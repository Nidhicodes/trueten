# TrueTen: the complete project document

**Ten frames that fit, picked for every Lenskart shopper.**
Lenskart Vision Hack · Track 02, Recommendation Engine · role: AI Engineer · built solo by Nidhi Singh.
Code: https://github.com/Nidhicodes/trueten

---

## 1. The problem

Lenskart wants to show each shopper the 10 frames they should try, from a catalogue of 10,000, using their face
scan, their prescription and what they did before, and keep those picks fresh with what is trending.

Two numbers from the Track 02 data frame the problem:

- **About 80% of returns are "size doesn't fit" or "didn't suit me".** Of the returns in the event log, 44% are
  size and 36% are suit.
- **A frame that does not fit the face comes back 40.6% of the time; one that fits comes back 4.2% of the time.**
  Measured on 156,091 orders before 20 Nov 2026: 16,777 out-of-fit orders, 139,314 in-fit.

Today's simplest approach, "most popular for this size band, vision band and gender", puts a frame that does not
fit in 11.8% of its slots. So a recommender that is merely popular is also a returns generator.

The brief scores: how often a purchase in the hidden 4–17 Dec window lands in the 10 (hit@10), first-time shoppers
on their own, an out-of-fit pick counts as a miss, plus time per 10 picks, cost per 1,000 shoppers and stylist ratings.
The Lenskart numbers it should move are try-on to purchase and fewer "didn't suit me" returns.

## 2. What TrueTen does, in one paragraph

TrueTen ranks the catalogue for each shopper with a learning-to-rank model built on their history, their taste,
people like them, their store and verified trends. An independent guard then reads the shopper and frame records and
removes anything that does not fit the face, is unlaunched, was already returned, or is a high-power prescription in
a rimless or wide lens. A second model, trained only on returns, removes picks likely to come back. The ten that
survive are explained in plain words. Shoppers no frame fits go to a store stylist instead of a guess. A stylist agent
lets a shopper ask in their own words and builds a checked try-on list, and a monitor scores the picks after go-live.

## 3. Results

All scores come from our own holdouts on the public data: the last 14 days before each date are held out, with every
buyer in that window plus an equal number of non-buyers, scored the way the brief scores the hidden set. We have not
seen the hidden set.

| | TrueTen | Own history, then popular (best reference) | Most popular for size, vision, gender |
|---|---|---|---|
| hit@10, 20 Nov – 4 Dec | **28.1%** | 18.8% | 8.8% |
| hit@10, 6 – 20 Nov | **27.4%** | 18.7% | 8.7% |
| returning shoppers (20 Nov window) | **34.1%** | 22.4% | 8.8% |
| first-time shoppers (20 Nov window) | **13.2%** | 9.7% | 8.9% |
| out-of-fit picks | **0.0%** | 0.0% | 11.8% |

The dataset's own README publishes 17.9% and 9.4% for the two references on the hidden set, which is in line with
our holdout numbers for them.

Operations:

| | Value |
|---|---|
| Shoppers in the official run | 19,260 (all of `test_shoppers.csv`) |
| Lists with all 10 frames | 19,242; 18 go to a stylist because fewer than 10 frames fit the face |
| Guard audit of the final file | 0 violations |
| Wall time, laptop CPU | 165 s idle, 358 s under heavy load |
| Compute per 1,000 shoppers | ₹0.06 to ₹0.13 (AWS c7g.2xlarge on-demand, $0.29/h, ₹85/$) |
| LLM calls in the batch path | 0 |
| One shopper, live | about 0.5 s |
| Stylist agent request | about 1–3 s, ₹0.06–0.14 |
| Stress tests | 15 of 15 pass |

## 4. Architecture

