"""The two reference recommenders from the README, rebuilt so our eval can be checked against them."""
from __future__ import annotations

import datetime as dt

import polars as pl

K = 10


def _fit_pairs(shoppers: pl.DataFrame, catalog: pl.DataFrame, cand: pl.DataFrame) -> pl.DataFrame:
    """Keep only (shopper, product) rows whose frame width is inside the shopper's fit window."""
    return (
        cand.join(shoppers.select("shopper_id", "fit_frame_width_min_mm", "fit_frame_width_max_mm"), on="shopper_id")
        .join(catalog.select("product_id", "frame_width_mm"), on="product_id")
        .filter(pl.col("frame_width_mm").is_between(pl.col("fit_frame_width_min_mm"), pl.col("fit_frame_width_max_mm")))
        .drop("fit_frame_width_min_mm", "fit_frame_width_max_mm", "frame_width_mm")
    )


def segment_popular(history: pl.DataFrame, shoppers: pl.DataFrame, as_of: dt.datetime, days: int = 60, top: int = 60) -> pl.DataFrame:
    """Top products by orders in the last `days`, per (size_band, vision_band, gender)."""
    seg = ["size_band", "vision_band", "gender"]
    recent = history.filter((pl.col("event_type") == "order") & (pl.col("ts") >= as_of - dt.timedelta(days=days)))
    return (
        recent.join(shoppers.select("shopper_id", *seg), on="shopper_id")
        .group_by(*seg, "product_id").agg(n=pl.len())
        .sort("n", descending=True)
        .group_by(*seg, maintain_order=True).head(top)
    )


def popular(split, pack, fit_filter: bool = False) -> pl.DataFrame:
    seg = ["size_band", "vision_band", "gender"]
    pop = segment_popular(split.history, pack.shoppers, split.as_of)
    test = pack.shoppers.filter(pl.col("shopper_id").is_in(split.test_ids)).select("shopper_id", *seg)
    cand = test.join(pop, on=seg, how="left").select("shopper_id", "product_id", "n").drop_nulls("product_id")
    if fit_filter:
        cand = _fit_pairs(pack.shoppers, pack.catalog, cand)
    return (
        cand.sort("n", descending=True).group_by("shopper_id", maintain_order=True)
        .agg(product_ids=pl.col("product_id").head(K))
    )


def history_then_popular(split, pack) -> pl.DataFrame:
    w = {"view": 1.0, "try_on": 3.0, "add_to_cart": 6.0}
    h = split.history.filter(pl.col("shopper_id").is_in(split.test_ids) & pl.col("event_type").is_in(list(w)))
    own = (
        h.with_columns(s=pl.col("event_type").replace_strict(w, default=0.0))
        .group_by("shopper_id", "product_id").agg(s=pl.col("s").sum(), last=pl.col("ts").max())
        .with_columns(n=pl.col("s") * 1e6)
        .select("shopper_id", "product_id", "n")
    )
    seg = ["size_band", "vision_band", "gender"]
    pop = segment_popular(split.history, pack.shoppers, split.as_of)
    test = pack.shoppers.filter(pl.col("shopper_id").is_in(split.test_ids)).select("shopper_id", *seg)
    fill = test.join(pop, on=seg).select("shopper_id", "product_id", pl.col("n").cast(pl.Float64))
    cand = pl.concat([own, fill]).group_by("shopper_id", "product_id").agg(pl.col("n").max())
    cand = _fit_pairs(pack.shoppers, pack.catalog, cand)
    return cand.sort("n", descending=True).group_by("shopper_id", maintain_order=True).agg(product_ids=pl.col("product_id").head(K))
