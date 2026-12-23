"""Return-risk guard model: a second, independent model that predicts whether a pick will come back.

The ranker learns what shoppers buy. This model learns what they return, from the return events in
the log, with its own features. It never sees the ranker's score. At pick time it sorts every
candidate into a risk tier:

  low      shown as is
  medium   shown, flagged "try in store first"
  high     blocked, and the list is refilled from the next candidate

The hard rules in guard.py (fit window, launch date, past returns, lens power) run before it, so the
model only has to judge risk among frames that are already allowed.
"""
from __future__ import annotations

import datetime as dt

import lightgbm as lgb
import numpy as np
import polars as pl

from . import features

C = pl.col
RISK_FEATURES = [
    "fit_gap", "fit_signed", "price", "lens_width_mm", "lens_height_mm", "weight_g", "rimless", "is_sun", "high_power", "power_clash",
    "gender_match", "sph_min", "cyl_max", "age_years", "lift_face_shape_frame_shape", "prod_ret_rate", "prod_suit_rate", "shopper_returns",
]
# Tier cut-offs on predicted return probability. The base return rate in the log is about 8%.
MEDIUM, HIGH = 0.15, 0.30


def _shape_lift(orders: pl.DataFrame) -> pl.DataFrame:
    g = orders.group_by("face_shape", "frame_shape").agg(n=pl.len())
    g = g.with_columns(ns=C("n").sum().over("face_shape"), nf=C("n").sum().over("frame_shape"), N=C("n").sum())
    return g.with_columns(((C("n") + 1) * C("N") / ((C("ns") + 1) * (C("nf") + 1))).log().alias("lift_face_shape_frame_shape")).select("face_shape", "frame_shape", "lift_face_shape_frame_shape")


def _context(history: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame):
    orders = history.filter(C("event_type") == "order").select("shopper_id", "product_id", "ts")
    rets = history.filter(C("event_type") == "return").select("shopper_id", "product_id", "return_reason").unique(["shopper_id", "product_id"])
    o = orders.join(rets, on=["shopper_id", "product_id"], how="left").with_columns(returned=C("return_reason").is_not_null())
    prod = o.group_by("product_id").agg(n=pl.len(), r=C("returned").sum(), s=(C("return_reason") == "didnt_suit_me").sum())
    prod = prod.with_columns(prod_ret_rate=(C("r") + 0.8) / (C("n") + 10), prod_suit_rate=(C("s") + 0.3) / (C("n") + 10)).select("product_id", "prod_ret_rate", "prod_suit_rate")
    shop = rets.group_by("shopper_id").agg(shopper_returns=pl.len())
    lift = _shape_lift(o.join(shoppers.select("shopper_id", "face_shape"), on="shopper_id").join(catalog.select("product_id", "frame_shape"), on="product_id"))
    return o, prod, shop, lift


def frame(pairs: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame, prod, shop, lift) -> pl.DataFrame:
    """Risk features for (shopper_id, product_id) pairs. Uses only the records, never the ranker."""
    keep_s = ["shopper_id", "gender", "age_years", "face_shape", "face_width_mm", "sph_right", "sph_left", "cyl_right", "cyl_left"]
    keep_p = ["product_id", "frame_shape", "product_gender", "classification", "rim_type", "price", "frame_width_mm", "lens_width_mm", "lens_height_mm", "weight_g"]
    df = pairs.select("shopper_id", "product_id").join(shoppers.select(keep_s), on="shopper_id").join(catalog.select(keep_p), on="product_id")
    df = df.join(prod, on="product_id", how="left").join(shop, on="shopper_id", how="left").join(lift, on=["face_shape", "frame_shape"], how="left")
    sph_min = pl.min_horizontal("sph_right", "sph_left")
    return df.with_columns(
        fit_gap=(C("frame_width_mm") - C("face_width_mm")).abs(), fit_signed=C("frame_width_mm") - C("face_width_mm"),
        rimless=(C("rim_type") == "Rimless").cast(pl.Int8), is_sun=(C("classification") == "sunglasses").cast(pl.Int8),
        high_power=(sph_min <= -5).cast(pl.Int8), sph_min=sph_min, cyl_max=pl.min_horizontal("cyl_right", "cyl_left").abs(),
        gender_match=(((C("gender") == "male") & (C("product_gender") != "Women")) | ((C("gender") == "female") & (C("product_gender") != "Men"))).cast(pl.Int8),
        shopper_returns=C("shopper_returns").fill_null(0),
        prod_ret_rate=C("prod_ret_rate").fill_null(0.08), prod_suit_rate=C("prod_suit_rate").fill_null(0.03),
    ).with_columns(power_clash=C("high_power") * ((C("rimless") == 1) | (C("lens_width_mm") > 54)).cast(pl.Int8))


