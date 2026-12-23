"""Record the TrueTen demo video from the real running UI.

  PYTHONPATH=src .venv/bin/python -m fitrec.demo --out out      # in another terminal
  .venv/bin/python video/record.py                               # writes runs/video/trueten_demo.mp4

Playwright drives the live app on 127.0.0.1:8765. An injected layer adds a camera (smooth zoom onto the
element being discussed), a cursor with click ripples, captions and title cards. macOS `say` (voice Tara)
reads video/narration.json; ffmpeg places each line at the moment its scene starts.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "video"
URL = "http://127.0.0.1:8765/"
W, H = 1440, 900
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
NARR = {s["id"]: s["text"] for s in json.loads((ROOT / "video" / "narration.json").read_text())}
DUR = json.loads((OUT / "durations.json").read_text())

OVERLAY = r"""
(() => {
  if (window.__tt) return;
  const css = document.createElement('style');
  css.textContent = `
  #root{transition:transform 1.1s cubic-bezier(.22,1,.36,1);will-change:transform}
  #tt-cap{position:fixed;left:50%;bottom:34px;transform:translateX(-50%) translateY(12px);max-width:1080px;padding:12px 22px;border-radius:14px;
    background:rgba(11,22,54,.86);color:#fff;font:600 21px/1.4 Inter,system-ui,sans-serif;text-align:center;opacity:0;z-index:2147483646;
    transition:opacity .35s, transform .35s;box-shadow:0 10px 30px rgba(0,0,0,.25);backdrop-filter:blur(6px)}
  #tt-cap.on{opacity:1;transform:translateX(-50%) translateY(0)}
  #tt-cur{position:fixed;left:0;top:0;width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;background:rgba(0,163,166,.9);
    border:3px solid #fff;box-shadow:0 4px 14px rgba(0,0,0,.35);z-index:2147483647;transition:left .75s cubic-bezier(.22,1,.36,1),top .75s cubic-bezier(.22,1,.36,1);pointer-events:none}
  .tt-rip{position:fixed;width:20px;height:20px;margin:-10px 0 0 -10px;border-radius:50%;border:3px solid #00a3a6;z-index:2147483646;pointer-events:none;animation:ttr .7s ease-out forwards}
  @keyframes ttr{to{transform:scale(4);opacity:0}}
  #tt-card{position:fixed;inset:0;z-index:2147483645;display:grid;place-items:center;opacity:0;pointer-events:none;transition:opacity .6s;
    background:radial-gradient(900px 420px at 80% 0%,rgba(0,163,166,.45),transparent 60%),radial-gradient(800px 400px at 0% 100%,rgba(109,74,255,.4),transparent 60%),#0b1636;color:#fff;font-family:Inter,system-ui,sans-serif}
  #tt-card.on{opacity:1}
  #tt-card .in{text-align:center;transform:translateY(16px) scale(.98);transition:transform .9s cubic-bezier(.22,1,.36,1)}
  #tt-card.on .in{transform:none}
  #tt-card h1{font-size:68px;margin:18px 0 6px;letter-spacing:-.03em}#tt-card h1 span{color:#5fe3e5}
  #tt-card p{font-size:24px;color:rgba(255,255,255,.75);margin:6px 0}
  #tt-card .hi{font-size:20px;color:rgba(255,255,255,.55)}
  #tt-card .stats{display:flex;gap:18px;justify-content:center;margin-top:28px}
  #tt-card .stat{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.14);border-radius:16px;padding:14px 20px;min-width:180px}
  #tt-card .stat b{display:block;font-size:30px}#tt-card .stat span{font-size:14px;color:rgba(255,255,255,.65)}
  #tt-term{width:980px;border-radius:16px;overflow:hidden;background:#0d1117;box-shadow:0 30px 80px rgba(0,0,0,.5);text-align:left;font:15px/1.7 ui-monospace,Menlo,monospace}
  #tt-term .bar{background:#161b22;padding:10px 14px;color:#8b949e;font-size:13px}#tt-term .bar i{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px}
  #tt-term pre{margin:0;padding:18px 22px;color:#c9d1d9;white-space:pre-wrap;min-height:330px}
  #tt-term .g{color:#3fb950}#tt-term .c{color:#79c0ff}#tt-term .m{color:#8b949e}`;
  document.head.appendChild(css);
  for (const [id, tag] of [['tt-cap','div'],['tt-cur','div'],['tt-card','div']]) { const e=document.createElement(tag); e.id=id; document.body.appendChild(e); }
  const cur = document.getElementById('tt-cur'); cur.style.left = '720px'; cur.style.top = '520px';
  const root = () => document.getElementById('root');
  window.__tt = {
    cap(t){ const c=document.getElementById('tt-cap'); if(!t){c.classList.remove('on');return;} c.textContent=t; c.classList.add('on'); },
    zoom(sel, s, opt={}){ const r=root(); if(!sel){ r.style.transform='none'; return; }
      const el=typeof sel==='string'?document.querySelector(sel):sel; if(!el) return;
      r.style.transform='none'; const b=el.getBoundingClientRect();
      const cx=b.left+window.scrollX+b.width/2, cy=b.top+window.scrollY+b.height/2;
      const vx=b.left+b.width/2, vy=b.top+b.height/2;
      const dx=(opt.x??innerWidth/2)-vx, dy=(opt.y??innerHeight/2-40)-vy;
      r.style.transformOrigin=cx+'px '+cy+'px'; r.style.transform=`translate(${dx}px,${dy}px) scale(${s})`; },
    point(el){ const b=el.getBoundingClientRect(); cur.style.left=(b.left+b.width/2)+'px'; cur.style.top=(b.top+b.height/2)+'px'; },
    ripple(){ const r=document.createElement('div'); r.className='tt-rip'; r.style.left=cur.style.left; r.style.top=cur.style.top; document.body.appendChild(r); setTimeout(()=>r.remove(),800); },
    card(html){ const c=document.getElementById('tt-card'); if(!html){c.classList.remove('on');return;} c.innerHTML='<div class="in">'+html+'</div>'; requestAnimationFrame(()=>c.classList.add('on')); },
  };
})();
"""

LOGO = """<svg width="96" height="96" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#00C2C5"/><stop offset="1" stop-color="#6D4AFF"/></linearGradient></defs>
<rect width="64" height="64" rx="18" fill="url(#g)"/><circle cx="20" cy="34" r="10.5" fill="none" stroke="white" stroke-width="4.5"/><circle cx="44" cy="34" r="10.5" fill="none" stroke="white" stroke-width="4.5"/>
<path d="M29.5 32.5q2.5-3 5 0" fill="none" stroke="white" stroke-width="4" stroke-linecap="round"/><path d="M9.5 30 5 24M54.5 30 59 24" stroke="white" stroke-width="4" stroke-linecap="round"/>
<path d="M39 34.5l3.6 3.6 6.4-7.2" fill="none" stroke="white" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>"""


def chunks(text: str, limit: int = 15) -> list[str]:
    """Subtitle lines: one sentence each; a long sentence splits at the comma nearest its middle."""
    import re
    out = []
    for sent in re.split(r"(?<=[.!?])\s+", text.strip()):
        words = sent.split()
        while len(words) > limit:
            mid = len(words) // 2
            commas = [i for i, w in enumerate(words[:-3], 1) if w.endswith(",") and i >= 4]
            cut = min(commas, key=lambda i: abs(i - mid)) if commas else mid
            out.append(" ".join(words[:cut])); words = words[cut:]
        if words:
            out.append(" ".join(words))
    return out


class Director:
    def __init__(self, page, t0):
        self.page, self.t0, self.cues, self.srt = page, t0, [], []

    def now(self):
        return time.monotonic() - self.t0

    def js(self, code, arg=None):
        return self.page.evaluate(code, arg)

    def zoom(self, sel, s=1.0, **opt):
        self.js("([s,z,o])=>__tt.zoom(s,z,o)", [sel, s, opt])

    def unzoom(self):
        self.js("()=>__tt.zoom(null)")

    def point(self, locator):
        h = locator.element_handle()
        self.page.evaluate("(el)=>__tt.point(el)", h)
        self.page.wait_for_timeout(850)

    def click(self, locator):
        self.point(locator)
        self.js("()=>__tt.ripple()")
        locator.click()

    def scene(self, sid, actions, tail=0.6):
        """Narrate one scene: captions are timed across the audio; `actions` run while it plays."""
        start = self.now()
        self.cues.append((sid, start))
        dur = DUR[sid]
        parts = chunks(NARR[sid])
        total_words = sum(len(p.split()) for p in parts)
        bounds, acc = [], 0.0
        for p in parts:
            d = dur * len(p.split()) / total_words
            bounds.append((start + acc, start + acc + d, p)); acc += d
        self.srt.extend(bounds)
        # captions run on the page's own clock, so a long action never delays them
        sched = [{"at": int(1000 * (a - start)), "text": t} for a, _, t in bounds] + [{"at": int(1000 * dur), "text": ""}]
        self.js("(s)=>{for(const c of s) setTimeout(()=>__tt.cap(c.text), c.at)}", sched)
        for _ in actions():
            pass
        left = start + dur - self.now()
        if left > 0:
            self.page.wait_for_timeout(int(left * 1000))
        self.page.wait_for_timeout(int(tail * 1000))


def main():
    if OUT.joinpath("raw").exists():
        shutil.rmtree(OUT / "raw")
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox", "--disable-gpu", "--in-process-gpu", "--use-angle=swiftshader"])
        ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1, record_video_dir=str(OUT / "raw"), record_video_size={"width": W, "height": H})
        page = ctx.new_page()
        t0 = time.monotonic()  # the recording starts with the page
        page.goto(URL, wait_until="networkidle")
        page.wait_for_selector("text=Ten picks", timeout=60000)
        page.wait_for_timeout(1500)
        page.evaluate(OVERLAY)
        d = Director(page, t0)
        wait = page.wait_for_timeout

        def intro():
            d.js("(h)=>__tt.card(h)", LOGO + '<h1>True<span>Ten</span></h1><p>Ten frames that fit, picked for every Lenskart shopper</p><p class="hi">आप पे जचेगा · Lenskart Vision Hack · Track 02</p>')
            yield wait(4000)
            d.js("(h)=>__tt.card(h)", '<h1 style="font-size:54px">80% of returns</h1><p>are "size doesn\'t fit" or "didn\'t suit me"</p><div class="stats"><div class="stat"><b>40.6%</b><span>returned when the frame did not fit</span></div><div class="stat"><b>4.2%</b><span>returned when it fit</span></div></div>')
            yield wait(5500)
            d.js("()=>__tt.card('')")
            yield wait(800)

        def baseline():
            yield d.zoom("main .min-w-0 > section:first-child", 1.25)
            yield wait(2400)
            d.unzoom(); yield wait(900)
            d.click(page.get_by_role("radio", name="Popular today")); yield wait(1200)
            d.zoom("main .min-w-0 > section:nth-child(2)", 1.12, y=360); yield wait(3500)
            d.unzoom(); yield wait(400)

        def picks():
            d.click(page.get_by_role("radio", name="TrueTen")); yield wait(1500)
            d.zoom("main .min-w-0 > section:first-child", 1.3); yield wait(2600)
            d.unzoom(); yield wait(700)
            card = page.locator("article").first
            d.zoom(card.element_handle(), 1.9); yield wait(3200)
            d.unzoom(); yield wait(400)

        def tryon():
            btn = page.get_by_role("button", name="Shopper tries this on").nth(1)
            btn.scroll_into_view_if_needed(); yield wait(500)
            d.click(btn); yield wait(2500)
            page.evaluate("window.scrollTo({top:0,behavior:'smooth'})"); yield wait(900)
            d.zoom("main .min-w-0 > section:first-child", 1.3); yield wait(2200)
            d.unzoom()

        def hard():
            d.unzoom()
            fw = page.locator('[role="slider"]').nth(0)
            d.point(fw); fw.focus()
            for _ in range(36):
                page.keyboard.press("ArrowLeft"); page.wait_for_timeout(25)
            yield wait(300)
            sph = page.locator('[role="slider"]').nth(1)
            d.point(sph); sph.focus()
            for _ in range(19):
                page.keyboard.press("ArrowLeft"); page.wait_for_timeout(30)
            yield wait(300)
            d.click(page.get_by_role("button", name="Find ten frames for this face")); yield wait(2600)
            d.zoom("main .min-w-0 > section:nth-child(2)", 1.15, y=330); yield wait(4200)
            d.unzoom(); yield wait(400)
            page.evaluate("window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})"); yield wait(2200)
            page.evaluate("window.scrollTo({top:0,behavior:'smooth'})"); yield wait(800)

        def stylist():
            d.click(page.get_by_role("tab", name="Stylist agent")); yield wait(1400)
            d.click(page.get_by_role("button", name="Black square eyeglasses for office, under ₹2,000"))
            page.wait_for_selector("text=saved", timeout=60000); yield wait(1500)
            tl = page.locator("section", has_text="Try-on list").first
            d.zoom(tl.element_handle(), 1.35); yield wait(3000); d.unzoom(); yield wait(500)
            inp = page.locator("input[placeholder^='e.g.']")
            d.point(inp); inp.click(); inp.type("Add 207671 and 207481 to my list", delay=35); yield wait(300)
            d.click(page.locator("form button"))
            page.wait_for_selector("text=Rejected by the action guard", timeout=60000); yield wait(1200)
            d.zoom(tl.element_handle(), 1.4); yield wait(3600); d.unzoom(); yield wait(400)
            tr = page.locator("section", has_text="Trace · last request").first
            d.zoom(tr.element_handle(), 1.25); yield wait(2600); d.unzoom()

        def trends():
            d.click(page.get_by_role("tab", name="Trends")); yield wait(2200)
            d.zoom("main section", 1.05); yield wait(1600); d.unzoom(); yield wait(400)
            scatter = page.locator("section", has_text="What posts say against what shoppers do").first
            d.zoom(scatter.element_handle(), 1.2); yield wait(4200)
            d.unzoom(); yield wait(500)
            gaps = page.locator("section", has_text="Lenskart has nothing for these").first
            d.zoom(gaps.element_handle(), 1.35); yield wait(3200)
            d.unzoom()

        def proof():
            d.click(page.get_by_role("tab", name="Proof")); yield wait(2400)
            hit = page.locator("section", has_text="Hit@10 on a 14-day holdout").first
            d.zoom(hit.element_handle(), 1.45); yield wait(7500)
            d.unzoom(); yield wait(400)

        def guards():
            risk = page.locator("section", has_text="Return-risk guard model").first
            risk.scroll_into_view_if_needed(); page.evaluate("window.scrollBy({top:-120})"); yield wait(600)
            d.zoom(risk.element_handle(), 1.55); yield wait(6500)
            d.unzoom(); yield wait(500)
            biz = page.locator("section", has_text="Business case").first
            d.zoom(biz.element_handle(), 1.55); yield wait(7000)
            d.unzoom()

        def monitor():
            mon = page.locator("section", has_text="Post-deploy monitor").first
            d.zoom(mon.element_handle(), 1.55); yield wait(4600)
            d.unzoom(); yield wait(400)
            st = page.locator("section", has_text="Live stress tests").first
            st.scroll_into_view_if_needed(); yield wait(600)
            d.zoom(st.element_handle(), 1.2); yield wait(2600)
            d.unzoom()

        def command():
            s = json.loads((ROOT / "out" / "summary.json").read_text())
            lines = [
                '<span class="g">$</span> <span class="c">PYTHONPATH=src python -m fitrec run --data data/t2/public --out out</span>',
                '<span class="m">[trends]</span> 2,635 posts read · 8 rising looks · 6 gaps · 0 LLM calls',
                '<span class="m">[train_ranker]</span> LambdaRank · 3 windows · 300 trees',
                '<span class="m">[candidates_features]</span> 19,260 shoppers · ~824 candidates each',
                '<span class="m">[train_risk_guard]</span> AUC %.2f on unseen orders' % s["risk_model"]["auc"],
                '<span class="m">[guard]</span> audit: 0 violations · %d lists to a stylist' % s["guard"]["lists_short_of_10"],
                '<span class="m">[write]</span> out/submission.csv · 19,260 rows',
                '<span class="g">done</span> · %s ms per 10 picks · ₹%s per 1,000 shoppers' % (s["ms_per_10_picks"], s["rs_per_1000_shoppers"]),
            ]
            term = '<div id="tt-term"><div class="bar"><i style="background:#ff5f56"></i><i style="background:#ffbd2e"></i><i style="background:#27c93f"></i> trueten</div><pre id="tt-pre"></pre></div>'
            d.js("(h)=>__tt.card(h)", term); yield wait(700)
            for ln in lines:
                d.js("(l)=>{document.getElementById('tt-pre').innerHTML += l + '\\n'}", ln); yield wait(720)

        def outro():
            d.js("(h)=>__tt.card(h)", LOGO + '<h1>True<span>Ten</span></h1><p>Ten frames that fit · आप पे जचेगा</p><div class="stats"><div class="stat"><b>28.1%</b><span>hit@10 vs 18.8%</span></div><div class="stat"><b>0%</b><span>out-of-fit picks</span></div><div class="stat"><b>45,640</b><span>fewer returns per 10 lakh orders</span></div></div><p class="hi" style="margin-top:26px">github.com/Nidhicodes/trueten · built solo by Nidhi Singh</p>')
            yield wait(5200)

        for sid, fn in [("intro", intro), ("baseline", baseline), ("picks", picks), ("tryon", tryon), ("hard", hard), ("stylist", stylist), ("trends", trends),
                        ("proof", proof), ("guards", guards), ("monitor", monitor), ("command", command), ("outro", outro)]:
            d.scene(sid, fn, tail=0.9 if sid != "outro" else 1.8)
        cues, srt = d.cues, d.srt
        video = page.video.path()
        ctx.close(); b.close()

    raw = OUT / "raw_demo.webm"
    shutil.move(video, raw)
    trim = max(0.0, cues[0][1] - 0.4)  # drop the page-load frames before the intro card
    cues = [(sid, s - trim) for sid, s in cues]
    srt = [(a - trim, b - trim, t) for a, b, t in srt]
    (OUT / "cues.json").write_text(json.dumps({"trim": trim, "cues": cues}))
    write_srt(srt, OUT / "trueten_demo.srt")
    mux(raw, cues, OUT / "trueten_demo.mp4", trim)


def ts(x):
    h, r = divmod(max(x, 0), 3600); m, s = divmod(r, 60)
    return f"{int(h):02}:{int(m):02}:{int(s):02},{int((s - int(s)) * 1000):03}"


def write_srt(rows, path):
    path.write_text("\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(rows, 1)))


def mux(raw, cues, out, trim=0.0):
    """Place each narration clip at its scene start, mix, and encode H.264 + AAC."""
    inputs, filters = ["-ss", f"{trim:.3f}", "-i", str(raw)], []
    for i, (sid, start) in enumerate(cues, 1):
        inputs += ["-i", str(OUT / "audio" / f"{sid}.aiff")]
        ms = int(start * 1000)
        filters.append(f"[{i}:a]aresample=48000,adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(1, len(cues) + 1))
    filters.append(f"{mix}amix=inputs={len(cues)}:normalize=0,volume=1.3,alimiter=limit=0.89,apad[aout]")
    vdur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(raw)], capture_output=True, text=True).stdout) - trim
    cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters), "-map", "0:v", "-map", "[aout]", "-t", f"{vdur - 0.3:.2f}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
