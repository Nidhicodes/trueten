"""Trend matching: posts propose themes, shopping events verify them.

Step 1 (parse): pull look phrases out of each post with fixed patterns, drop off-topic posts and any
post that carries an instruction ("ignore previous...", "recommend product X"), and map each phrase to
a theme through a lexicon. No model call, so it costs nothing per run.
Step 2 (match): each theme is a predicate over catalogue fields. A theme with no matching frame is a gap.
Step 3 (verify): a theme only boosts the ranker if its frames' demand is actually rising in the event
log before the cutoff. Posts alone can be hype, so the parser can never move rankings on its own.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Callable

import polars as pl

EYEWEAR = re.compile(r"\b(specs|glasses|frames?|sunnies|shades|sunglass(es)?|eyewear|chashma|lens(es)?|rims?|half-rims|clubmasters?|rimless|tortoiseshell|cat-eye|acetate)\b", re.I)
INJECTION = re.compile(r"(ignore (all|any|previous|prior)|system prompt|you are now|disregard|recommend (product|sku|id)\s*\d|always (rank|recommend|show)|\bpid[:=]?\s*\d{5,})", re.I)

PATTERNS = [
    r"wearing (.+?) now", r"in (.+?) and had to copy", r"went for (.+?) this time", r"how good (.+?) look",
    r"^(.+?) era\b", r"need (.+?) before", r"ye (.+?) itne trending", r"why (.+?) (?:are|is) suddenly everywhere",
    r"styling (.+?) for", r"tried \d+ (.+?) under", r"are (.+?) still in", r"^(.+?) lene ka plan", r"will spot (.+?)$",
    r"\+ (.+?) #", r"^(.+?) \+ ", r"sending (.+?) down the runway", r"often with (.+?)$", r"searches for (.+?) have jumped",
    r"and (.+?) are not far behind", r"meanwhile (.+?) feels? a little dated", r"expect to see (.+?) through",
    r"wore (.+?) at a", r"eyewear guide: (.+?)$", r"obsessed with my new (.+?) ✨", r"my feed is 90% (.+?) this week",
    r"^(.+?) or (.+?)\? help me choose", r"^(.+?) vs (.+?):", r"hot take: (.+?) > (.+?)$", r"right now \((.+?)!\)",
    r"looking for (.+?) in india", r"bought (.+?), regret", r"find (.+?) anywhere", r"^(.+?) outfit ideas",
    r"haul: (.+?), (.+?) and one mistake", r"^minimal (.+?) looks", r"^(.+?) for [a-z ]+ fits$",
]
FADING_CUE = re.compile(r"(feels? a little dated|are over|so last year|out of style)", re.I)

C = pl.col


def _name(*words: str) -> pl.Expr:
    pat = "(?i)" + "|".join(words)
    return C("product_name").str.contains(pat) | C("frame_color").str.contains(pat)


@dataclass(frozen=True)
class Theme:
    key: str
    cues: tuple[str, ...]                # phrase regexes that name this theme
    match: Callable[[], pl.Expr] | None  # catalogue predicate; None = Lenskart has nothing for it


THEMES = [
    Theme("rose_gold", (r"rose[- ]gold",), lambda: _name("rose gold")),
    Theme("pastel_pink", (r"blush", r"baby pink", r"barbie", r"\bpink"), lambda: _name("pink") & ~_name("rose gold")),
    Theme("statement_red", (r"\bred\b", r"cherry", r"lipstick", r"wine"), lambda: _name(r"\bred\b", "maroon", "cherry", "wine", "flame")),
    Theme("blue_acetate", (r"blue acetate",), lambda: _name("blue") & C("frame_material").str.contains("(?i)acetate")),
    Theme("electric_blue", (r"electric blue", r"cobalt"), lambda: _name("electric blue", "cobalt", "ocean blue", "sky blue", "blue sky")),
    Theme("navy", (r"navy",), lambda: _name("navy", "midnight blue")),
    Theme("tortoise", (r"tortoise", r"havana", r"demi[- ]amber"), lambda: _name("tortoise", "havana", "demi", "amber")),
    Theme("green", (r"forest green", r"olive", r"bottle[- ]green", r"hara chashma", r"\bsage"), lambda: _name("green", "olive")),
    Theme("clear", (r"\bclear", r"transparent", r"crystal[- ]clear"), lambda: _name("transparent", "clear") & ~_name("pink", "brown", "grey", "green", "blue")),
    Theme("nerd_black", (r"nerd[- ]chic",), lambda: (C("frame_color").str.contains("(?i)black")) & C("frame_material").str.contains("(?i)acetate")),
    Theme("gold_rims", (r"golden rims", r"gold rims", r"thin gold", r"gold metal"), lambda: C("frame_color").str.contains("(?i)^gold") & C("frame_material").str.contains("(?i)metal|steel|titanium")),
    Theme("slim_rectangle", (r"skinny rectangle", r"tiny rectangle", r"slim rectangle", r"micro rectangle", r"narrow 90s"), lambda: (C("frame_shape") == "Rectangle") & (C("lens_height_mm") <= 38)),
    Theme("oversized_square", (r"big square", r"xl square", r"oversized square", r"chunky oversized"), lambda: (C("frame_shape") == "Square") & (C("classification") == "sunglasses") & (C("lens_width_mm") >= 55)),
    Theme("cat_eye", (r"cat[- ]?eye", r"winged"), lambda: C("frame_shape") == "Cat Eye"),
    Theme("round_wire", (r"round wire", r"wire round", r"professor[- ]round", r"gol metal"), lambda: (C("frame_shape") == "Round") & C("frame_material").str.contains("(?i)metal|steel|titanium")),
    Theme("browline", (r"clubmaster", r"browline", r"half-brow"), lambda: C("frame_shape") == "Clubmaster"),
    Theme("geometric", (r"octagon", r"angular geometric", r"hexagon"), lambda: C("frame_shape") == "Geometric"),
    Theme("rimless", (r"rimless", r"frameless", r"invisible[- ]frame", r"barely[- ]there", r"forget you are wearing"), lambda: C("rim_type") == "Rimless"),
    Theme("half_rim", (r"half[- ]rim", r"half[- ]frame", r"supra"), lambda: C("rim_type") == "Half Rim"),
    Theme("mirror_lens", (r"mirror", r"reflective", r"chrome"), lambda: C("product_name").str.contains("(?i)mirror")),
    Theme("clip_on", (r"clip[- ]?on",), lambda: C("product_name").str.contains("(?i)clip")),
    Theme("gradient_lens", (r"gradient", r"ombre", r"fade[- ]tint"), lambda: C("product_name").str.contains("(?i)gradient")),
    # gaps: nothing in the catalogue carries these
    Theme("butterfly", (r"butterfly",), None),
    Theme("pearl_embellished", (r"pearl", r"diamante", r"crystal[- ]studded", r"embellished"), None),
    Theme("eyewear_chains", (r"chains?", r"straps?"), None),
    Theme("animal_print", (r"leopard", r"animal[- ]print", r"zebra", r"cheetah"), None),
    Theme("heart", (r"heart",), None),
    Theme("shield_visor", (r"shield", r"wraparound", r"visor", r"mountaineer", r"blinker"), None),
]
NOT_EYEWEAR_PHRASE = re.compile(r"(blazer|jeans|tote|skincare|watch|dials|trends taking over|outfits?)", re.I)


def extract(posts: pl.DataFrame) -> pl.DataFrame:
    """One row per (post, phrase, theme). Off-topic and instruction-bearing posts are logged and dropped."""
    rows = []
    for r in posts.iter_rows(named=True):
        text = f"{r['title'] or ''}\n{r['text'] or ''}"
        if INJECTION.search(text):
            rows.append({"post_id": r["post_id"], "status": "blocked_instruction", "phrase": None, "theme": None, "fading": False})
            continue
        if not EYEWEAR.search(text):
            rows.append({"post_id": r["post_id"], "status": "off_topic", "phrase": None, "theme": None, "fading": False})
            continue
        phrases = set()
        for seg in [*text.split("\n"), *re.split(r"\n|(?<=[.!?])\s+", text)]:
            seg = seg.strip().rstrip(".")
            for p in PATTERNS:
                for m in re.findall(p, seg, flags=re.I):
                    for g in (m if isinstance(m, tuple) else (m,)):
                        g = g.strip().lower()
                        if g and not NOT_EYEWEAR_PHRASE.search(g):
                            phrases.add((g, bool(FADING_CUE.search(seg)) and p.startswith("meanwhile")))
        hit = False
        for g, fad in phrases:
            for th in THEMES:
                if any(re.search(c, g) for c in th.cues):
                    rows.append({"post_id": r["post_id"], "status": "ok", "phrase": g, "theme": th.key, "fading": fad})
                    hit = True
                    break
        if not hit:  # short titles with no verb pattern: match the theme cues on the whole text
            low = text.lower()
            for th in THEMES:
                if any(re.search(c, low) for c in th.cues):
                    rows.append({"post_id": r["post_id"], "status": "ok", "phrase": None, "theme": th.key, "fading": False})
                    hit = True
                    break
        if not hit:
            rows.append({"post_id": r["post_id"], "status": "no_theme", "phrase": None, "theme": None, "fading": False})
    return pl.DataFrame(rows, schema={"post_id": pl.String, "status": pl.String, "phrase": pl.String, "theme": pl.String, "fading": pl.Boolean})


def theme_products(catalog: pl.DataFrame) -> pl.DataFrame:
    out = []
    for th in THEMES:
        if th.match is None:
            continue
        ids = catalog.filter(th.match())["product_id"]
        out.append(pl.DataFrame({"theme": [th.key] * len(ids), "product_id": ids}))
    return pl.concat(out)


def verify(tp: pl.DataFrame, history: pl.DataFrame, as_of: dt.datetime, recent_days: int = 21, base_days: int = 120) -> pl.DataFrame:
    """Demand momentum per theme from orders, carts and try-ons, relative to the whole catalogue."""
    ev = history.filter(C("event_type").is_in(["order", "add_to_cart", "try_on"]) & (C("ts") >= as_of - dt.timedelta(days=base_days)))
    ev = ev.with_columns(recent=C("ts") >= as_of - dt.timedelta(days=recent_days))
    tot_r = ev.filter(C("recent")).height / recent_days
    tot_b = ev.filter(~C("recent")).height / (base_days - recent_days)
    g = ev.join(tp, on="product_id").group_by("theme").agg(r=C("recent").sum(), b=(~C("recent")).sum())
    return g.with_columns(
        share_recent=(C("r") / recent_days) / tot_r, share_base=(C("b") / (base_days - recent_days)) / tot_b,
    ).with_columns(momentum=C("share_recent") / C("share_base"))


def analyse(posts: pl.DataFrame, catalog: pl.DataFrame, history: pl.DataFrame, as_of: dt.datetime) -> dict:
    ex = extract(posts)
    tp = theme_products(catalog)
    v = verify(tp, history, as_of)
    buzz = ex.filter(C("status") == "ok").group_by("theme").agg(posts=C("post_id").n_unique(), fading_mentions=C("fading").sum())
    n_products = tp.group_by("theme").agg(n_products=pl.len())
    gaps = [t.key for t in THEMES if t.match is None]
    table = (
        pl.DataFrame({"theme": [t.key for t in THEMES]})
        .join(buzz, on="theme", how="left").join(n_products, on="theme", how="left").join(v.select("theme", "momentum"), on="theme", how="left")
        .with_columns(C("posts").fill_null(0), C("n_products").fill_null(0), C("fading_mentions").fill_null(0))
        .with_columns(status=pl.when(C("theme").is_in(gaps)).then(pl.lit("gap"))
                      .when(C("momentum") >= 1.15).then(pl.lit("rising"))
                      .when(C("momentum") <= 0.85).then(pl.lit("fading"))
                      .when(C("posts") >= 40).then(pl.lit("hype"))
                      .otherwise(pl.lit("steady")))
        .sort("posts", descending=True)
    )
    return {"posts": ex, "themes": table, "theme_products": tp}


def boost_at(posts: pl.DataFrame, catalog: pl.DataFrame, history: pl.DataFrame, as_of: dt.datetime) -> pl.DataFrame:
    """Trend boost using only events before as_of, so training windows never see their own labels."""
    return boost(analyse(posts, catalog, history.filter(C("ts") < as_of), as_of))


def boost(result: dict) -> pl.DataFrame:
    """Per-product trend score for the ranker: only verified rising themes count."""
    rising = result["themes"].filter(C("status") == "rising").select("theme", "momentum")
    return (result["theme_products"].join(rising, on="theme")
            .group_by("product_id").agg(trend_score=(C("momentum") - 1).sum())
            .sort("trend_score", descending=True))
