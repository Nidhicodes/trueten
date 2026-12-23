"""Post-deploy monitor: after picks go live, score them against what shoppers actually did.

  python -m fitrec.monitor --picks out/submission.csv --as-of 2026-12-04 --data <dir with newer events>
  python -m fitrec.monitor ... --retrain-on-alert     # closes the loop: retrain and re-rank on alert

Checks, each against a floor or ceiling taken from the holdout we shipped with:
  hit@10           share of buyers since go-live whose purchase was in their ten
  out-of-fit picks any frame outside the fit window in the live file (must be 0)
  pick return rate returns among purchases that came from our lists
  coverage         share of live lists that still have 10 frames
  trend drift      looks whose verified status changed since go-live (rising -> fading, etc.)
Writes monitor_report.json and exits 1 on any alert, so a scheduler can page or retrain.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import polars as pl

from . import data, trends

C = pl.col
DEFAULT_LIMITS = {"hit@10_min": 0.20, "out_of_fit_max": 0.0, "pick_return_rate_max": 0.08, "coverage_min": 0.99}


def evaluate(pack: data.Pack, picks: pl.DataFrame, as_of: dt.datetime, until: dt.datetime | None, limits: dict) -> dict:
    ev = pack.events.filter(C("ts") >= as_of)
    if until is not None:
        ev = ev.filter(C("ts") < until)
    long = (picks.with_columns(C("product_ids").str.split(";")).explode("product_ids")
            .rename({"product_ids": "product_id"}).drop_nulls("product_id"))
    ids = picks["shopper_id"].to_list()

    orders = ev.filter((C("event_type") == "order") & C("shopper_id").is_in(ids)).select("shopper_id", "product_id").unique()
    buyers = orders["shopper_id"].n_unique()
    hit_buyers = orders.join(long, on=["shopper_id", "product_id"], how="semi")["shopper_id"].n_unique()
    from_list = orders.join(long, on=["shopper_id", "product_id"], how="semi")
    rets = ev.filter(C("event_type") == "return").select("shopper_id", "product_id").unique()
    list_returns = from_list.join(rets, on=["shopper_id", "product_id"], how="semi").height

    fit = (long.join(pack.shoppers.select("shopper_id", "fit_frame_width_min_mm", "fit_frame_width_max_mm"), on="shopper_id", how="left")
           .join(pack.catalog.select("product_id", "frame_width_mm"), on="product_id", how="left"))
    out_of_fit = fit.select((~C("frame_width_mm").is_between(C("fit_frame_width_min_mm"), C("fit_frame_width_max_mm"))).fill_null(True).mean()).item()
    coverage = (picks["product_ids"].fill_null("").str.split(";").list.len() >= 10).mean()

    hist_then = pack.events.filter(C("ts") < as_of)
    now = (until or pack.events["ts"].max() + dt.timedelta(seconds=1))
    t_then = trends.analyse(pack.trends, pack.catalog, hist_then, as_of)["themes"].select("theme", pl.col("status").alias("status_then"))
    t_now = trends.analyse(pack.trends, pack.catalog, pack.events.filter(C("ts") < now), now)["themes"].select("theme", "status")
    drift = t_then.join(t_now, on="theme").filter(C("status_then") != C("status")).to_dicts()

    m = {
        "window": [str(as_of), str(now)], "buyers": buyers,
        "hit@10": round(hit_buyers / buyers, 4) if buyers else None,
        "out_of_fit": round(out_of_fit, 4), "coverage": round(float(coverage), 4),
        "purchases_from_lists": from_list.height,
        "pick_return_rate": round(list_returns / from_list.height, 4) if from_list.height else None,
        "trend_drift": drift,
    }
    alerts = []
    if m["hit@10"] is not None and m["hit@10"] < limits["hit@10_min"]:
        alerts.append({"check": "hit@10", "value": m["hit@10"], "limit": limits["hit@10_min"], "action": "retrain the ranker on recent events"})
    if m["out_of_fit"] > limits["out_of_fit_max"]:
        alerts.append({"check": "out_of_fit", "value": m["out_of_fit"], "limit": 0, "action": "stop serving: the guard was bypassed or shopper scans changed"})
    if m["pick_return_rate"] is not None and m["pick_return_rate"] > limits["pick_return_rate_max"]:
        alerts.append({"check": "pick_return_rate", "value": m["pick_return_rate"], "limit": limits["pick_return_rate_max"], "action": "retrain the return-risk guard and tighten its tiers"})
    if m["coverage"] < limits["coverage_min"]:
        alerts.append({"check": "coverage", "value": m["coverage"], "limit": limits["coverage_min"], "action": "check the catalogue feed: too few frames fit"})
    if drift:
        alerts.append({"check": "trend_drift", "value": len(drift), "limit": 0, "action": "re-rank with the current trend verdicts"})
    m["alerts"] = alerts
    m["status"] = "ALERT" if alerts else "OK"
    return m


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fitrec.monitor")
    ap.add_argument("--data", default=str(data.DEFAULT_DIR))
    ap.add_argument("--picks", required=True, help="the submission.csv that went live")
    ap.add_argument("--as-of", required=True, help="go-live date of those picks")
    ap.add_argument("--until", default=None)
    ap.add_argument("--out", default="runs/monitor")
    ap.add_argument("--retrain-on-alert", action="store_true")
    a = ap.parse_args(argv)
    pack = data.load(a.data)
    as_of = dt.datetime.combine(dt.date.fromisoformat(a.as_of), dt.time())
    until = dt.datetime.combine(dt.date.fromisoformat(a.until), dt.time()) if a.until else None
    picks = pl.read_csv(a.picks, infer_schema_length=0)
    rep = evaluate(pack, picks, as_of, until, DEFAULT_LIMITS)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if rep["alerts"] and a.retrain_on_alert:
        from .__main__ import main as run
        new_as_of = (until or pack.events["ts"].max()).date()
        test = out / "relaunch_test.csv"
        picks.select("shopper_id").with_columns(as_of=pl.lit(str(new_as_of))).write_csv(test)
        run(["run", "--data", a.data, "--test", str(test), "--as-of", str(new_as_of), "--out", str(out / "relaunch")])
        rep["retrained"] = {"as_of": str(new_as_of), "out": str(out / "relaunch")}
    (out / "monitor_report.json").write_text(json.dumps(rep, indent=2, default=str))
    print(json.dumps(rep, indent=2, default=str))
    return 1 if rep["alerts"] else 0


if __name__ == "__main__":
    sys.exit(main())
