import { Loader2, type LucideIcon } from "lucide-react";
import type { HTMLAttributes, ReactNode } from "react";

import { cn, initials } from "@/lib/utils";

/** A top-level panel: white, hairline border, soft tinted shadow, the largest radius. */
export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("rounded-panel border border-border bg-surface shadow-card", className)} {...props} />;
}

export function CardHeader({ title, subtitle, action }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
      <div className="min-w-0">
        <h3 className="font-display text-[16px] leading-6 font-semibold tracking-tight text-text">{title}</h3>
        {subtitle && <p className="mt-0.5 text-[13px] leading-5 text-muted">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

type Tone = "neutral" | "primary" | "live" | "success" | "warning" | "danger";

const tones: Record<Tone, string> = {
  neutral: "bg-surface-2 text-muted border-border",
  primary: "bg-primary-soft text-primary border-primary/15",
  live: "bg-live-soft text-live border-live/20",
  success: "bg-success-soft text-success border-success/20",
  warning: "bg-warning-soft text-warning border-warning/20",
  danger: "bg-danger-soft text-danger border-danger/20",
};

export function Badge({ tone = "neutral", className, children }: { tone?: Tone; className?: string; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[12px] leading-4 font-semibold whitespace-nowrap",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

type TileTone = Tone | "violet" | "orange";

const tileTones: Record<TileTone, string> = {
  neutral: "bg-surface-2 text-muted",
  primary: "bg-primary-soft text-primary",
  live: "bg-live-soft text-live",
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
  violet: "bg-[color-mix(in_srgb,var(--accent-2)_14%,transparent)] text-accent-2",
  orange: "bg-[color-mix(in_srgb,var(--series-2)_14%,transparent)] text-[var(--series-2)]",
};

/** A soft coloured square holding an icon: each kind of thing keeps its colour across the app. */
export function IconTile({ icon: Icon, tone = "primary", size = "md", className }: { icon: LucideIcon; tone?: TileTone; size?: "sm" | "md" | "lg"; className?: string }) {
  const box = { sm: "size-8 rounded-[10px] [&_svg]:size-4", md: "size-10 rounded-tile [&_svg]:size-[18px]", lg: "size-12 rounded-tile [&_svg]:size-5" }[size];
  return (
    <span className={cn("grid shrink-0 place-items-center", box, tileTones[tone], className)} aria-hidden>
      <Icon />
    </span>
  );
}

export function Avatar({ name, src, size = 36, className }: { name: string; src?: string | null; size?: number; className?: string }) {
  const style = { width: size, height: size, fontSize: size * 0.38 };
  if (src) {
    return <img src={src} alt="" style={style} className={cn("shrink-0 rounded-full object-cover", className)} />;
  }
  return (
    <span
      style={style}
      className={cn(
        "inline-grid shrink-0 place-items-center rounded-full bg-gradient-to-br from-primary to-accent-2 font-display font-semibold text-white select-none",
        className,
      )}
      aria-hidden
    >
      {initials(name) || "?"}
    </span>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("size-5 animate-spin text-muted", className)} />;
}

export function FullPageSpinner() {
  return (
    <div className="grid h-full min-h-60 place-items-center">
      <Spinner className="size-7 text-primary" />
    </div>
  );
}

/** The page title: the place's name in the display face, what it is for in one line, and its main actions. */
export function PageHeader({ title, subtitle, action }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="font-display text-[28px] leading-9 font-bold tracking-[-0.025em] text-text">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-[14px] leading-6 text-muted">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function EmptyState({ icon, title, children }: { icon?: ReactNode; title: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      {icon && <div className="mb-2 grid size-12 place-items-center rounded-tile bg-primary-soft text-primary [&_svg]:size-6">{icon}</div>}
      <p className="font-display text-[16px] font-semibold text-text">{title}</p>
      {children && <div className="max-w-md text-[13px] leading-5 text-muted">{children}</div>}
    </div>
  );
}
