import { AlertTriangle, Ban, Brain, CheckCircle2, Clock3, Loader2, RotateCcw, ScanFace, Search, ShieldCheck, Sparkles, UserRound } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { api, Overview, Rec, sizeBand } from "../api";
import { FitRuler } from "../components/FitRuler";
import { BaseCard, FrameCard, gridVariants } from "../components/FrameCard";
import { Badge, Banner, Card, Range, Segmented } from "../components/ui";

const RULES: Record<string, string> = {
  fit: "outside fit window", power: "high power + rimless or wide lens", returned: "already returned", unlaunched: "not launched yet", duplicate: "duplicate",
  risk: "high return risk (guard model)",
};
const STEP_COLORS = ["#0e1b3d", "#00a3a6", "#6d4aff", "#f79009", "#12a150"];

export function ShopperPage({ ov }: { ov: Overview }) {
  const [id, setId] = useState("");
  const [rec, setRec] = useState<Rec | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [view, setView] = useState("ours");
  const [scan, setScan] = useState({ gender: "female", face_shape: "Oval", face_width_mm: 136, sph: -1.25, age: 27, zone: "South" });

  async function run(p: Promise<Rec>) {
    setBusy(true); setErr("");
    try { setRec(await p); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }
  const look = (v = id) => { const s = v.trim(); if (!s) return; setId(s); run(api.shopper(s)); };
  const [last, setLast] = useState("");
  const tryOn = (p: { product_id: string; product_name: string }) => {
    const sid = rec?.shopper?.shopper_id;
    if (!sid) return;
    setLast(p.product_name);
    run(api.event(sid, p.product_id, "try_on"));
  };
  useEffect(() => { if (ov.samples.returning[0]) look(ov.samples.returning[0]); }, []);

  const s = rec?.shopper;
  const frames = rec ? (view === "ours" ? rec.picks.map((p) => ({ w: p.frame_width_mm, name: p.product_name })) : rec.baseline.map((p) => ({ w: p.frame_width_mm, name: p.product_name }))) : [];
  const miss = rec ? rec.baseline.filter((b) => !b.fits).length : 0;
  const total = rec ? rec.steps.reduce((a, x) => a + x.ms, 0) || 1 : 1;

  return (
    <div className="grid gap-5 lg:grid-cols-[340px_1fr]">
      <div className="space-y-5">
        <Card title="Find a shopper" icon={<Search size={14} />}>
          <form onSubmit={(e) => { e.preventDefault(); look(); }} className="flex gap-2">
            <input value={id} onChange={(e) => setId(e.target.value)} placeholder="Shopper id, e.g. S0173057"
              className="min-w-0 flex-1 rounded-xl border border-line bg-canvas px-3 py-2.5 text-[14px] outline-none transition focus:border-teal focus:bg-white focus:ring-4 focus:ring-teal/15" />
            <button className="rounded-xl bg-ink px-4 font-bold text-white transition hover:bg-ink-2 active:scale-95">Go</button>
          </form>
          {(["returning", "first_time"] as const).map((k) => (
            <div key={k}>
              <div className="mb-2 mt-4 text-[12px] font-semibold text-mute">{k === "returning" ? "Returning shoppers" : "First visit · face scan only"}</div>
              <div className="flex flex-wrap gap-1.5">
                {ov.samples[k].map((x) => (
                  <motion.button whileTap={{ scale: 0.94 }} key={x} onClick={() => look(x)}
                    className={`rounded-full border px-2.5 py-1 text-[12px] font-medium transition ${s?.shopper_id === x ? "border-teal bg-teal-50 text-teal-600" : "border-line bg-white hover:border-teal hover:text-teal-600"}`}>{x}</motion.button>
                ))}
              </div>
            </div>
          ))}
        </Card>

        <Card title="Scan a new face" icon={<ScanFace size={14} />}>
          <div className="space-y-4">
            <Segmented value={scan.gender} onChange={(v) => setScan({ ...scan, gender: v })} options={[{ value: "female", label: "Female" }, { value: "male", label: "Male" }]} />
            <div>
              <div className="mb-2 text-[12px] font-semibold text-mute">Face shape</div>
              <div className="grid grid-cols-3 gap-1.5">
                {["Oval", "Round", "Square", "Heart", "Oblong", "Diamond"].map((f) => (
                  <button key={f} onClick={() => setScan({ ...scan, face_shape: f })}
                    className={`rounded-lg border py-1.5 text-[12px] font-semibold transition ${scan.face_shape === f ? "border-ink bg-ink text-white" : "border-line hover:border-ink/40"}`}>{f}</button>
                ))}
              </div>
            </div>
            <Range label="Face width" value={scan.face_width_mm} min={115} max={160} step={0.5} onChange={(v) => setScan({ ...scan, face_width_mm: v })}
              format={(v) => <>{v} mm <span className="font-medium text-mute">· {sizeBand(v)}</span></>} />
            <Range label="Prescription (SPH)" value={scan.sph} min={-8} max={4} step={0.25} onChange={(v) => setScan({ ...scan, sph: v })}
              format={(v) => <>{v > 0 ? "+" : ""}{v.toFixed(2)} {v <= -5 && <Badge tone="amber">high power</Badge>}</>} />
            <Range label="Age" value={scan.age} min={18} max={70} step={1} onChange={(v) => setScan({ ...scan, age: v })} format={(v) => v} />
            <Segmented value={scan.zone} onChange={(v) => setScan({ ...scan, zone: v })} options={["South", "North", "West", "East"].map((z) => ({ value: z, label: z }))} />
            <motion.button whileTap={{ scale: 0.97 }} onClick={() => run(api.scan(scan))}
              className="w-full rounded-xl bg-gradient-to-r from-teal to-violet py-3 font-bold text-white shadow-[0_8px_20px_-8px_rgba(0,163,166,.7)] transition hover:brightness-105">
              Find ten frames for this face
            </motion.button>
            <p className="text-[12px] leading-relaxed text-mute">Try SPH −6 to see the power rule block rimless frames, or 118 mm to see the hand-off to a stylist.</p>
          </div>
        </Card>
      </div>

      <div className="min-w-0 space-y-5">
        <Card>
          {!s ? <div className="py-6 text-center text-mute">Pick a shopper, or scan a new face.</div> : !s.face_width_mm ? (
            <Banner tone="rose" icon={<AlertTriangle size={16} />}>No record for <b>{s.shopper_id}</b>. TrueTen won't guess: this shopper goes to a stylist for a face scan.</Banner>
          ) : (
            <div className="grid items-center gap-5 md:grid-cols-[auto_1fr_1.2fr]">
              <div className="grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-teal-50 to-violet-50 text-teal-600"><UserRound size={26} /></div>
              <div>
                <div className="text-[17px] font-extrabold">{s.shopper_id === "NEW" ? "New face scan" : s.shopper_id}</div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  <Badge>{s.gender}, {s.age_years}</Badge><Badge>{s.face_shape} face</Badge><Badge tone="teal">{s.size_band}</Badge>
                  <Badge tone={Math.min(s.sph_right ?? 0, s.sph_left ?? 0) <= -5 ? "amber" : "slate"}>SPH {s.sph_right} / {s.sph_left}</Badge><Badge>{s.zone}</Badge>
                </div>
                <div className="mt-2 text-[12px] text-mute">
                  {Object.keys(rec!.history).length ? Object.entries(rec!.history).map(([k, v]) => `${v} ${k.replace("_", " ")}`).join(" · ") : "No history: first visit"}
                </div>
                {rec!.memory && Object.keys(rec!.memory.likes).length > 0 && (
                  <motion.div layout className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    <span className="flex items-center gap-1 text-[11px] font-bold text-violet"><Brain size={12} />Remembers</span>
                    {Object.entries(rec!.memory.likes).filter(([k]) => ["frame_shape", "frame_color", "rim_type"].includes(k)).flatMap(([, v]) => v.slice(0, 2)).map((v) => (
                      <motion.span layout key={v} initial={{ scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
                        className="rounded-md bg-violet-50 px-1.5 py-0.5 text-[11px] font-medium text-violet">{v}</motion.span>
                    ))}
                    {rec!.memory.avoids.slice(0, 3).map((v) => <span key={"a" + v} className="rounded-md bg-rose-50 px-1.5 py-0.5 text-[11px] font-medium text-rose">avoids {v}</span>)}
                  </motion.div>
                )}
              </div>
              <div>
                <div className="mb-1 text-[11px] font-semibold text-mute">Frame widths that fit this face · a tick for each frame below</div>
                <FitRuler s={s} frames={frames} />
              </div>
            </div>
          )}
        </Card>

        <Card title={view === "ours" ? "Ten picks" : "Most popular for this size, vision and gender"} icon={<CheckCircle2 size={14} />}
          right={<div className="w-[320px]"><Segmented value={view} onChange={setView} options={[{ value: "ours", label: "TrueTen" }, { value: "base", label: "Popular today" }]} /></div>}>
          <AnimatePresence mode="popLayout">
            {err && <Banner key="err" tone="rose" icon={<AlertTriangle size={16} />}>{err}</Banner>}
            {rec && view === "ours" && rec.exceptions.length > 0 && (
              <Banner key="exc" tone="amber" icon={<AlertTriangle size={16} />}><b>Handed to a stylist.</b> {rec.exceptions[0].reason}. Only the {rec.picks.length} frames that fit are shown.</Banner>
            )}
            {rec && rec.event_added && view === "ours" && (
              <Banner key={"ev" + rec.total_ms} tone="teal" icon={<Sparkles size={16} />}>
                <span className="flex flex-wrap items-center gap-2">
                  Memory updated: the shopper tried on <b>{last}</b>. The ten were re-ranked in {rec.total_ms} ms.
                  <button onClick={() => { const sid = rec.shopper.shopper_id; api.reset().then(() => look(sid)); }}
                    className="inline-flex items-center gap-1 rounded-md bg-white px-2 py-0.5 text-[12px] font-semibold text-teal-600"><RotateCcw size={12} />Reset demo</button>
                </span>
              </Banner>
            )}
            {rec && view === "ours" && rec.picks.length > 0 && (
              <Banner key="ok" tone="leaf" icon={<ShieldCheck size={16} />}>All {rec.picks.length} picks sit inside the fit window. Hover a frame to see it from the side.</Banner>
            )}
            {rec && view === "base" && (miss
              ? <Banner key="miss" tone="rose" icon={<Ban size={16} />}><b>{miss} of {rec.baseline.length}</b> of today's most popular frames won't fit this face. Each is a likely "size doesn't fit" return.</Banner>
              : <Banner key="nomiss" tone="leaf" icon={<CheckCircle2 size={16} />}>Today's most popular frames happen to fit this face, but they ignore what this shopper likes.</Banner>)}
          </AnimatePresence>
          <div className="relative min-h-[200px]">
            <AnimatePresence>{busy && (
              <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-0 z-20 grid place-items-center rounded-xl bg-white/70 backdrop-blur-sm">
                <div className="flex items-center gap-2 text-[13px] font-semibold text-mute"><Loader2 className="animate-spin" size={18} />Ranking the catalogue…</div>
              </motion.div>)}
            </AnimatePresence>
            {rec && (
              <motion.div key={(s?.shopper_id ?? "") + view + rec.total_ms} variants={gridVariants} initial="hidden" animate="show"
                className="grid grid-cols-[repeat(auto-fill,minmax(215px,1fr))] gap-4">
                {view === "ours" ? rec.picks.map((p, i) => <FrameCard key={p.product_id} p={p} i={i} onTry={s?.shopper_id && s.shopper_id !== "NEW" && s.face_width_mm ? tryOn : undefined} />) : rec.baseline.map((p, i) => <BaseCard key={p.product_id} p={p} i={i} />)}
              </motion.div>
            )}
          </div>
        </Card>

        <div className="grid gap-5 xl:grid-cols-2">
          <Card title="Guard · what it blocked" icon={<ShieldCheck size={14} />}>
            {!rec ? <p className="text-mute">Nothing yet.</p> : rec.rejected.length === 0 ? (
              <Banner tone="leaf" icon={<CheckCircle2 size={16} />}>No candidate near the top broke a rule for this shopper.</Banner>
            ) : (
              <div className="space-y-2">
                <p className="text-[13px] text-mute">The ranker wanted these. The guard reads the records itself and said no.</p>
                {rec.rejected.map((r, i) => (
                  <motion.div key={r.product_id} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.04 }}
                    className="flex items-center gap-3 rounded-xl border border-rose/20 bg-rose-50/50 px-3 py-2">
                    <span className="tabular rounded-md bg-white px-1.5 text-[11px] font-bold text-mute">#{r.rank_raw}</span>
                    <div className="min-w-0 flex-1"><div className="truncate text-[13px] font-semibold">{r.product_name}</div>
                      <div className="text-[11px] text-mute">{r.frame_width_mm} mm · {r.rim_type} · lens {r.lens_width_mm} mm</div></div>
                    <div className="flex flex-wrap justify-end gap-1">{r.reason.split(",").map((k) => <Badge key={k} tone="rose"><Ban size={10} />{RULES[k] ?? k}</Badge>)}</div>
                  </motion.div>
                ))}
              </div>
            )}
          </Card>
          <Card title="Trace · this request" icon={<Clock3 size={14} />}>
            {!rec ? <p className="text-mute">Nothing yet.</p> : (
              <div>
                <div className="flex items-baseline gap-2"><span className="text-[34px] font-extrabold tracking-tight">{rec.total_ms}</span><span className="font-semibold text-mute">ms to ten checked picks</span></div>
                <div className="mb-3 text-[12px] text-mute">0 LLM calls · {rec.steps[0]?.candidates ?? 0} candidates scored</div>
                <div className="flex h-8 overflow-hidden rounded-xl bg-canvas">
                  {rec.steps.map((st, i) => (
                    <motion.div key={st.step + rec.total_ms} initial={{ width: 0 }} animate={{ width: `${Math.max(7, (st.ms / total) * 100)}%` }} transition={{ delay: i * 0.12, duration: 0.5 }}
                      className="grid place-items-center text-[11px] font-bold text-white" style={{ background: STEP_COLORS[i % 5] }}>{st.ms}</motion.div>
                  ))}
                </div>
                <div className="mt-3 space-y-1.5">
                  {rec.steps.map((st, i) => (
                    <div key={st.step} className="flex items-center gap-2 text-[12px]">
                      <span className="h-2.5 w-2.5 rounded-sm" style={{ background: STEP_COLORS[i % 5] }} /><span className="font-semibold">{st.step}</span>
                      <span className="text-mute">{st.candidates != null && `${st.candidates} candidates`}{st.rejected != null && `${st.rejected} blocked · audit ${st.audit_ok ? "clean" : "failed"}`}{(st as any).paths != null && `${(st as any).paths} picks reached by a graph path`}</span>
                      <span className="tabular ml-auto text-mute">{st.ms} ms</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
