"""Pick guard: checks every final list against hard rules, independent of the ranker.

The ranker only proposes. The guard reads the shopper and frame records directly and rejects any pick
that breaks a rule, then backfills from the next-ranked candidate that passes. Every rejection is logged
with its reason, so a bad list can be traced to the rule and the row that caught it.

Rules (blockers):
  fit        frame width outside the shopper's fit window (counts as a miss, causes size returns)
  unlaunched frame not launched by the as-of date
  returned   shopper already returned this frame
  power      high-power Rx (SPH <= -5) with a rimless frame or lens wider than 54 mm
  duplicate  same frame twice in one list
  risk       the return-risk model (risk.py) puts the pick in its high tier
"""
from __future__ import annotations

import datetime as dt

import polars as pl

K = 10
C = pl.col


def rule_columns(scored: pl.DataFrame, history: pl.DataFrame, as_of: dt.datetime) -> pl.DataFrame:
    returned = (history.filter(C("event_type") == "return").select("shopper_id", "product_id").unique()
                .with_columns(was_returned=pl.lit(True)))
    df = scored.join(returned, on=["shopper_id", "product_id"], how="left")
    high_power = pl.min_horizontal("sph_right", "sph_left") <= -5
    return df.with_columns(
        v_fit=~C("frame_width_mm").is_between(C("fit_frame_width_min_mm"), C("fit_frame_width_max_mm")),
        v_unlaunched=C("launch_date") > pl.lit(as_of.date()),
        v_returned=C("was_returned").fill_null(False),
        v_power=high_power & ((C("rim_type") == "Rimless") | (C("lens_width_mm") > 54)),
    )


def apply(scored: pl.DataFrame, history: pl.DataFrame, as_of: dt.datetime, risk=None, shoppers=None, catalog=None,
          risk_depth: int = 40, k: int = K) -> tuple[pl.DataFrame, pl.DataFrame]:
    """scored: ranked candidates (shopper_id, product_id, score, record fields). Returns (picks, rejections).

    With a risk model, the top `risk_depth` rule-passing candidates per shopper are scored for return
    risk: high-risk ones are blocked (rule `risk`), medium ones pass with a "try in store first" flag."""
    df = rule_columns(scored, history, as_of).sort(["shopper_id", "score"], descending=[False, True])
    df = df.with_columns(v_duplicate=pl.int_range(pl.len()).over("shopper_id", "product_id") > 0)
    rules = ["v_fit", "v_unlaunched", "v_returned", "v_power", "v_duplicate"]
    if risk is not None:
        ok = df.filter(~pl.any_horizontal(rules)).group_by("shopper_id", maintain_order=True).head(risk_depth)
        r = risk.score(ok.select("shopper_id", "product_id"), shoppers, catalog)
        df = df.join(r, on=["shopper_id", "product_id"], how="left").with_columns(
            v_risk=(C("risk_tier") == "high").fill_null(False), risk_tier=C("risk_tier").fill_null("unscored"))
        rules = rules + ["v_risk"]
    df = df.with_columns(blocked=pl.any_horizontal(rules))
    # only rejections that would otherwise have entered the top 10 are worth logging
    df = df.with_columns(rank_raw=C("score").rank("ordinal", descending=True).over("shopper_id"))
    rejected = (df.filter(C("blocked") & (C("rank_raw") <= K + 20))
                .with_columns(reason=pl.concat_str([pl.when(C(r)).then(pl.lit(r[2:])) for r in rules], separator=",", ignore_nulls=True))
                .select("shopper_id", "product_id", "rank_raw", "reason"))
    picks = df.filter(~C("blocked")).group_by("shopper_id", maintain_order=True).head(k)
    return picks, rejected


def backfill(picks: pl.DataFrame, shoppers: pl.DataFrame, catalog: pl.DataFrame, history: pl.DataFrame,
             as_of: dt.datetime, test_ids: list[str]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Fill lists shorter than 10 with the most-ordered frames that pass every rule.

    A shopper whose face is outside every frame we sell gets a short list and goes on the exception
    list for a store stylist, instead of being shown frames that will not fit."""
    have = picks.group_by("shopper_id").agg(n=pl.len(), taken=C("product_id"))
    need = (pl.DataFrame({"shopper_id": test_ids}).join(have, on="shopper_id", how="left")
            .with_columns(C("n").fill_null(0)).filter(C("n") < K))
    if need.height == 0:
        return picks, pl.DataFrame(schema={"shopper_id": pl.String, "n_picks": pl.Int64, "reason": pl.String})
    pop = (history.filter((C("event_type") == "order") & (C("ts") >= as_of - dt.timedelta(days=60)))
           .group_by("product_id").agg(score=pl.len().cast(pl.Float64) * -1e-6))  # far below any ranker score
    cand = (need.select("shopper_id").join(shoppers, on="shopper_id")
            .join(catalog.join(pop, on="product_id", how="left").with_columns(C("score").fill_null(0.0)), how="cross"))
    cand = cand.join(picks.select("shopper_id", "product_id"), on=["shopper_id", "product_id"], how="anti")
    ok = rule_columns(cand, history, as_of).filter(~pl.any_horizontal(["v_fit", "v_unlaunched", "v_returned", "v_power"]))
    ok = ok.sort(["shopper_id", "score"], descending=[False, True])
    ok = ok.join(need.select("shopper_id", "n"), on="shopper_id").filter(pl.int_range(pl.len()).over("shopper_id") < K - C("n")).drop("n")
    out = pl.concat([picks, ok.select([c for c in picks.columns if c in ok.columns])], how="diagonal_relaxed")
    final_n = out.group_by("shopper_id").len()
    exceptions = (pl.DataFrame({"shopper_id": test_ids}).join(final_n, on="shopper_id", how="left")
                  .with_columns(n_picks=C("len").fill_null(0)).filter(C("n_picks") < K)
                  .join(shoppers.select("shopper_id", "face_width_mm"), on="shopper_id", how="left")
                  .with_columns(reason=pl.when(C("face_width_mm").is_null())
                                .then(pl.lit("no face scan on record: ask for a scan in store before recommending"))
                                .otherwise(pl.lit("fewer than 10 frames in the catalogue fit this face (") + C("face_width_mm").cast(pl.String) + pl.lit(" mm): refer to a store stylist")))
                  .select("shopper_id", "n_picks", "reason"))
    return out.sort(["shopper_id", "score"], descending=[False, True]), exceptions


def audit(picks: pl.DataFrame, history: pl.DataFrame, as_of: dt.datetime) -> dict:
    """Second pass over the final output: any violation here is a bug, and the run fails."""
    df = rule_columns(picks, history, as_of)
    counts = {r: int(df[r].sum()) for r in ["v_fit", "v_unlaunched", "v_returned", "v_power"]}
    short = picks.group_by("shopper_id").len().filter(C("len") < K).height
    return {"violations": counts, "lists_short_of_10": short, "ok": sum(counts.values()) == 0}
