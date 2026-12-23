import { motion } from "motion/react";

/** A pair of frames whose right lens carries a tick: the frame is checked before it is shown. */
export function LogoMark({ size = 40 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden>
      <defs>
        <linearGradient id="jg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#00C2C5" />
          <stop offset="1" stopColor="#6D4AFF" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="18" fill="url(#jg)" />
      <g>
        <motion.circle cx="20" cy="34" r="10.5" fill="none" stroke="white" strokeWidth="4.5"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.8 }} />
        <motion.circle cx="44" cy="34" r="10.5" fill="none" stroke="white" strokeWidth="4.5"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.8, delay: 0.15 }} />
        <path d="M29.5 32.5q2.5-3 5 0" fill="none" stroke="white" strokeWidth="4" strokeLinecap="round" />
        <path d="M9.5 30 5 24M54.5 30 59 24" stroke="white" strokeWidth="4" strokeLinecap="round" />
      </g>
      <motion.path d="M39 34.5l3.6 3.6 6.4-7.2" fill="none" stroke="white" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"
        initial={{ pathLength: 0, opacity: 0 }} animate={{ pathLength: 1, opacity: 1 }} transition={{ duration: 0.5, delay: 0.9 }} />
    </svg>
  );
}

export function Wordmark() {
  return (
    <div className="flex items-center gap-3">
      <LogoMark size={44} />
      <div className="leading-tight">
        <div className="flex items-baseline gap-2">
          <span className="text-[22px] font-extrabold tracking-tight text-white">True<span className="text-[#5fe3e5]">Ten</span></span>
          <span className="text-sm font-medium text-white/55">आप पे जचेगा</span>
        </div>
        <div className="text-[13px] text-white/60">Ten frames that fit, picked for every Lenskart shopper</div>
      </div>
    </div>
  );
}
