"""One command, new data in, submission out.

  python -m fitrec run  --data data/t2/public --out out          # official: test_shoppers.csv as of 4 Dec
  python -m fitrec eval --data data/t2/public --as-of 2026-11-20  # local 14-day holdout with scores
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import polars as pl

from . import data, explain, features, graph, guard, metrics, model, risk, trends

# Compute price for the cost line: AWS c7g.2xlarge on-demand, us-east-1 ($0.29/h), at Rs 85/$.
RS_PER_HOUR = 0.29 * 85


class Trace:
    def __init__(self, out: Path):
        self.f = (out / "trace.jsonl").open("w")
        self.t0 = time.time()
        self.steps = []

    def step(self, name: str, t: float, **kw):
        rec = {"step": name, "secs": round(time.time() - t, 3), **kw}
        self.steps.append(rec)
        self.f.write(json.dumps(rec, default=str) + "\n")
        self.f.flush()
        print(f"[{name}] " + json.dumps({k: v for k, v in rec.items() if k != "step"}, default=str), flush=True)

    def total(self):
        return time.time() - self.t0


def pipeline(pack: data.Pack, split: data.Split, out: Path, use_trends: bool = True, ranker: str | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    tr = Trace(out)

    t = time.time()
    tres = trends.analyse(pack.trends, pack.catalog, split.history, split.as_of)
    themes = tres["themes"]
    st = tres["posts"].group_by("status").len()
    (out / "trends.json").write_text(json.dumps({
        "as_of": str(split.as_of.date()),
        "themes": themes.to_dicts(),
        "gaps": themes.filter(pl.col("status") == "gap")["theme"].to_list(),
        "theme_products": {k: v for k, v in tres["theme_products"].group_by("theme").agg(pl.col("product_id")).rows()},
    }, indent=1, default=str))
    tres["posts"].write_csv(out / "trend_post_log.csv")
    tr.step("trends", t, posts=dict(st.rows()), rising=themes.filter(pl.col("status") == "rising")["theme"].to_list(),
            gaps=themes.filter(pl.col("status") == "gap")["theme"].to_list(), llm_calls=0)

    t = time.time()
    if ranker:
        import lightgbm as lgb
        booster = lgb.Booster(model_file=ranker)
        tr.step("load_ranker", t, path=ranker, trees=booster.num_trees())
    else:
        booster = model.fit(pack, split.as_of, use_trends=use_trends, log=lambda m: None)
        booster.save_model(str(out / "ranker.txt"))
        tr.step("train_ranker", t, windows=model.TRAIN_WINDOWS, trees=booster.num_trees())

    t = time.time()
    boost = trends.boost(tres) if use_trends else None
    cat = features.enrich_catalog(pack.catalog)
    f = features.build(split.history, pack.shoppers, cat, pack.stock, split.test_ids, split.as_of, trend_boost=boost)
    tr.step("candidates_features", t, shoppers=len(split.test_ids), rows=f.height, per_shopper=round(f.height / max(1, len(split.test_ids)), 1))

    t = time.time()
    scored = model.rank(booster, f)
    tr.step("rank", t)

    t = time.time()
    rm = risk.fit(split.history, pack.shoppers, pack.catalog, split.as_of)
    (out / "risk_model.json").write_text(json.dumps(rm.metrics, indent=2))
    tr.step("train_risk_guard", t, **rm.metrics)

    t = time.time()
    picks, rejected = guard.apply(scored, split.history, split.as_of, risk=rm, shoppers=pack.shoppers, catalog=cat)
    rejected.write_csv(out / "guard_rejections.csv")
    picks, exceptions = guard.backfill(picks, pack.shoppers, cat, split.history, split.as_of, split.test_ids)
    exceptions.write_csv(out / "exceptions_for_stylist.csv")
    aud = guard.audit(picks, split.history, split.as_of)
    by_reason = rejected.with_columns(pl.col("reason").str.split(",")).explode("reason").group_by("reason").len()
    tiers = dict(picks.group_by("risk_tier").len().rows()) if "risk_tier" in picks.columns else {}
    exp_ret = float(picks["p_return"].mean()) if "p_return" in picks.columns else None
    tr.step("guard", t, rejected=rejected.height, by_reason=dict(by_reason.rows()), exceptions=exceptions.height, pick_tiers=tiers,
            expected_return_rate_of_picks=round(exp_ret, 4) if exp_ret is not None else None, audit=aud)
    if not aud["ok"]:
        raise SystemExit(f"guard audit failed: {aud}")

    t = time.time()
    theme_of = None
    if use_trends:
        rising = themes.filter(pl.col("status") == "rising")["theme"].to_list()
        theme_of = (tres["theme_products"].filter(pl.col("theme").is_in(rising))
                    .group_by("product_id").agg(trend_theme=pl.col("theme").first()))
    exp = explain.reasons(picks, theme_of)
    exp.select([c for c in ["shopper_id", "product_id", "score", "product_name", "frame_shape", "frame_color", "price", "image_url", "fit", "why", "risk_tier", "p_return"] if c in exp.columns]).write_parquet(out / "picks_explained.parquet")
    recs = picks.group_by("shopper_id", maintain_order=True).agg(product_ids=pl.col("product_id"))
    sub = (pl.DataFrame({"shopper_id": split.test_ids}).join(recs, on="shopper_id", how="left")
           .with_columns(product_ids=pl.col("product_ids").list.join(";")))
    sub.write_csv(out / "submission.csv")
    tr.step("write", t, rows=sub.height, empty=int(sub["product_ids"].is_null().sum()))

    t = time.time()
    mem = graph.Memory.build(split.history, pack.catalog, split.as_of)
    mem.save(out / "memory")
    tr.step("memory", t, rows=mem.rows.height, as_of=str(mem.as_of))

    total = tr.total()
    n = len(split.test_ids)
    summary = {
        "shoppers": n, "total_secs": round(total, 1), "ms_per_10_picks": round(1000 * total / n, 2),
        "rs_per_1000_shoppers": round(RS_PER_HOUR * total / 3600 / n * 1000, 4), "llm_calls": 0,
        "guard": aud, "risk_model": rm.metrics,
        "expected_return_rate_of_picks": round(exp_ret, 4) if exp_ret is not None else None,
    }
    if split.truth is not None:
        summary["score"] = metrics.score(recs, split.truth, pack.shoppers, pack.catalog)
    tr.step("summary", time.time(), **summary)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fitrec")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="recommend for test_shoppers.csv")
    r.add_argument("--data", default=str(data.DEFAULT_DIR))
    r.add_argument("--test", default=None, help="defaults to <data>/test_shoppers.csv")
    r.add_argument("--out", default="out")
    r.add_argument("--as-of", default=None, help="defaults to the as_of column of the test file")
    r.add_argument("--no-trends", action="store_true")
    r.add_argument("--ranker", default=None, help="reuse a saved ranker.txt instead of retraining")
    e = sub.add_parser("eval", help="score on a local 14-day holdout")
    e.add_argument("--data", default=str(data.DEFAULT_DIR))
    e.add_argument("--as-of", default="2026-11-20")
    e.add_argument("--out", default="runs/holdout")
    e.add_argument("--no-trends", action="store_true")
    a = ap.parse_args(argv)

    pack = data.load(a.data)
    if a.cmd == "run":
        test = Path(a.test) if a.test else Path(a.data) / "test_shoppers.csv"
        tdf = pl.read_csv(test, infer_schema_length=0)  # all strings: ids like "S0001" must never become ints
        tdf = (tdf.with_columns(pl.col("shopper_id").str.strip_chars()).filter(pl.col("shopper_id").is_not_null() & (pl.col("shopper_id") != ""))
               .unique("shopper_id", keep="first", maintain_order=True))
        if "as_of" not in tdf.columns:
            tdf = tdf.with_columns(as_of=pl.lit("2026-12-04"))
        as_of = dt.date.fromisoformat(a.as_of or str(tdf["as_of"][0]))
        t0 = dt.datetime.combine(as_of, dt.time())
        split = data.Split(as_of=t0, history=pack.events.filter(pl.col("ts") < t0), test_ids=tdf["shopper_id"].to_list(), truth=None)
    else:
        split = data.local_split(pack, dt.date.fromisoformat(a.as_of))
    s = pipeline(pack, split, Path(a.out), use_trends=not a.no_trends, ranker=getattr(a, "ranker", None))
    print(json.dumps(s, indent=2, default=str))


if __name__ == "__main__":
    sys.exit(main())
