"""Score recommenders on a local 14-day holdout that mimics the hidden 4-17 Dec test.

uv run python evals/run_eval.py --models popular,history
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fitrec import baselines, data, metrics  # noqa: E402

MODELS = {
    "popular": lambda s, p: baselines.popular(s, p),
    "popular_fit": lambda s, p: baselines.popular(s, p, fit_filter=True),
    "history": baselines.history_then_popular,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="2026-11-20")
    ap.add_argument("--models", default="popular,history")
    args = ap.parse_args()

    try:
        from fitrec import model as fr  # registered once the main model exists
        MODELS["fitrec"] = fr.recommend
        MODELS["fitrec_notrend"] = lambda s, p: fr.recommend(s, p, use_trends=False)
    except ImportError:
        pass

    t = time.time()
    pack = data.load()
    split = data.local_split(pack, dt.date.fromisoformat(args.as_of))
    print(f"loaded + split in {time.time()-t:.1f}s: {len(split.test_ids)} test shoppers, "
          f"{split.truth['shopper_id'].n_unique()} buyers", flush=True)

    out = {}
    for name in args.models.split(","):
        t = time.time()
        recs = MODELS[name](split, pack)
        secs = time.time() - t
        res = metrics.score(recs, split.truth, pack.shoppers, pack.catalog)
        res["secs"] = round(secs, 2)
        res["ms_per_shopper"] = round(1000 * secs / len(split.test_ids), 3)
        out[name] = res
        print(name, json.dumps(res), flush=True)
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    (runs / f"eval_{args.as_of}_{int(time.time())}.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
