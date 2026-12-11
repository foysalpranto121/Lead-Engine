import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, FlaskConical, Pin, PinOff, Search } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { AgentAvatar } from "@/components/agents/AgentBits";
import { BarList } from "@/components/charts/BarList";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/overlays";
import { fmtUsd, MODEL_GROUPS, PROFILES, TASK_AGENT, type CatalogModel, type ModelGroup, type ModelsState, type Profile } from "@/lib/agents";
import { api } from "@/lib/api";
import { fmtNumber } from "@/lib/format";
import { useToastError } from "@/lib/hooks";
import { cn } from "@/lib/utils";

type Target = ModelGroup | "fallback";

/** "anthropic/claude-haiku-5.5" -> "claude-haiku-5.5" */
const short = (id: string) => id.split("/").pop() ?? id;

/** USD per million tokens, without needless zeros: 4, 0.10, 0.025. */
function price(n: number) {
  const v = Math.round(n * 1000) / 1000; // 0.09999999 from the per-token price is 0.1
  if (v === 0) return "0";
  if (v < 0.1) return v.toFixed(3).replace(/0+$/, "");
  return v.toFixed(2).replace(/\.00$/, "");
}

function useSaveModels() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  return useMutation({
    mutationFn: (body: Partial<Record<Target | "profile", string>> & { daily_budget_usd?: number }) => api.put<ModelsState>("/models", body),
    onSuccess: (res) => {
      qc.setQueryData(["models"], res);
      void qc.invalidateQueries({ queryKey: ["agents"] });
      toast(t("room.saved"));
    },
    onError: toastError,
  });
}

function useCatalog(enabled: boolean) {
  return useQuery({
    queryKey: ["model-catalog"],
    queryFn: () => api.get<CatalogModel[]>("/models/catalog"),
    enabled,
    staleTime: 3_600_000,
  });
}

/** Which model does which job, the fallback, the daily budget and what AI cost this week. */
export function ModelsPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelsState>("/models") });
  const [picking, setPicking] = useState<Target | null>(null);
  if (q.isLoading || !q.data) return q.isError ? <EmptyState title={t("errors.unknown")} /> : <FullPageSpinner />;
  const m = q.data;

  return (
    <div className="space-y-6">
      <PageHeader title={t("models.title")} subtitle={t("models.subtitle")} />
      <Profiles state={m} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Groups state={m} onPick={setPicking} />
        <Budget state={m} />
      </div>
      <Week state={m} />
      <p className="flex items-center gap-2 text-sm text-muted">
        <FlaskConical className="size-4" /> {t("models.lab")}
      </p>
      <ModelPicker target={picking} state={m} onClose={() => setPicking(null)} />
    </div>
  );
}

