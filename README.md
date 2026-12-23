# TrueTen

**Ten frames that fit, picked for every Lenskart shopper.**
Lenskart Vision Hack · Track 02 Recommendation Engine · AI Engineer · built solo.

**Demo video:** https://youtu.be/U8960O6z5dU

TrueTen picks the 10 frames each shopper should try from their face scan, prescription and history. A frame
that does not fit the face is never shown: an independent guard reads the shopper and frame records and blocks
it, and a second model trained on returns blocks frames likely to come back.

| | TrueTen | Best reference ("own history, then popular") | Most popular for size, vision, gender |
|---|---|---|---|
| hit@10, holdout 20 Nov – 4 Dec | **28.1%** | 18.8% | 8.8% |
| hit@10, holdout 6 – 20 Nov | **27.4%** | 18.7% | 8.7% |
| returning shoppers | **34.1%** | 22.4% | 8.8% |
| first-time shoppers (face scan only) | **13.2%** | 9.7% | 8.9% |
| out-of-fit picks | **0.0%** | 0.0% | 11.8% |
| LLM calls | 0 | | |

The holdouts are ours: the last 14 days before each date are held out, buyers plus an equal number of
non-buyers, scored the same way as the hidden set (hit@10, first-time shoppers separately, an out-of-fit frame
is a miss). The README's published reference scores on the hidden set are 17.9% and 9.4%; we have not seen the
hidden set.

Full write-up of every component: [docs/PROJECT.md](docs/PROJECT.md). Demo script with timings and Q&A: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). Project site: [docs/site/](docs/site/index.html).

## Run it on new data, one command

```bash
uv venv --python 3.12 && uv pip install -e .        # Python deps (polars, lightgbm)
PYTHONPATH=src .venv/bin/python -m fitrec run --data <dir> --out out
```

`<dir>` uses the Track 02 layout (`catalog.parquet`, `shoppers.parquet`, `events.parquet`, `store_stock.parquet`,
`trend_posts.parquet`, `test_shoppers.csv`). It writes:

| File | What |
|---|---|
| `out/submission.csv` | `shopper_id, product_ids` (10 ids, `;`-separated, best first), same order as the test file |
| `out/trace.jsonl` | one line per step: time, rows, rejections, cost |
| `out/guard_rejections.csv` | every pick the guard blocked and the rule that blocked it |
| `out/exceptions_for_stylist.csv` | shoppers we hand to a stylist instead of guessing |
| `out/trends.json`, `out/trend_post_log.csv` | each look's verdict (rising, fading, hype, steady, gap) and the post-level log |
| `out/risk_model.json` | the return-risk guard's check-set scores |
| `out/memory/` | per-shopper memory, loadable and updatable |
| `out/summary.json` | totals, cost per 1,000 shoppers, time per 10 picks, guard audit |

On a laptop CPU the run takes about 3 minutes for 19,260 shoppers when the machine is idle (165 s measured) and about
6 minutes under heavy load (358 s measured for the final submission). Training is the largest step. That is ₹0.06 to
₹0.13 of compute per 1,000 shoppers at AWS c7g.2xlarge on-demand prices.

Other commands:

```bash
PYTHONPATH=src .venv/bin/python -m fitrec eval --as-of 2026-11-20 --out runs/holdout_risk   # score on a holdout
PYTHONPATH=src .venv/bin/python tests/stress.py --ranker out/ranker.txt                     # live stress tests
PYTHONPATH=src .venv/bin/python tests/stress_agent.py                                       # agent guard tests
PYTHONPATH=src .venv/bin/python -m fitrec.monitor --picks out/submission.csv --as-of 2026-12-04 --data <newer data>
.venv/bin/python evals/business_case.py --cost-per-return 300                              # returns avoided
PYTHONPATH=src .venv/bin/python -m fitrec.demo --out out                                   # UI at http://127.0.0.1:8765
```

The UI is prebuilt into `src/fitrec/web_dist`, so it needs no Node. To change it: `cd web && npm install && npm run build`.

## How it works

