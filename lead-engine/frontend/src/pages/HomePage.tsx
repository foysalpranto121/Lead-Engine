import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  Check,
  ClipboardCheck,
  Clock,
  Database,
  Flame,
  Inbox,
  MessageSquareReply,
  PhoneCall,
  Send,
  Sheet,
  Trophy,
  UsersRound,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { AgentAvatar, ModeBadge, useAgentStatusText } from "@/components/agents/AgentBits";
import { BarList } from "@/components/charts/BarList";
import { TrendChart } from "@/components/charts/TrendChart";
import { useActorName, useEventText } from "@/components/leads/LeadDrawer";
import { Tour, tourSeen } from "@/components/layout/Tour";
import { buttonStyles } from "@/components/ui/button";
import { Card, CardHeader, EmptyState, IconTile, Spinner } from "@/components/ui/misc";
import { useAgents } from "@/lib/agents";
import { api } from "@/lib/api";
import { fmtDay, fmtNumber, fmtRelative } from "@/lib/format";
import { useMe, usePerm } from "@/lib/hooks";
import { PARKED, useOpenLead } from "@/lib/leads";
import { AGENTS } from "@/lib/nav";
import { useInboxCounts } from "@/lib/outreach";
import type { ChecklistItem, Overview } from "@/lib/types";
import { cn } from "@/lib/utils";

import type { Briefing } from "./agents/PenthousePage";
import { pretty } from "./leads/LeadsPage";

/** Dhaka time decides the greeting, wherever the browser is. */
function greetingKey() {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hour12: false, timeZone: "Asia/Dhaka" }).format(new Date()));
  if (hour >= 5 && hour < 12) return "morning";
  if (hour >= 12 && hour < 17) return "afternoon";
  if (hour >= 17 && hour < 21) return "evening";
  return "night";
}

function useToday() {
  const { i18n } = useTranslation();
  return new Intl.DateTimeFormat(i18n.resolvedLanguage === "en" ? "en-GB" : "bn-BD", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "Asia/Dhaka",
  }).format(new Date());
}

export function HomePage() {
  const { t } = useTranslation();
  const can = usePerm();
  const { data: me } = useMe();
  const today = useToday();
  const checklist = useQuery({ queryKey: ["checklist"], queryFn: () => api.get<ChecklistItem[]>("/setup/checklist") });
  const overview = useQuery({
    queryKey: ["overview"],
    queryFn: () => api.get<Overview>("/insights/overview"),
    enabled: can("insights.read"),
  });
  const [tour, setTour] = useState(false);
  useEffect(() => {
    if (me && !tourSeen(me.user.id)) setTour(true);
  }, [me]);
  if (!me) return null;

  const firstName = me.user.full_name.split(/\s+/)[0];
  const hasLeads = (overview.data?.kpis.total ?? 0) > 0;

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-primary">
            {me.org.name} <span className="font-medium text-muted">/ {today}</span>
          </p>
          <h1 className="mt-1.5 font-display text-[32px] leading-10 font-semibold tracking-tight">
            {t(`home.greeting.${greetingKey()}`, { name: firstName })}
          </h1>
          <p className="mt-1.5 text-[14px] text-muted">
            {hasLeads ? t("home.subtitleWork") : t("home.subtitle")}{" "}
            <button type="button" onClick={() => setTour(true)} className="font-semibold text-primary hover:underline">
              {t("home.tour.open")}
            </button>
          </p>
        </div>
      </header>
      <Tour userId={me.user.id} open={tour} onClose={() => setTour(false)} />

      {can("insights.read") &&
        (overview.isLoading ? (
          <div className="grid place-items-center py-16">
            <Spinner className="size-6 text-primary" />
          </div>
        ) : overview.data && hasLeads ? (
          <CommandCenter data={overview.data} checklist={checklist.data ?? []} />
        ) : overview.data ? (
          <Card>
            <EmptyState icon={<Sheet />} title={t("home.noLeads")}>
              <p>{t("home.noLeadsHint")}</p>
              {can("data.import") && (
                <Link to="/data" className={buttonStyles({ className: "mt-4" })}>
                  <Database /> {t("home.importNow")}
                </Link>
              )}
            </EmptyState>
          </Card>
        ) : null)}
      {!can("insights.read") && <Setup items={checklist.data ?? []} />}
      <Office />
    </div>
  );
}

