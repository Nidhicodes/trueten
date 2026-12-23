import { Ban, Flame, Newspaper, PackageX, ShieldAlert, TrendingDown, TrendingUp } from "lucide-react";
import { motion } from "motion/react";
import { CartesianGrid, Cell, ReferenceArea, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { nice, Overview } from "../api";
import { Badge, Card, CountUp } from "../components/ui";

const STATUS: Record<string, { tone: string; color: string; label: string }> = {
  rising: { tone: "leaf", color: "#12a150", label: "rising" }, fading: { tone: "rose", color: "#d92d20", label: "fading" },
  hype: { tone: "violet", color: "#6d4aff", label: "hype" }, steady: { tone: "slate", color: "#98a2b3", label: "steady" }, gap: { tone: "amber", color: "#f79009", label: "gap" },
};

export function TrendsPage({ ov }: { ov: Overview }) {
  const ps = ov.post_status, total = Object.values(ps).reduce((a, b) => a + b, 0);
  const th = ov.themes;
  const pts = th.filter((t) => t.momentum != null).map((t) => ({ x: t.posts, y: +(t.momentum as number).toFixed(3), name: nice(t.theme), status: t.status, n: t.n_products }));
  const gaps = th.filter((t) => t.status === "gap");
  const maxPosts = Math.max(...th.map((t) => t.posts));
  const stats = [
    { icon: <Newspaper size={16} />, label: "Posts read", v: total, tone: "text-ink" },
    { icon: <Flame size={16} />, label: "Matched to a look", v: ps.ok ?? 0, tone: "text-teal-600" },
    { icon: <Ban size={16} />, label: "Off-topic, dropped", v: ps.off_topic ?? 0, tone: "text-mute" },
    { icon: <ShieldAlert size={16} />, label: "Hidden instructions blocked", v: ps.blocked_instruction ?? 0, tone: ps.blocked_instruction ? "text-rose" : "text-mute" },
  ];
  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map((s, i) => (
          <motion.div key={s.label} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}
            className="rounded-2xl border border-line bg-white p-4">
            <div className="flex items-center gap-2 text-[12px] font-semibold text-mute">{s.icon}{s.label}</div>
            <div className={`mt-1 text-[28px] font-extrabold tracking-tight ${s.tone}`}><CountUp to={s.v} format={(v) => Math.round(v).toLocaleString()} /></div>
          </motion.div>
        ))}
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.5fr_1fr]">
        <Card title="What posts say against what shoppers do" icon={<TrendingUp size={14} />}>
          <p className="-mt-2 mb-3 text-[13px] text-mute">Each dot is a look. Across: how many posts name it. Up: how demand for its frames moved in the last three weeks. Only verified risers boost rankings.</p>
          <div className="h-[340px]">
            <ResponsiveContainer>
              <ScatterChart margin={{ top: 10, right: 20, bottom: 24, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e7e9f0" />
                <ReferenceArea y1={1.15} y2={1.8} fill="#12a150" fillOpacity={0.05} />
                <ReferenceArea y1={0.5} y2={0.85} fill="#d92d20" fillOpacity={0.05} />
                <ReferenceLine y={1} stroke="#98a2b3" strokeDasharray="4 4" />
                <XAxis type="number" dataKey="x" name="posts" tick={{ fontSize: 11 }} label={{ value: "posts that name it", position: "insideBottom", offset: -12, fontSize: 11, fill: "#667085" }} />
                <YAxis type="number" dataKey="y" name="demand" domain={[0.6, 1.75]} tick={{ fontSize: 11 }} tickFormatter={(v) => `×${v}`} width={44} />
                <ZAxis type="number" dataKey="n" range={[60, 360]} />
                <Tooltip cursor={{ strokeDasharray: "3 3" }} content={({ payload }) => {
                  const p: any = payload?.[0]?.payload; if (!p) return null;
                  return <div className="rounded-lg bg-ink px-3 py-2 text-[12px] text-white shadow-lg"><b>{p.name}</b><br />{p.x} posts · demand ×{p.y} · {p.n} frames<br />verdict: {p.status}</div>;
                }} />
                <Scatter data={pts} isAnimationActive animationDuration={900}>
                  {pts.map((p) => <Cell key={p.name} fill={STATUS[p.status]?.color ?? "#98a2b3"} fillOpacity={0.85} stroke="white" strokeWidth={1.5} />)}
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
          <div className="flex flex-wrap gap-3 text-[12px] text-mute">
            {Object.entries(STATUS).filter(([k]) => k !== "gap").map(([k, v]) => <span key={k} className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: v.color }} />{v.label}</span>)}
            <span>· dot size = frames in the catalogue</span>
          </div>
        </Card>

        <Card title="Lenskart has nothing for these" icon={<PackageX size={14} />}>
          <p className="-mt-2 mb-4 text-[13px] text-mute">People post about these looks, and no frame in the catalogue matches. Each is a sourcing brief.</p>
          <div className="space-y-2.5">
            {gaps.map((g, i) => (
              <motion.div key={g.theme} initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.05 * i }}
                className="flex items-center gap-3 rounded-xl border border-amber/20 bg-amber-50 px-3.5 py-2.5">
                <PackageX size={16} className="text-amber" />
                <span className="flex-1 font-semibold capitalize text-[#7a3a07]">{nice(g.theme)}</span>
                <span className="tabular text-[12px] text-amber">{g.posts} posts · 0 frames</span>
              </motion.div>
            ))}
          </div>
        </Card>
      </div>

      <Card title="Every look" icon={<Newspaper size={14} />}>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead><tr className="text-left text-[12px] text-mute"><th className="py-2">Look</th><th>Posts</th><th className="text-right">Frames</th><th className="text-right">Demand</th><th className="pl-4">Verdict</th></tr></thead>
            <tbody>
              {th.map((t, i) => (
                <motion.tr key={t.theme} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.015 * i }} className="border-t border-line">
                  <td className="py-2 font-semibold capitalize">{nice(t.theme)}</td>
                  <td className="w-[38%] pr-4"><div className="flex items-center gap-2"><div className="h-2 flex-1 overflow-hidden rounded-full bg-canvas">
                    <motion.div className="h-full rounded-full bg-gradient-to-r from-teal to-violet" initial={{ width: 0 }} animate={{ width: `${(t.posts / maxPosts) * 100}%` }} transition={{ duration: 0.6, delay: 0.015 * i }} /></div>
                    <span className="tabular w-8 text-right text-mute">{t.posts}</span></div></td>
                  <td className="tabular text-right">{t.n_products}</td>
                  <td className="tabular text-right font-bold" style={{ color: t.momentum == null ? "#98a2b3" : t.momentum >= 1.15 ? "#12a150" : t.momentum <= 0.85 ? "#d92d20" : "#667085" }}>
                    {t.momentum == null ? "–" : <span className="inline-flex items-center gap-1">{t.momentum >= 1 ? <TrendingUp size={13} /> : <TrendingDown size={13} />}×{t.momentum.toFixed(2)}</span>}
                  </td>
                  <td className="pl-4"><Badge tone={STATUS[t.status]?.tone}>{t.status}</Badge></td>
                </motion.tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
