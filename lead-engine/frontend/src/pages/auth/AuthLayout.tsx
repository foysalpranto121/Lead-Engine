import {
  BriefcaseBusiness,
  Check,
  CircleCheck,
  Globe,
  Inbox,
  MapPin,
  PenLine,
  PhoneCall,
  Radar,
  ScanSearch,
  Send,
  Sparkles,
  ThumbsUp,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";

import { Logo } from "@/components/brand/Logo";
import { LanguageToggle, ThemeToggle } from "@/components/layout/toggles";
import { buttonStyles } from "@/components/ui/button";
import { IconTile } from "@/components/ui/misc";
import { useMeta } from "@/lib/hooks";
import { cn } from "@/lib/utils";

type Tone = NonNullable<Parameters<typeof IconTile>[0]["tone"]>;
interface Chip {
  key: string;
  icon: LucideIcon;
  tone: Tone;
}

/** Where leads come from (left) and what the agents hand back (right): the real pipeline, not decoration. */
const SOURCES: Chip[] = [
  { key: "maps", icon: MapPin, tone: "success" },
  { key: "facebook", icon: ThumbsUp, tone: "primary" },
  { key: "bdjobs", icon: BriefcaseBusiness, tone: "orange" },
  { key: "form", icon: Globe, tone: "live" },
];
const RESULTS: Chip[] = [
  { key: "qualified", icon: CircleCheck, tone: "success" },
  { key: "drafted", icon: PenLine, tone: "violet" },
  { key: "calls", icon: PhoneCall, tone: "orange" },
  { key: "replies", icon: Inbox, tone: "live" },
];
const STEPS: { key: string; icon: LucideIcon; tone: Tone; agents: string[] }[] = [
  { key: "find", icon: Radar, tone: "primary", agents: ["rafi", "nadia"] },
  { key: "research", icon: ScanSearch, tone: "live", agents: ["tanvir", "mithila"] },
  { key: "write", icon: PenLine, tone: "violet", agents: ["sadia", "arif"] },
  { key: "follow", icon: Send, tone: "orange", agents: ["imran", "rakib", "nusrat"] },
];

// The flow lines are drawn in pixels, so the chips and the card's connection point share these numbers.
const CHIP_H = 44;
const CHIP_GAP = 14;
const STACK_H = SOURCES.length * CHIP_H + (SOURCES.length - 1) * CHIP_GAP;
const PORT_Y = 196; // where the lines meet the card, measured from its top edge

function useReducedMotion() {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduce, setReduce] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const onChange = () => setReduce(m.matches);
    m.addEventListener("change", onChange);
    return () => m.removeEventListener("change", onChange);
  }, []);
  return reduce;
}

/** Curves from each chip into the card (in), or from the card out to each chip (out), with a dot travelling along. */
function Lines({ kind }: { kind: "in" | "out" }) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(0);
  const reduce = useReducedMotion();
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const mid = STACK_H / 2;
  const paths = SOURCES.map((_, i) => {
    const y = CHIP_H / 2 + i * (CHIP_H + CHIP_GAP);
    return kind === "in"
      ? `M 0 ${y} C ${w * 0.55} ${y}, ${w * 0.45} ${mid}, ${w} ${mid}`
      : `M 0 ${mid} C ${w * 0.55} ${mid}, ${w * 0.45} ${y}, ${w} ${y}`;
  });
  return (
    <div ref={ref} className="relative min-w-0 flex-1" style={{ height: STACK_H }} aria-hidden>
      {w > 24 && (
        <svg width={w} height={STACK_H} className="absolute inset-0 overflow-visible">
          {paths.map((d, i) => (
            <path key={i} d={d} fill="none" stroke="var(--border-strong)" strokeWidth={1.5} />
          ))}
          {!reduce &&
            paths.map((d, i) => {
              // Leads flow in one after another; the results leave once a lead has passed through.
              const begin = `-${(kind === "in" ? 0 : 1.7) + i * 0.85}s`;
              return (
                <circle key={`dot${i}`} r={3.5} fill="var(--primary)">
                  <animateMotion dur="3.4s" begin={begin} repeatCount="indefinite" path={d} />
                  <animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.12;0.86;1" dur="3.4s" begin={begin} repeatCount="indefinite" />
                </circle>
              );
            })}
        </svg>
      )}
    </div>
  );
}

