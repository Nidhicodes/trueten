"""Scoring that matches the Track 02 brief: hit@10, recall@10, first-time split, fit misses."""
from __future__ import annotations

import polars as pl


def score(recs: pl.DataFrame, truth: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame) -> dict:
    """recs: shopper_id, product_ids (list[str], best first). truth: shopper_id, product_id, first_time."""
    long = recs.explode("product_ids").rename({"product_ids": "product_id"}).drop_nulls("product_id")
    fit = (
        long.join(shoppers.select("shopper_id", "fit_frame_width_min_mm", "fit_frame_width_max_mm"), on="shopper_id", how="left")
        .join(catalog.select("product_id", "frame_width_mm"), on="product_id", how="left")
        .with_columns(
            fits=(pl.col("frame_width_mm") >= pl.col("fit_frame_width_min_mm"))
            & (pl.col("frame_width_mm") <= pl.col("fit_frame_width_max_mm"))
        )
    )
    fit_miss_rate = 1.0 - fit["fits"].fill_null(False).mean()
    good = fit.filter(pl.col("fits")).select("shopper_id", "product_id")

    buyers = truth.group_by("shopper_id").agg(pl.col("first_time").first(), n_bought=pl.len())
    hits = truth.join(good, on=["shopper_id", "product_id"], how="inner").group_by("shopper_id").agg(n_hit=pl.len())
    b = buyers.join(hits, on="shopper_id", how="left").with_columns(pl.col("n_hit").fill_null(0))
    b = b.with_columns(hit=pl.col("n_hit") > 0, recall=pl.col("n_hit") / pl.col("n_bought").clip(upper_bound=10))

    def part(df):
        return {"n": df.height, "hit@10": round(df["hit"].mean() or 0.0, 4), "recall@10": round(df["recall"].mean() or 0.0, 4)}

    return {
        "all": part(b),
        "returning": part(b.filter(~pl.col("first_time"))),
        "first_time": part(b.filter(pl.col("first_time"))),
        "fit_miss_rate": round(fit_miss_rate, 4),
        "covered_buyers": int(b.join(recs.select("shopper_id"), on="shopper_id", how="semi").height),
    }