const KPI_TILES: { key: keyof Overview["kpis"]; icon: LucideIcon; tone: "primary" | "success" | "violet" | "live" | "orange" | "warning" }[] = [
  { key: "total", icon: UsersRound, tone: "primary" },
  { key: "qualified", icon: BadgeCheck, tone: "success" },
  { key: "approval", icon: ClipboardCheck, tone: "violet" },
  { key: "contacted", icon: Send, tone: "live" },
  { key: "replied", icon: MessageSquareReply, tone: "orange" },
  { key: "won", icon: Trophy, tone: "warning" },
];

function CommandCenter({ data, checklist }: { data: Overview; checklist: ChecklistItem[] }) {
  const { t } = useTranslation();
  const can = usePerm();
  const k = data.kpis;
  const stageTotal = data.stages.reduce((n, s) => n + s.count, 0);
  const trendNew = data.trend.reduce((n, d) => n + d.new, 0);
  const trendQualified = data.trend.reduce((n, d) => n + d.qualified, 0);
  const notes: Partial<Record<keyof Overview["kpis"], string>> = {
    total: t("home.kpi.newWeek", { count: k.new_week }),
    qualified: t("home.kpi.hot", { count: k.hot }),
    replied: t("home.kpi.meetings", { count: k.meetings }),
  };
  const links: Partial<Record<keyof Overview["kpis"], string>> = {
    total: "/leads",
    qualified: "/leads?stage=qualified",
    approval: can("outreach.approve") ? "/approvals" : "/leads?stage=approval",
    contacted: "/leads?stage=contacted&stage=replied&stage=meeting&stage=won",
    replied: "/leads?stage=replied&stage=meeting&stage=won",
    won: "/leads?stage=won",
  };

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {KPI_TILES.map(({ key, icon, tone }) => (
          <Link
            key={key}
            to={links[key] ?? "/leads"}
            className="group rounded-panel border border-border bg-surface p-4 shadow-card transition-[border-color,transform] hover:-translate-y-0.5 hover:border-primary/35"
          >
            <IconTile icon={icon} tone={tone} size="sm" />
            <p className="mt-3 font-display text-[26px] leading-8 font-semibold tracking-tight tabular-nums group-hover:text-primary">{fmtNumber(k[key])}</p>
            <p className="truncate text-[13px] font-medium text-muted">{t(`home.kpi.${key}`)}</p>
            {notes[key] && <p className="mt-0.5 truncate text-[12px] text-muted">{notes[key]}</p>}
          </Link>
        ))}
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-6">
          <Card>
            <CardHeader title={t("home.trend.title")} subtitle={t("home.trend.subtitle", { added: fmtNumber(trendNew), qualified: fmtNumber(trendQualified) })} />
            <div className="p-5">
              <TrendChart
                title={t("home.trend.title")}
                days={data.trend.map((d) => d.day)}
                formatDay={fmtDay}
                series={[
                  { key: "new", label: t("home.trend.new"), color: "var(--series-1)", values: data.trend.map((d) => d.new) },
                  { key: "qualified", label: t("home.trend.qualified"), color: "var(--series-2)", values: data.trend.map((d) => d.qualified) },
                ]}
              />
            </div>
          </Card>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title={t("home.stages.title")} subtitle={t("home.stages.subtitle")} />
              <div className="p-5">
                <BarList
                  label={t("home.stages.title")}
                  total={stageTotal}
                  items={data.stages.map((s) => ({
                    key: s.stage,
                    label: t(`stages.${s.stage}`),
                    value: s.count,
                    muted: PARKED.includes(s.stage),
                    href: `/leads?stage=${s.stage}`,
                  }))}
                />
                <p className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-muted">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2.5 rounded-[3px] bg-series-1" aria-hidden /> {t("home.stages.working")}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2.5 rounded-[3px] bg-viz-muted" aria-hidden /> {t("home.stages.parked")}
                  </span>
                </p>
              </div>
            </Card>
            <Card>
              <CardHeader title={t("home.sources.title")} subtitle={t("home.sources.subtitle")} />
              <div className="p-5">
                <BarList
                  label={t("home.sources.title")}
                  total={k.total}
                  items={data.sources.map((s) => ({
                    key: s.source || "-",
                    label: s.source ? pretty(s.source) : t("home.unknown"),
                    value: s.total,
                    note: t("home.sources.qualified", { count: s.qualified }),
                    href: s.source ? `/leads?source=${encodeURIComponent(s.source)}` : undefined,
                  }))}
                />
                <div className="mt-5 border-t border-border pt-4">
                  <p className="mb-2 text-[13px] font-semibold">{t("home.types.title")}</p>
                  <BarList
                    label={t("home.types.title")}
                    total={k.total}
                    items={data.types.slice(0, 5).map((s) => ({
                      key: s.type || "-",
                      label: s.type ? pretty(s.type) : t("home.unknown"),
                      value: s.total,
                      href: s.type ? `/leads?type=${encodeURIComponent(s.type)}` : undefined,
                    }))}
                  />
                </div>
              </div>
            </Card>
          </div>
        </div>
        <div className="space-y-6">
          <TodayCard needsCheck={k.needs_check} />
          <Setup items={checklist} />
          <Activity data={data} />
        </div>
      </div>
    </div>
  );
}