function Profiles({ state }: { state: ModelsState }) {
  const { t } = useTranslation();
  const save = useSaveModels();
  return (
    <section aria-label={t("models.profile")} className="grid gap-4 md:grid-cols-3">
      {PROFILES.map((p: Profile) => {
        const on = state.profile === p;
        return (
          <div
            key={p}
            className={cn(
              "flex flex-col rounded-2xl border bg-surface p-5 shadow-card",
              on ? "border-primary ring-2 ring-primary/20" : "border-border",
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold">{t(`models.profiles.${p}.name`)}</h2>
              {on && (
                <Badge tone="primary">
                  <Check className="size-3" /> {t("models.current")}
                </Badge>
              )}
            </div>
            <p className="mt-1 text-sm text-muted">{t(`models.profiles.${p}.note`)}</p>
            <dl className="mt-4 space-y-1.5 text-xs">
              {MODEL_GROUPS.map((g) => (
                <div key={g} className="flex items-baseline justify-between gap-3">
                  <dt className="text-muted">{t(`models.groups.${g}`)}</dt>
                  <dd className="truncate font-mono">{short(state.profiles[p][g])}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-auto pt-4">
              {!on && (
                <Button variant="outline" size="sm" loading={save.isPending && save.variables?.profile === p} onClick={() => save.mutate({ profile: p })}>
                  {t("models.use")}
                </Button>
              )}
            </div>
          </div>
        );
      })}
    </section>
  );
}

function PriceLine({ model, state }: { model: string; state: ModelsState }) {
  const { t } = useTranslation();
  const catalog = useCatalog(false).data;
  const known = state.prices[model];
  const live = catalog?.find((c) => c.id === model);
  const p = live ? { input: live.prompt, output: live.completion } : known;
  if (!p) return <span className="text-xs text-muted">{t("models.unknownPrice")}</span>;
  return <span className="text-xs text-muted">{t("models.price", { input: price(p.input), output: price(p.output) })}</span>;
}

function Groups({ state, onPick }: { state: ModelsState; onPick: (t: Target) => void }) {
  const { t } = useTranslation();
  const save = useSaveModels();
  return (
    <Card>
      <CardHeader title={t("models.jobs")} />
      <ul className="divide-y divide-border">
        {MODEL_GROUPS.map((g) => {
          const info = state.groups[g];
          const agents = [...new Set(info.tasks.map((task) => TASK_AGENT[task]).filter(Boolean))];
          return (
            <li key={g} className="px-5 py-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-sm font-semibold">{t(`models.groups.${g}`)}</p>
                  <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    {agents.map((a) => (
                      <span key={a} className="inline-flex items-center gap-1 rounded-full bg-surface-2 py-0.5 pr-2 pl-0.5">
                        <AgentAvatar code={a} className="size-4 rounded-full text-[9px] shadow-none" />
                        {t(`agents.${a}.name`)}
                      </span>
                    ))}
                  </p>
                </div>
                <div className="flex gap-1.5">
                  <Button variant="outline" size="sm" onClick={() => onPick(g)}>
                    <Pin /> {t("models.pin")}
                  </Button>
                  {info.pinned && (
                    <Button variant="ghost" size="sm" loading={save.isPending && save.variables?.[g] === ""} onClick={() => save.mutate({ [g]: "" })}>
                      <PinOff /> {t("models.unpin")}
                    </Button>
                  )}
                </div>
              </div>
              <p className="mt-3 flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm break-all">{info.model}</span>
                <Badge tone={info.pinned ? "warning" : "neutral"}>{info.pinned ? t("models.pinned") : t("models.fromProfile")}</Badge>
              </p>
              <PriceLine model={info.model} state={state} />
            </li>
          );
        })}
        <li className="px-5 py-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="text-sm font-semibold">{t("models.fallback")}</p>
              <p className="mt-0.5 text-xs text-muted">{t("models.fallbackHelp")}</p>
            </div>
            <Button variant="outline" size="sm" onClick={() => onPick("fallback")}>
              {t("models.change")}
            </Button>
          </div>
          <p className="mt-3 font-mono text-sm break-all">{state.fallback}</p>
          <PriceLine model={state.fallback} state={state} />
        </li>
      </ul>
    </Card>
  );
}

function Budget({ state }: { state: ModelsState }) {
  const { t } = useTranslation();
  const save = useSaveModels();
  const [value, setValue] = useState(String(state.daily_budget_usd));
  const n = Number(value);
  const bad = value.trim() === "" || !Number.isFinite(n) || n < 0 || n > 1000;
  const pct = state.daily_budget_usd > 0 ? Math.min(100, (state.spent_today_usd / state.daily_budget_usd) * 100) : 0;
  return (
    <Card className="self-start">
      <CardHeader title={t("models.limit")} />
      <form
        className="space-y-4 px-5 py-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!bad) save.mutate({ daily_budget_usd: n });
        }}
      >
        <Field label={t("models.budget")} hint={t("models.budgetHelp")} error={bad ? t("models.budgetBad") : undefined}>
          {(id) => <Input id={id} type="number" step="0.5" min={0} max={1000} value={value} aria-invalid={bad} onChange={(e) => setValue(e.target.value)} />}
        </Field>
        <div>
          <p className="text-sm">{t("models.spentToday", { spent: fmtUsd(state.spent_today_usd) })}</p>
          <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-surface-2" aria-hidden>
            <div className={cn("h-full rounded-full", pct >= 100 ? "bg-danger" : pct >= 80 ? "bg-warning" : "bg-primary")} style={{ width: `${pct}%` }} />
          </div>
        </div>
        <Button type="submit" size="sm" disabled={bad || n === state.daily_budget_usd} loading={save.isPending && save.variables?.daily_budget_usd != null}>
          {t("common.save")}
        </Button>
      </form>
    </Card>
  );
}

function Tile({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-2xl border border-border bg-surface px-4 py-3.5 shadow-card">
      <p className="truncate text-xs font-medium text-muted">{label}</p>
      <p className="mt-1 text-xl font-semibold tabular-nums">{value}</p>
    </div>
  );
}

function Week({ state }: { state: ModelsState }) {
  const { t } = useTranslation();
  const w = state.week;
  const perLead = w.leads_scored ? w.cost_usd / w.leads_scored : null;
  return (
    <section className="space-y-4">
      <h2 className="text-lg font-semibold">{t("models.week")}</h2>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Tile label={t("models.cost")} value={fmtUsd(w.cost_usd)} />
        <Tile label={t("models.calls")} value={fmtNumber(w.calls)} />
        <Tile label={t("models.failed")} value={fmtNumber(w.failed)} />
        <Tile label={t("models.scored")} value={fmtNumber(w.leads_scored)} />
        <Tile label={t("models.perLead")} value={perLead == null ? "—" : fmtUsd(perLead)} />
      </div>
      {w.calls === 0 ? (
        <Card>
          <EmptyState title={t("models.noCalls")} />
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader title={t("models.byModel")} />
            <div className="px-5 py-4">
              <BarList
                label={t("models.byModel")}
                format={fmtUsd}
                items={[...w.by_model]
                  .sort((a, b) => b.cost_usd - a.cost_usd)
                  .map((r) => ({ key: r.model, label: <span className="font-mono text-xs">{r.model}</span>, value: r.cost_usd, note: t("models.callsN", { n: r.calls, count: r.calls }) }))}
              />
            </div>
          </Card>
          <Card>
            <CardHeader title={t("models.byAgent")} />
            <div className="px-5 py-4">
              <BarList
                label={t("models.byAgent")}
                format={fmtUsd}
                items={[...w.by_agent]
                  .sort((a, b) => b.cost_usd - a.cost_usd)
                  .map((r) => ({
                    key: r.agent,
                    label: t(`agents.${r.agent}.name`, { defaultValue: r.agent }),
                    value: r.cost_usd,
                    note: t("models.callsN", { n: r.calls, count: r.calls }),
                  }))}
              />
            </div>
          </Card>
        </div>
      )}
    </section>
  );
}

function ModelPicker({ target, state, onClose }: { target: Target | null; state: ModelsState; onClose: () => void }) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const catalog = useCatalog(!!target);
  const save = useSaveModels();
  const current = target === "fallback" ? state.fallback : target ? state.groups[target].model : "";
  const shown = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return (catalog.data ?? []).filter((m) => words.every((w) => `${m.id} ${m.name}`.toLowerCase().includes(w))).slice(0, 80);
  }, [catalog.data, query]);

  return (
    <Dialog
      open={!!target}
      onOpenChange={(o) => {
        if (!o) {
          onClose();
          setQuery("");
        }
      }}
      title={target ? (target === "fallback" ? t("models.fallback") : t(`models.groups.${target}`)) : ""}
      description={t("models.catalog")}
      className="w-[min(94vw,38rem)]"
    >
      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
        <Input autoFocus placeholder={t("models.search")} value={query} onChange={(e) => setQuery(e.target.value)} className="pl-9" />
      </div>
      <div className="mt-3 max-h-[55vh] overflow-y-auto rounded-xl border border-border">
        {catalog.isLoading ? (
          <p className="flex items-center gap-2 px-4 py-6 text-sm text-muted">
            <Spinner className="size-4" /> {t("models.loadingCatalog")}
          </p>
        ) : catalog.isError ? (
          <p className="px-4 py-6 text-sm text-danger">{t("errors.upstream_failed")}</p>
        ) : !shown.length ? (
          <p className="px-4 py-6 text-sm text-muted">{t("models.none")}</p>
        ) : (
          <ul className="divide-y divide-border">
            {shown.map((m) => {
              const on = m.id === current;
              return (
                <li key={m.id}>
                  <button
                    type="button"
                    disabled={save.isPending}
                    onClick={() =>
                      target &&
                      save.mutate(
                        { [target]: m.id },
                        {
                          onSuccess: () => {
                            onClose();
                            setQuery("");
                          },
                        },
                      )
                    }
                    className={cn("flex w-full items-start gap-3 px-4 py-2.5 text-left hover:bg-surface-2 disabled:opacity-60", on && "bg-primary-soft")}
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-mono text-sm">{m.id}</span>
                      <span className="block truncate text-xs text-muted">
                        {m.name}
                        {m.context ? ` · ${t("models.context", { n: Math.round(m.context / 1000) })}` : ""}
                      </span>
                    </span>
                    <span className="shrink-0 text-right text-xs text-muted tabular-nums">
                      ${price(m.prompt)} / ${price(m.completion)}
                    </span>
                    {on && <Check className="mt-0.5 size-4 shrink-0 text-primary" />}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <p className="mt-2 text-[11px] text-muted">{t("models.priceNote")}</p>
    </Dialog>
  );
}
