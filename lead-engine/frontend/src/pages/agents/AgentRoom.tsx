import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, CircleMinus, FlaskConical, Loader2, Lock, Rocket, X, XCircle } from "lucide-react";
import { Dialog as D } from "radix-ui";
import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { AgentAvatar, ModeBadge, useAgentStatusText, useQueueText } from "@/components/agents/AgentBits";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Badge, EmptyState, Spinner } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { agentState, fmtUsd, OWN_BATCH, useIntervalText, type AgentInfo, type AgentMode, type AgentRun, type AgentsData, type LogLine } from "@/lib/agents";
import { api } from "@/lib/api";
import { fmtDateTime, fmtNumber, fmtRelative, fmtTime } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const INTERVALS = [15, 30, 60, 120, 360, 720, 1440, 10080];
const MODES: AgentMode[] = ["off", "dry_run", "live"];
/** Agents that take leads in batches ("leads per run"). */
const BATCHED = ["tanvir", "mithila", "arif", "sadia", "imran", "nusrat"];

/** One agent's room: what it does, its switch, its schedule, today's numbers and its last runs. */
export function AgentRoom({ code, data, onClose }: { code: string | null; data: AgentsData; onClose: () => void }) {
  const { t } = useTranslation();
  const agent = data.agents.find((a) => a.code === code) ?? null;
  return (
    <D.Root open={!!code} onOpenChange={(o) => !o && onClose()}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[1px]" />
        <D.Content className="fixed inset-y-0 right-0 z-50 flex w-full max-w-xl flex-col border-l border-border bg-surface shadow-card focus:outline-none">
          {agent ? (
            <RoomBody agent={agent} data={data} />
          ) : (
            <>
              <D.Title className="sr-only">{t("tower.title")}</D.Title>
              <D.Description className="sr-only">{t("tower.subtitle")}</D.Description>
              <div className="flex justify-end p-3">
                <D.Close className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text" aria-label={t("common.close")}>
                  <X className="size-5" />
                </D.Close>
              </div>
              <EmptyState title={t("errors.not_found")} />
            </>
          )}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

function useRunStarted() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  return () => {
    toast(t("room.started"));
    for (const k of ["agents", "agent-runs", "activity"]) void qc.invalidateQueries({ queryKey: [k] });
  };
}

function RoomBody({ agent: a, data }: { agent: AgentInfo; data: AgentsData }) {
  const { t } = useTranslation();
  const can = usePerm();
  const status = useAgentStatusText();
  const queue = useQueueText();
  const every = useIntervalText();
  const state = agentState(a, data.halted);
  const name = t(`agents.${a.code}.name`);
  const q = a.implemented ? queue(a) : null;

  return (
    <>
      <div className="border-b border-border px-5 pt-4 pb-4">
        <div className="flex items-start gap-3">
          <AgentAvatar code={a.code} className="size-11 text-base" />
          <div className="min-w-0 flex-1">
            <D.Title className="text-lg leading-snug font-semibold">{t("room.title", { name })}</D.Title>
            <D.Description className="mt-0.5 text-sm text-muted">
              {t(`agents.${a.code}.role`)} · {t("common.floor", { defaultValue: "Floor" })} {t(`agents.${a.code}.floor`)}
            </D.Description>
          </div>
          <D.Close className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text" aria-label={t("common.close")}>
            <X className="size-5" />
          </D.Close>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <ModeBadge agent={a} />
          <span className={cn("flex items-center gap-1.5", state === "error" ? "text-danger" : state === "running" ? "text-live" : "text-muted")}>
            {state === "running" && <Loader2 className="size-3.5 animate-spin" />}
            {status(a, data.halted)}
          </span>
          {q && <Badge>{q}</Badge>}
        </div>
      </div>

      <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
        <p className="text-sm leading-relaxed text-muted">{t(`agents.${a.code}.desc`)}</p>

        {!a.implemented ? (
          <p className="rounded-xl border border-dashed border-border px-4 py-6 text-center text-sm text-muted">
            {t("room.soon", { name, n: a.phase })}
          </p>
        ) : (
          <>
            {can("agents.control") ? (
              <Control agent={a} halted={data.halted} />
            ) : (
              <p className="flex items-start gap-2 rounded-xl bg-surface-2 px-4 py-3 text-sm text-muted">
                <Lock className="mt-0.5 size-4 shrink-0" /> {t("room.readOnly")}
              </p>
            )}
            {can("agents.configure") && <Settings key={`${a.code}-${a.interval_minutes}-${a.batch_size}`} agent={a} batchDefault={data.batch_default} />}

            <section>
              <h3 className="mb-2 text-sm font-semibold">{t("room.stats")}</h3>
              <dl className="grid grid-cols-3 gap-2">
                <Stat label={t("room.runsToday")} value={fmtNumber(a.today.runs)} />
                <Stat label={t("room.doneToday")} value={fmtNumber(a.today.items)} />
                <Stat label={t("room.costToday")} value={fmtUsd(a.today.cost_usd)} />
              </dl>
              <ul className="mt-3 space-y-1 text-xs text-muted">
                <li>{t("agent.every", { interval: every(a.interval_minutes) })}</li>
                <li>{a.last_run_at ? t("agent.lastRun", { when: fmtRelative(a.last_run_at) }) : t("room.never")}</li>
                {a.mode !== "off" && a.next_run_at && <li>{t("agent.nextRun", { when: fmtRelative(a.next_run_at) })}</li>}
                {a.model && (
                  <li>
                    {t("agent.model")}: <span className="font-mono text-text">{a.model}</span>
                  </li>
                )}
                <li>{a.paid.length ? t("room.paidList", { list: a.paid.map((p) => t(`agent.paid.${p}`)).join(", ") }) : t("room.paidNone")}</li>
              </ul>
            </section>

            <Runs agent={a} />
          </>
        )}
      </div>
    </>
  );
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-xl border border-border px-3 py-2.5">
      <dt className="truncate text-[11px] text-muted">{label}</dt>
      <dd className="mt-0.5 text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Control({ agent: a, halted }: { agent: AgentInfo; halted: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const started = useRunStarted();
  const every = useIntervalText();
  const [confirmEl, ask] = useConfirm();
  const name = t(`agents.${a.code}.name`);
  const paid = a.paid.map((p) => t(`agent.paid.${p}`)).join(", ");

  const setMode = useMutation({
    mutationFn: (mode: AgentMode) => api.patch<AgentsData>(`/agents/${a.code}`, { mode }),
    onSuccess: (res) => {
      qc.setQueryData(["agents"], res);
      toast(t("room.saved"));
    },
    onError: toastError,
  });
  const run = useMutation({
    mutationFn: (mode: "dry_run" | "live") => api.post(`/agents/${a.code}/run`, { mode }),
    onSuccess: started,
    onError: toastError,
  });

  const choose = (mode: AgentMode) => {
    if (mode === a.mode) return;
    if (mode === "live") {
      const interval = every(a.interval_minutes);
      ask(
        a.sends
          ? t("room.goLiveConfirmSends", { name, interval })
          : paid
            ? t("room.goLiveConfirm", { name, interval, paid })
            : t("room.goLiveConfirmFree", { name, interval }),
        () => setMode.mutateAsync("live"),
      );
    } else {
      setMode.mutate(mode);
    }
  };

  return (
    <section>
      {confirmEl}
      <h3 className="mb-2 text-sm font-semibold">{t("room.control")}</h3>
      <div role="radiogroup" aria-label={t("room.mode")} className="grid grid-cols-3 gap-1 rounded-xl bg-surface-2 p-1">
        {MODES.map((m) => {
          const on = a.mode === m;
          return (
            <button
              key={m}
              type="button"
              role="radio"
              aria-checked={on}
              disabled={setMode.isPending}
              onClick={() => choose(m)}
              className={cn(
                "rounded-lg px-3 py-2 text-sm font-medium transition-colors disabled:opacity-60",
                on
                  ? m === "live"
                    ? "bg-success text-white shadow-sm"
                    : m === "dry_run"
                      ? "bg-primary text-primary-fg shadow-sm"
                      : "bg-surface text-text shadow-sm"
                  : "text-muted hover:text-text",
              )}
            >
              {t(`agent.mode.${m}`)}
            </button>
          );
        })}
      </div>
      <p className="mt-2 text-xs leading-relaxed text-muted">
        {t(`agent.modeHelp.${a.mode}`)}
        {a.mode === "live" && (paid ? ` ${paid}.` : ` ${t("room.paidNone")}`)}
      </p>
      {halted && <p className="mt-2 rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">{t("room.haltedLive")}</p>}

      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => run.mutate("dry_run")} loading={run.isPending && run.variables === "dry_run"} disabled={a.running}>
          <FlaskConical /> {t("room.runDry")}
        </Button>
        <Button
          variant="outline"
          disabled={a.running || halted}
          loading={run.isPending && run.variables === "live"}
          onClick={() =>
            ask(
              a.sends ? t("room.liveConfirmSends", { name }) : paid ? t("room.liveConfirm", { name, paid }) : t("room.liveConfirmFree", { name }),
              () => run.mutateAsync("live"),
            )
          }
        >
          <Rocket /> {t("room.runLive")}
        </Button>
      </div>
    </section>
  );
}

