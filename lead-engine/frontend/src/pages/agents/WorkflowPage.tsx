import { ArrowRight, ChevronRight, Lightbulb, PhoneCall, Repeat, ShieldCheck, UsersRound } from "lucide-react";
import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { AgentAvatar, ModeBadge } from "@/components/agents/AgentBits";
import { Card, CardHeader, EmptyState, FullPageSpinner, PageHeader } from "@/components/ui/misc";
import { fmtUsd, OWN_BATCH, useAgents, useIntervalText, type AgentInfo, type AgentsData } from "@/lib/agents";
import { fmtNumber } from "@/lib/format";
import { STAGE_DOT } from "@/lib/leads";
import type { Stage } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Step {
  key: string;
  agent?: AgentInfo; // none: people do this step
  count: number;
  href: string;
}

const PARKED_STAGES: Stage[] = ["needs_check", "nurture", "cold", "lost"];
const BATCHED = ["tanvir", "mithila", "sadia", "imran", "nusrat"];

function steps(d: AgentsData): Step[] {
  const by = Object.fromEntries(d.agents.map((a) => [a.code, a]));
  const s = (k: string) => d.stages[k] ?? 0;
  return [
    { key: "find", agent: by.rafi, count: by.rafi?.queue ?? 0, href: "/sources" },
    { key: "research", agent: by.tanvir, count: by.tanvir?.queue ?? 0, href: "/leads?stage=new" },
    { key: "score", agent: by.mithila, count: by.mithila?.queue ?? 0, href: "/leads?stage=new" },
    { key: "write", agent: by.sadia, count: by.sadia?.queue ?? s("qualified"), href: "/leads?stage=qualified" },
    { key: "approve", count: s("approval"), href: "/approvals" },
    { key: "send", agent: by.imran, count: by.imran?.queue ?? s("contacted"), href: "/sequences" },
    { key: "reply", agent: by.nusrat, count: by.nusrat?.queue ?? s("replied") + s("meeting"), href: "/inbox" },
  ];
}

/** The schedule line ("Every 30 min · 10 per run") and the unit under the count. */
function useStepText(batchDefault: number) {
  const { t } = useTranslation();
  const every = useIntervalText();
  return (step: Step) => {
    const a = step.agent;
    const meta: string[] = [];
    if (a?.implemented) {
      meta.push(t("agent.every", { interval: every(a.interval_minutes) }));
      if (BATCHED.includes(a.code)) meta.push(t("workflow.perRun", { n: a.batch_size ?? OWN_BATCH[a.code] ?? batchDefault }));
    }
    return { meta: meta.join(" · "), unit: t(`workflow.unit.${step.key}`, { count: step.count }) };
  };
}

