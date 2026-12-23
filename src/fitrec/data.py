"""Load the Track 02 public pack and build time splits."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import polars as pl

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "data" / "t2" / "public"
HORIZON_DAYS = 14


@dataclass
class Pack:
    catalog: pl.DataFrame
    shoppers: pl.DataFrame
    events: pl.DataFrame
    stock: pl.DataFrame
    trends: pl.DataFrame


def load(data_dir: str | Path = DEFAULT_DIR) -> Pack:
    d = Path(data_dir)
    return Pack(
        catalog=pl.read_parquet(d / "catalog.parquet"),
        shoppers=pl.read_parquet(d / "shoppers.parquet"),
        events=pl.read_parquet(d / "events.parquet"),
        stock=pl.read_parquet(d / "store_stock.parquet"),
        trends=pl.read_parquet(d / "trend_posts.parquet"),
    )


@dataclass
class Split:
    as_of: dt.datetime
    history: pl.DataFrame          # events strictly before as_of
    test_ids: list[str]            # shoppers to recommend for
    truth: pl.DataFrame | None     # shopper_id, product_id, first_time (orders in the window)


def local_split(pack: Pack, as_of: dt.date, seed: int = 7) -> Split:
    """Mimic the hidden test: orders in [as_of, as_of+14d), plus an equal number of non-buyers."""
    t0 = dt.datetime.combine(as_of, dt.time())
    t1 = t0 + dt.timedelta(days=HORIZON_DAYS)
    ev = pack.events
    history = ev.filter(pl.col("ts") < t0)
    window = ev.filter((pl.col("ts") >= t0) & (pl.col("ts") < t1))
    orders = window.filter(pl.col("event_type") == "order").select("shopper_id", "product_id").unique()
    seen = set(history["shopper_id"].unique().to_list())
    buyers = orders["shopper_id"].unique().sort()
    truth = orders.with_columns(first_time=~pl.col("shopper_id").is_in(list(seen)))
    # non-buyers: known shoppers (first seen before as_of) who did not order in the window
    pool = (
        pack.shoppers.filter(pl.col("first_seen_date") < as_of)
        .filter(~pl.col("shopper_id").is_in(buyers.to_list()))
        .sample(n=min(len(buyers), pack.shoppers.height), seed=seed)["shopper_id"]
    )
    test_ids = sorted(set(buyers.to_list()) | set(pool.to_list()))
    return Split(as_of=t0, history=history, test_ids=test_ids, truth=truth)


def official_split(pack: Pack, test_csv: str | Path | None = None) -> Split:
    test_csv = Path(test_csv) if test_csv else Path(DEFAULT_DIR) / "test_shoppers.csv"
    ids = pl.read_csv(test_csv)["shopper_id"].to_list()
    t0 = dt.datetime(2026, 12, 4)
    return Split(as_of=t0, history=pack.events.filter(pl.col("ts") < t0), test_ids=ids, truth=None)