/** What waits for a person now, the most urgent first; the top item is called out. */
function TodayCard({ needsCheck }: { needsCheck: number }) {
  const { t } = useTranslation();
  const can = usePerm();
  const counts = useInboxCounts();
  const brief = useQuery({ queryKey: ["briefing"], queryFn: () => api.get<Briefing>("/briefing"), refetchInterval: 60_000 });
  const c = counts.data;
  const b = brief.data;
  const rows = [
    { key: "hot", n: c?.hot ?? 0, icon: Flame, tone: "danger" as const, to: "/inbox", show: can("inbox.reply") },
    { key: "approvals", n: c?.approvals ?? 0, icon: ClipboardCheck, tone: "violet" as const, to: "/approvals", show: can("outreach.approve") },
    { key: "calls", n: b?.calls ?? 0, icon: PhoneCall, tone: "live" as const, to: "/calls", show: can("calls.log") },
    { key: "check", n: needsCheck, icon: AlertTriangle, tone: "warning" as const, to: "/leads?stage=needs_check", show: true },
    { key: "open", n: c?.open ?? 0, icon: Inbox, tone: "primary" as const, to: "/inbox", show: can("inbox.reply") },
  ].filter((r) => r.show);
  const waiting = rows.filter((r) => r.n > 0);
  const top = waiting[0];
  return (
    <Card>
      <CardHeader title={t("home.today.title")} subtitle={t("home.today.subtitle")} />
      <div className="space-y-3 p-4">
        {top ? (
          <div
            className={cn(
              "rounded-tile border px-4 py-3.5",
              top.tone === "danger" ? "border-danger/25 bg-danger-soft" : top.tone === "warning" ? "border-warning/25 bg-warning-soft" : "border-primary/20 bg-primary-soft",
            )}
          >
            <p className={cn("text-[12px] font-semibold", top.tone === "danger" ? "text-danger" : top.tone === "warning" ? "text-warning" : "text-primary")}>
              {t("home.today.first")}
            </p>
            <p className="mt-0.5 font-display text-[17px] leading-6 font-semibold">{t(`home.today.call.${top.key}`, { count: top.n })}</p>
            <Link to={top.to} className={buttonStyles({ size: "sm", className: "mt-3" })}>
              {t(`home.today.go.${top.key}`)} <ArrowRight />
            </Link>
          </div>
        ) : (
          <div className="flex items-center gap-3 rounded-tile border border-success/20 bg-success-soft px-4 py-3.5">
            <IconTile icon={Check} tone="success" size="sm" />
            <p className="text-[13.5px] font-semibold text-success">{t("home.today.clear")}</p>
          </div>
        )}
        <ul className="divide-y divide-border">
          {rows.map((r) => (
            <li key={r.key}>
              <Link to={r.to} className="group flex items-center gap-3 py-2.5">
                <IconTile icon={r.icon} tone={r.n ? r.tone : "neutral"} size="sm" />
                <span className="min-w-0 flex-1 text-[13.5px] font-medium">{t(`home.today.items.${r.key}`)}</span>
                <span className={cn("font-display text-[17px] font-semibold tabular-nums", r.n ? "text-text" : "text-muted")}>{fmtNumber(r.n)}</span>
                <ArrowRight className="size-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
              </Link>
            </li>
          ))}
        </ul>
        {b && (
          <div className="rounded-tile bg-surface-2 p-3">
            <p className="mb-2 text-[12px] font-semibold text-muted">{t("home.today.last24")}</p>
            <dl className="grid grid-cols-4 gap-2 text-center">
              {(["found", "qualified", "sent", "replies"] as const).map((key) => (
                <div key={key}>
                  <dt className="sr-only">{t(`penthouse.b.${key}`)}</dt>
                  <dd className="font-display text-[18px] font-semibold tabular-nums">{fmtNumber(b[key])}</dd>
                  <dd className="text-[11px] text-muted">{t(`penthouse.b.${key}`)}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
      </div>
    </Card>
  );
}

/** The first steps, until they are all done: progress, and the open ones as links. */
function Setup({ items }: { items: ChecklistItem[] }) {
  const { t } = useTranslation();
  const done = items.filter((i) => i.done).length;
  if (!items.length || done === items.length) return null;
  const open = items.filter((i) => !i.done);
  return (
    <Card>
      <div className="px-5 pt-4">
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="font-display text-[16px] font-semibold tracking-tight">{t("home.checklist.title")}</h3>
          <span className="text-[12px] font-medium text-muted">{t("home.checklist.progress", { done, total: items.length })}</span>
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface-3">
          <div className="h-full rounded-full bg-gradient-to-r from-primary to-accent-2" style={{ width: `${(done / items.length) * 100}%` }} />
        </div>
      </div>
      <ul className="p-2">
        {open.map((item) => {
          const later = item.phase > 0;
          const body = (
            <>
              <span className="grid size-6 shrink-0 place-items-center rounded-full border border-border-strong text-muted">
                {later ? <Clock className="size-3.5" /> : null}
              </span>
              <span className="flex-1 text-[13.5px]">{t(`home.checklist.${item.key}`)}</span>
              {later ? (
                <span className="text-[12px] text-muted">{t("common.phase", { n: item.phase })}</span>
              ) : (
                <ArrowRight className="size-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-primary" />
              )}
            </>
          );
          return (
            <li key={item.key}>
              {later ? (
                <div className="flex items-center gap-3 px-3 py-2.5">{body}</div>
              ) : (
                <Link to={item.link} className="group flex items-center gap-3 rounded-[10px] px-3 py-2.5 hover:bg-surface-2">
                  {body}
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function Activity({ data }: { data: Overview }) {
  const { t } = useTranslation();
  const openLead = useOpenLead();
  const eventText = useEventText();
  const actorName = useActorName();
  return (
    <Card>
      <CardHeader title={t("home.activity.title")} />
      {data.activity.length ? (
        <ul className="divide-y divide-border">
          {data.activity.slice(0, 8).map((a) => (
            <li key={a.id}>
              <button onClick={() => openLead(a.lead_id)} className="block w-full px-5 py-3 text-left hover:bg-surface-2">
                <span className="block truncate text-[13.5px] font-semibold">{a.lead_name}</span>
                <span className="block truncate text-[12.5px] text-muted">{eventText(a)}</span>
                <span className="mt-0.5 block text-[12px] text-muted">
                  {actorName(a)}, {fmtRelative(a.created_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState title={t("home.activity.empty")} />
      )}
    </Card>
  );
}

/** The twelve agents, one row each: who they are, what they are doing, and their switch. */
function Office() {
  const { t } = useTranslation();
  const agents = useAgents(true, 30_000);
  const status = useAgentStatusText();
  return (
    <Card>
      <CardHeader
        title={t("home.office.title")}
        subtitle={t("home.office.subtitle")}
        action={
          <Link to="/tower" className={buttonStyles({ size: "sm", variant: "outline" })}>
            {t("home.office.open")}
          </Link>
        }
      />
      <ul className="grid gap-px overflow-hidden rounded-b-panel bg-border sm:grid-cols-2 xl:grid-cols-3">
        {AGENTS.map((a) => {
          const live = agents.data?.agents.find((x) => x.code === a.key);
          return (
            <li key={a.key} className="bg-surface">
              <Link to={`/tower?agent=${a.key}`} className="flex items-center gap-3 px-4 py-3.5 hover:bg-surface-2">
                <span className="relative">
                  <AgentAvatar code={a.key} className="size-10" />
                  {live?.running && <span className="absolute -top-0.5 -right-0.5 size-3 rounded-full border-2 border-surface bg-live motion-safe:animate-pulse" aria-hidden />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline gap-2">
                    <span className="truncate text-[14px] font-semibold">{t(`agents.${a.key}.name`)}</span>
                    <span className="text-[11px] font-medium text-muted">{t(`agents.${a.key}.floor`)}</span>
                  </span>
                  <span className="block truncate text-[12.5px] text-muted">
                    {live?.implemented && (live.mode !== "off" || live.running) ? status(live, agents.data?.halted ?? false) : t(`agents.${a.key}.role`)}
                  </span>
                </span>
                {live ? (
                  <ModeBadge agent={live} />
                ) : (
                  <span className="rounded-md border border-dashed border-border px-1.5 py-0.5 text-[10px] font-medium text-muted">{t("home.office.joining", { n: a.phase })}</span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