/** The whole pipeline on one page: each step, who works it, what waits there, and the rules of the loop. */
export function WorkflowPage() {
  const { t } = useTranslation();
  const q = useAgents();
  if (q.isLoading || !q.data) return q.isError ? <EmptyState title={t("errors.unknown")} /> : <FullPageSpinner />;
  const data = q.data;
  const list = steps(data);
  const sentinel = data.agents.find((a) => a.code === "sentinel");
  const arif = data.agents.find((a) => a.code === "arif");
  const rakib = data.agents.find((a) => a.code === "rakib");

  return (
    <div className="space-y-6">
      <PageHeader title={t("workflow.title")} subtitle={t("workflow.subtitle")} />

      {/* very wide screens: the steps side by side, left to right */}
      <ol className="hidden items-stretch gap-2 2xl:flex">
        {list.map((step, i) => (
          <Fragment key={step.key}>
            {i > 0 && (
              <li aria-hidden className="flex shrink-0 items-center text-muted">
                <ChevronRight className="size-5" />
              </li>
            )}
            <li className="min-w-0 flex-1">
              <StepCard n={i + 1} step={step} batchDefault={data.batch_default} />
            </li>
          </Fragment>
        ))}
      </ol>
      {/* everywhere else: top to bottom, one row per step */}
      <ol className="2xl:hidden">
        {list.map((step, i) => (
          <StepRow key={step.key} n={i + 1} step={step} last={i === list.length - 1} batchDefault={data.batch_default} />
        ))}
      </ol>

      <div className="grid gap-3 lg:grid-cols-3">
        {[arif, rakib, sentinel].map(
          (a) =>
            a && (
              <Link
                key={a.code}
                to={`/tower?agent=${a.code}`}
                className="flex flex-col gap-3 rounded-panel border border-border bg-surface p-4 shadow-card transition-colors hover:border-primary/40"
              >
                <span className="flex items-center gap-3">
                  <AgentAvatar code={a.code} />
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5 text-sm font-semibold">
                      {a.code === "sentinel" ? (
                        <ShieldCheck className="size-4 shrink-0 text-muted" />
                      ) : a.code === "rakib" ? (
                        <PhoneCall className="size-4 shrink-0 text-muted" />
                      ) : (
                        <Lightbulb className="size-4 shrink-0 text-muted" />
                      )}
                      <span className="truncate">{t(`agents.${a.code}.name`)}</span>
                    </span>
                    <span className="block truncate text-xs text-muted">{t(`workflow.helper.${a.code}`)}</span>
                  </span>
                  <ModeBadge agent={a} />
                </span>
                <span className="block text-[13px] leading-5 text-muted">{t(`agents.${a.code}.desc`)}</span>
                {a.queue ? (
                  <span className={cn("mt-auto text-xs font-semibold", a.code === "sentinel" ? "text-warning" : "text-text")}>
                    {t(`agent.queue.${a.code}`, { n: a.queue, count: a.queue })}
                  </span>
                ) : null}
              </Link>
            ),
        )}
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title={t("workflow.parked")} />
          <ul className="grid grid-cols-2 gap-2 p-4">
            {PARKED_STAGES.map((s) => (
              <li key={s}>
                <Link to={`/leads?stage=${s}`} className="flex items-center gap-2 rounded-xl border border-border px-3 py-2.5 text-sm hover:bg-surface-2">
                  <span className={cn("size-2 rounded-full", STAGE_DOT[s])} aria-hidden />
                  <span className="min-w-0 flex-1 truncate">{t(`stages.${s}`)}</span>
                  <span className="font-semibold tabular-nums">{fmtNumber(data.stages[s] ?? 0)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <Repeat className="size-4 text-muted" /> {t("workflow.rules")}
              </span>
            }
          />
          <ol className="list-decimal space-y-2 py-4 pr-5 pl-10 text-sm leading-relaxed text-muted marker:text-xs marker:font-semibold">
            <li>{t("workflow.rule1")}</li>
            <li>{t("workflow.rule2")}</li>
            <li>{t("workflow.rule3", { days: data.repeat_days })}</li>
            <li>{t("workflow.rule4", { budget: fmtUsd(data.ai_budget_usd) })}</li>
          </ol>
        </Card>
      </div>
    </div>
  );
}

function Who({ agent, compact }: { agent?: AgentInfo; compact?: boolean }) {
  const { t } = useTranslation();
  const later = agent ? !agent.implemented : false;
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      {agent ? (
        <AgentAvatar code={agent.code} className={cn("size-8 text-xs", later && "opacity-60 grayscale-[0.5]")} />
      ) : (
        <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-surface-2 text-muted">
          <UsersRound className="size-4" />
        </span>
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{agent ? t(`agents.${agent.code}.name`) : t("workflow.people")}</span>
        {agent && !compact && <span className="block truncate text-[11px] text-muted">{t(`agents.${agent.code}.role`)}</span>}
      </span>
    </div>
  );
}

function OpenAgent({ agent }: { agent?: AgentInfo }) {
  const { t } = useTranslation();
  if (!agent) return null;
  return (
    <Link to={`/tower?agent=${agent.code}`} className="inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap text-primary hover:underline">
      {t("workflow.edit")} <ArrowRight className="size-3" />
    </Link>
  );
}

function StepCard({ n, step, batchDefault }: { n: number; step: Step; batchDefault: number }) {
  const { t } = useTranslation();
  const text = useStepText(batchDefault)(step);
  const a = step.agent;
  return (
    <div
      className={cn(
        "flex h-full flex-col rounded-2xl border bg-surface p-4 shadow-card",
        a && !a.implemented ? "border-dashed border-border" : "border-border",
        a?.running && "border-live/50 ring-2 ring-live/20",
      )}
    >
      <p className="text-[12px] font-semibold text-muted">
        {n}. {t(`workflow.${step.key}`)}
      </p>
      <div className="mt-3">
        <Who agent={a} compact />
      </div>
      {a && (
        <div className="mt-2">
          <ModeBadge agent={a} />
        </div>
      )}
      <Link to={step.href} className="group mt-4 block">
        <span className="block text-2xl font-semibold tabular-nums group-hover:text-primary">{fmtNumber(step.count)}</span>
        <span className="block text-xs text-muted">{text.unit}</span>
      </Link>
      <div className="mt-auto space-y-1.5 pt-3">
        {text.meta && <p className="text-[11px] text-muted">{text.meta}</p>}
        <OpenAgent agent={a} />
      </div>
    </div>
  );
}

function StepRow({ n, step, last, batchDefault }: { n: number; step: Step; last: boolean; batchDefault: number }) {
  const { t } = useTranslation();
  const text = useStepText(batchDefault)(step);
  const a = step.agent;
  return (
    <li className="flex gap-3 sm:gap-4">
      {/* the rail: step number and the line down to the next step */}
      <div className="flex flex-col items-center" aria-hidden>
        <span
          className={cn(
            "grid size-8 shrink-0 place-items-center rounded-full border text-xs font-semibold",
            a?.running ? "border-live bg-live-soft text-live" : "border-border bg-surface text-muted",
          )}
        >
          {n}
        </span>
        {!last && <span className="w-px flex-1 bg-border" />}
      </div>
      <div
        className={cn(
          "mb-3 min-w-0 flex-1 rounded-2xl border bg-surface px-4 py-3 shadow-card",
          a && !a.implemented ? "border-dashed border-border" : "border-border",
          a?.running && "border-live/50 ring-2 ring-live/20",
        )}
      >
        <div className="grid items-center gap-x-6 gap-y-3 sm:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_minmax(0,1fr)]">
          <div className="min-w-0">
            <p className="mb-2 text-[12px] font-semibold text-muted">{t(`workflow.${step.key}`)}</p>
            <div className="flex items-center gap-3">
              <div className="min-w-0 flex-1">
                <Who agent={a} />
              </div>
              {a && <ModeBadge agent={a} />}
            </div>
          </div>
          <Link to={step.href} className="group flex items-baseline gap-2">
            <span className="text-2xl font-semibold tabular-nums group-hover:text-primary">{fmtNumber(step.count)}</span>
            <span className="text-xs text-muted">{text.unit}</span>
          </Link>
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 sm:block sm:space-y-1 sm:text-right">
            {text.meta && <p className="text-xs text-muted">{text.meta}</p>}
            <OpenAgent agent={a} />
          </div>
        </div>
      </div>
    </li>
  );
}
