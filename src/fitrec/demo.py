"""Local demo: look up any shopper, or type in a new face scan, and get 10 guarded, explained picks live.

  python -m fitrec.demo --out out        # then open http://127.0.0.1:8765
Binds to 127.0.0.1 only. The data stays on this machine.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import lightgbm as lgb
import polars as pl

from . import baselines, data, explain, features, guard, model, trends

def _age_band(age: int) -> str:
    lo = max(18, age // 5 * 5)
    return f"{lo}-{lo + 4}"


SIZE_BANDS = [(129, "Extra Narrow"), (134, "Narrow"), (140, "Medium"), (146, "Wide"), (999, "Extra Wide")]


class App:
    def __init__(self, data_dir: str, out: Path, as_of: dt.date):
        t = time.time()
        self.pack = data.load(data_dir)
        self.as_of = dt.datetime.combine(as_of, dt.time())
        self.hist = self.pack.events.filter(pl.col("ts") < self.as_of)
        self.cat = features.enrich_catalog(self.pack.catalog)
        self.booster = lgb.Booster(model_file=str(out / "ranker.txt"))
        self.tres = trends.analyse(self.pack.trends, self.pack.catalog, self.hist, self.as_of)
        self.boost = trends.boost(self.tres)
        rising = self.tres["themes"].filter(pl.col("status") == "rising")["theme"].to_list()
        self.theme_of = (self.tres["theme_products"].filter(pl.col("theme").is_in(rising))
                         .group_by("product_id").agg(trend_theme=pl.col("theme").first()))
        self.seg_pop = baselines.segment_popular(self.hist, self.pack.shoppers, self.as_of)
        self.out = out
        sr = Path("runs/stress/results.json")
        self.stress = json.loads(sr.read_text()) if sr.exists() else []
        self.summary = json.loads((out / "summary.json").read_text()) if (out / "summary.json").exists() else {}
        hold = Path("runs/holdout3/summary.json")
        self.holdout = json.loads(hold.read_text()) if hold.exists() else {}
        self.trace = [json.loads(l) for l in (out / "trace.jsonl").read_text().splitlines()] if (out / "trace.jsonl").exists() else []
        test = pl.read_csv(Path(data_dir) / "test_shoppers.csv")["shopper_id"]
        seen = self.hist.select("shopper_id").unique()
        ret = test.filter(test.is_in(seen["shopper_id"].to_list())).head(400).to_list()
        seg = ["size_band", "vision_band", "gender"]
        pop10 = baselines.segment_popular(self.hist, self.pack.shoppers, self.as_of).group_by(seg, maintain_order=True).head(10)
        miss = (self.pack.shoppers.filter(pl.col("shopper_id").is_in(ret)).join(pop10, on=seg).join(self.pack.catalog.select("product_id", "frame_width_mm"), on="product_id")
                .with_columns(m=~pl.col("frame_width_mm").is_between(pl.col("fit_frame_width_min_mm"), pl.col("fit_frame_width_max_mm")))
                .group_by("shopper_id").agg(pl.col("m").sum()).sort(["m", "shopper_id"], descending=[True, False]))
        ret = miss["shopper_id"].head(4).to_list() + [r for r in ret if r not in miss["shopper_id"].head(4).to_list()][:4]
        self.samples = {
            "returning": ret,
            "first_time": test.filter(~test.is_in(seen["shopper_id"].to_list())).head(8).to_list(),
        }
        print(f"demo ready in {time.time()-t:.1f}s", flush=True)

    def recommend(self, shoppers: pl.DataFrame, sid: str) -> dict:
        t0 = time.perf_counter()
        steps = []
        t = time.perf_counter()
        f = features.build(self.hist, shoppers, self.cat, self.pack.stock, [sid], self.as_of, trend_boost=self.boost)
        steps.append({"step": "candidates + features", "ms": round(1000 * (time.perf_counter() - t)), "candidates": f.height})
        t = time.perf_counter()
        scored = model.rank(self.booster, f)
        steps.append({"step": "rank (LightGBM)", "ms": round(1000 * (time.perf_counter() - t))})
        t = time.perf_counter()
        picks, rej = guard.apply(scored, self.hist, self.as_of)
        picks, exc = guard.backfill(picks, shoppers, self.cat, self.hist, self.as_of, [sid])
        aud = guard.audit(picks, self.hist, self.as_of)
        steps.append({"step": "guard", "ms": round(1000 * (time.perf_counter() - t)), "rejected": rej.height, "audit_ok": aud["ok"]})
        exp = explain.reasons(picks, self.theme_of)
        cols = ["product_id", "product_name", "brand_name", "frame_shape", "frame_color", "rim_type", "classification", "price",
                "image_url", "side_image_url", "frame_width_mm", "fit", "why", "score"]
        rej_rows = rej.join(self.pack.catalog.select("product_id", "product_name", "frame_width_mm", "rim_type", "lens_width_mm"), on="product_id").head(10)
        prof = shoppers.filter(pl.col("shopper_id") == sid)
        base = []
        if prof.height:
            seg = prof.select("size_band", "vision_band", "gender").row(0, named=True)
            b = (self.seg_pop.filter((pl.col("size_band") == seg["size_band"]) & (pl.col("vision_band") == seg["vision_band"]) & (pl.col("gender") == seg["gender"]))
                 .head(10).join(self.pack.catalog.select("product_id", "product_name", "image_url", "price", "frame_width_mm"), on="product_id"))
            lo, hi = prof["fit_frame_width_min_mm"].item(), prof["fit_frame_width_max_mm"].item()
            base = b.with_columns(fits=pl.col("frame_width_mm").is_between(lo, hi)).select("product_id", "product_name", "image_url", "price", "frame_width_mm", "fits").to_dicts()
        hist_n = self.hist.filter(pl.col("shopper_id") == sid).group_by("event_type").len()
        return {
            "shopper": prof.select("shopper_id", "gender", "age_years", "zone", "face_shape", "face_width_mm", "size_band",
                                   "fit_frame_width_min_mm", "fit_frame_width_max_mm", "sph_right", "sph_left", "home_store").to_dicts()[0] if prof.height else {"shopper_id": sid},
            "history": dict(hist_n.rows()),
            "baseline": base,
            "picks": exp.select([c for c in cols if c in exp.columns]).to_dicts(),
            "rejected": rej_rows.to_dicts(),
            "exceptions": exc.to_dicts(),
            "steps": steps,
            "total_ms": round(1000 * (time.perf_counter() - t0)),
        }

    def new_shopper(self, q: dict) -> dict:
        """A face scan and Rx typed in by hand: nobody in the data, no history at all."""
        fw = float(q.get("face_width_mm", 138))
        band = next(b for lim, b in SIZE_BANDS if fw < lim)
        base = self.pack.shoppers.row(0, named=True)
        row = {**base, "shopper_id": "NEW", "gender": q.get("gender", "female"), "age_years": int(q.get("age", 28)),
               "age_band": _age_band(int(q.get("age", 28))), "zone": q.get("zone", "South"),
               "face_shape": q.get("face_shape", "Oval"), "face_width_mm": fw, "size_band": band,
               "fit_frame_width_min_mm": fw - 5, "fit_frame_width_max_mm": fw + 5,
               "sph_right": float(q.get("sph", -1.0)), "sph_left": float(q.get("sph", -1.0)), "home_store": q.get("home_store", base["home_store"])}
        sh = pl.concat([self.pack.shoppers, pl.DataFrame([row], schema=self.pack.shoppers.schema)])
        return self.recommend(sh, "NEW")

    def overview(self) -> dict:
        th = self.tres["themes"].select("theme", "posts", "n_products", "momentum", "status").to_dicts()
        return {"stress": self.stress, "summary": self.summary, "holdout": self.holdout, "trace": self.trace, "themes": th, "samples": self.samples,
                "post_status": dict(self.tres["posts"].group_by("status").len().rows())}


PAGE = Path(__file__).parent / "demo.html"          # plain fallback if the web app was never built
DIST = Path(__file__).parent / "web_dist"           # built from web/ with `npm run build`
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png"}


def serve(app: App, port: int):
    class H(BaseHTTPRequestHandler):
        def _json(self, obj, code=200):
            b = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path in ("/", "/index.html") or u.path.startswith("/assets/"):
                    rel = "index.html" if u.path in ("/", "/index.html") else u.path.lstrip("/")
                    f = (DIST / rel).resolve()
                    if not DIST.exists():
                        f = PAGE
                    elif DIST.resolve() not in f.parents or not f.is_file():  # no path escapes outside the bundle
                        return self._json({"error": "not found"}, 404)
                    b = f.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", TYPES.get(f.suffix, "application/octet-stream"))
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                elif u.path == "/api/overview":
                    self._json(app.overview())
                elif u.path == "/api/shopper":
                    sid = q.get("id", "").strip()
                    if not sid:
                        return self._json({"error": "id required"}, 400)
                    self._json(app.recommend(app.pack.shoppers, sid))
                elif u.path == "/api/new":
                    self._json(app.new_shopper(q))
                else:
                    self._json({"error": "not found"}, 404)
            except Exception as e:  # keep the demo up on a bad request, and say what broke
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"open http://127.0.0.1:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(data.DEFAULT_DIR))
    ap.add_argument("--out", default="out")
    ap.add_argument("--as-of", default="2026-12-04")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    serve(App(a.data, Path(a.out), dt.date.fromisoformat(a.as_of)), a.port)
