"""Candidate generation and features over structured records (shopper, frame, store stock, events).

Every feature is computed from events strictly before `as_of`, so the same code runs on the local
holdout and on the official 4 Dec test without leaking the future.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl

EVENT_W = {"view": 1.0, "try_on": 3.0, "add_to_cart": 6.0, "order": 10.0}
TASTE_ATTRS = ["frame_shape", "rim_type", "mat_fam", "colour_fam", "price_tier", "brand_fam"]

_COLOUR_FAM = [
    ("transparent", "clear"), ("crystal", "clear"), ("clear", "clear"),
    ("tortoise", "tortoise"), ("havana", "tortoise"), ("brown", "brown"),
    ("black", "black"), ("gunmetal", "grey"), ("grey", "grey"), ("gray", "grey"),
    ("gold", "gold"), ("silver", "silver"), ("rose", "pink"), ("pink", "pink"),
    ("blue", "blue"), ("navy", "blue"), ("green", "green"), ("red", "red"),
    ("maroon", "red"), ("wine", "red"), ("purple", "purple"), ("violet", "purple"),
    ("white", "white"), ("nude", "pastel"), ("peach", "pastel"), ("lilac", "pastel"),
    ("beige", "pastel"), ("yellow", "yellow"), ("orange", "orange"),
]


def colour_family(c: str | None) -> str:
    s = (c or "").lower()
    for k, fam in _COLOUR_FAM:
        if k in s:
            return fam
    return "other"


def enrich_catalog(catalog: pl.DataFrame) -> pl.DataFrame:
    cuts = [1000.0, 2000.0, 3000.0, 5000.0]  # fixed rupee tiers; catalogue quantiles collide on round prices
    return catalog.with_columns(
        colour_fam=pl.col("frame_color").map_elements(colour_family, return_dtype=pl.String),
        brand_fam=pl.col("brand_name").str.replace(" Online", "", literal=True),
        mat_fam=pl.when(pl.col("frame_material").str.contains("(?i)acetate")).then(pl.lit("acetate"))
        .when(pl.col("frame_material").str.contains("(?i)steel|metal|titanium|alloy")).then(pl.lit("metal"))
        .when(pl.col("frame_material").str.contains("(?i)tr90|ultem")).then(pl.lit("tr90"))
        .otherwise(pl.lit("plastic")),
        price_tier=pl.col("price").cut(list(cuts), labels=["p1", "p2", "p3", "p4", "p5"]).cast(pl.String),
    )


def _fits() -> pl.Expr:
    return pl.col("frame_width_mm").is_between(pl.col("fit_frame_width_min_mm"), pl.col("fit_frame_width_max_mm"))


def build(history: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame, stock: pl.DataFrame,
          test_ids: list[str], as_of: dt.datetime, n_pop: int = 900, trend_boost: pl.DataFrame | None = None) -> pl.DataFrame:
    cat = enrich_catalog(catalog) if "colour_fam" not in catalog.columns else catalog
    sh = shoppers.filter(pl.col("shopper_id").is_in(test_ids))
    hist = history.join(cat.select("product_id", *TASTE_ATTRS, "price", "product_gender"), on="product_id", how="left")

    # ---------- candidates: own interactions + segment popularity (gender x size band) ----------
    def recent(days):
        return history.filter(pl.col("ts") >= as_of - dt.timedelta(days=days))

    r30 = recent(30).filter(pl.col("event_type").is_in(["order", "add_to_cart", "try_on"]))
    seg_pop = (
        r30.with_columns(w=pl.col("event_type").replace_strict(EVENT_W, default=0.0))
        .join(shoppers.select("shopper_id", "gender", "size_band"), on="shopper_id")
        .group_by("gender", "size_band", "product_id").agg(seg_pop30=pl.col("w").sum())
    )
    seg_top = seg_pop.sort("seg_pop30", descending=True).group_by("gender", "size_band", maintain_order=True).head(n_pop)
    own_raw = history.filter(pl.col("shopper_id").is_in(test_ids) & (pl.col("product_id") != ""))
    own = own_raw.group_by("shopper_id", "product_id").agg(
        own_view=(pl.col("event_type") == "view").sum(),
        own_try=(pl.col("event_type") == "try_on").sum(),
        own_cart=(pl.col("event_type") == "add_to_cart").sum(),
        own_order=(pl.col("event_type") == "order").sum(),
        own_return=(pl.col("event_type") == "return").sum(),
        own_days=(as_of - pl.col("ts").max()).dt.total_hours() / 24.0,
    )
    cand = pl.concat([
        sh.select("shopper_id", "gender", "size_band").join(seg_top.select("gender", "size_band", "product_id"), on=["gender", "size_band"]).select("shopper_id", "product_id"),
        own.select("shopper_id", "product_id"),
    ]).unique()

    if trend_boost is not None and trend_boost.height:
        # rising-trend products that fit the shopper's segment join the candidate pool
        tb = sh.select("shopper_id").join(trend_boost.select("product_id").head(300), how="cross")
        cand = pl.concat([cand, tb]).unique()

    # ---------- fit guard: drop anything outside the shopper's frame-width window ----------
    cand = (
        cand.join(sh, on="shopper_id")
        .join(cat, on="product_id")
        .filter(_fits())
    )

    # ---------- product-level popularity and momentum ----------
    ord_ = history.filter(pl.col("event_type").is_in(["order", "add_to_cart", "try_on"])).with_columns(w=pl.col("event_type").replace_strict(EVENT_W, default=0.0))
    def pop(days, name):
        return ord_.filter(pl.col("ts") >= as_of - dt.timedelta(days=days)).group_by("product_id").agg(pl.col("w").sum().alias(name))
    prod = pop(7, "pop7").join(pop(30, "pop30"), on="product_id", how="full", coalesce=True).join(pop(120, "pop120"), on="product_id", how="full", coalesce=True).fill_null(0)
    prod = prod.with_columns(mom=(pl.col("pop7") / 7 + 0.1) / (pl.col("pop120") / 120 + 0.1))
    ret = history.filter(pl.col("event_type") == "return").group_by("product_id").agg(n_ret=pl.len())
    nord = history.filter(pl.col("event_type") == "order").group_by("product_id").agg(n_ord=pl.len())
    prod = prod.join(ret, on="product_id", how="left").join(nord, on="product_id", how="left").fill_null(0).with_columns(ret_rate=(pl.col("n_ret") + 0.5) / (pl.col("n_ord") + 5))

    # ---------- shopper taste: weighted share of interactions per attribute value, vs base rate ----------
    hw = hist.filter(pl.col("shopper_id").is_in(test_ids) & pl.col("event_type").is_in(list(EVENT_W))).with_columns(w=pl.col("event_type").replace_strict(EVENT_W, default=0.0))
    tot = hw.group_by("shopper_id").agg(taste_n=pl.len(), taste_w=pl.col("w").sum(), price_med=pl.col("price").median(), price_max_cart=pl.col("price").filter(pl.col("event_type").is_in(["add_to_cart", "order"])).max())
    taste_tables = {}
    base_all = hist.filter(pl.col("event_type").is_in(list(EVENT_W))).with_columns(w=pl.col("event_type").replace_strict(EVENT_W, default=0.0))
    for a in TASTE_ATTRS:
        base = base_all.group_by(a).agg(bw=pl.col("w").sum()).with_columns(base=pl.col("bw") / pl.col("bw").sum()).select(a, "base")
        t = (hw.group_by("shopper_id", a).agg(sw=pl.col("w").sum())
             .join(tot.select("shopper_id", "taste_w"), on="shopper_id")
             .join(base, on=a)
             .with_columns(((pl.col("sw") + 2 * pl.col("base")) / (pl.col("taste_w") + 2) / pl.col("base")).log().alias(f"taste_{a}"))
             .select("shopper_id", a, f"taste_{a}"))
        taste_tables[a] = t

    # ---------- population lifts: shopper attribute x product attribute, from orders ----------
    orders = history.filter(pl.col("event_type") == "order").join(shoppers, on="shopper_id").join(cat.select("product_id", *TASTE_ATTRS, "product_gender", "classification"), on="product_id")
    pairs = [("face_shape", "frame_shape"), ("face_shape", "rim_type"), ("face_shape", "colour_fam"), ("face_proportion", "frame_shape"),
             ("age_band", "price_tier"), ("age_band", "brand_fam"), ("age_band", "frame_shape"), ("zone", "price_tier"), ("zone", "brand_fam"),
             ("vision_band", "rim_type"), ("vision_band", "mat_fam"), ("skin_tone", "colour_fam"), ("gender", "product_gender"), ("gender", "frame_shape")]
    lift_tables = []
    for sa, pa in pairs:
        g = orders.group_by(sa, pa).agg(n=pl.len())
        g = g.with_columns(ns=pl.col("n").sum().over(sa), np_=pl.col("n").sum().over(pa), N=pl.col("n").sum())
        g = g.with_columns(((pl.col("n") + 1) * pl.col("N") / ((pl.col("ns") + 1) * (pl.col("np_") + 1))).log().alias(f"lift_{sa}_{pa}"))
        lift_tables.append((sa, pa, g.select(sa, pa, f"lift_{sa}_{pa}")))

    # ---------- product-level lifts per shopper segment (what people like this person pick) ----------
    seg_attrs = ["face_shape", "age_band", "zone", "vision_band", "face_proportion", "skin_tone"]
    e120 = ord_.filter(pl.col("ts") >= as_of - dt.timedelta(days=120)).join(shoppers.select("shopper_id", "gender", *seg_attrs), on="shopper_id")
    pg = e120.group_by("gender", "product_id").agg(pw=pl.col("w").sum()).with_columns(pshare=pl.col("pw") / pl.col("pw").sum().over("gender"))
    seg_lift_tables = []
    for a in seg_attrs:
        g = (e120.group_by("gender", a, "product_id").agg(sw=pl.col("w").sum())
             .with_columns(sshare=pl.col("sw") / pl.col("sw").sum().over("gender", a))
             .join(pg, on=["gender", "product_id"])
             # smoothed log of (share inside the segment / share across the gender)
             .with_columns(((pl.col("sshare") * 1e4 + 1) / (pl.col("pshare") * 1e4 + 1)).log().alias(f"plift_{a}"))
             .select("gender", a, "product_id", f"plift_{a}"))
        seg_lift_tables.append((a, g))

    # ---------- assemble ----------
    f = cand.join(own, on=["shopper_id", "product_id"], how="left").join(prod, on="product_id", how="left").join(seg_pop, on=["gender", "size_band", "product_id"], how="left")
    for a, t in taste_tables.items():
        f = f.join(t, on=["shopper_id", a], how="left")
    for sa, pa, t in lift_tables:
        f = f.join(t, on=[sa, pa], how="left")
    for a, t in seg_lift_tables:
        f = f.join(t, on=["gender", a, "product_id"], how="left")
    f = f.join(tot, on="shopper_id", how="left")
    st = stock.select(pl.col("store_code").alias("home_store"), "product_id", "qty_on_hand")
    f = f.join(st, on=["home_store", "product_id"], how="left")
    if trend_boost is not None and trend_boost.height:
        f = f.join(trend_boost.select("product_id", "trend_score"), on="product_id", how="left")
    else:
        f = f.with_columns(trend_score=pl.lit(0.0))

    f = f.with_columns(
        pl.col(["own_view", "own_try", "own_cart", "own_order", "own_return", "pop7", "pop30", "pop120", "seg_pop30", "qty_on_hand", "taste_n", "trend_score"]).fill_null(0),
        own_days=pl.col("own_days").fill_null(999.0),
        fit_gap=(pl.col("frame_width_mm") - pl.col("face_width_mm")).abs(),
        fit_signed=pl.col("frame_width_mm") - pl.col("face_width_mm"),
        price_ratio=pl.col("price") / pl.col("price_med"),
        over_cart_max=(pl.col("price") > pl.col("price_max_cart") * 1.2).cast(pl.Int8),
        launch_days=(pl.lit(as_of.date()) - pl.col("launch_date")).dt.total_days(),
        is_sun=(pl.col("classification") == "sunglasses").cast(pl.Int8),
        high_power=((pl.min_horizontal("sph_right", "sph_left") <= -5)).cast(pl.Int8),
        rimless=(pl.col("rim_type") == "Rimless").cast(pl.Int8),
        gender_match=(((pl.col("gender") == "male") & (pl.col("product_gender") != "Women")) | ((pl.col("gender") == "female") & (pl.col("product_gender") != "Men"))).cast(pl.Int8),
    ).with_columns(power_clash=pl.col("high_power") * (pl.col("rimless") + (pl.col("lens_width_mm") > 54).cast(pl.Int8)))
    return f


FEATURES = [
    "own_view", "own_try", "own_cart", "own_order", "own_return", "own_days",
    "pop7", "pop30", "pop120", "mom", "ret_rate", "seg_pop30",
    *[f"taste_{a}" for a in TASTE_ATTRS], "taste_n", "taste_w",
    "lift_face_shape_frame_shape", "lift_face_shape_rim_type", "lift_face_shape_colour_fam", "lift_face_proportion_frame_shape",
    "lift_age_band_price_tier", "lift_age_band_brand_fam", "lift_age_band_frame_shape", "lift_zone_price_tier", "lift_zone_brand_fam",
    "lift_vision_band_rim_type", "lift_vision_band_mat_fam", "lift_skin_tone_colour_fam", "lift_gender_product_gender", "lift_gender_frame_shape",
    "plift_face_shape", "plift_age_band", "plift_zone", "plift_vision_band", "plift_face_proportion", "plift_skin_tone",
    "qty_on_hand", "fit_gap", "fit_signed", "price", "price_ratio", "over_cart_max", "launch_days", "is_sun",
    "high_power", "power_clash", "gender_match", "trend_score", "age_years",
]


def matrix(f: pl.DataFrame) -> np.ndarray:
    return f.select([pl.col(c).cast(pl.Float32) for c in FEATURES]).to_numpy()
