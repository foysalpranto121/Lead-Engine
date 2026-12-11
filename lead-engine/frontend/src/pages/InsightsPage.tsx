import { useQuery } from "@tanstack/react-query";
import { BarChart3, CircleCheck, Coins, MessageSquareReply, Printer, UsersRound, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BarList } from "@/components/charts/BarList";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, IconTile, PageHeader } from "@/components/ui/misc";
import { fmtUsd } from "@/lib/agents";
import { api } from "@/lib/api";
import { fmtDate, fmtNumber } from "@/lib/format";
import { catKey } from "@/lib/outreach";
import { cn } from "@/lib/utils";

interface Deep {
  days: number;
  funnel: Record<"captured" | "qualified" | "contacted" | "replied" | "interested" | "meeting" | "won", number>;
  pathway: Record<"sent" | "replied" | "interested" | "meeting", number>;
  steps: { step: number; sent: number; replied: number }[];
  templates: { template: string; sent: number; replied: number }[];
  heatmap: number[][];
  categories: Record<string, number>;
  channels: Record<string, number>;
  sources: { source: string; leads: number; qualified: number; contacted: number; replied: number }[];
  cities: { city: string; leads: number; qualified: number }[];
  agents: { agent: string; runs: number; errors: number; items: number; cost_usd: number }[];
  cost: { ai_usd: number; total_usd: number; per_qualified: number | null };
}

interface ReportRow {
  id: number;
  period_start: string;
  period_end: string;
  narrative: { headline?: string; findings?: string[]; suggestions?: { title: string; why: string }[] };
  model: string | null;
  created_at: string;
}

const RANGES = [7, 30, 90];
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const pct = (a: number, b: number) => (b ? `${Math.round((a / b) * 100)}%` : "—");

