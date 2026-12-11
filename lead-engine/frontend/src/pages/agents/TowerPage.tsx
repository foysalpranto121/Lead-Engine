import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Info, OctagonX, Play, Power, ShieldAlert, ShieldCheck, Sparkles } from "lucide-react";
import { lazy, Suspense, useState, type CSSProperties, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { AgentAvatar, useAgentStatusText, useQueueText } from "@/components/agents/AgentBits";
import { useActorName, useEventText } from "@/components/leads/LeadDrawer";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, PageHeader, Spinner } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { agentState, fmtUsd, useAgentParam, useAgents, type ActivityItem, type AgentInfo, type AgentsData, type AlertRow } from "@/lib/agents";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { useOpenLead } from "@/lib/leads";
import { cn } from "@/lib/utils";

import { AgentRoom } from "./AgentRoom";

// The 3D office (three.js) loads only when this page shows it.
const Office3D = lazy(() => import("@/components/office/Office3D"));

function hasWebGL() {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

type View = "office" | "building";

const FLOOR_H = 64; // px, the height of one floor (h-16)

/** Agents whose work moves leads up the lift: Rafi finds (1), Tanvir reads (3), Mithila scores (4). */
const LIFT_AGENTS = ["rafi", "tanvir", "mithila"];

export function TowerPage() {
  const { t } = useTranslation();
  const can = usePerm();
  const q = useAgents();
  const [room, openRoom] = useAgentParam();
  const [webgl] = useState(hasWebGL);
  const [view, setView] = useState<View>(() => (localStorage.getItem("le_tower_view") as View) || "office");
  const pick = (v: View) => {
    localStorage.setItem("le_tower_view", v);
    setView(v);
  };
  const showOffice = view === "office" && webgl;

  if (q.isLoading || !q.data) return q.isError ? <EmptyState title={t("errors.unknown")} /> : <FullPageSpinner />;
  const data = q.data;
  const implemented = data.agents.filter((a) => a.implemented);
  const allOff = implemented.every((a) => a.mode === "off");

  return (
    <div className="space-y-5">
      <PageHeader
        title={t("tower.title")}
        subtitle={t("tower.subtitle")}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <AiToday spent={data.ai_today_usd} budget={data.ai_budget_usd} />
            {can("killswitch") && <KillSwitch halted={data.halted} />}
          </div>
        }
      />

      {data.halted && (
        <Banner tone="danger" icon={<OctagonX />}>
          {t("tower.halted")}
          {data.halted_at && <span className="ml-1 text-danger/80">{t("tower.haltedSince", { when: fmtRelative(data.halted_at) })}</span>}
        </Banner>
      )}
      {!data.scheduler && <Banner tone="neutral" icon={<Info />}>{t("tower.schedulerOff")}</Banner>}
      {allOff && !data.halted && can("agents.control") && <Banner tone="primary" icon={<Play />}>{t("tower.allOff")}</Banner>}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-tile border border-border bg-surface p-1" role="tablist" aria-label={t("tower.title")}>
          {(["office", "building"] as const).map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              onClick={() => pick(v)}
              className={cn(
                "rounded-[10px] px-3.5 py-1.5 text-[13.5px] font-semibold transition-colors",
                view === v ? "bg-primary-soft text-primary" : "text-muted hover:text-text",
              )}
            >
              {t(`tower.view.${v}`)}
            </button>
          ))}
        </div>
        {view === "office" && !webgl && <p className="text-sm text-muted">{t("office.noWebgl")}</p>}
      </div>

      {showOffice && (
        <Suspense fallback={<div className="grid h-[min(72vh,680px)] min-h-[420px] place-items-center rounded-panel border border-border bg-surface"><Spinner /></div>}>
          <Office3D data={data} onOpen={openRoom} />
        </Suspense>
      )}

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        {showOffice ? <Roster data={data} onOpen={openRoom} /> : <Building data={data} selected={room} onOpen={openRoom} />}
        <div className="space-y-5">
          {can("agents.control") && <AlertsCard />}
          <ActivityFeed running={data.agents.some((a) => a.running)} onOpenAgent={openRoom} />
        </div>
      </div>

      <AgentRoom code={room} data={data} onClose={() => openRoom(null)} />
    </div>
  );
}

