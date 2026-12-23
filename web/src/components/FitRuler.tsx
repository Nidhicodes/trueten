import { motion } from "motion/react";
import { Shopper } from "../api";
import { Tip } from "./ui";

const LO = 114, HI = 160;
const x = (v: number) => Math.max(0, Math.min(100, ((v - LO) / (HI - LO)) * 100));

/** The shopper's face width, the window of frame widths that fit it, and a tick for every frame on screen. */
export function FitRuler({ s, frames }: { s: Shopper; frames: { w: number; name: string }[] }) {
  if (!s.face_width_mm || s.fit_frame_width_min_mm == null || s.fit_frame_width_max_mm == null) return null;
  const lo = s.fit_frame_width_min_mm, hi = s.fit_frame_width_max_mm;
  return (
    <div className="relative h-16 select-none">
      <div className="absolute inset-x-0 top-7 h-2 rounded-full bg-line" />
      <motion.div className="absolute top-7 h-2 rounded-full bg-gradient-to-r from-teal to-violet"
        initial={false} animate={{ left: `${x(lo)}%`, width: `${x(hi) - x(lo)}%` }} transition={{ type: "spring", stiffness: 160, damping: 22 }} />
      {frames.map((f, i) => {
        const ok = f.w >= lo && f.w <= hi;
        return (
          <Tip key={i} content={<>{f.name}<br />{f.w} mm · {ok ? "fits" : "won't fit"}</>}>
            <motion.div className="absolute top-5 h-6 w-[3px] cursor-help rounded-full" style={{ background: ok ? "#12a150" : "#d92d20" }}
              initial={{ left: `${x(f.w)}%`, scaleY: 0 }} animate={{ left: `${x(f.w)}%`, scaleY: 1 }} transition={{ delay: 0.03 * i }} />
          </Tip>
        );
      })}
      <motion.div className="absolute top-1 flex -translate-x-1/2 flex-col items-center" initial={false} animate={{ left: `${x(s.face_width_mm)}%` }}
        transition={{ type: "spring", stiffness: 160, damping: 22 }}>
        <span className="whitespace-nowrap rounded-md bg-ink px-1.5 py-0.5 text-[10px] font-bold text-white">face {s.face_width_mm} mm</span>
        <span className="h-7 w-0.5 bg-ink" />
      </motion.div>
      <span className="tabular absolute top-11 -translate-x-1/2 text-[10px] text-mute" style={{ left: `${x(lo)}%` }}>{lo}</span>
      <span className="tabular absolute top-11 -translate-x-1/2 text-[10px] text-mute" style={{ left: `${x(hi)}%` }}>{hi}</span>
      {x(lo) > 12 && <span className="absolute left-0 top-11 text-[10px] text-mute/60">{LO} mm</span>}
      {x(hi) < 88 && <span className="absolute right-0 top-11 text-[10px] text-mute/60">{HI} mm</span>}
    </div>
  );
}
