"""Context graph over Lenskart's records, plus a per-shopper memory that updates as events arrive.

Nodes: shopper, frame, model family (same model_no, other colours), look (trend theme), store.
Edges:
  shopper -[viewed|tried|carted|ordered|returned]-> frame      (from events, weighted, time-decayed)
  frame   -[co-chosen]-> frame                                  (two frames tried, carted or bought by the same shopper)
  frame   -[same family]-> frame                                (same model_no)
  frame   -[in look]-> look                                     (trends.theme_products)
  store   -[stocks]-> frame                                     (store_stock)
  shopper -[home]-> store

Two traversals feed the ranker:
  shopper -> frames they touched -> co-chosen frames           ("shoppers who tried X also chose Y")
  shopper -> frames they touched -> same family, other colours
Each returns a score and the frame it came through, so a pick can say which path found it.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl

C = pl.col
W = {"view": 1.0, "try_on": 3.0, "add_to_cart": 6.0, "order": 10.0}


def shopper_frame_edges(history: pl.DataFrame, as_of: dt.datetime, days: int = 180, half_life: float = 45.0) -> pl.DataFrame:
    h = history.filter((C("ts") >= as_of - dt.timedelta(days=days)) & C("event_type").is_in(list(W)) & (C("product_id") != ""))
    age = (pl.lit(as_of) - C("ts")).dt.total_hours() / 24.0
    return (h.with_columns(w=C("event_type").replace_strict(W, default=0.0) * (0.5 ** (age / half_life)))
            .group_by("shopper_id", "product_id").agg(w=C("w").sum(), last=C("ts").max()))


def co_chosen(history: pl.DataFrame, as_of: dt.datetime, days: int = 150, top: int = 40) -> pl.DataFrame:
    """frame -> frame edges: both tried, carted or ordered by the same shopper. Normalised so hugely popular frames do not dominate."""
    h = (history.filter((C("ts") >= as_of - dt.timedelta(days=days)) & C("event_type").is_in(["try_on", "add_to_cart", "order"]))
         .select("shopper_id", "product_id").unique())
    deg = h.group_by("product_id").agg(d=pl.len())
    pairs = (h.join(h, on="shopper_id", suffix="_j").filter(C("product_id") != C("product_id_j"))
             .group_by("product_id", "product_id_j").agg(n=pl.len()))
    pairs = (pairs.join(deg, on="product_id").join(deg.rename({"product_id": "product_id_j", "d": "d_j"}), on="product_id_j")
             .with_columns(cw=C("n") / (C("d") * C("d_j")).sqrt())
             .sort("cw", descending=True).group_by("product_id", maintain_order=True).head(top))
    return pairs.select("product_id", "product_id_j", "cw")


def traverse(edges: pl.DataFrame, cochosen: pl.DataFrame, catalog: pl.DataFrame, shopper_ids: list[str], seeds: int = 15, keep: int = 150) -> pl.DataFrame:
    """Two-hop scores per (shopper, frame): through co-chosen frames, and through the same model family."""
    seed = (edges.filter(C("shopper_id").is_in(shopper_ids)).sort("w", descending=True)
            .group_by("shopper_id", maintain_order=True).head(seeds))
    co = (seed.join(cochosen, on="product_id")
          .with_columns(s=C("w") * C("cw"))
          .sort("s", descending=True)
          .group_by("shopper_id", "product_id_j").agg(graph_co=C("s").sum(), graph_via=C("product_id").first())
          .rename({"product_id_j": "product_id"}))
    fam = catalog.select("product_id", "model_no")
    sib = (seed.join(fam, on="product_id").join(fam.rename({"product_id": "product_id_j"}), on="model_no")
           .filter(C("product_id") != C("product_id_j"))
           .group_by("shopper_id", "product_id_j").agg(graph_family=C("w").sum())
           .rename({"product_id_j": "product_id"}))
    out = co.join(sib, on=["shopper_id", "product_id"], how="full", coalesce=True).with_columns(
        C("graph_co").fill_null(0.0), C("graph_family").fill_null(0.0))
    return (out.with_columns(_s=C("graph_co") + 0.3 * C("graph_family")).sort("_s", descending=True)
            .group_by("shopper_id", maintain_order=True).head(keep).drop("_s"))


# ---------------------------------------------------------------- memory
class Memory:
    """Per-shopper memory: decayed taste weights per attribute value, return history, last seen.

    Built once from the log, then updated incrementally with new events (`update`), so a live service
    does not recompute everything. Stored as a parquet file of (shopper_id, attr, value, w) rows plus a
    small JSON header with the time it is current to."""

    ATTRS = ["frame_shape", "rim_type", "frame_color", "frame_material", "brand_name"]

    def __init__(self, rows: pl.DataFrame, as_of: dt.datetime, half_life: float = 60.0):
        self.rows, self.as_of, self.half_life = rows, as_of, half_life

    @classmethod
    def build(cls, history: pl.DataFrame, catalog: pl.DataFrame, as_of: dt.datetime) -> "Memory":
        m = cls(pl.DataFrame(schema={"shopper_id": pl.String, "attr": pl.String, "value": pl.String, "w": pl.Float64}), as_of - dt.timedelta(days=3650))
        return m.update(history.filter(C("ts") < as_of), catalog, as_of)

    def update(self, events: pl.DataFrame, catalog: pl.DataFrame, now: dt.datetime) -> "Memory":
        decay = 0.5 ** (((now - self.as_of).total_seconds() / 86400) / self.half_life)
        new = events.filter((C("ts") > self.as_of) & (C("ts") <= now) & C("event_type").is_in(list(W) + ["return"]))
        ev = new.join(catalog.select("product_id", *self.ATTRS), on="product_id", how="inner")
        age = (pl.lit(now) - C("ts")).dt.total_hours() / 24.0
        ev = ev.with_columns(w=pl.when(C("event_type") == "return").then(-8.0).otherwise(C("event_type").replace_strict(W, default=0.0)) * (0.5 ** (age / self.half_life)))
        add = pl.concat([ev.select("shopper_id", pl.lit(a).alias("attr"), C(a).cast(pl.String).alias("value"), "w") for a in self.ATTRS])
        rows = pl.concat([self.rows.with_columns(w=C("w") * decay), add]).group_by("shopper_id", "attr", "value").agg(C("w").sum())
        return Memory(rows.filter(C("w").abs() > 1e-3), now, self.half_life)

    def profile(self, shopper_id: str, top: int = 3) -> dict:
        r = self.rows.filter(C("shopper_id") == shopper_id).sort("w", descending=True)
        likes = {a: r.filter((C("attr") == a) & (C("w") > 0)).head(top)["value"].to_list() for a in self.ATTRS}
        avoids = r.filter(C("w") < 0)["value"].to_list()[:5]
        return {"as_of": str(self.as_of), "likes": {k: v for k, v in likes.items() if v}, "avoids": avoids}

    def save(self, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        self.rows.write_parquet(path / "memory.parquet")
        (path / "memory.json").write_text(json.dumps({"as_of": str(self.as_of), "half_life_days": self.half_life, "rows": self.rows.height}))

    @classmethod
    def load(cls, path: Path) -> "Memory":
        meta = json.loads((path / "memory.json").read_text())
        return cls(pl.read_parquet(path / "memory.parquet"), dt.datetime.fromisoformat(meta["as_of"]), meta["half_life_days"])
