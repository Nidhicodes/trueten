"""Plain reasons for each pick, read from the same features the ranker used."""
from __future__ import annotations

import polars as pl

C = pl.col


def reasons(picks: pl.DataFrame, theme_of: pl.DataFrame | None = None) -> pl.DataFrame:
    df = picks
    if theme_of is not None and theme_of.height:
        df = df.join(theme_of, on="product_id", how="left")
    else:
        df = df.with_columns(trend_theme=pl.lit(None, dtype=pl.String))
    parts = [
        pl.when(C("own_cart") > 0).then(pl.lit("you added it to cart")),
        pl.when((C("own_cart") == 0) & (C("own_try") > 0)).then(pl.lit("you tried it on")),
        pl.when((C("own_cart") == 0) & (C("own_try") == 0) & (C("own_view") > 0)).then(pl.lit("you viewed it")),
        pl.when(C("taste_frame_shape") > 0.4).then(pl.lit("your shape: ") + C("frame_shape").str.to_lowercase()),
        pl.when(C("taste_colour_fam") > 0.4).then(pl.lit("your colour: ") + C("colour_fam")),
        pl.when(C("taste_mat_fam") > 0.4).then(pl.lit("your material: ") + C("mat_fam")),
        pl.when(C("taste_price_tier") > 0.4).then(pl.lit("your price range")),
        pl.when(C("lift_face_shape_frame_shape") > 0.15).then(pl.lit("popular with ") + C("face_shape").str.to_lowercase() + pl.lit(" faces")),
        pl.when(C("trend_theme").is_not_null()).then(pl.lit("trending: ") + C("trend_theme").str.replace_all("_", " ")),
        pl.when(C("qty_on_hand") > 0).then(pl.lit("in stock nearby")),
    ]
    if "risk_tier" in df.columns:
        parts.append(pl.when(C("risk_tier") == "medium").then(pl.lit("try in store first: some return risk")))
    df = df.with_columns(why=pl.concat_str(parts, separator="; ", ignore_nulls=True))
    return df.with_columns(
        why=pl.when(C("why") == "").then(pl.lit("top seller for your size and segment")).otherwise(C("why")),
        fit=pl.lit("frame ") + C("frame_width_mm").cast(pl.Int32).cast(pl.String) + pl.lit(" mm, face ")
        + C("face_width_mm").round(0).cast(pl.Int32).cast(pl.String) + pl.lit(" mm"),
    )