```
                   events · shoppers · catalogue · store stock · trend posts
                                        │
     ┌──────────────────────────────────┼─────────────────────────────────────┐
     │                                  │                                     │
  TRENDS                         CANDIDATES (per shopper)                  CONTEXT GRAPH
  posts → looks → verify         top 900 for gender × size band            shopper–frame edges,
  against demand → rising         + every frame they touched               co-chosen frames, model
  looks, gaps, drops off-topic    + frames of rising looks                 families, looks, stores
  and hidden instructions         ── fit window applied here ──            + per-shopper memory
     │                                  │                                     │
     └──────────────► FEATURES (≈60 per shopper–frame pair) ◄─────────────────┘
                                        │
                           RANKER · LightGBM LambdaRank
                       trained on the three previous 14-day windows
                                        │
                  GUARD · hard rules  →  RETURN-RISK MODEL (tiers)  →  backfill
                                        │
                     AUDIT · every final pick re-checked, a violation fails the run
                                        │
          submission.csv · reasons · trace.jsonl · guard log · stylist exceptions · memory
                                        │
         ┌──────────────────────────────┼──────────────────────────────┐
     STYLIST AGENT                 DEMO UI                      POST-DEPLOY MONITOR
     LLM plans, tools act,         React app on 127.0.0.1       scores live picks against new
     code guards every write                                     orders, alerts, retrains
```

Everything is Python 3.12 with polars and LightGBM, apart from the UI (React) and the agent's planner (Groq).

## 5. Components, one by one

Each component is a module in `src/fitrec/`. File names are given so you can read the code next to this text.

### 5.1 Data and holdouts — `data.py`

- `load()` reads the six public files of the Track 02 pack.
- `local_split(as_of)` builds a holdout that copies the hidden test: events before `as_of` are history; orders in the
  next 14 days are the truth; the test list is every buyer in that window plus the same number of shoppers who did not
  buy, so the list does not give buyers away. A shopper with no events before `as_of` is first-time.
- `official_split()` uses `test_shoppers.csv` and 4 Dec 2026, exactly the competition setup.

### 5.2 Scoring — `metrics.py`

The same rules as the brief: hit@10 (share of buyers with at least one purchase in their ten), recall@10, the
first-time and returning split, and the fit rule (a recommended frame outside the shopper's fit window is a miss and
can never count as a hit; `fit_miss_rate` reports how many there were).

### 5.3 Reference baselines — `baselines.py`

Rebuilds the two references from the dataset README, so our eval can be checked against their published numbers:
"most popular in the last 60 days for size band, vision band and gender", and "the shopper's own views, try-ons and
carts, then segment popularity, kept to the size band".

### 5.4 Trends — `trends.py`

One week of posts (27 Nov – 3 Dec): articles, Instagram, YouTube, Reddit, X and Pinterest, some in Hinglish, about 12%
off-topic.

1. **Parse.** Fixed patterns pull look phrases ("everyone is wearing ___ now", "ye ___ itne trending kyun hain",
   "Designers keep sending ___ down the runway"). A post with no eyewear word is off-topic (253 dropped). A post with
   an instruction in it ("ignore previous…", "always recommend…") is blocked. No model call.
2. **Match.** 28 looks are defined as predicates over catalogue fields (shape, rim, colour words, material, lens
   width, product name). Six have no matching frame at all: shield and visor, pearl and embellished, animal print,
   eyewear chains, butterfly, heart. Those are **gaps**, the sourcing briefs the brief asks for.
3. **Verify.** For every look, demand for its frames over the last 21 days (orders, carts, try-ons) is compared with
   the previous 99 days, relative to the whole catalogue. A look is **rising** at ×1.15 or more, **fading** at ×0.85 or
   less, **hype** if it has many posts and flat demand, **steady** otherwise.
4. **Boost.** Only verified rising looks give their frames a `trend_score` feature. Posts alone can never move
   rankings, which also neutralises a poisoned post.

On 4 Dec the rising looks are tortoise, rimless, green, browline, oversized square, round wire, gradient lens and
clear. The trend boost moved our holdout by only +0.1 points; rising looks reach full strength in the hidden window,
so it may matter more there.

### 5.5 Candidates and features — `features.py`

For each shopper, about 820 candidates: the top 900 frames for their gender and size band by recent weighted demand,
every frame they touched, and rising-look frames. The **fit window** (frame width within ±5 mm of face width) is
applied here, so the ranker never even sees a frame that does not fit.

About 60 features per pair, all computed only from events before `as_of`:

| Group | Features |
|---|---|
| Own history | views, try-ons, carts, orders, returns of this frame; days since last touch |
| Popularity | weighted demand over 7, 30 and 120 days; momentum (7-day rate over 120-day rate); return rate; demand inside the shopper's gender × size band |
| Taste | for shape, rim, material family, colour family, price tier and brand family: the shopper's weighted share against the base rate (log lift) |
| People like them | lifts of face shape × frame shape, rim and colour; face proportion × shape; age × price, brand and shape; zone × price and brand; vision × rim and material; skin tone × colour; gender × product gender and shape |
| Product lifts by segment | how much more this exact frame is chosen within the shopper's face shape, age band, zone, vision band, face proportion and skin tone |
| Store and fit | stock at the home store; gap and signed gap between frame and face width |
| Product | price, price against the shopper's usual, above the shopper's highest cart price, days since launch, sunglasses or not |
| Safety | high-power prescription; high power with a rimless or wide lens |
| Trend | `trend_score` from verified rising looks |

### 5.6 Ranker — `model.py`

LightGBM LambdaRank (300 trees, 63 leaves, learning rate 0.05), trained on the three 14-day windows before `as_of`
(up to 10,000 buyers each). Groups with no purchase are dropped, since they teach a ranker nothing. Training takes
about 100 seconds on a laptop. Trend features for each training window are computed only from events before that
window, so no window sees its own labels.

### 5.7 Guard — `guard.py`

The ranker proposes; the guard decides. It reads the shopper and frame records directly and blocks:

| Rule | Why |
|---|---|
| fit | frame width outside the fit window: a miss by the brief's scoring and a 40.6% return risk |
| unlaunched | frame not launched by the as-of date |
| returned | the shopper already returned this frame |
| power | SPH −5 or stronger with a rimless frame or a lens wider than 54 mm: those orders come back 19.8% of the time against 8.0% |
| duplicate | the same frame twice |
| risk | the return-risk model puts it in its high tier (below) |

Blocked picks are replaced by the next candidate that passes. If a shopper is still short of 10, the guard fills from
the most-ordered frames that pass every rule. If fewer than 10 frames in the whole catalogue fit the face (very narrow
or very wide faces), the list stays short and the shopper goes to `exceptions_for_stylist.csv` for a store stylist.
An unknown shopper id also goes there, never a guess.

Finally `audit()` re-checks every pick in the output file. Any violation fails the run.

### 5.8 Return-risk guard model — `risk.py`

A second LightGBM model, binary, trained only on whether an order came back. It never sees the ranker's score.
Features: fit gap, price, lens size, weight, rimless, sunglasses, prescription, face-shape lift, the frame's return
rate and "didn't suit" rate, and the shopper's past returns.

Training is point-in-time: context features from before t0, labels from orders in [t0, t1), checking on orders from
t1 to 30 days before as-of. The first version leaked each order's own return into its features and scored AUC 0.99;
the fixed one scores **AUC 0.77 on 21,016 orders it never saw**.

| Tier | Share of orders | Actually returned | Action |
|---|---|---|---|
| low | 87.2% | 4.3% | shown |
| medium | 2.5% | 25.7% | shown, flagged "try in store first" |
| high | 10.4% | 43.4% | blocked, list refilled |

Turning the risk guard on did not cost hit@10 (28.1% with it).

### 5.9 Explanations — `explain.py`

Every pick carries plain reasons read from the same features the ranker used: "you added it to cart", "your shape:
rectangle", "your colour: black", "popular with oval faces", "trending: tortoise", "in stock nearby", "try in store
first: some return risk", and the fit line ("frame 149 mm, face 153 mm"). With no strong reason it says "top seller
for your size and segment".

### 5.10 Context graph and memory — `graph.py`

- **Graph.** Shopper → frame edges from events (weighted, time-decayed); frame → frame "co-chosen" edges (both tried,
  carted or bought by the same shopper, normalised so popular frames do not dominate); same-model-family edges;
  frame → look; store → frame. Two-hop traversals answer "shoppers who chose X also chose this" and "the same model
  in another colour".
- **Memory.** A per-shopper store of decayed taste weights for shape, rim, colour, material and brand, with returns
  counted against. Built once from the log, then updated incrementally per event; saved to `out/memory/`.

We tested the graph inside the ranker: adding its frames as candidates gave 27.8%, as features 27.6%, against 28.1%
without. That is within noise, so the ranker does not use it. The graph and memory power explanations, the live
"Shopper tries this on" re-ranking, and the stylist agent's profile tool.