/** The whole picture: funnel, the way from a message to a meeting, what works, when replies come, what it cost. */
export function InsightsPage() {
  const { t } = useTranslation();
  const [days, setDays] = useState(30);
  const q = useQuery({ queryKey: ["insights-deep", days], queryFn: () => api.get<Deep>(`/insights/deep?days=${days}`) });
  const reports = useQuery({ queryKey: ["reports"], queryFn: () => api.get<ReportRow[]>("/reports") });
  const d = q.data;
  return (
    <div className="space-y-6 print:space-y-4">
      <PageHeader
        title={t("insights.title")}
        subtitle={t("insights.subtitle")}
        action={
          <div className="flex items-center gap-2 print:hidden">
            <div className="flex rounded-lg border border-border bg-surface p-0.5" role="tablist">
              {RANGES.map((r) => (
                <button
                  key={r}
                  role="tab"
                  aria-selected={days === r}
                  onClick={() => setDays(r)}
                  className={cn("rounded-md px-3 py-1.5 text-sm font-medium", days === r ? "bg-primary-soft text-primary" : "text-muted hover:text-text")}
                >
                  {t("insights.days", { n: r })}
                </button>
              ))}
            </div>
            <Button variant="outline" size="sm" onClick={() => window.print()}>
              <Printer /> {t("insights.print")}
            </Button>
          </div>
        }
      />
      <LatestReport rows={reports.data ?? []} />
      {q.isLoading || !d ? (
        q.isError ? <EmptyState title={t("errors.unknown")} /> : <FullPageSpinner />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile icon={UsersRound} tone="primary" label={t("insights.found")} value={fmtNumber(d.funnel.captured)} />
            <Tile icon={CircleCheck} tone="success" label={t("insights.qualified")} value={fmtNumber(d.funnel.qualified)} note={pct(d.funnel.qualified, d.funnel.captured)} />
            <Tile
              icon={MessageSquareReply}
              tone="orange"
              label={t("insights.replyRate")}
              value={pct(d.funnel.replied, d.funnel.contacted)}
              note={t("insights.ofContacted", { n: d.funnel.contacted })}
            />
            <Tile
              icon={Coins}
              tone="warning"
              label={t("insights.costPerQualified")}
              value={d.cost.per_qualified != null ? fmtUsd(d.cost.per_qualified) : "—"}
              note={t("insights.spent", { cost: fmtUsd(d.cost.total_usd) })}
            />
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title={t("insights.funnel")} subtitle={t("insights.funnelHint")} />
              <div className="p-5">
                <BarList
                  label={t("insights.funnel")}
                  items={(["captured", "qualified", "contacted", "replied", "interested", "meeting", "won"] as const).map((k) => ({
                    key: k,
                    label: t(`insights.f.${k}`),
                    value: d.funnel[k],
                  }))}
                />
              </div>
            </Card>
            <Card>
              <CardHeader title={t("insights.path")} subtitle={t("insights.pathHint")} />
              <ol className="space-y-3 p-5">
                {(["sent", "replied", "interested", "meeting"] as const).map((k, i, all) => {
                  const prev = i ? d.pathway[all[i - 1]] : null;
                  return (
                    <li key={k} className="flex items-center gap-3">
                      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary">{i + 1}</span>
                      <span className="min-w-0 flex-1 text-sm">{t(`insights.p.${k}`)}</span>
                      <span className="text-lg font-semibold tabular-nums">{fmtNumber(d.pathway[k])}</span>
                      <span className="w-14 text-right text-xs text-muted tabular-nums">{prev != null ? pct(d.pathway[k], prev) : ""}</span>
                    </li>
                  );
                })}
              </ol>
            </Card>
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title={t("insights.steps")} subtitle={t("insights.stepsHint")} />
              <SimpleTable
                head={[t("insights.step"), t("insights.sent"), t("insights.replies"), t("insights.rate")]}
                rows={d.steps.map((s) => [s.step === 0 ? t("outreach.kind.first") : t("outreach.kind.followup", { n: s.step }), s.sent, s.replied, pct(s.replied, s.sent)])}
                empty={t("insights.noSends")}
              />
            </Card>
            <Card>
              <CardHeader title={t("insights.templates")} subtitle={t("insights.templatesHint")} />
              <SimpleTable
                head={[t("insights.template"), t("insights.sent"), t("insights.replies"), t("insights.rate")]}
                rows={d.templates.map((x) => [x.template, x.sent, x.replied, pct(x.replied, x.sent)])}
                empty={t("insights.noSends")}
              />
            </Card>
          </div>
          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title={t("insights.when")} subtitle={t("insights.whenHint")} />
              <Heatmap data={d.heatmap} />
            </Card>
            <Card>
              <CardHeader title={t("insights.kinds")} />
              <div className="p-5">
                {Object.keys(d.categories).length ? (
                  <BarList
                    label={t("insights.kinds")}
                    items={Object.entries(d.categories)
                      .sort((a, b) => b[1] - a[1])
                      .map(([k, v]) => ({ key: k, label: t(`inbox.cat.${catKey(k)}`, { defaultValue: k === "unread" ? t("inbox.unread") : k }), value: v }))}
                  />
                ) : (
                  <p className="text-sm text-muted">{t("insights.noReplies")}</p>
                )}
              </div>
            </Card>
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title={t("insights.sources")} subtitle={t("insights.sourcesHint")} />
              <SimpleTable
                head={[t("insights.source"), t("insights.leads"), t("insights.qualified"), t("insights.f.contacted"), t("insights.f.replied")]}
                rows={d.sources.map((s) => [s.source ? s.source.replace(/_/g, " ") : "—", s.leads, `${s.qualified} (${pct(s.qualified, s.leads)})`, s.contacted, s.replied])}
                empty={t("insights.none")}
              />
            </Card>
            <Card>
              <CardHeader title={t("insights.cities")} subtitle={t("insights.citiesHint")} />
              <div className="p-5">
                <BarList
                  label={t("insights.cities")}
                  items={d.cities.map((c) => ({ key: c.city, label: c.city, value: c.leads, note: t("insights.qualifiedN", { n: c.qualified }), href: `/leads?q=${encodeURIComponent(c.city)}` }))}
                />
              </div>
            </Card>
          </div>
          <Card>
            <CardHeader title={t("insights.agents")} subtitle={t("insights.agentsHint")} />
            <SimpleTable
              head={[t("insights.agent"), t("insights.runs"), t("insights.errors"), t("insights.done"), t("insights.cost")]}
              rows={d.agents.map((a) => [t(`agents.${a.agent}.name`, { defaultValue: a.agent }), a.runs, a.errors, a.items, fmtUsd(a.cost_usd)])}
              empty={t("insights.noRuns")}
            />
          </Card>
        </>
      )}
    </div>
  );
}

