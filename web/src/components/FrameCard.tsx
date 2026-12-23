import clsx from "clsx";
import { Eye, Flame, GitBranch, Heart, Palette, Ruler, ShieldAlert, ShoppingCart, Shapes, Sparkles, Store, Users, Wallet, X, Check } from "lucide-react";
import { motion } from "motion/react";
import { ReactNode, useState } from "react";
import { BasePick, Pick, rupees } from "../api";

function reasonChip(w: string): { icon: ReactNode; cls: string } {
  if (w.startsWith("try in store")) return { icon: <ShieldAlert size={11} />, cls: "bg-amber-50 text-amber" };
  if (w.startsWith("trending")) return { icon: <Flame size={11} />, cls: "bg-violet-50 text-violet" };
  if (w.includes("stock")) return { icon: <Store size={11} />, cls: "bg-leaf-50 text-leaf" };
  if (w.includes("cart")) return { icon: <ShoppingCart size={11} />, cls: "bg-amber-50 text-amber" };
  if (w.includes("tried")) return { icon: <Sparkles size={11} />, cls: "bg-amber-50 text-amber" };
  if (w.includes("viewed")) return { icon: <Eye size={11} />, cls: "bg-amber-50 text-amber" };
  if (w.includes("shape")) return { icon: <Shapes size={11} />, cls: "bg-teal-50 text-teal-600" };
  if (w.includes("colour") || w.includes("material")) return { icon: <Palette size={11} />, cls: "bg-teal-50 text-teal-600" };
  if (w.includes("price")) return { icon: <Wallet size={11} />, cls: "bg-teal-50 text-teal-600" };
  if (w.includes("faces")) return { icon: <Users size={11} />, cls: "bg-teal-50 text-teal-600" };
  return { icon: <Heart size={11} />, cls: "bg-teal-50 text-teal-600" };
}

const item = { hidden: { opacity: 0, y: 14, scale: 0.98 }, show: { opacity: 1, y: 0, scale: 1 } };

function Img({ front, side }: { front: string; side?: string }) {
  const [err, setErr] = useState(false);
  return (
    <div className="relative grid h-32 place-items-center overflow-hidden bg-gradient-to-b from-white to-canvas">
      {err ? <span className="text-[11px] text-mute">image unavailable</span> : (
        <>
          <img loading="lazy" src={front} onError={() => setErr(true)} alt=""
            className={clsx("absolute max-h-28 max-w-[92%] object-contain transition-all duration-300", side && "group-hover:scale-95 group-hover:opacity-0")} />
          {side && <img loading="lazy" src={side} alt="" className="absolute max-h-28 max-w-[92%] scale-105 object-contain opacity-0 transition-all duration-300 group-hover:scale-100 group-hover:opacity-100" />}
        </>
      )}
    </div>
  );
}

export function FrameCard({ p, i, onTry }: { p: Pick; i: number; onTry?: (p: Pick) => void }) {
  const risk = p.p_return != null ? Math.round(100 * p.p_return) : null;
  return (
    <motion.article variants={item} layout whileHover={{ y: -4 }} transition={{ type: "spring", stiffness: 380, damping: 28 }}
      className="group flex flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-[0_1px_2px_rgba(16,24,40,.04)] hover:shadow-[0_14px_30px_-12px_rgba(14,27,61,.25)]">
      <div className="relative">
        <span className="absolute left-3 top-3 z-10 rounded-lg bg-ink px-2 py-0.5 text-[11px] font-bold text-white">#{i + 1}</span>
        <span className="absolute right-3 top-3 z-10 flex items-center gap-1 rounded-lg bg-leaf-50 px-2 py-0.5 text-[11px] font-bold text-leaf"><Ruler size={11} />{p.frame_width_mm} mm</span>
        <Img front={p.image_url} side={p.side_image_url} />
      </div>
      <div className="flex flex-1 flex-col gap-2 p-3.5">
        <h3 className="line-clamp-2 min-h-[34px] text-[13px] font-semibold leading-snug">{p.product_name}</h3>
        <div className="flex items-center justify-between text-[12px]">
          <span className="text-[15px] font-extrabold">{rupees(p.price)}</span>
          <span className="text-mute">{p.frame_shape} · {p.rim_type}</span>
        </div>
        <div className="flex items-center justify-between gap-2 text-[11px] font-semibold">
          <span className="flex items-center gap-1.5 text-leaf"><Check size={13} strokeWidth={3} />{p.fit}</span>
          {risk != null && (
            <span title="Return risk from the guard model"
              className={clsx("rounded-md px-1.5 py-0.5", p.risk_tier === "medium" ? "bg-amber-50 text-amber" : "bg-canvas text-mute")}>{risk}% return risk</span>
          )}
        </div>
        {(p.graph_via_name || (p.graph_family ?? 0) > 0) && (
          <div className="flex items-start gap-1.5 rounded-lg bg-violet-50/60 px-2 py-1.5 text-[11px] text-[#4b32b8]">
            <GitBranch size={12} className="mt-0.5 shrink-0" />
            <span className="line-clamp-2">{p.graph_via_name ? <>Shoppers who chose <b>{p.graph_via_name}</b> also chose this</> : "Same model as a frame you chose, another colour"}</span>
          </div>
        )}
        <div className="mt-auto flex flex-wrap gap-1">
          {p.why.split("; ").filter(Boolean).map((w) => {
            const c = reasonChip(w);
            return <span key={w} className={clsx("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium", c.cls)}>{c.icon}{w}</span>;
          })}
        </div>
        {onTry && (
          <motion.button whileTap={{ scale: 0.95 }} onClick={() => onTry(p)}
            className="mt-1 rounded-lg border border-line py-1.5 text-[12px] font-semibold text-ink transition hover:border-teal hover:bg-teal-50 hover:text-teal-600">
            Shopper tries this on
          </motion.button>
        )}
      </div>
    </motion.article>
  );
}

export function BaseCard({ p, i }: { p: BasePick; i: number }) {
  return (
    <motion.article variants={item} layout
      className={clsx("group flex flex-col overflow-hidden rounded-2xl border bg-white", p.fits ? "border-line" : "border-rose/30 ring-1 ring-rose/10")}>
      <div className="relative">
        <span className="absolute left-3 top-3 z-10 rounded-lg bg-mute px-2 py-0.5 text-[11px] font-bold text-white">#{i + 1}</span>
        {!p.fits && <div className="absolute inset-0 z-[5] bg-rose-50/60" />}
        <Img front={p.image_url} />
      </div>
      <div className="flex flex-1 flex-col gap-2 p-3.5">
        <h3 className="line-clamp-2 min-h-[34px] text-[13px] font-semibold leading-snug">{p.product_name}</h3>
        <div className="flex items-center justify-between"><span className="text-[15px] font-extrabold">{rupees(p.price)}</span><span className="tabular text-[12px] text-mute">{p.frame_width_mm} mm</span></div>
        {p.fits
          ? <span className="inline-flex w-fit items-center gap-1 rounded-md bg-leaf-50 px-2 py-0.5 text-[11px] font-bold text-leaf"><Check size={12} strokeWidth={3} />fits</span>
          : <span className="inline-flex w-fit items-center gap-1 rounded-md bg-rose-50 px-2 py-0.5 text-[11px] font-bold text-rose"><X size={12} strokeWidth={3} />won't fit this face</span>}
      </div>
    </motion.article>
  );
}

export const gridVariants = { hidden: {}, show: { transition: { staggerChildren: 0.045 } } };