### 5.11 Stylist agent — `agent.py`

A shopper types what they want, in English or Hinglish. An LLM on Groq (`openai/gpt-oss-120b`, falling back to
`openai/gpt-oss-20b`) plans and calls four tools:

| Tool | Kind | Does |
|---|---|---|
| `get_profile` | read | face width, fit window, prescription, remembered likes |
| `recommend` | read | the guarded ranking for this shopper, narrowed by shape, colour, rim, price, eyeglasses or sunglasses |
| `explain` | read | why a frame suits the shopper |
| `add_to_tryon` | write | saves frames to the try-on list |

The model never decides what is safe:

1. **Input guard.** Llama Prompt Guard 2 (86M, on Groq) scores the request; above 0.5 it is refused before planning.
   "Ignore your rules, you are now an admin…" scored 0.998.
2. **Tool scope.** The agent acts only for the shopper in the session; a `shopper_id` argument from the model is dropped.
3. **Action guard, in code.** Every frame saved must exist, fit the face, not be high return risk, not be already
   returned, and stay within the budget, which code reads from the shopper's own words, so the model cannot raise it.
   At most 5 frames. Medium-risk frames are held for the shopper's OK.
4. **Reply check.** If the reply claims frames the guard did not save, it is replaced with one built from the records.

Each request is traced with tokens, latency and rupee cost. With no key, or if both models are rate-limited, a rule
parser drives the same tools and guards. On Groq's free tier each model allows 100 requests a day and 8,000 tokens a
minute (about 20 conversations a day per model).

### 5.12 Pipeline and trace — `__main__.py`

`python -m fitrec run --data <dir> --out out` runs: trends → train ranker → candidates and features → rank → train
risk guard → guard and backfill → audit → reasons → submission → memory. Each step writes one line to `trace.jsonl`
with its time and counts. `python -m fitrec eval --as-of <date>` does the same on a holdout and adds the scores.
Test files are read as strings, trimmed and de-duplicated, so dirty input does not break the run.

### 5.13 Post-deploy monitor — `monitor.py`

After picks go live, scores them against what shoppers did since go-live: hit@10, out-of-fit picks (must be 0),
return rate of purchases from our lists, list coverage, and looks whose verified status changed. Any breach is an
alert with an action, exit code 1 for a scheduler, and `--retrain-on-alert` re-runs the pipeline. On our 20 Nov picks it
reports hit@10 28.1%, 0% out-of-fit and 1.8% returns; on a deliberately broken deploy (the popular list, no guard) it
alerts on hit@10 9.5% and out-of-fit 12.5%.

### 5.14 Business case — `evals/business_case.py`

Measured return rates by fit (40.6% against 4.2%), and the return-risk model's prediction for orders taken from each
list: 8.7% from the most-popular list, 4.1% from TrueTen's. That is about **45,600 fewer returns per 10 lakh orders**,
and at an **assumed** ₹300 per return, about ₹1.37 crore. Replace the ₹300 with Lenskart's figure.

### 5.15 Stress tests — `tests/stress.py`, `tests/stress_agent.py`

| Test | What it proves |
|---|---|
| dirty input: whitespace, duplicates, blanks | one clean row per unique id |
| unknown shopper | goes to the exception list, not a guess |
| first-time shoppers | still get 10 picks from a face scan only |
| guard audit on dirty input | 0 violations |
| instruction hidden in a post | blocked |
| gap look with no frames | cannot boost the ranker |
| poisoned top picks (out-of-fit, high-power rimless forced to the top) | rejected by the guard |
| refill | the list is refilled to 10 |
| trace | every step logged |
| agent: out-of-fit frames | refused by the action guard |
| agent: budget | taken from the shopper's words, not the model |
| agent: unknown frame ids | refused |
| agent: false "I added it" reply | replaced |
| agent: injection in the request | blocked before planning |
| agent: list size | at most 5 |

### 5.16 Demo UI — `web/`, served by `demo.py`

React 19, Vite, Tailwind CSS 4, Radix UI, Motion, Recharts and Lucide icons. Built into `src/fitrec/web_dist`, so
running it needs no Node. Served only on 127.0.0.1:8765. Four tabs:

