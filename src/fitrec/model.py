"""LightGBM LambdaRank over the candidate features, trained on earlier 14-day windows."""
from __future__ import annotations

import datetime as dt
import time

import lightgbm as lgb
import numpy as np
import polars as pl

from . import data, features

K = 10
TRAIN_WINDOWS = 3          # how many earlier 14-day windows to learn from
MAX_TRAIN_BUYERS = 10000    # per window, to bound memory and time


def _trend(pack, as_of, use_trends):
    if not use_trends:
        return None
    from . import trends
    return trends.boost_at(pack.trends, pack.catalog, pack.events, as_of)


def _train_frame(pack, cat, as_of: dt.datetime, seed: int, use_trends=True) -> pl.DataFrame:
    split = data.local_split(pack, as_of.date(), seed=seed)
    trend = _trend(pack, split.as_of, use_trends)
    buyers = split.truth["shopper_id"].unique().sample(n=min(MAX_TRAIN_BUYERS, split.truth["shopper_id"].n_unique()), seed=seed).to_list()
    f = features.build(split.history, pack.shoppers, cat, pack.stock, buyers, split.as_of, trend_boost=trend)
    lab = split.truth.select("shopper_id", "product_id").with_columns(label=pl.lit(1))
    f = f.join(lab, on=["shopper_id", "product_id"], how="left").with_columns(pl.col("label").fill_null(0))
    # groups with no positive teach nothing to a ranker
    keep = f.group_by("shopper_id").agg(pl.col("label").max()).filter(pl.col("label") > 0)["shopper_id"]
    return f.filter(pl.col("shopper_id").is_in(keep.to_list())).sort("shopper_id")


def fit(pack, as_of: dt.datetime, use_trends=True, log=print) -> lgb.Booster:
    cat = features.enrich_catalog(pack.catalog)
    frames = []
    for i in range(1, TRAIN_WINDOWS + 1):
        t = time.time()
        fr = _train_frame(pack, cat, as_of - dt.timedelta(days=14 * i), seed=i, use_trends=use_trends)
        log(f"  train window -{14*i}d: {fr.height:,} rows, {fr['shopper_id'].n_unique():,} groups, {time.time()-t:.1f}s")
        frames.append(fr)
    tr = pl.concat(frames, how="diagonal_relaxed").sort("shopper_id")
    groups = tr.group_by("shopper_id", maintain_order=True).len()["len"].to_numpy()
    ds = lgb.Dataset(features.matrix(tr), label=tr["label"].to_numpy(), group=groups, feature_name=features.FEATURES)
    params = dict(objective="lambdarank", metric="ndcg", eval_at=[10], learning_rate=0.05, num_leaves=63,
                  min_data_in_leaf=100, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, verbose=-1, seed=7)
    return lgb.train(params, ds, num_boost_round=300)


def rank(booster, f: pl.DataFrame) -> pl.DataFrame:
    f = f.with_columns(score=pl.Series(booster.predict(features.matrix(f)), dtype=pl.Float64))
    return f.sort(["shopper_id", "score"], descending=[False, True])


def recommend(split, pack, use_trends=True, booster=None, return_scored: bool = False, log=print):
    trend = _trend(pack, split.as_of, use_trends)
    if booster is None:
        booster = fit(pack, split.as_of, use_trends=use_trends, log=log)
    cat = features.enrich_catalog(pack.catalog)
    f = features.build(split.history, pack.shoppers, cat, pack.stock, split.test_ids, split.as_of, trend_boost=trend)
    scored = rank(booster, f)
    recs = scored.group_by("shopper_id", maintain_order=True).agg(product_ids=pl.col("product_id").head(K))
    return (recs, scored, booster) if return_scored else recs
