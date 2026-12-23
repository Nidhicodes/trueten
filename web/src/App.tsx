import * as Tabs from "@radix-ui/react-tabs";
import * as Tooltip from "@radix-ui/react-tooltip";
import { Loader2 } from "lucide-react";
import { AnimatePresence, MotionConfig, motion } from "motion/react";
import { useEffect, useState } from "react";
import { api, Overview } from "./api";
import { Wordmark } from "./components/Logo";
import { CountUp } from "./components/ui";
import { ProofPage } from "./pages/Proof";
import { ShopperPage } from "./pages/Shopper";
import { StylistPage } from "./pages/Stylist";
import { TrendsPage } from "./pages/Trends";

const TABS = [{ v: "shop", l: "Shopper" }, { v: "stylist", l: "Stylist agent" }, { v: "trends", l: "Trends" }, { v: "proof", l: "Proof" }];

export default function App() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [err, setErr] = useState("");
  const [tab, setTabState] = useState(() => (["shop", "stylist", "trends", "proof"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "shop"));
  const setTab = (t: string) => { setTabState(t); history.replaceState(null, "", "#" + t); };
  useEffect(() => { api.overview().then(setOv).catch((e) => setErr(e.message)); }, []);
  const h = ov?.holdout?.score, s = ov?.summary;

  const kpis = ov ? [
    { v: h?.all?.["hit@10"] ?? 0, f: (x: number) => `${(100 * x).toFixed(1)}%`, l: "hit@10", sub: "vs 18.7% for the best reference" },
    { v: h?.fit_miss_rate ?? 0, f: (x: number) => `${(100 * x).toFixed(1)}%`, l: "out-of-fit picks", sub: "most-popular list: 11.8%" },
    { v: s?.rs_per_1000_shoppers ?? 0, f: (x: number) => `₹${x.toFixed(2)}`, l: "per 1,000 shoppers", sub: "compute, no LLM calls" },
    { v: s?.ms_per_10_picks ?? 0, f: (x: number) => `${x.toFixed(1)} ms`, l: "per ten picks", sub: `${(s?.shoppers ?? 0).toLocaleString()} shoppers in ${s?.total_secs} s` },
  ] : [];

  return (
    <MotionConfig reducedMotion="user">
      <Tooltip.Provider>
        <Tabs.Root value={tab} onValueChange={setTab}>
          <header className="hero-bg text-white">
            <div className="mx-auto max-w-[1440px] px-7 pt-6">
              <Wordmark />
              <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {kpis.map((k, i) => (
                  <motion.div key={k.l} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 + i * 0.08 }} className="glass rounded-2xl px-4 py-3.5">
                    <div className="text-[26px] font-extrabold tracking-tight"><CountUp to={k.v} format={k.f} /></div>
                    <div className="text-[13px] font-semibold text-white/85">{k.l}</div>
                    <div className="text-[12px] text-teal-50/60">{k.sub}</div>
                  </motion.div>
                ))}
              </div>
              <Tabs.List className="mt-6 flex gap-1">
                {TABS.map((t) => (
                  <Tabs.Trigger key={t.v} value={t.v} className="relative rounded-t-xl px-5 py-2.5 text-[14px] font-bold outline-none transition-colors data-[state=active]:text-ink data-[state=inactive]:text-white/60 hover:text-white">
                    {tab === t.v && <motion.span layoutId="tab" className="absolute inset-0 -z-0 rounded-t-xl bg-canvas" transition={{ type: "spring", stiffness: 420, damping: 36 }} />}
                    <span className="relative">{t.l}</span>
                  </Tabs.Trigger>
                ))}
              </Tabs.List>
            </div>
          </header>
          <main className="mx-auto max-w-[1440px] px-7 py-6">
            {err && <div className="rounded-xl bg-rose-50 px-4 py-3 text-rose">Could not reach the TrueTen service: {err}</div>}
            {!ov && !err && <div className="flex items-center gap-2 py-20 text-mute"><Loader2 className="animate-spin" />Loading…</div>}
            {ov && (
              <AnimatePresence mode="wait">
                <motion.div key={tab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.22 }}>
                  {tab === "shop" && <ShopperPage ov={ov} />}
                  {tab === "stylist" && <StylistPage ov={ov} />}
                  {tab === "trends" && <TrendsPage ov={ov} />}
                  {tab === "proof" && <ProofPage ov={ov} />}
                </motion.div>
              </AnimatePresence>
            )}
          </main>
          <footer className="mx-auto max-w-[1440px] px-7 pb-8 text-[12px] text-mute">TrueTen · Lenskart Vision Hack, Track 02 · synthetic shoppers, real catalogue · runs on this machine only</footer>
        </Tabs.Root>
      </Tooltip.Provider>
    </MotionConfig>
  );
}