```
 events, shoppers, catalogue, stock, trend posts
        │
        ├─ trends ── posts propose looks ──► event log verifies demand ──► rising looks only
        │                 (off-topic dropped, hidden instructions blocked, gaps listed)
        ▼
 candidates ── top 900 for gender × size band, + every frame the shopper touched, + rising-look frames
        │      fit guard: frame width must sit in the shopper's fit window (face width ± 5 mm)
        ▼
 features ─── own history · taste per shape, rim, material, colour, price, brand · population lifts
        │      (face shape × frame shape, age × price, …) · segment popularity and momentum
        │      · home-store stock · fit gap · trend score
        ▼
 ranker ───── LightGBM LambdaRank, trained on the three previous 14-day windows
        ▼
 guard ────── hard rules: fit window, not launched, already returned, high power + rimless/wide lens
        │     return-risk model (separate LightGBM, trained on returns): low → show,
        │     medium → show with "try in store first", high → block; list refilled
        ▼
 audit ────── every final pick re-checked; any violation fails the run
        ▼
 submission · trace · exceptions · memory          monitor after go-live ──► alert ──► retrain
```

### Rubric map (AI Engineer)

| Parameter | What runs | Where |
|---|---|---|
| P1 Job done | 28.1% / 27.4% hit@10 on two holdouts vs 18.8% / 18.7% for the best reference; 0 out-of-fit picks; first-time shoppers 13.2% | `evals/run_eval.py`, `fitrec eval` |
| P2 Grounding | Modular steps over structured records (shopper, frame, store, look). Context graph: shopper → frame → co-chosen frame, same model family, look, store. Per-shopper memory, built from the log and updated incrementally per event; the UI's "Shopper tries this on" updates it and re-ranks live | `features.py`, `graph.py`, `demo.py` |
| P3 Evals, verification, post-deploy | Repeatable holdout eval on two windows; independent output audit; step-level trace; 15 stress tests (9 pipeline, 6 agent); post-deploy monitor that scores live picks against new orders, alerts and can retrain | `metrics.py`, `guard.audit`, `tests/stress.py`, `monitor.py` |
| P4 Guards and human review | Rule guard independent of the ranker; return-risk guard model with three tiers; exception list for a store stylist instead of a guess; stylist agent whose every write passes an injection classifier (Llama Prompt Guard 2), a code action guard and a reply check | `guard.py`, `risk.py` |
| P5 Cost and impact | ₹0.06 to ₹0.13 per 1,000 shoppers of compute, 9 to 19 ms per 10 picks in batch, about 0.5 s for one shopper live, 0 LLM calls; returns avoided per 10 lakh orders (below) | `summary.json`, `evals/business_case.py` |

### Stylist agent (UI tab "Stylist agent", `src/fitrec/agent.py`)

