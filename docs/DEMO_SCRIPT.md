# TrueTen demo script

Two versions: the **5-minute stage demo** (the handbook's format: 30 s context, 3 min live demo, 1 min 30 s proof,
then 2 min of questions) and a **90-second version** for a quick walk-up. Every number below is from the repo's own
runs; say "on our holdout", not "on the hidden set".

## Before you start (5 minutes ahead)

1. Terminal 1, in the repo: `PYTHONPATH=src .venv/bin/python -m fitrec.demo --out out`
   Wait for `open http://127.0.0.1:8765`.
2. Open http://127.0.0.1:8765 in Chrome, full screen, zoom 100%.
3. Click **Reset demo** if a previous try-on is showing (or restart the server), so S0061178 starts clean.
4. Open the **Stylist agent** tab once and send one request, to warm up the Groq connection. Then reload.
5. Terminal 2, ready but not run: `PYTHONPATH=src .venv/bin/python -m fitrec run --data data/t2/public --out out_live`
6. Have `runs/video/trueten_demo.mp4` open in a player as the backup. If the live demo fails, say what it should do,
   switch to the video and keep talking.

---

## The 5-minute stage demo

### 0:00 – 0:30 · Context (no screen changes)

> "About 80% of Lenskart's returns are 'size doesn't fit' or 'didn't suit me'. In this data, a frame that doesn't fit
> the face comes back 41% of the time, against 4% when it fits. TrueTen picks the ten frames each shopper should try,
> and never shows one that doesn't fit."

### 0:30 – 1:20 · One real shopper (Shopper tab)

1. S0061178 is already selected. Point at the ruler.
   > "This shopper's face is 153 mm wide. Frames between 148 and 158 mm fit."
2. Click **Popular today**.
   > "This is what today's most-popular list would show. Ten out of ten are too narrow for this face. Every red tick
   > is a likely return."
3. Click **TrueTen**.
   > "These are TrueTen's ten. Every tick is green. Each card says why it was picked, from this shopper's own history
   > and people like them, and shows its return risk from a separate model."
4. Hover the first card to show the side view. Point at one reason chip and the return-risk badge.

### 1:20 – 1:45 · Memory, live

5. Click **Shopper tries this on** on any card.
   > "When the shopper tries a frame on, their memory updates and the ten re-rank in about half a second."
6. Point at the teal banner and the **Remembers** chips.

### 1:45 – 2:35 · The hard case

7. In **Scan a new face**, drag face width to **118 mm** and SPH to **−6**. Click **Find ten frames for this face**.
   > "A new face, 118 mm wide, minus six. High-power lenses in rimless frames come back about 20% of the time, so the
   > power rule blocks them. And so few frames in the catalogue fit this face that TrueTen hands the shopper to a store
   > stylist instead of guessing."
8. Point at the amber **Handed to a stylist** banner, then scroll to the **Guard** panel.

### 2:35 – 3:30 · The stylist agent (Stylist agent tab)

9. Click the chip **Black square eyeglasses for office, under ₹2,000**.
   > "A shopper can also ask in plain words. A model on Groq plans and calls tools over the same records."
10. When it answers, point at the try-on list and the cost badge.
    > "Three frames that fit, under budget, in about two seconds, for about ten paise."
11. Type **Add 207671 and 207481 to my list** and send.
    > "Now ask for frames that don't fit. The model can ask; the guard in code refuses. The budget is read from the
    > shopper's words, so the model can't raise it, and if the reply claims something the guard didn't save, it's
    > replaced."
12. Point at **Rejected by the action guard** and the trace.

### 3:30 – 5:00 · Proof (Proof tab)

13. **Hit@10 bars.**
    > "On a 14-day holdout, 28.1% of buyers had a purchase in their ten, against 18.8% for the best reference. A second
    > window holds at 27.4%. Zero out-of-fit picks."
14. **Return-risk guard.**
    > "Trained only on returns, AUC 0.77 on orders it never saw. Its high tier comes back 43% of the time, so those are
    > blocked."
15. **Business case.**
    > "That's about 45,600 fewer returns per ten lakh orders. At an assumed ₹300 a return, about ₹1.4 crore."
16. **Monitor and stress tests.**
    > "After go-live, a monitor scores the picks against real orders and retrains on an alert. Fifteen of fifteen stress
    > tests pass, including dirty input, a poisoned post, poisoned picks and the agent's guards."
17. Optional if time: switch to Terminal 2 and run the command.
    > "It all runs with one command on new data. No LLM in the batch path, about six to thirteen paise per thousand
    > shoppers."

---

## The 90-second version

1. (10 s) "80% of returns are size or suit. TrueTen picks ten frames that fit."
2. (25 s) Shopper tab, S0061178: **Popular today** (10 of 10 won't fit) → **TrueTen** (all fit, with reasons).
3. (25 s) Stylist agent tab: the office chip → three frames saved; then "Add 207671 and 207481" → refused.
4. (20 s) Proof tab: 28.1% against 18.8%, two windows, 0% out of fit, 45,600 fewer returns per ten lakh orders.
5. (10 s) "One command, 15 of 15 stress tests, built solo."

---

## Questions to expect, with short answers

**Is 28% on your holdout what you'd get on the hidden set?**
"We don't know the hidden score. We held out two separate 14-day windows the same way the hidden set is built, and
got 28.1% and 27.4%. The dataset's own published references score about the same on the hidden set as on our
holdouts, which suggests the holdout is a fair copy."

**Why no LLM in the recommendations?**
"Ranking 19,260 shoppers is a tabular problem. LambdaRank does it in one batch for about ten paise per thousand
shoppers. The rules that matter — fit, lens power, past returns — are code the ranker can't override. The LLM is
used where language matters: the stylist agent."

**What stops the agent doing something wrong?**
"Four things, in order: an injection classifier on the request, tools scoped to the one shopper, an action guard in
code on every saved frame, and a check that the reply only claims what was saved. The model can ask; it can't decide."

**Show me a failure.**
Proof tab → Post-deploy monitor → **Broken deploy**: "hit@10 9.5%, 12.5% out of fit, so it alerts and retrains." Or open
`out/guard_rejections.csv` and `out/trace.jsonl`.

**Why is first-time only 13.2%?**
"A first-time shopper has only a face scan. We tried two things — home-store stock as candidates and a separate
first-time model — and both scored 12.2%, so we kept the shared model. It's the biggest open item."

**What does it cost at Lenskart scale?**
"About ₹0.06–0.13 of compute per thousand shoppers for the batch, about ten paise per agent conversation, and it
removes about 45,600 returns per ten lakh orders."

**Where's the business number from?**
"Return rates by fit are measured from the event log. The 8.7% against 4.1% is the return model's prediction. The ₹300
per return is my assumption; the script takes Lenskart's real figure as an argument."

**Does it work outside India?**
"Nothing in the code is India-specific. About 44% of Lenskart's revenue is international now; it needs that market's
catalogue and events."
