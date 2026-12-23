"""Business case from the dataset's own numbers: how many returns do TrueTen's picks avoid?

  python evals/business_case.py --as-of 2026-11-20 --picks runs/holdout_risk/picks_explained.parquet

Everything except --cost-per-return is measured from the data. The cost per return is an assumption
(reverse shipping + handling + a lens that cannot be reused); pass Lenskart's real figure to replace it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fitrec import baselines, data, features, risk  # noqa: E402

C = pl.col


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="2026-11-20")
    ap.add_argument("--picks", default=str(ROOT / "runs/holdout_risk/picks_explained.parquet"))
    ap.add_argument("--cost-per-return", type=float, default=300.0, help="rupees; ASSUMPTION, replace with Lenskart's figure")
    ap.add_argument("--orders", type=float, default=1_000_000)
    a = ap.parse_args()
    pack = data.load()
    as_of = dt.datetime.combine(dt.date.fromisoformat(a.as_of), dt.time())
    hist = pack.events.filter(C("ts") < as_of)

    # 1. measured: how often an order comes back, by whether the frame fit the face
    o = hist.filter(C("event_type") == "order").select("shopper_id", "product_id").unique()
    r = hist.filter(C("event_type") == "return").select("shopper_id", "product_id", "return_reason").unique(["shopper_id", "product_id"])
    o = (o.join(r, on=["shopper_id", "product_id"], how="left")
         .join(pack.shoppers.select("shopper_id", "fit_frame_width_min_mm", "fit_frame_width_max_mm"), on="shopper_id")
         .join(pack.catalog.select("product_id", "frame_width_mm"), on="product_id")
         .with_columns(fits=C("frame_width_mm").is_between(C("fit_frame_width_min_mm"), C("fit_frame_width_max_mm")), returned=C("return_reason").is_not_null()))
    by_fit = o.group_by("fits").agg(orders=pl.len(), return_rate=C("returned").mean()).sort("fits")
    reasons = r.group_by("return_reason").len().with_columns(share=C("len") / C("len").sum()).sort("len", descending=True)

    # 2. predicted by the return-risk model: expected return rate of each list of ten
    rm = risk.fit(hist, pack.shoppers, pack.catalog, as_of)
    ours = pl.read_parquet(a.picks).select("shopper_id", "product_id")
    ids = ours["shopper_id"].unique().to_list()
    seg = ["size_band", "vision_band", "gender"]
    pop = baselines.segment_popular(hist, pack.shoppers, as_of).group_by(seg, maintain_order=True).head(10)
    base = pack.shoppers.filter(C("shopper_id").is_in(ids)).select("shopper_id", *seg).join(pop, on=seg).select("shopper_id", "product_id")
    p_ours = rm.score(ours, pack.shoppers, pack.catalog)["p_return"].mean()
    p_base = rm.score(base, pack.shoppers, pack.catalog)["p_return"].mean()
    fit_miss_base = (base.join(pack.shoppers.select("shopper_id", "fit_frame_width_min_mm", "fit_frame_width_max_mm"), on="shopper_id")
                     .join(pack.catalog.select("product_id", "frame_width_mm"), on="product_id")
                     .select((~C("frame_width_mm").is_between(C("fit_frame_width_min_mm"), C("fit_frame_width_max_mm"))).mean()).item())

    avoided = a.orders * (p_base - p_ours)
    out = {
        "measured_return_rate_by_fit": by_fit.to_dicts(),
        "return_reasons": reasons.to_dicts(),
        "risk_model_check": rm.metrics,
        "popular_list_out_of_fit_share": round(fit_miss_base, 4),
        "predicted_return_rate_popular_list": round(p_base, 4),
        "predicted_return_rate_trueten": round(p_ours, 4),
        "per_orders": a.orders,
        "returns_avoided": round(avoided),
        "cost_per_return_rs_ASSUMED": a.cost_per_return,
        "saving_rs": round(avoided * a.cost_per_return),
        "note": "Return rates by fit and return reasons are measured from the event log. List return rates are the risk model's prediction "
                "(check-set AUC above), assuming shoppers buy from the list. Cost per return is an assumption.",
    }
    (ROOT / "runs").mkdir(exist_ok=True)
    (ROOT / "runs" / "business_case.json").write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