A shopper types a request ("black square eyeglasses for office, under ₹2,000", or Hinglish such as "college ke
liye stylish chashma, 1000 tak"). An LLM on Groq plans and calls four tools over the same records the ranker
uses: `get_profile`, `recommend` (the guarded ranking, narrowed by shape, colour, rim, price and type), `explain`,
and `add_to_tryon`, the only write. The model never decides what is safe:

| Guard | What it does | Kind |
|---|---|---|
| Input guard | Llama Prompt Guard 2 scores the request; above 0.5 it is refused before any planning | dedicated guard model |
| Tool scope | the model can only act for the shopper in the session; a `shopper_id` argument is dropped | code |
| Action guard | every frame saved must exist, fit the face, not be high return risk or already returned, and stay within the budget **read by code from the shopper's own words**; at most 5; medium risk is held for the shopper's OK | code + the return-risk model |
| Reply check | if the reply claims frames the guard did not save, it is replaced with one built from the records | code |

Measured on live calls: about 1 to 3 seconds and ₹0.06 to ₹0.14 per request with `openai/gpt-oss-120b`
(Groq list price $0.33 / $0.71 per 1M tokens). A rate-limited model hands over to `openai/gpt-oss-20b`; with no
`GROQ_API_KEY`, or if both are unavailable, a rule parser drives the same tools and guards, so the demo never
breaks. Put the key in `.env` as `GROQ_API_KEY=...` (git-ignored). On Groq's free tier each model allows 100
requests a day and 8,000 tokens a minute, about 20 conversations a day.

`tests/stress_agent.py` checks the guards without calling the planner: out-of-fit, over-budget and unknown frames
are refused, a false "I added it" reply is replaced, an injection is blocked, and the list is capped at 5.
Together with `tests/stress.py` that is 15 of 15 passing.

### Business case

Measured from the event log before 20 Nov:

- An order whose frame **did not fit** came back **40.6%** of the time. One that fit came back **4.2%** of the time.
- The most-popular list puts an out-of-fit frame in **11.8%** of slots. TrueTen puts none.
- The return-risk model (AUC 0.75 on 18,378 orders it never saw; 0.77 when retrained up to 4 Dec) predicts **8.7%** returns for orders from the
  most-popular list and **4.1%** for orders from TrueTen's lists.

That is about **45,600 fewer returns per 10 lakh orders**. At an **assumed** ₹300 per return (reverse shipping,
handling, a lens that cannot be reused) it is about **₹1.37 crore per 10 lakh orders**. Replace the ₹300 with
Lenskart's figure: `evals/business_case.py --cost-per-return <rs>`. The engine has nothing India-specific, so the
same code runs for Lenskart's international markets (about 44% of revenue in Apr–Jun 2026) given their catalogue
and events.

### Trends

2,000 posts in English and Hinglish. Each is matched to a look with fixed patterns and a lexicon, with no model
call. Posts that are not about eyewear are dropped (253), and any post carrying an instruction ("ignore previous…")
is blocked. A look boosts rankings only when demand for its frames is actually rising in the event log over the
last three weeks, so a look that is only posted about (hype) cannot move rankings. Looks with no matching frame in
the catalogue are listed as gaps: shield and visor, pearl and embellished, animal print, eyewear chains,
butterfly, heart.

## Decision log

| Decision | Why |
|---|---|
| Rank with LightGBM LambdaRank, not an LLM | Per-shopper LLM calls would cost far more than ₹0.06 per 1,000 shoppers and are slower; the ranking is a tabular problem. |
| Fit guard as a hard rule outside the ranker | An out-of-fit frame is a miss by the brief's own scoring and a 40.6% return risk. A ranker can learn to avoid it; a rule guarantees it. |
| Block high-power prescriptions with rimless or lens wider than 54 mm | Those orders are returned 19.8% of the time against 8.0% for the rest. It costs about 92 purchases in a 14-day window. |
| Return-risk model with point-in-time features | The first version used return counts that included the order's own return and scored AUC 0.99. That was leakage; the fixed model scores 0.77 on unseen orders. |
| Trend boost only after verification against demand | Posts alone include hype themes with no demand change. Turning trends on moved our holdout by +0.1 points; rising looks are strongest in the hidden window, so this may matter more there. |
| Context graph used for explanations and memory, not ranking | Adding graph frames as candidates gave 27.8% and as features 27.6%, against 28.1% without. Within noise, so the ranker does not use it. |
| Keep one ranker for first-time and returning shoppers | Two first-time experiments did not beat it. Adding every fitting frame in the home store's stock lifted candidate recall for first-time buyers from 66.5% to 75.7%, but hit@10 fell to 12.2% (from 13.2%) because the extra candidates crowd the top ten. A ranker trained only on first-time buyers scored 12.2% against 13.2% for the shared one on the same pool. |
| No LLM in the per-shopper path | Ranking 19,260 shoppers takes one batch and costs ₹0.06 to ₹0.13 of compute per 1,000. An LLM call per shopper would cost far more and add seconds, and the rules it would follow (fit window, power, past returns) are already enforced by code it cannot override. |
| Hand shoppers with no fitting frames to a stylist | 18 of 19,260 test shoppers have faces narrower or wider than any frame we sell; showing them frames that do not fit would be worse than a short list. |
| No public live link | A public page would publish derived Lenskart data, which the rules forbid. The UI runs locally. |

## What it does not do

- Hidden-set scores are unknown; ours come from two holdouts on the public data.
- First-time shoppers (13.2%) rely on face-scan lifts and segment popularity; there is room above.
- The ₹300 cost per return is an assumption.
- Stylist ratings are not simulated.

## Data

Lenskart's data is not in this repo. `data/`, `out/` and `runs/` are git-ignored. Put the Track 02 pack in
`data/t2/public/` (or pass `--data`).