function Banner({ tone, icon, children }: { tone: "danger" | "neutral" | "primary"; icon: ReactNode; children: ReactNode }) {
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-xl border px-4 py-3 text-sm [&>svg]:mt-0.5 [&>svg]:size-4 [&>svg]:shrink-0",
        tone === "danger" && "border-danger/30 bg-danger-soft text-danger",
        tone === "neutral" && "border-border bg-surface-2 text-muted",
        tone === "primary" && "border-primary/20 bg-primary-soft text-primary",
      )}
    >
      {icon}
      <p>{children}</p>
    </div>
  );
}

function AiToday({ spent, budget }: { spent: number; budget: number }) {
  const { t } = useTranslation();
  const pct = budget > 0 ? (spent / budget) * 100 : 0;
  return (
    <div
      className="flex h-9 items-center gap-2 rounded-full border border-border bg-surface px-3 text-xs"
      title={t("tower.aiToday", { spent: fmtUsd(spent), budget: fmtUsd(budget) })}
    >
      <Sparkles className="size-3.5 text-primary" />
      <span className="tabular-nums">{t("tower.aiToday", { spent: fmtUsd(spent), budget: fmtUsd(budget) })}</span>
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <span
          className={cn("block h-full rounded-full", pct >= 100 ? "bg-danger" : pct >= 80 ? "bg-warning" : "bg-primary")}
          style={{ width: `${Math.min(100, Math.max(pct > 0 ? 4 : 0, pct))}%` }}
        />
      </span>
    </div>
  );
}

