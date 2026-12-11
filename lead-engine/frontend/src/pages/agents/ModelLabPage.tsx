import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Calculator, Check, FlaskConical, Pin } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { LeadPicker } from "@/components/outreach/OutreachBits";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, PageHeader } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { fmtUsd, type CatalogModel, type ModelsState } from "@/lib/agents";
import { api } from "@/lib/api";
import { useToastError } from "@/lib/hooks";

type Task = "score" | "write" | "classify_reply" | "guide";
const TASKS: Task[] = ["write", "score", "classify_reply", "guide"];
const GROUP: Record<Task, "classify" | "write"> = { score: "classify", classify_reply: "classify", write: "write", guide: "write" };

interface LabResult {
  model: string;
  ok: boolean;
  data?: Record<string, unknown>;
  error?: string;
  model_used?: string;
  cost?: number;
  tokens_in?: number;
  tokens_out?: number;
  attempts?: number;
  ms: number;
}

/** The same real job on two or three models side by side: answer, cost and time. Changes nothing else. */
export function ModelLabPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const state = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelsState>("/models") });
  const catalog = useQuery({ queryKey: ["models-catalog"], queryFn: () => api.get<CatalogModel[]>("/models/catalog"), staleTime: 3_600_000 });
  const [task, setTask] = useState<Task>("write");
  const [lead, setLead] = useState<{ id: number; name: string } | null>(null);
  const [text, setText] = useState("");
  const [models, setModels] = useState<string[]>(["", "", ""]);
  const [estimate, setEstimate] = useState<number | null>(null);
  const [results, setResults] = useState<LabResult[] | null>(null);

  const chosen = models.map((m) => m.trim()).filter(Boolean);
  const current = state.data?.groups[GROUP[task]]?.model;
  const ready = chosen.length > 0 && (task === "classify_reply" || lead);
  const body = () => ({ task, models: chosen, lead_id: lead?.id ?? null, text: task === "classify_reply" ? text || null : null });

  const est = useMutation({
    mutationFn: () => api.post<{ estimate_usd: number }>("/lab/estimate", body()),
    onSuccess: (r) => setEstimate(r.estimate_usd),
    onError: toastError,
  });
  const run = useMutation({
    mutationFn: () => api.post<{ results: LabResult[] }>("/lab/run", body()),
    onSuccess: (r) => setResults(r.results),
    onError: toastError,
  });
  const pin = useMutation({
    mutationFn: (model: string) => api.put<ModelsState>("/models", { [GROUP[task]]: model }),
    onSuccess: (s) => {
      qc.setQueryData(["models"], s);
      toast.success(t("lab.pinned", { group: t(`models.groups.${GROUP[task]}`) }));
    },
    onError: toastError,
  });

  const fillDefaults = () => {
    const s = state.data;
    if (!s) return;
    const g = GROUP[task];
    const picks = [s.groups[g].model, s.fallback, s.profiles.balanced[g] !== s.groups[g].model ? s.profiles.balanced[g] : s.profiles.quality[g]];
    setModels([...new Set(picks)].concat(["", "", ""]).slice(0, 3));
  };

  return (
    <div className="space-y-6">
      <PageHeader title={t("lab.title")} subtitle={t("lab.subtitle")} />
      <Card>
        <CardHeader title={t("lab.setup")} subtitle={t("lab.setupHint")} />
        <div className="grid gap-4 p-5 lg:grid-cols-2">
          <div className="space-y-4">
            <Field label={t("lab.job")}>
              {(id) => (
                <Select
                  id={id}
                  value={task}
                  onChange={(e) => {
                    setTask(e.target.value as Task);
                    setResults(null);
                    setEstimate(null);
                  }}
                >
                  {TASKS.map((x) => (
                    <option key={x} value={x}>
                      {t(`lab.tasks.${x}`)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t("inbox.lead")} optional={task === "classify_reply"}>
              {() => <LeadPicker value={lead} onChange={setLead} />}
            </Field>
            {task === "classify_reply" && (
              <Field label={t("lab.reply")} hint={t("lab.replyHint")}>
                {(id) => <Textarea id={id} value={text} onChange={(e) => setText(e.target.value)} className="min-h-24" maxLength={4000} />}
              </Field>
            )}
          </div>
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <p className="text-sm font-medium">{t("lab.models")}</p>
              <Button variant="ghost" size="sm" onClick={fillDefaults} disabled={!state.data}>
                {t("lab.fill")}
              </Button>
            </div>
            <datalist id="lab-models">
              {(catalog.data ?? []).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </datalist>
            {models.map((m, i) => (
              <Input
                key={i}
                list="lab-models"
                value={m}
                placeholder={t("lab.modelN", { n: i + 1 })}
                onChange={(e) => {
                  const next = [...models];
                  next[i] = e.target.value;
                  setModels(next);
                  setEstimate(null);
                }}
                className="font-mono text-xs"
                aria-label={t("lab.modelN", { n: i + 1 })}
              />
            ))}
            {current && <p className="text-xs text-muted">{t("lab.current", { model: current })}</p>}
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button variant="outline" size="sm" disabled={!ready} loading={est.isPending} onClick={() => est.mutate()}>
                <Calculator /> {t("lab.estimate")}
              </Button>
              <Button
                size="sm"
                disabled={!ready}
                loading={run.isPending}
                onClick={() => ask(t("lab.runConfirm", { n: chosen.length, cost: estimate != null ? fmtUsd(estimate) : "?" }), () => run.mutateAsync(), false)}
              >
                <FlaskConical /> {t("lab.run")}
              </Button>
              {estimate != null && <Badge>{t("lab.about", { cost: fmtUsd(estimate) })}</Badge>}
            </div>
            <p className="text-xs text-muted">{t("lab.safe")}</p>
          </div>
        </div>
      </Card>

      {results && (
        <div className="grid gap-4 lg:grid-cols-3">
          {results.map((r) => (
            <Card key={r.model} className="flex flex-col">
              <div className="border-b border-border px-4 py-3">
                <p className="truncate font-mono text-xs font-semibold" title={r.model}>
                  {r.model}
                </p>
                <p className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted tabular-nums">
                  <span>{(r.ms / 1000).toFixed(1)} s</span>
                  {r.cost != null && <span>{fmtUsd(r.cost)}</span>}
                  {r.tokens_in != null && <span>{t("lab.tokens", { i: r.tokens_in, o: r.tokens_out })}</span>}
                  {r.attempts && r.attempts > 1 && <span className="text-warning">{t("lab.retried")}</span>}
                </p>
              </div>
              <div className="flex-1 px-4 py-3 text-sm">
                {r.ok ? <Answer data={r.data ?? {}} /> : (
                  <p className="flex items-start gap-1.5 text-danger">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {r.error}
                  </p>
                )}
              </div>
              {r.ok && (
                <div className="border-t border-border px-4 py-2.5">
                  {current === r.model ? (
                    <span className="flex items-center gap-1 text-xs text-success">
                      <Check className="size-3.5" /> {t("lab.inUse")}
                    </span>
                  ) : (
                    <Button variant="ghost" size="sm" loading={pin.isPending && pin.variables === r.model} onClick={() => pin.mutate(r.model)}>
                      <Pin /> {t("lab.use", { group: t(`models.groups.${GROUP[task]}`) })}
                    </Button>
                  )}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
      {confirmEl}
    </div>
  );
}

/** The model's JSON answer, field by field (lists as bullets). */
function Answer({ data }: { data: Record<string, unknown> }) {
  return (
    <dl className="space-y-2">
      {Object.entries(data).map(([k, v]) => (
        <div key={k}>
          <dt className="text-[11px] font-semibold text-muted">{k.replace(/_/g, " ")}</dt>
          <dd className="break-words whitespace-pre-wrap">
            {Array.isArray(v) ? (
              <ul className="list-disc pl-4">
                {v.map((x, i) => (
                  <li key={i}>{typeof x === "object" ? Object.values(x as object).join(": ") : String(x)}</li>
                ))}
              </ul>
            ) : typeof v === "object" && v ? (
              JSON.stringify(v)
            ) : (
              String(v ?? "—")
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
