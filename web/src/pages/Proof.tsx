import { Activity, CheckCircle2, Gauge, ListChecks, Target, XCircle } from "lucide-react";
import { motion } from "motion/react";
import { nice, Overview, pct } from "../api";
import { Card } from "../components/ui";

const COLORS = ["#0e1b3d", "#00a3a6", "#6d4aff", "#f79009", "#12a150", "#d92d20", "#667085"];

export function ProofPage({ ov }: { ov: Overview }) {
  const h = ov.holdout?.score ?? {}, s = ov.summary ?? {};
  const bars = [
    { name: "Most popular (size, vision, gender)", v: 0.088, us: false },
    { name: "Same, fit-filtered", v: 0.0971, us: false },
    { name: "Own history, then popular", v: 0.1875, us: false },
    { name: "Jachega · first visit", v: h.first_time?.["hit@10"], us: true },
    { name: "Jachega · all buyers", v: h.all?.["hit@10"], us: true },
    { name: "Jachega · returning", v: h.returning?.["hit@10"], us: true },
  ];
  const tr = (ov.trace ?? []).filter((t) => t.step !== "summary");
  const tt = tr.reduce((a, t) => a + t.secs, 0) || 1;
  const stats = [
    ["Shoppers", (s.shoppers ?? 0).toLocaleString()], ["Wall time on a laptop", `${s.total_secs} s`], ["Per 10 picks", `${s.ms_per_10_picks} ms`],
    ["Compute per 1,000 shoppers", `₹${s.rs_per_1000_shoppers}`], ["LLM calls", s.llm_calls], ["Lists handed to a stylist", s.guard?.lists_short_of_10],
  ];
  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
        <Card title="Hit@10 on a 14-day holdout · 20 Nov to 4 Dec" icon={<Target size={14} />}>
          <p className="-mt-2 mb-2 text-[13px] text-mute">Share of buyers with a frame they bought in their ten. A frame outside the face's fit window never counts.</p>
          <div className="space-y-3 py-2">
            {bars.map((b, i) => (
              <div key={b.name} className="grid grid-cols-[210px_1fr_56px] items-center gap-3">
                <span className={`text-right text-[12px] ${b.us ? "font-bold text-ink" : "text-mute"}`}>{b.name}</span>
                <div className="h-6 overflow-hidden rounded-lg bg-canvas">
                  <motion.div className={`h-full rounded-lg ${b.us ? "bg-gradient-to-r from-teal to-violet" : "bg-[#cfd4dd]"}`}
                    initial={{ width: 0 }} animate={{ width: `${((b.v ?? 0) / 0.4) * 100}%` }} transition={{ delay: 0.08 * i, duration: 0.8, ease: [0.16, 1, 0.3, 1] }} />
                </div>
                <span className="tabular text-[13px] font-extrabold">{pct(b.v)}</span>
              </div>
            ))}
          </div>
          <p className="text-[12px] text-mute">Out-of-fit picks: Jachega {pct(h.fit_miss_rate)}, most-popular list 11.8%. Scores from our own holdout, not Lenskart's hidden set.</p>
        </Card>
        <Card title="Official run · test shoppers as of 4 Dec" icon={<Gauge size={14} />}>
          <div className="mb-4 flex items-center gap-3 rounded-xl bg-leaf-50 px-4 py-3 text-[#0b6b35]">
            <CheckCircle2 size={20} /><div><div className="font-bold">Guard audit on the final file: {s.guard?.ok ? "0 violations" : "failed"}</div>
              <div className="text-[12px]">Every pick re-checked for fit, launch date, past returns and lens power.</div></div>
          </div>
          <dl className="divide-y divide-line">
            {stats.map(([k, v], i) => (
              <motion.div key={k} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.05 }} className="flex justify-between py-2.5 text-[13px]">
                <dt className="text-mute">{k}</dt><dd className="tabular font-bold">{v}</dd>
              </motion.div>
            ))}
          </dl>
        </Card>
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <Card title="Live stress tests" icon={<ListChecks size={14} />} right={<span className="text-[12px] font-bold text-leaf">{ov.stress.filter((x) => x.ok).length}/{ov.stress.length} pass</span>}>
          <div className="space-y-1">
            {ov.stress.map((x, i) => (
              <motion.div key={x.check} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.06 * i }} className="flex gap-3 rounded-xl px-2 py-2 hover:bg-canvas">
                {x.ok ? <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-leaf" /> : <XCircle size={18} className="mt-0.5 shrink-0 text-rose" />}
                <div><div className="text-[13px] font-semibold">{x.check}</div>{x.detail && <div className="text-[12px] text-mute">{x.detail}</div>}</div>
              </motion.div>
            ))}
            {!ov.stress.length && <p className="text-mute">Run tests/stress.py to fill this.</p>}
          </div>
        </Card>
        <Card title="Official run trace" icon={<Activity size={14} />}>
          <div className="flex h-9 overflow-hidden rounded-xl bg-canvas">
            {tr.map((t, i) => (
              <motion.div key={t.step} initial={{ width: 0 }} animate={{ width: `${Math.max(5, (t.secs / tt) * 100)}%` }} transition={{ delay: i * 0.1, duration: 0.6 }}
                className="grid place-items-center text-[11px] font-bold text-white" style={{ background: COLORS[i % 7] }}>{t.secs >= 1 ? `${t.secs.toFixed(0)}s` : ""}</motion.div>
            ))}
          </div>
          <div className="mt-4 space-y-2">
            {tr.map((t, i) => (
              <div key={t.step} className="flex gap-2 text-[12px]">
                <span className="mt-1 h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: COLORS[i % 7] }} />
                <span className="w-36 shrink-0 font-semibold capitalize">{nice(t.step)}</span>
                <span className="min-w-0 flex-1 truncate text-mute">{Object.entries(t).filter(([k]) => !["step", "secs"].includes(k)).map(([k, v]) => `${nice(k)}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ")}</span>
                <span className="tabular text-mute">{t.secs.toFixed(1)} s</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