function Tile({ icon, tone, label, value, note }: { icon: LucideIcon; tone: "primary" | "success" | "orange" | "warning"; label: string; value: string; note?: string }) {
  return (
    <Card className="flex items-start gap-3.5 p-4">
      <IconTile icon={icon} tone={tone} />
      <div className="min-w-0">
        <p className="truncate text-[13px] font-medium text-muted">{label}</p>
        <p className="mt-0.5 font-display text-[26px] leading-8 font-semibold tracking-tight tabular-nums">{value}</p>
        {note && <p className="truncate text-xs text-muted">{note}</p>}
      </div>
    </Card>
  );
}

function SimpleTable({ head, rows, empty }: { head: string[]; rows: (string | number)[][]; empty: string }) {
  if (!rows.length) return <p className="px-5 py-6 text-center text-sm text-muted">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left text-xs text-muted">
            {head.map((h, i) => (
              <th key={h} className={cn("px-5 py-2.5 font-medium", i > 0 && "text-right")}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j} className={cn("px-5 py-2.5", j > 0 && "text-right tabular-nums")}>
                  {typeof c === "number" ? fmtNumber(c) : c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Replies by weekday and hour (Dhaka time): one hue, darker = more. Every cell has its number on hover. */
function Heatmap({ data }: { data: number[][] }) {
  const { t } = useTranslation();
  const max = Math.max(0, ...data.flat());
  if (!max) return <p className="px-5 py-6 text-center text-sm text-muted">{t("insights.noReplies")}</p>;
  // Saturday first, as the week runs in Bangladesh
  const order = [5, 6, 0, 1, 2, 3, 4];
  return (
    <div className="overflow-x-auto p-5">
      <table className="border-separate border-spacing-0.5 text-[10px]" aria-label={t("insights.when")}>
        <thead>
          <tr>
            <th />
            {Array.from({ length: 24 }, (_, h) => (
              <th key={h} className="w-5 font-normal text-muted">
                {h % 3 === 0 ? h : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {order.map((di) => (
            <tr key={di}>
              <th className="pr-2 text-right font-normal text-muted">{t(`sequences.day.${DAYS[di]}`)}</th>
              {data[di].map((v, h) => (
                <td
                  key={h}
                  title={`${t(`sequences.day.${DAYS[di]}`)} ${h}:00 · ${v}`}
                  className="size-5 rounded-[3px]"
                  style={{ background: v ? `color-mix(in srgb, var(--series-1) ${20 + Math.round((v / max) * 80)}%, transparent)` : "var(--color-surface-2)" }}
                />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LatestReport({ rows }: { rows: ReportRow[] }) {
  const { t } = useTranslation();
  const r = rows[0];
  if (!r) {
    return (
      <Card className="flex flex-wrap items-center gap-3 px-5 py-4 text-sm print:hidden">
        <BarChart3 className="size-5 text-muted" />
        <span className="min-w-0 flex-1 text-muted">{t("insights.noReport")}</span>
        <Link to="/tower?agent=farhan" className="font-medium text-primary hover:underline">
          {t("insights.openFarhan")}
        </Link>
      </Card>
    );
  }
  const n = r.narrative;
  return (
    <Card>
      <CardHeader
        title={n.headline || t("insights.reportTitle")}
        subtitle={t("insights.reportBy", { from: fmtDate(r.period_start), to: fmtDate(r.period_end) })}
        action={<Badge>{t("agents.farhan.name")}</Badge>}
      />
      <div className="grid gap-5 px-5 py-4 md:grid-cols-2">
        {n.findings?.length ? (
          <ul className="list-disc space-y-1 pl-5 text-sm marker:text-muted">
            {n.findings.map((f, i) => (
              <li key={i}>{f}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted">{t("insights.numbersOnly")}</p>
        )}
        {n.suggestions?.length ? (
          <div>
            <p className="mb-1 text-xs font-semibold text-muted">{t("insights.tryNext")}</p>
            <ul className="space-y-1.5 text-sm">
              {n.suggestions.map((s, i) => (
                <li key={i}>
                  <span className="font-medium">{s.title}</span>
                  {s.why && <span className="text-muted"> · {s.why}</span>}
                </li>
              ))}
            </ul>
            <Link to="/penthouse" className="mt-2 inline-block text-xs font-medium text-primary hover:underline print:hidden">
              {t("insights.toProposals")}
            </Link>
          </div>
        ) : null}
      </div>
    </Card>
  );
}
