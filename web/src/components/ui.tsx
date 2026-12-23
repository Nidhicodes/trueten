import * as Slider from "@radix-ui/react-slider";
import * as ToggleGroup from "@radix-ui/react-toggle-group";
import * as Tooltip from "@radix-ui/react-tooltip";
import clsx from "clsx";
import { animate, motion, useInView, useMotionValue, useTransform } from "motion/react";
import { ReactNode, useEffect, useRef } from "react";

export function Card({ title, icon, right, children, className }: { title?: ReactNode; icon?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <motion.section layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35 }}
      className={clsx("rounded-2xl border border-line bg-white p-5 shadow-[0_1px_2px_rgba(16,24,40,.04)]", className)}>
      {(title || right) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 text-[12px] font-bold uppercase tracking-[.08em] text-mute">{icon}{title}</h2>
          {right}
        </div>
      )}
      {children}
    </motion.section>
  );
}

const tones: Record<string, string> = {
  teal: "bg-teal-50 text-teal-600", violet: "bg-violet-50 text-violet", leaf: "bg-leaf-50 text-leaf", rose: "bg-rose-50 text-rose",
  amber: "bg-amber-50 text-amber", slate: "bg-canvas text-mute", ink: "bg-ink text-white",
};
export function Badge({ tone = "slate", children, className }: { tone?: string; children: ReactNode; className?: string }) {
  return <span className={clsx("inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-semibold", tones[tone], className)}>{children}</span>;
}

export function Segmented({ value, onChange, options, dark }: { value: string; onChange: (v: string) => void; options: { value: string; label: ReactNode }[]; dark?: boolean }) {
  return (
    <ToggleGroup.Root type="single" value={value} onValueChange={(v) => v && onChange(v)}
      className={clsx("relative flex rounded-xl p-1", dark ? "bg-white/10" : "bg-canvas")}>
      {options.map((o) => (
        <ToggleGroup.Item key={o.value} value={o.value}
          className={clsx("relative z-10 flex-1 rounded-lg px-3 py-1.5 text-[13px] font-semibold transition-colors outline-none focus-visible:ring-2 focus-visible:ring-teal",
            value === o.value ? (dark ? "text-ink" : "text-ink") : dark ? "text-white/70 hover:text-white" : "text-mute hover:text-ink")}>
          {value === o.value && (
            <motion.span layoutId={`seg-${options.map((x) => x.value).join("")}`} className="absolute inset-0 -z-10 rounded-lg bg-white shadow-sm"
              transition={{ type: "spring", stiffness: 500, damping: 38 }} />
          )}
          {o.label}
        </ToggleGroup.Item>
      ))}
    </ToggleGroup.Root>
  );
}

export function Range({ label, value, min, max, step, onChange, format }: { label: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void; format: (v: number) => ReactNode }) {
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between">
        <span className="text-[12px] font-semibold text-mute">{label}</span>
        <span className="tabular text-[13px] font-bold">{format(value)}</span>
      </div>
      <Slider.Root className="relative flex h-5 w-full touch-none select-none items-center" value={[value]} min={min} max={max} step={step}
        onValueChange={([v]) => onChange(v)} aria-label={label}>
        <Slider.Track className="relative h-1.5 grow rounded-full bg-line"><Slider.Range className="absolute h-full rounded-full bg-gradient-to-r from-teal to-violet" /></Slider.Track>
        <Slider.Thumb className="block h-5 w-5 rounded-full border-2 border-white bg-ink shadow-md outline-none transition-transform hover:scale-110 focus-visible:ring-4 focus-visible:ring-teal/30" />
      </Slider.Root>
    </div>
  );
}

export function CountUp({ to, format, duration = 1.1 }: { to: number; format: (v: number) => string; duration?: number }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const mv = useMotionValue(0);
  const text = useTransform(mv, (v) => format(v));
  useEffect(() => {
    if (!inView || !Number.isFinite(to)) return;
    const c = animate(mv, to, { duration, ease: [0.16, 1, 0.3, 1] });
    return () => c.stop();
  }, [inView, to]);
  return <motion.span ref={ref} className="tabular">{text}</motion.span>;
}

export function Tip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <Tooltip.Root delayDuration={150}>
      <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content sideOffset={6} className="z-50 max-w-xs rounded-lg bg-ink px-3 py-2 text-[12px] text-white shadow-lg">
          {content}<Tooltip.Arrow className="fill-ink" />
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

export function Banner({ tone, icon, children }: { tone: "leaf" | "rose" | "amber" | "teal"; icon?: ReactNode; children: ReactNode }) {
  const c = { leaf: "bg-leaf-50 text-[#0b6b35]", rose: "bg-rose-50 text-[#8f1d14]", amber: "bg-amber-50 text-amber", teal: "bg-teal-50 text-teal-600" }[tone];
  return (
    <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }}
      className={clsx("mb-3 flex items-start gap-2 overflow-hidden rounded-xl px-4 py-3 text-[13px]", c)}>
      {icon && <span className="mt-0.5 shrink-0">{icon}</span>}<div>{children}</div>
    </motion.div>
  );
}