function KillSwitch({ halted }: { halted: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const set = useMutation({
    mutationFn: (value: boolean) => api.post<{ halted: boolean; halted_at: string | null }>("/agents/halt", { halted: value }),
    onSuccess: (res) => {
      qc.setQueryData<AgentsData>(["agents"], (old) => (old ? { ...old, ...res } : old));
      void qc.invalidateQueries({ queryKey: ["agents"] });
    },
    onError: toastError,
  });
  return (
    <>
      {confirmEl}
      {halted ? (
        <Button variant="primary" onClick={() => ask(t("tower.resume") + "?", () => set.mutateAsync(false), false)} loading={set.isPending}>
          <Power /> {t("tower.resume")}
        </Button>
      ) : (
        <Button variant="danger" onClick={() => ask(t("tower.haltConfirm"), () => set.mutateAsync(true))} loading={set.isPending}>
          <OctagonX /> {t("tower.halt")}
        </Button>
      )}
    </>
  );
}

// ---------------------------------------------------------------- the building

function seeded(i: number) {
  const x = Math.sin(i * 9301 + 49297) * 233280;
  return x - Math.floor(x);
}

function Building({ data, selected, onOpen }: { data: AgentsData; selected: string | null; onOpen: (code: string) => void }) {
  const { t } = useTranslation();
  const above = data.agents.filter((a) => a.floor !== "B1");
  const below = data.agents.filter((a) => a.floor === "B1");
  const lit = data.agents.some((a) => a.implemented && (a.running || a.mode === "live"));

  // The lift waits on the ground floor, or stands at the floor of an agent at work.
  const ground = above.length - 1;
  const busy = above.map((a, i) => (a.running ? i : -1)).filter((i) => i >= 0);
  const car = busy.length ? Math.max(...busy) : ground;
  const idx = (code: string) => above.findIndex((a) => a.code === code);
  const moving = data.agents.some((a) => LIFT_AGENTS.includes(a.code) && a.running);
  const from = idx("rafi");
  const to = idx("mithila");
  const rise = from >= 0 && to >= 0 ? (from - to) * FLOOR_H : 0;

  return (
    <section aria-label={t("tower.title")} className="relative overflow-hidden rounded-3xl border border-border">
      {/* sky: day in the light theme, night in the dark one */}
      <div className="absolute inset-0 bg-gradient-to-b from-[#bccbff] via-[#dfe6ff] to-[#eef1fb] dark:from-[#04070f] dark:via-[#0a1124] dark:to-[#101a3a]" />
      <div className="pointer-events-none absolute inset-x-0 top-0 h-64 dark:hidden" aria-hidden>
        <span className="absolute top-10 left-[8%] h-6 w-28 rounded-full bg-white/70 blur-md" />
        <span className="absolute top-24 right-[10%] h-5 w-36 rounded-full bg-white/60 blur-md" />
        <span className="absolute top-44 left-[14%] h-4 w-20 rounded-full bg-white/50 blur-md" />
      </div>
      <div className="pointer-events-none absolute inset-x-0 top-0 hidden h-72 dark:block" aria-hidden>
        {Array.from({ length: 34 }, (_, i) => (
          <span
            key={i}
            className="absolute rounded-full bg-white motion-safe:animate-pulse"
            style={{
              left: `${seeded(i + 100) * 100}%`,
              top: `${seeded(i + 200) * 100}%`,
              width: 1 + seeded(i + 300) * 1.6,
              height: 1 + seeded(i + 300) * 1.6,
              opacity: 0.25 + seeded(i + 400) * 0.55,
              animationDelay: `${seeded(i) * 3}s`,
              animationDuration: `${2.5 + seeded(i + 5) * 3}s`,
            }}
          />
        ))}
      </div>

      <div className="relative px-3 pt-8 sm:px-8">
        <div className="mx-auto max-w-2xl">
          {/* roof: antenna and the sign */}
          <div className="mx-auto flex w-[72%] flex-col items-center" aria-hidden>
            <span className="size-1.5 rounded-full bg-red-400 shadow-[0_0_8px_#f87171] motion-safe:animate-pulse" />
            <span className="h-6 w-px bg-[#5b6a9e]" />
            <div className="w-full rounded-t-xl border border-b-0 border-[#2b3a73] bg-[#101736] px-4 pt-2.5 pb-2 text-center">
              <span
                className={cn(
                  "font-display text-xs font-semibold tracking-[0.4em] sm:text-sm",
                  lit ? "text-white [text-shadow:0_0_14px_rgba(34,211,238,0.7)]" : "text-[#8b9bd9]",
                )}
              >
                {t("tower.roof")}
              </span>
              <span className={cn("mx-auto mt-1.5 block h-0.5 w-16 rounded-full", lit ? "bg-cyan-400/80" : "bg-white/10")} />
            </div>
          </div>

          {/* the floors above ground, with the lift on the left */}
          <div className="relative overflow-hidden rounded-t-md border border-b-0 border-[#2b3a73] bg-gradient-to-b from-[#1d2a55] to-[#141d40]">
            <div className="absolute top-0 left-9 w-6 border-x border-white/10 bg-black/25" style={{ height: above.length * FLOOR_H }} aria-hidden>
              <span
                className={cn(
                  "absolute inset-x-[3px] h-[52px] rounded-[5px] border transition-[top] duration-1000 ease-in-out",
                  moving || busy.length ? "border-cyan-300/60 bg-cyan-400/25 shadow-[0_0_12px_rgba(34,211,238,0.45)]" : "border-white/15 bg-white/[0.06]",
                )}
                style={{ top: car * FLOOR_H + 6 }}
              />
              {moving &&
                rise > 0 &&
                [0, 1, 2].map((i) => (
                  <span
                    key={i}
                    className="absolute left-1/2 size-1.5 rounded-full bg-cyan-300 opacity-0 shadow-[0_0_8px_#22d3ee] motion-reduce:hidden"
                    style={
                      {
                        top: from * FLOOR_H + FLOOR_H / 2,
                        animation: `le-packet 2.4s ease-in-out ${i * 0.8}s infinite both`,
                        "--rise": `-${rise}px`,
                      } as CSSProperties
                    }
                  />
                ))}
            </div>
            {moving && <span className="sr-only">{t("tower.packets")}</span>}
            {above.map((a) => (
              <Floor key={a.code} agent={a} halted={data.halted} selected={selected === a.code} onOpen={onOpen} />
            ))}
          </div>
        </div>
      </div>

      {/* street level, then the basement */}
      <div className="relative">
        <div className="h-2 bg-[#c3cbe0] dark:bg-[#2a3350]" />
        <div className="flex h-6 items-center bg-[#3a4258] dark:bg-[#151b2b]" aria-hidden>
          <span className="mx-4 h-0.5 w-full bg-[repeating-linear-gradient(90deg,rgba(255,255,255,0.45)_0_18px,transparent_18px_36px)]" />
        </div>
        <div className="bg-[#1b2133] px-3 pt-3 pb-4 sm:px-8 dark:bg-[#090d18]">
          <div className="mx-auto max-w-2xl overflow-hidden rounded-xl border border-white/10 bg-[#0f1530]">
            {below.map((a) => (
              <Floor key={a.code} agent={a} halted={data.halted} selected={selected === a.code} onOpen={onOpen} basement />
            ))}
          </div>
          <Legend />
        </div>
      </div>
    </section>
  );
}

const WINDOW: Record<string, string> = {
  running: "bg-cyan-300 shadow-[0_0_10px_rgba(103,232,249,0.7)] motion-safe:animate-pulse",
  live: "bg-[#fde68a] shadow-[0_0_8px_rgba(253,230,138,0.45)]",
  dry_run: "bg-[#fde68a]/35",
  error: "bg-red-400/70",
  off: "bg-white/[0.07]",
};

function windowState(a: AgentInfo, halted: boolean) {
  const s = agentState(a, halted);
  if (s === "running") return "running";
  if (s === "error") return "error";
  if (s === "soon" || s === "off" || s === "halted") return "off";
  return a.mode;
}

const DOT: Record<string, string> = {
  running: "bg-cyan-300 motion-safe:animate-pulse",
  live: "bg-emerald-400",
  dry_run: "bg-indigo-300",
  error: "bg-red-400",
  off: "bg-slate-500",
};

function Floor({
  agent: a,
  halted,
  selected,
  onOpen,
  basement,
}: {
  agent: AgentInfo;
  halted: boolean;
  selected: boolean;
  onOpen: (code: string) => void;
  basement?: boolean;
}) {
  const { t } = useTranslation();
  const status = useAgentStatusText();
  const queue = useQueueText();
  const state = agentState(a, halted);
  const win = windowState(a, halted);
  const name = t(`agents.${a.code}.name`);
  const q = a.implemented && a.queue ? queue(a) : null;
  return (
    <button
      type="button"
      onClick={() => onOpen(a.code)}
      aria-label={t("tower.open", { name })}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "group relative flex h-16 w-full items-center gap-3 pr-3 text-left transition-colors focus-visible:bg-white/[0.08] focus-visible:outline-none",
        basement ? "pl-4" : "pl-[4.5rem] [&:not(:first-of-type)]:border-t [&:not(:first-of-type)]:border-white/[0.06]",
        selected ? "bg-white/[0.09]" : "hover:bg-white/[0.05]",
        state === "soon" && "opacity-60",
      )}
    >
      {!basement && <span className="absolute left-0 w-9 text-center font-mono text-[11px] text-[#8b9bd9]">{a.floor}</span>}
      {selected && <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-cyan-300" aria-hidden />}
      {basement && <span className="w-7 shrink-0 font-mono text-[11px] text-[#8b9bd9]">{a.floor}</span>}
      <span className="relative">
        <AgentAvatar code={a.code} className={cn(state === "soon" && "grayscale-[0.6]")} />
        {state !== "soon" && (
          <span
            className={cn("absolute -right-0.5 -bottom-0.5 size-3 rounded-full border-2 border-[#1a2650]", DOT[state === "idle" ? a.mode : state === "halted" ? "off" : state])}
            aria-hidden
          />
        )}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline gap-2">
          <span className="truncate text-sm font-semibold text-white">{name}</span>
          <span className="hidden truncate text-xs text-[#a5b4fc] sm:inline">{t(`agents.${a.code}.role`)}</span>
        </span>
        <span className={cn("block truncate text-xs", state === "error" ? "text-red-300" : state === "running" ? "text-cyan-200" : "text-[#c7d2fe]/75")}>
          {status(a, halted)}
        </span>
      </span>
      {q && <span className="hidden shrink-0 rounded-md bg-white/[0.07] px-1.5 py-0.5 text-[11px] text-[#c7d2fe] md:inline">{q}</span>}
      <TowerPill agent={a} />
      <span className="hidden shrink-0 gap-1 sm:flex" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className={cn("h-4 w-2.5 rounded-[2px]", WINDOW[win])} style={win === "running" ? { animationDelay: `${i * 0.25}s` } : undefined} />
        ))}
      </span>
    </button>
  );
}