function Side({ kind }: { kind: "in" | "out" }) {
  const { t } = useTranslation();
  const chips = kind === "in" ? SOURCES : RESULTS;
  const list = (
    <ul aria-label={t(kind === "in" ? "auth.landing.sources" : "auth.landing.results")} className="flex w-max shrink-0 flex-col" style={{ gap: CHIP_GAP }}>
      {chips.map((c) => (
        <li
          key={c.key}
          style={{ height: CHIP_H }}
          className={cn(
            "flex items-center gap-2.5 rounded-[14px] border border-border bg-surface px-2 shadow-card",
            kind === "in" ? "pr-4" : "flex-row-reverse pl-4",
          )}
        >
          <IconTile icon={c.icon} tone={c.tone} size="sm" className="size-7 rounded-lg [&_svg]:size-3.5" />
          <span className="text-[14px] font-medium whitespace-nowrap text-text">{t(`auth.landing.${kind === "in" ? "src" : "out"}.${c.key}`)}</span>
        </li>
      ))}
    </ul>
  );
  return (
    <div className="hidden xl:flex" style={{ paddingTop: PORT_Y - STACK_H / 2 }}>
      {kind === "in" ? list : <Lines kind="out" />}
      {kind === "in" ? <Lines kind="in" /> : list}
    </div>
  );
}