def _m(df):
    return df.select([C(c).cast(pl.Float32) for c in RISK_FEATURES]).to_numpy()


class RiskModel:
    def __init__(self, booster, prod, shop, lift, metrics):
        self.booster, self.prod, self.shop, self.lift, self.metrics = booster, prod, shop, lift, metrics

    def score(self, pairs: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame) -> pl.DataFrame:
        f = frame(pairs, shoppers, catalog, self.prod, self.shop, self.lift)
        p = self.booster.predict(_m(f))
        return f.select("shopper_id", "product_id").with_columns(
            p_return=pl.Series(p),
        ).with_columns(risk_tier=pl.when(C("p_return") >= HIGH).then(pl.lit("high")).when(C("p_return") >= MEDIUM).then(pl.lit("medium")).otherwise(pl.lit("low")))


def fit(history: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame, as_of: dt.datetime, settle_days: int = 30) -> RiskModel:
    """Point-in-time training, so no order ever sees its own return in its features.

    context  : orders and returns before t0 -> product return rates, shopper return counts, shape lifts
    train    : orders in [t0, t1), labelled by whether they came back
    check    : orders in [t1, as_of - settle_days), same labels, never trained on
    Serving uses context from all history before as_of.
    """
    t1 = as_of - dt.timedelta(days=settle_days + 30)
    t0 = t1 - dt.timedelta(days=90)
    o_all, _, _, _ = _context(history, shoppers, catalog)
    _, prod0, shop0, lift0 = _context(history.filter(C("ts") < t0), shoppers, catalog)
    tr = o_all.filter((C("ts") >= t0) & (C("ts") < t1)).unique(["shopper_id", "product_id"])
    te = o_all.filter((C("ts") >= t1) & (C("ts") < as_of - dt.timedelta(days=settle_days))).unique(["shopper_id", "product_id"])
    ftr = frame(tr, shoppers, catalog, prod0, shop0, lift0).join(tr.select("shopper_id", "product_id", "returned"), on=["shopper_id", "product_id"])
    # the check set may use context up to t1, which is still before every check order
    _, prod1, shop1, lift1 = _context(history.filter(C("ts") < t1), shoppers, catalog)
    fte = frame(te, shoppers, catalog, prod1, shop1, lift1).join(te.select("shopper_id", "product_id", "returned"), on=["shopper_id", "product_id"])
    params = dict(objective="binary", learning_rate=0.05, num_leaves=31, min_data_in_leaf=200, feature_fraction=0.9, verbose=-1, seed=7)
    b = lgb.train(params, lgb.Dataset(_m(ftr), label=ftr["returned"].cast(pl.Int8).to_numpy(), feature_name=RISK_FEATURES), num_boost_round=250)
    p = b.predict(_m(fte))
    y = fte["returned"].to_numpy().astype(int)
    metrics = {"train_orders": ftr.height, "check_orders": fte.height, "base_return_rate": round(float(y.mean()), 4), "auc": round(_auc(y, p), 4)}
    for name, lo, hi in [("low", 0, MEDIUM), ("medium", MEDIUM, HIGH), ("high", HIGH, 1.01)]:
        m = (p >= lo) & (p < hi)
        metrics[f"{name}_share"] = round(float(m.mean()), 4)
        metrics[f"{name}_actual_return_rate"] = round(float(y[m].mean()), 4) if m.any() else None
    _, prod, shop, lift = _context(history, shoppers, catalog)
    return RiskModel(b, prod, shop, lift, metrics)


def _auc(y: np.ndarray, p: np.ndarray) -> float:
    order = np.argsort(p)
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, len(p) + 1)
    pos = y == 1
    n1, n0 = pos.sum(), (~pos).sum()
    return float((ranks[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else float("nan")