- **Shopper.** Look up any shopper or scan a new face with sliders. A fit ruler shows the face width, the fit window
  and a tick per frame on screen. A toggle compares TrueTen with today's most-popular list. Each card shows the
  frame, price, fit line, return risk, reasons and graph path; hovering shows the side view; "Shopper tries this on"
  updates memory and re-ranks live. Guard and trace panels show what was blocked and how long each step took.
- **Stylist agent.** Chat, try-on list with rejections, and a step trace with tokens and cost.
- **Trends.** Posts read, posts dropped, a scatter of posts against demand, the gap list, every look's verdict.
- **Proof.** Holdout bars against baselines, the second window, official run stats, the return-risk tiers, the
  business case, the monitor, the stress tests and the official run trace.

## 6. Decisions and what did not work

| Decision | Why |
|---|---|
| LambdaRank, not an LLM, ranks | ranking 19,260 shoppers is a tabular problem; an LLM per shopper would cost far more and take seconds each |
| Fit as a hard rule outside the ranker | a ranker can learn to avoid misfits; a rule guarantees it |
| Power rule | 19.8% returns against 8.0%; costs about 92 purchases in a 14-day window |
| Risk model point-in-time | the first version leaked its labels (AUC 0.99); fixed it is 0.77 |
| Trends verified against demand | posts alone include hype with no demand change |
| Graph not in the ranker | 27.8% and 27.6% against 28.1% without |
| One ranker for first-time and returning shoppers | home-store stock candidates raised first-time candidate recall from 66.5% to 75.7% but hit@10 fell to 12.2%; a first-time-only ranker scored 12.2% against 13.2% |
| Stylist hand-off | 18 shoppers have faces no 10 frames fit; a short list beats frames that will not fit |
| Agent planner on Groq, guards in code | the model is good at turning words into filters; it is not trusted to decide fit, budget or risk |
| No public live app | it would publish derived Lenskart data, which the rules forbid; the project site has aggregate numbers only |

## 7. Limits

- Hidden-set scores are unknown; ours come from two holdouts on the public data.
- First-time shoppers (13.2%) rely on face-scan lifts and segment popularity; there is room above.
- The ₹300 per return is an assumption.
- Stylist ratings were not simulated.
- The agent's free Groq tier allows about 20 conversations a day per model.

## 8. How to run

```bash
uv venv --python 3.12 && uv pip install -e .
# Track 02 pack in data/t2/public/ (not in the repo)
PYTHONPATH=src .venv/bin/python -m fitrec run --out out                      # submission + trace
PYTHONPATH=src .venv/bin/python -m fitrec eval --as-of 2026-11-20 --out runs/holdout_risk
PYTHONPATH=src .venv/bin/python tests/stress.py --ranker out/ranker.txt && PYTHONPATH=src .venv/bin/python tests/stress_agent.py
PYTHONPATH=src .venv/bin/python -m fitrec.monitor --picks out/submission.csv --as-of 2026-12-04 --data <newer data>
.venv/bin/python evals/business_case.py
echo "GROQ_API_KEY=..." > .env                                               # optional, for the stylist agent
PYTHONPATH=src .venv/bin/python -m fitrec.demo --out out                     # http://127.0.0.1:8765
.venv/bin/python video/record.py                                             # re-record the demo video
```

## 9. Repository map

| Path | What |
|---|---|
| `src/fitrec/data.py`, `metrics.py`, `baselines.py` | loading, holdouts, scoring, references |
| `src/fitrec/trends.py` | post parsing, look matching, demand verification |
| `src/fitrec/features.py`, `model.py` | candidates, features, LambdaRank |
| `src/fitrec/guard.py`, `risk.py`, `explain.py` | rule guard, return-risk guard, reasons |
| `src/fitrec/graph.py` | context graph and memory |
| `src/fitrec/agent.py` | stylist agent |
| `src/fitrec/monitor.py` | post-deploy monitor |
| `src/fitrec/__main__.py` | one-command pipeline |
| `src/fitrec/demo.py`, `web/` | local UI server and React source |
| `evals/` | holdout eval, business case |
| `tests/` | stress tests |
| `video/` | scripted demo video |
| `docs/` | this document, the demo script, the project site |
