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

from . import baselines, data, explain, features, graph, guard, model, risk, trends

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
        self.risk = risk.fit(self.hist, self.pack.shoppers, self.pack.catalog, self.as_of)
        self.base_hist = self.hist
        self._rebuild_graph()
        from .agent import Stylist
        self.stylist = Stylist(self)
        self.out = out
        sr = Path("runs/stress/results.json")
        self.stress = json.loads(sr.read_text()) if sr.exists() else []
        self.summary = json.loads((out / "summary.json").read_text()) if (out / "summary.json").exists() else {}
        hold = Path("runs/holdout_risk/summary.json")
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

    def _rebuild_graph(self):
        self.edges = graph.shopper_frame_edges(self.hist, self.as_of)
        self.cochosen = graph.co_chosen(self.hist, self.as_of)
        self.memory = graph.Memory.build(self.hist, self.pack.catalog, self.as_of)

    def add_event(self, sid: str, pid: str, kind: str) -> dict:
        """Live demo of memory: append one event for this shopper, update memory incrementally, re-rank."""
        if kind not in ("view", "try_on", "add_to_cart", "return"):
            raise ValueError("kind must be view, try_on, add_to_cart or return")
        if self.pack.catalog.filter(pl.col("product_id") == pid).height == 0:
            raise ValueError("unknown frame")
        ts = self.as_of - dt.timedelta(minutes=1)
        row = {c: None for c in self.hist.columns} | {"event_id": -1, "ts": ts, "shopper_id": sid, "session_id": -1, "channel": "app",
                                                      "store_code": "", "event_type": kind, "product_id": pid, "order_id": "", "return_reason": ""}
        ev = pl.DataFrame([row], schema=self.hist.schema)
        self.hist = pl.concat([self.hist, ev])
        self.memory = graph.Memory(self.memory.rows, self.as_of - dt.timedelta(minutes=2), self.memory.half_life).update(ev, self.pack.catalog, self.as_of)
        self.edges = graph.shopper_frame_edges(self.hist, self.as_of)
        out = self.recommend(self.pack.shoppers, sid)
        out["event_added"] = {"kind": kind, "product_id": pid}
        return out

    def reset(self):
        self.hist = self.base_hist
        self._rebuild_graph()
        self.stylist._rank_cache = {}
        return {"ok": True}

    def ask(self, sid: str, text: str) -> dict:
        if not sid or not text.strip():
            raise ValueError("id and q are required")
        self.stylist._rank_cache = {}
        out = self.stylist.run(sid, text.strip()[:1000])
        prof = self.stylist.t_profile(sid)
        out["shopper"] = {k: prof.get(k) for k in ["shopper_id", "face_width_mm", "fit_window_mm", "size_band", "face_shape"]}
        out["model"] = out.get("planner") or (" / ".join(m for m in __import__("fitrec.agent", fromlist=["MODELS"]).MODELS) + " on Groq" if self.stylist.client else "rule parser (no GROQ_API_KEY)")
        return out

    def recommend(self, shoppers: pl.DataFrame, sid: str, depth: int = 10) -> dict:
        """depth > 10 also returns `pool`: the top `depth` guarded frames, for the stylist agent to filter."""
        t0 = time.perf_counter()
        steps = []
        t = time.perf_counter()
        f = features.build(self.hist, shoppers, self.cat, self.pack.stock, [sid], self.as_of, trend_boost=self.boost)
        steps.append({"step": "candidates + features", "ms": round(1000 * (time.perf_counter() - t)), "candidates": f.height})
        t = time.perf_counter()
        scored = model.rank(self.booster, f)
        steps.append({"step": "rank (LightGBM)", "ms": round(1000 * (time.perf_counter() - t))})
        t = time.perf_counter()
        pool, rej = guard.apply(scored, self.hist, self.as_of, risk=self.risk, shoppers=shoppers, catalog=self.cat, risk_depth=max(40, depth), k=depth)
        picks, exc = guard.backfill(pool.head(10), shoppers, self.cat, self.hist, self.as_of, [sid])
        aud = guard.audit(picks, self.hist, self.as_of)
        steps.append({"step": "guard", "ms": round(1000 * (time.perf_counter() - t)), "rejected": rej.height, "audit_ok": aud["ok"]})
        exp = explain.reasons(picks, self.theme_of)
        t = time.perf_counter()
        gp = graph.traverse(self.edges, self.cochosen, self.pack.catalog, [sid], keep=400)
        names = self.pack.catalog.select(pl.col("product_id").alias("graph_via"), pl.col("product_name").alias("graph_via_name"))
        exp = exp.join(gp.select("product_id", "graph_via", "graph_co", "graph_family"), on="product_id", how="left").join(names, on="graph_via", how="left")
        steps.append({"step": "context graph", "ms": round(1000 * (time.perf_counter() - t)), "paths": int(exp["graph_via"].is_not_null().sum())})
        cols = ["product_id", "product_name", "brand_name", "frame_shape", "frame_color", "rim_type", "classification", "price",
                "image_url", "side_image_url", "frame_width_mm", "fit", "why", "score", "risk_tier", "p_return", "graph_via_name", "graph_family"]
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
        pool_rows = []
        if depth > 10:
            pexp = explain.reasons(pool, self.theme_of).join(gp.select("product_id", "graph_via"), on="product_id", how="left").join(names, on="graph_via", how="left")
            pool_rows = pexp.select([c for c in cols if c in pexp.columns]).to_dicts()
        return {
            "pool": pool_rows,
            "shopper": prof.select("shopper_id", "gender", "age_years", "zone", "face_shape", "face_width_mm", "size_band",
                                   "fit_frame_width_min_mm", "fit_frame_width_max_mm", "sph_right", "sph_left", "home_store").to_dicts()[0] if prof.height else {"shopper_id": sid},
            "history": dict(hist_n.rows()),
            "baseline": base,
            "memory": self.memory.profile(sid) if sid != "NEW" else {"likes": {}, "avoids": []},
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
        return {"risk_model": self.risk.metrics, "business": json.loads(Path("runs/business_case.json").read_text()) if Path("runs/business_case.json").exists() else {},
                "holdout2": json.loads(Path("runs/holdout_nov06/summary.json").read_text()) if Path("runs/holdout_nov06/summary.json").exists() else {},
                "monitor": {k: json.loads(Path(f"runs/{k}/monitor_report.json").read_text()) for k in ["monitor_ok", "monitor_bad"] if Path(f"runs/{k}/monitor_report.json").exists()},
                "stress": self.stress, "summary": self.summary, "holdout": self.holdout, "trace": self.trace, "themes": th, "samples": self.samples,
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
                elif u.path == "/api/event":
                    self._json(app.add_event(q.get("id", "").strip(), q.get("product", "").strip(), q.get("kind", "try_on")))
                elif u.path == "/api/ask":
                    self._json(app.ask(q.get("id", "").strip(), q.get("q", "")))
                elif u.path == "/api/reset":
                    self._json(app.reset())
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