function HowItWorks() {
  const { t } = useTranslation();
  return (
    <section className="border-t border-border/70 bg-surface/55 py-16 sm:py-20">
      <div className="mx-auto max-w-[1280px] px-5 sm:px-8">
        <div className="mx-auto max-w-2xl text-center">
          <h2 className="font-display text-[clamp(1.75rem,2.4vw+0.9rem,2.6rem)] leading-tight font-bold tracking-[-0.03em]">{t("auth.landing.howTitle")}</h2>
          <p className="mt-3 text-[16px] leading-7 text-muted">{t("auth.landing.howBody")}</p>
        </div>
        <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map((s) => (
            <article key={s.key} className="flex flex-col rounded-[20px] border border-border bg-surface p-6 shadow-card">
              <div className="flex items-start justify-between gap-3">
                <IconTile icon={s.icon} tone={s.tone} size="lg" />
                <span className="rounded-full border border-border bg-surface-2 px-2.5 py-1 text-[12px] leading-4 font-semibold text-muted">
                  {s.agents.map((a) => t(`agents.${a}.name`)).join(", ")}
                </span>
              </div>
              <h3 className="mt-5 font-display text-[19px] leading-7 font-semibold tracking-[-0.01em]">{t(`auth.landing.steps.${s.key}.title`)}</h3>
              <p className="mt-1.5 mb-5 text-[14px] leading-6 text-muted">{t(`auth.landing.steps.${s.key}.body`)}</p>
              <ul className="mt-auto space-y-2 border-t border-border pt-4">
                {(["c1", "c2"] as const).map((c) => (
                  <li key={c} className="flex items-start gap-2 text-[13px] leading-5 text-text">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-success" strokeWidth={2.5} />
                    {t(`auth.landing.steps.${s.key}.${c}`)}
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

/**
 * The front door: a headline that says what the office does, the sign-in card in the middle of the pipeline
 * (sources flow in on the left, results flow out on the right), and the four steps below the fold.
 */
export function AuthLayout({ title, subtitle, children, footer }: { title: ReactNode; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const { data: meta } = useMeta();
  const org = meta?.org_name ?? "LEAD ENGINE";
  const onLogin = pathname.startsWith("/login");
  const navLink = onLogin
    ? meta?.registration_open !== false && { to: "/request-access", label: t("auth.login.requestAccess") }
    : { to: "/login", label: t("auth.request.signIn") };

  return (
    <div className="relative min-h-full overflow-x-hidden">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-[880px] overflow-hidden">
        <div className="auth-dots absolute inset-0" />
        <div className="absolute -top-56 left-1/2 h-[560px] w-[min(980px,100%)] -translate-x-1/2 rounded-full bg-primary/12 blur-3xl" />
      </div>

      <header className="relative z-10 mx-auto flex h-[72px] max-w-[1280px] items-center justify-between gap-3 px-5 sm:px-8">
        <Link to="/login" className="rounded-lg focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary">
          <Logo size={30} />
        </Link>
        <div className="flex items-center gap-1">
          <LanguageToggle />
          <ThemeToggle />
          {navLink && (
            <Link to={navLink.to} className={cn(buttonStyles({ variant: "outline", size: "sm" }), "ml-2 hidden h-9 rounded-full px-4 sm:inline-flex")}>
              {navLink.label}
            </Link>
          )}
        </div>
      </header>

      <main className="relative z-10">
        <section className="mx-auto max-w-[1280px] px-5 pt-6 pb-16 sm:px-8 sm:pt-8 sm:pb-20 short:pt-3">
          <div className="mx-auto max-w-3xl text-center">
            <p className="inline-flex items-center gap-2 rounded-full border border-border bg-surface/85 px-3.5 py-1.5 text-[13px] font-semibold text-primary shadow-card backdrop-blur short:hidden">
              <Sparkles className="size-3.5" aria-hidden />
              {t("auth.landing.eyebrow", { org })}
            </p>
            <h1 className="mt-6 font-display text-[clamp(2rem,4.2vw+1rem,4.1rem)] leading-[1.05] font-bold tracking-[-0.035em] text-text short:mt-0 short:text-[clamp(2rem,2.6vw+1rem,3.1rem)]">
              <span className="block">{t("auth.landing.line1")}</span>
              <span className="block bg-gradient-to-r from-primary to-accent-2 bg-clip-text pb-[0.08em] text-transparent">{t("auth.landing.line2")}</span>
            </h1>
            <p className="mx-auto mt-5 max-w-[620px] text-[16.5px] leading-7 text-muted short:mt-3 short:text-[15px] short:leading-6">{t("auth.landing.body")}</p>
          </div>

          <div className="mt-10 grid items-start xl:grid-cols-[minmax(0,1fr)_420px_minmax(0,1fr)] short:mt-7">
            <Side kind="in" />
            <div className="relative mx-auto w-full max-w-[420px] rounded-[22px] border border-border bg-surface p-7 shadow-lift sm:p-8">
              {/* the points where the pipeline meets the card (wide screens, where the lines are drawn) */}
              <span aria-hidden className="absolute -left-[7px] hidden size-3.5 -translate-y-1/2 rounded-full border-[3px] border-primary bg-surface xl:block" style={{ top: PORT_Y }} />
              <span aria-hidden className="absolute -right-[7px] hidden size-3.5 -translate-y-1/2 rounded-full border-[3px] border-primary bg-surface xl:block" style={{ top: PORT_Y }} />
              <h2 className="font-display text-[26px] leading-8 font-bold tracking-[-0.02em]">{title}</h2>
              {subtitle && <p className="mt-1.5 text-[14px] text-muted">{subtitle}</p>}
              <div className="mt-7">{children}</div>
              {footer && <div className="mt-7 border-t border-border pt-5 text-center text-sm text-muted">{footer}</div>}
            </div>
            <Side kind="out" />
          </div>
        </section>

        <HowItWorks />
      </main>

      <footer className="relative z-10 mx-auto flex max-w-[1280px] flex-wrap items-center justify-between gap-3 px-5 py-7 text-[13px] text-muted sm:px-8">
        <span>{t("auth.landing.copyright", { year: new Date().getFullYear(), org })}</span>
        <Logo size={22} />
      </footer>
    </div>
  );
}
