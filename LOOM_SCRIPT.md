# Loom script · about 4 minutes

Start the UI first: `PYTHONPATH=src .venv/bin/python -m fitrec.demo --out out`, open http://127.0.0.1:8765.

**0:00 – 0:20 · The problem.**
"Lenskart's 'didn't suit me' and 'size doesn't fit' returns are 80% of all returns in this data. A frame that does
not fit the face comes back 40% of the time. TrueTen picks the ten frames each shopper should try, and never shows
one that does not fit."

**0:20 – 1:30 · One real case, then a hard one.** Shopper tab.
1. Shopper S0061178 is selected. Point at the fit ruler: face 152.6 mm, frames that fit 147.6 to 157.6 mm.
2. Click **Popular today**: "10 of 10 of today's most popular frames will not fit this face." The ticks turn red.
3. Click **TrueTen**: ten picks, all green, each with its reasons and its return risk.
4. Click **Shopper tries this on** on one frame: memory updates and the ten re-rank in about half a second.
5. Scan a new face: set face width to 118 mm and SPH to −6, click **Find ten frames**. The power rule blocks
   rimless frames, and the stylist hand-off appears because too few frames fit.

**1:30 – 2:30 · Proof.** Proof tab.
1. hit@10 28.1% against 18.8% for the best reference, and 27.4% on a second window.
2. Return-risk guard: three tiers, high tier returned 43% of the time, blocked.
3. Business case: 45,600 fewer returns per 10 lakh orders; the cost per return is an assumption.
4. Post-deploy monitor: healthy on our picks, alert and retrain on a broken deploy.
5. Stress tests 9/9, and the trace of the official run.

**2:30 – 3:15 · Trends.** Trends tab: posts against demand; only verified risers boost; gaps are sourcing briefs.

**3:15 – 3:45 · One command.** In a terminal: `PYTHONPATH=src .venv/bin/python -m fitrec run --data <dir> --out out`.
"New data in, submission, trace, guard log and exceptions out. No LLM calls, about ₹0.06 to ₹0.13 per thousand shoppers."

**Team line:** "Built solo by Nidhi Singh: data, ranker, guards, trends, monitor and UI."