function Settings({ agent: a, batchDefault }: { agent: AgentInfo; batchDefault: number }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const every = useIntervalText();
  const [interval, setEvery] = useState(a.interval_minutes);
  const [batch, setBatch] = useState(a.batch_size != null ? String(a.batch_size) : "");
  const batched = BATCHED.includes(a.code);
  const options = INTERVALS.includes(a.interval_minutes) ? INTERVALS : [...INTERVALS, a.interval_minutes].sort((x, y) => x - y);
  const batchNum = batch === "" ? null : Number(batch);
  const batchBad = batchNum != null && (!Number.isInteger(batchNum) || batchNum < 1 || batchNum > 100);
  const dirty = interval !== a.interval_minutes || (batched && batchNum !== a.batch_size && batch !== "");

  const save = useMutation({
    mutationFn: () =>
      api.patch<AgentsData>(`/agents/${a.code}`, {
        interval_minutes: interval,
        ...(batched && batchNum != null ? { batch_size: batchNum } : {}),
      }),
    onSuccess: (res) => {
      qc.setQueryData(["agents"], res);
      toast(t("room.saved"));
    },
    onError: toastError,
  });

  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold">{t("room.settings")}</h3>
      <form
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!batchBad && dirty) save.mutate();
        }}
      >
        <Field label={t("room.interval")}>
          {(id) => (
            <Select id={id} value={interval} onChange={(e) => setEvery(Number(e.target.value))}>
              {options.map((m) => (
                <option key={m} value={m}>
                  {every(m)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {batched && (
          <Field
            label={t(`room.batchLabel.${a.code}`, { defaultValue: t("room.batch") })}
            hint={t("room.batchHelp", { n: OWN_BATCH[a.code] ?? batchDefault })}
            error={batchBad ? t("room.batchBad") : undefined}
          >
            {(id) => (
              <Input
                id={id}
                type="number"
                inputMode="numeric"
                min={1}
                max={100}
                placeholder={String(batchDefault)}
                value={batch}
                aria-invalid={batchBad}
                onChange={(e) => setBatch(e.target.value)}
              />
            )}
          </Field>
        )}
        <div className="sm:col-span-2">
          <Button type="submit" size="sm" disabled={!dirty || batchBad} loading={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </section>
  );
}

// ---------------------------------------------------------------- runs

function Runs({ agent: a }: { agent: AgentInfo }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({
    queryKey: ["agent-runs", a.code],
    queryFn: () => api.get<AgentRun[]>(`/agents/${a.code}/runs?limit=10`),
    refetchInterval: a.running ? 2_500 : 10_000,
  });
  const runs = q.data ?? [];
  // A run started by hand opens by itself, so its plan shows as soon as it is ready.
  const newest = runs[0]?.id;
  useEffect(() => {
    if (newest && runs[0]?.status === "running") setOpen(newest);
  }, [newest]);

  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold">{t("room.runs")}</h3>
      {q.isLoading ? (
        <Spinner />
      ) : !runs.length ? (
        <p className="text-sm text-muted">{t("room.noRuns")}</p>
      ) : (
        <ul className="space-y-2">
          {runs.map((r) => (
            <RunRow key={r.id} run={r} open={open === r.id} onToggle={() => setOpen(open === r.id ? null : r.id)} />
          ))}
        </ul>
      )}
    </section>
  );
}

const RUN_ICON = {
  ok: <CheckCircle2 className="size-4 text-success" />,
  error: <XCircle className="size-4 text-danger" />,
  skipped: <CircleMinus className="size-4 text-muted" />,
  running: <Loader2 className="size-4 animate-spin text-live" />,
} as Record<string, ReactNode>;

function RunRow({ run: r, open, onToggle }: { run: AgentRun; open: boolean; onToggle: () => void }) {
  const { t } = useTranslation();
  return (
    <li className="rounded-xl border border-border">
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-surface-2">
        <span className="mt-0.5">{RUN_ICON[r.status] ?? RUN_ICON.skipped}</span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-medium">
            {t(`tower.run.${r.status}`, { defaultValue: r.status })}
            {r.mode === "dry_run" ? <Badge tone="primary">{t("agent.mode.dry_run")}</Badge> : <Badge tone="success">{t("agent.mode.live")}</Badge>}
            <span className="text-xs font-normal text-muted">
              {t(`room.trigger.${r.trigger}`, { defaultValue: r.trigger })} · <time title={fmtDateTime(r.started_at)}>{fmtRelative(r.started_at)}</time>
            </span>
          </span>
          {r.summary && <span className={cn("mt-0.5 block text-xs leading-relaxed text-muted", !open && "line-clamp-2")}>{r.summary}</span>}
          {r.error && <span className="mt-0.5 block text-xs break-words text-danger">{r.error}</span>}
        </span>
        <span className="shrink-0 text-right text-[11px] leading-5 text-muted tabular-nums">
          {t("room.items", { n: r.items_out })}
          {r.cost_usd > 0 && <span className="block">{fmtUsd(r.cost_usd)}</span>}
        </span>
        <ChevronDown className={cn("mt-0.5 size-4 shrink-0 text-muted transition-transform", open && "rotate-180")} />
      </button>
      {open && <RunDetails id={r.id} running={r.status === "running"} />}
    </li>
  );
}

function RunDetails({ id, running }: { id: number; running: boolean }) {
  const { t } = useTranslation();
  const can = usePerm();
  const q = useQuery({
    queryKey: ["agent-run", id],
    queryFn: () => api.get<AgentRun>(`/agent-runs/${id}`),
    refetchInterval: running ? 2_000 : false,
  });
  if (!can("agents.control")) return null;
  if (!q.data) return <div className="border-t border-border px-3 py-3">{q.isError ? t("errors.unknown") : <Spinner className="size-4" />}</div>;
  const plan = q.data.plan ?? {};
  const log = q.data.log ?? [];
  return (
    <div className="space-y-3 border-t border-border px-3 py-3">
      {Object.keys(plan).length > 0 && (
        <div>
          <h4 className="mb-1.5 text-[13px] font-semibold text-muted">{t("room.plan")}</h4>
          <PlanView plan={plan} />
        </div>
      )}
      {log.length > 0 && (
        <div>
          <h4 className="mb-1.5 text-[13px] font-semibold text-muted">{t("room.log")}</h4>
          <LogView lines={log} />
        </div>
      )}
    </div>
  );
}

/** Plan values that are US dollars. */
const MONEY = new Set([
  "estimate_usd",
  "allowance",
  "monthly",
  "used",
  "pages_budget",
  "openrouter_credit",
  "apify_used",
  "apify_limit",
  "ai_spent_today",
  "ai_budget",
]);
/** Internal ids the plan keeps for the run itself. */
const HIDDEN = new Set(["maps", "fbs", "maps_body", "fbs_body"]);

function empty(v: unknown) {
  return v == null || v === "" || (Array.isArray(v) && v.length === 0) || (typeof v === "object" && !Array.isArray(v) && Object.keys(v as object).length === 0);
}

function PlanView({ plan }: { plan: Record<string, unknown> }) {
  const { t } = useTranslation();
  const entries = Object.entries(plan).filter(([k, v]) => !HIDDEN.has(k) && !empty(v));
  return (
    <dl className="space-y-2 text-sm">
      {entries.map(([k, v]) => (
        <div key={k} className="grid gap-1 sm:grid-cols-[9.5rem_1fr]">
          <dt className="text-xs text-muted">{t(`room.planKeys.${k}`, { defaultValue: k.replace(/_/g, " ") })}</dt>
          <dd className="min-w-0 break-words">
            <PlanValue k={k} v={v} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function PlanValue({ k, v }: { k: string; v: unknown }) {
  const { t } = useTranslation();
  if (typeof v === "number") return <span className="tabular-nums">{MONEY.has(k) ? fmtUsd(v) : fmtNumber(v)}</span>;
  if (typeof v === "string" || typeof v === "boolean") return <span className={cn(k === "model" || k === "fallback" ? "font-mono text-xs" : "")}>{String(v)}</span>;
  if (Array.isArray(v)) {
    const shown = v.slice(0, 12);
    const more = v.length - shown.length;
    if (shown.every((x) => typeof x === "string" || typeof x === "number")) {
      return (
        <span className="flex flex-wrap gap-1">
          {shown.map((x, i) => (
            <span key={i} className="rounded-md bg-surface-2 px-1.5 py-0.5 text-xs">
              {String(x)}
            </span>
          ))}
          {more > 0 && <span className="px-1 text-xs text-muted">+{more}</span>}
        </span>
      );
    }
    return (
      <ul className="space-y-1">
        {shown.map((x, i) => {
          const o = (x ?? {}) as Record<string, unknown>;
          if (typeof o.title === "string") {
            return (
              <li key={i} className="flex items-start gap-1.5 text-xs">
                <Badge tone={o.level === "critical" ? "danger" : "warning"}>{t(`tower.level.${String(o.level)}`, { defaultValue: String(o.level ?? "") })}</Badge>
                <span>{o.title}</span>
              </li>
            );
          }
          const label = String(o.name ?? o.title ?? o.id ?? JSON.stringify(o));
          return (
            <li key={i} className="text-xs">
              {typeof o.id === "number" ? (
                <Link to={`/leads?lead=${o.id}`} className="text-primary hover:underline">
                  {label}
                </Link>
              ) : (
                label
              )}
              {typeof o.website === "string" && o.website && <span className="ml-1.5 text-muted">{o.website}</span>}
            </li>
          );
        })}
        {more > 0 && <li className="text-xs text-muted">+{more}</li>}
      </ul>
    );
  }
  if (v && typeof v === "object") {
    return (
      <span className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
        {Object.entries(v as Record<string, unknown>).map(([kk, vv]) => (
          <span key={kk}>
            <span className="text-muted">{kk}</span>{" "}
            <span className="tabular-nums">{typeof vv === "number" ? (k === "caps" ? fmtUsd(vv) : fmtNumber(vv)) : String(vv)}</span>
          </span>
        ))}
      </span>
    );
  }
  return null;
}

function LogView({ lines }: { lines: LogLine[] }) {
  return (
    <ol className="max-h-72 space-y-0.5 overflow-y-auto rounded-lg bg-surface-2 p-2.5 font-mono text-[11.5px] leading-relaxed">
      {lines.map((l, i) => (
        <li key={i} className="flex gap-2">
          <span className="shrink-0 text-muted">{fmtTime(l.t)}</span>
          <span className={cn("min-w-0 break-words", l.level === "error" ? "text-danger" : l.level === "warning" ? "text-warning" : "text-text")}>{l.msg}</span>
        </li>
      ))}
    </ol>
  );
}