/** The mode on the tower's dark glass. */
function TowerPill({ agent: a }: { agent: AgentInfo }) {
  const { t } = useTranslation();
  if (!a.implemented) {
    return (
      <span className="shrink-0 rounded-full border border-dashed border-white/25 px-2 py-0.5 text-[11px] font-medium text-slate-300">
        {t("common.phase", { n: a.phase })}
      </span>
    );
  }
  return (
    <span
      className={cn(
        "shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1",
        a.mode === "live" && "bg-emerald-400/15 text-emerald-300 ring-emerald-400/30",
        a.mode === "dry_run" && "bg-indigo-400/15 text-indigo-200 ring-indigo-300/30",
        a.mode === "off" && "bg-white/5 text-slate-300 ring-white/10",
      )}
    >
      {t(`agent.mode.${a.mode}`)}
    </span>
  );
}

function Legend() {
  const { t } = useTranslation();
  const items = [
    { key: "running", label: t("agent.status.running") },
    { key: "live", label: t("agent.mode.live") },
    { key: "dry_run", label: t("agent.mode.dry_run") },
    { key: "off", label: t("agent.mode.off") },
  ];
  return (
    <ul className="mx-auto mt-3 flex max-w-2xl flex-wrap justify-center gap-x-4 gap-y-1 text-[11px] text-slate-300">
      {items.map((i) => (
        <li key={i.key} className="flex items-center gap-1.5">
          <span className={cn("h-3 w-2 rounded-[2px]", WINDOW[i.key].replace("motion-safe:animate-pulse", ""))} aria-hidden />
          {i.label}
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- alerts and activity

function AlertsCard() {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["alerts"],
    queryFn: () => api.get<AlertRow[]>("/alerts"),
    refetchInterval: 20_000,
  });
  const rows = q.data ?? [];
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <ShieldAlert className="size-4 text-muted" /> {t("tower.alerts")}
          </span>
        }
        action={rows.length ? <Badge tone={rows.some((r) => r.level === "critical") ? "danger" : "warning"}>{rows.length}</Badge> : undefined}
      />
      {!rows.length ? (
        <p className="flex items-center gap-2 px-5 py-4 text-sm text-muted">
          <ShieldCheck className="size-4 text-success" /> {q.isLoading ? "…" : t("tower.alertsEmpty")}
        </p>
      ) : (
        <ul className="divide-y divide-border">
          {rows.map((a) => (
            <li key={a.id} className="flex gap-3 px-5 py-3">
              <AlertTriangle className={cn("mt-0.5 size-4 shrink-0", a.level === "critical" ? "text-danger" : "text-warning")} />
              <div className="min-w-0 flex-1">
                <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
                  {a.title}
                  <Badge tone={a.level === "critical" ? "danger" : "warning"}>{t(`tower.level.${a.level}`, { defaultValue: a.level })}</Badge>
                </p>
                {a.detail && <p className="mt-0.5 text-xs leading-relaxed text-muted">{a.detail}</p>}
                <p className="mt-1 text-[11px] text-muted">{t("tower.seen", { n: a.count, count: a.count, when: fmtRelative(a.first_seen_at) })}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ActivityFeed({ running, onOpenAgent }: { running: boolean; onOpenAgent: (code: string) => void }) {
  const { t } = useTranslation();
  const eventText = useEventText();
  const actorName = useActorName();
  const openLead = useOpenLead();
  const q = useQuery({
    queryKey: ["activity"],
    queryFn: () => api.get<ActivityItem[]>("/activity?limit=40"),
    refetchInterval: running ? 3_000 : 8_000,
  });
  const items = q.data ?? [];
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <span className="relative flex size-2">
              {running && <span className="absolute inline-flex size-full rounded-full bg-live opacity-60 motion-safe:animate-ping" />}
              <span className={cn("relative inline-flex size-2 rounded-full", running ? "bg-live" : "bg-muted/50")} />
            </span>
            {t("tower.feed")}
          </span>
        }
      />
      {!items.length ? (
        <p className="px-5 py-6 text-sm text-muted">{q.isLoading ? "…" : t("tower.feedEmpty")}</p>
      ) : (
        <ol className="max-h-[34rem] divide-y divide-border overflow-y-auto" aria-live="polite">
          {items.map((it) => {
            const who = it.agent ? actorName({ actor: "agent", agent: it.agent, user_name: null }) : t("common.system");
            const isRun = it.type === "run";
            const mode = isRun ? String(it.data?.mode ?? "") : "";
            return (
              <li key={it.id} className="flex gap-3 px-5 py-3">
                <AgentAvatar code={it.agent ?? ""} className="size-7 rounded-lg text-xs" />
                <div className="min-w-0 flex-1 text-sm">
                  <p className="leading-snug">
                    <span className="font-medium">{who}</span>{" "}
                    {isRun ? (
                      <button
                        type="button"
                        onClick={() => it.agent && onOpenAgent(it.agent)}
                        className={cn("hover:underline", it.kind === "error" ? "text-danger" : "text-muted")}
                      >
                        {t(`tower.run.${it.kind}`, { defaultValue: it.kind })}
                      </button>
                    ) : (
                      <span className="text-muted">{eventText({ kind: it.kind, data: it.data ?? {} })}</span>
                    )}
                    {mode === "dry_run" && (
                      <Badge tone="primary" className="ml-1.5 align-[1px]">
                        {t("agent.mode.dry_run")}
                      </Badge>
                    )}
                  </p>
                  {!isRun && it.lead_id && (
                    <button type="button" onClick={() => openLead(it.lead_id ?? null)} className="mt-0.5 block max-w-full truncate text-left text-xs text-primary hover:underline">
                      {it.lead_name || it.lead_ref}
                    </button>
                  )}
                  {isRun && it.summary && <p className="mt-0.5 line-clamp-2 text-xs text-muted">{it.summary}</p>}
                </div>
                <time className="shrink-0 text-[11px] whitespace-nowrap text-muted" dateTime={it.at}>
                  {fmtRelative(it.at)}
                </time>
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}

/** Under the 3D office: the whole team at a glance, one row per agent, each opening its room. */
function Roster({ data, onOpen }: { data: AgentsData; onOpen: (code: string) => void }) {
  const { t } = useTranslation();
  const status = useAgentStatusText();
  const queue = useQueueText();
  return (
    <Card className="self-start">
      <CardHeader title={t("tower.roster")} subtitle={t("tower.rosterHint")} />
      <ul className="grid divide-y divide-border sm:grid-cols-2 sm:divide-y-0">
        {data.agents.map((a) => {
          const state = agentState(a, data.halted);
          const q = a.implemented && a.queue ? queue(a) : null;
          return (
            <li key={a.code} className="sm:border-b sm:border-border sm:odd:border-r">
              <button type="button" onClick={() => onOpen(a.code)} className="flex w-full items-center gap-3 px-4 py-3 text-left transition-colors hover:bg-surface-2">
                <span className="relative">
                  <AgentAvatar code={a.code} />
                  <span
                    className={cn(
                      "absolute -right-0.5 -bottom-0.5 size-3 rounded-full border-2 border-surface",
                      state === "running" ? "bg-success" : state === "error" || state === "halted" ? "bg-danger" : state === "off" || state === "soon" ? "bg-muted/60" : "bg-warning",
                    )}
                  />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-sm font-semibold">
                    {t(`agents.${a.code}.name`)}
                    <span className="truncate text-xs font-normal text-muted">{t(`agents.${a.code}.role`)}</span>
                  </span>
                  <span className="block truncate text-xs text-muted">{q ?? status(a, data.halted)}</span>
                </span>
                <Badge tone={a.mode === "live" ? "success" : a.mode === "dry_run" ? "primary" : "neutral"}>{t(`agent.mode.${a.mode}`)}</Badge>
              </button>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
