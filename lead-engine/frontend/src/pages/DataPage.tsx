import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  CloudDownload,
  Download,
  FileSpreadsheet,
  History,
  Info,
  Sheet,
  Upload,
  XCircle,
} from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { toast } from "sonner";

import { useLeadsChanged } from "@/components/leads/LeadDrawer";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { api } from "@/lib/api";
import { fmtDateTime, fmtNumber, fmtRelative } from "@/lib/format";
import { useErrorText, usePerm, useToastError } from "@/lib/hooks";
import type { ImportIssue, ImportJob, ImportPolicy, ImportSheet, Snapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

const TABLES = ["leads", "contacts", "products", "sources", "templates", "calls", "dm_roles", "settings"] as const;
const CONFIG_TABLES = new Set(["sources", "templates", "dm_roles", "settings"]);
const SKIP = "__skip";
const EXTRA = "__extra";

export function DataPage() {
  const { t } = useTranslation();
  const can = usePerm();
  const [params, setParams] = useSearchParams();
  const jobId = Number(params.get("job")) || null;
  const setJob = (id: number | null) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (id) next.set("job", String(id));
      else next.delete("job");
      return next;
    });

  return (
    <>
      <PageHeader title={t("data.title")} subtitle={t("data.subtitle")} />
      <div className="space-y-6">
        {jobId ? (
          <ImportWizard jobId={jobId} onClose={() => setJob(null)} />
        ) : (
          <div className="grid gap-6 lg:grid-cols-2">
            <SnapshotCard onJob={setJob} />
            <UploadCard onJob={setJob} />
          </div>
        )}
        {can("data.export") && <ExportCard />}
        <HistoryCard onOpen={setJob} />
      </div>
    </>
  );
}

// ---------- start an import ----------
function SnapshotCard({ onJob }: { onJob: (id: number) => void }) {
  const { t } = useTranslation();
  const toastError = useToastError();
  const snaps = useQuery({ queryKey: ["snapshots"], queryFn: () => api.get<Snapshot[]>("/data/snapshots") });
  const start = useMutation({
    mutationFn: (name: string) => api.post<ImportJob>("/data/import/snapshot", { name }),
    onSuccess: (job) => onJob(job.id),
    onError: toastError,
  });
  return (
    <Card>
      <CardHeader title={t("data.snapshot.title")} subtitle={t("data.snapshot.subtitle")} />
      <div className="p-5">
        {snaps.isLoading ? (
          <Spinner />
        ) : !snaps.data?.length ? (
          <p className="text-sm text-muted">{t("data.snapshot.none")}</p>
        ) : (
          <ul className="space-y-3">
            {snaps.data.map((s) => {
              const tabs = Object.entries(s.tabs).filter(([name, n]) => n > 0 && !["how_to_use", "alerts"].includes(name));
              return (
                <li key={s.name} className="rounded-xl border border-border p-4">
                  <div className="flex items-start gap-3">
                    <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-success-soft text-success">
                      <Sheet className="size-5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="font-medium">{t("data.snapshot.copyOf", { when: s.taken_at ? fmtDateTime(s.taken_at) : s.name })}</p>
                      <p className="mt-1 flex flex-wrap gap-1.5">
                        {tabs.map(([name, n]) => (
                          <Badge key={name}>
                            {name} {fmtNumber(n)}
                          </Badge>
                        ))}
                      </p>
                    </div>
                  </div>
                  <Button className="mt-4 w-full" loading={start.isPending && start.variables === s.name} onClick={() => start.mutate(s.name)}>
                    {t("data.snapshot.preview")} <ArrowRight />
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Card>
  );
}

function UploadCard({ onJob }: { onJob: (id: number) => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const input = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const upload = useMutation({
    mutationFn: (file: File) => api.upload<ImportJob>("/data/import/upload", file),
    onSuccess: (job) => onJob(job.id),
    onError: (e) => setError(errorText(e)),
  });
  const pick = (file: File | undefined) => {
    if (!file) return;
    setError(null);
    if (file.size > 20 * 1024 * 1024) {
      setError(t("data.upload.tooLarge"));
      return;
    }
    upload.mutate(file);
  };
  return (
    <Card>
      <CardHeader title={t("data.upload.title")} subtitle={t("data.upload.subtitle")} />
      <div className="p-5">
        <button
          type="button"
          onClick={() => input.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            pick(e.dataTransfer.files[0]);
          }}
          disabled={upload.isPending}
          className={cn(
            "flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-border px-6 py-10 text-center transition-colors hover:border-primary/50 hover:bg-primary-soft/30",
            dragOver && "border-primary bg-primary-soft/40",
          )}
        >
          {upload.isPending ? <Spinner className="size-7" /> : <Upload className="size-7 text-muted" />}
          <span className="text-sm font-medium">{upload.isPending ? t("data.upload.reading") : t("data.upload.drop")}</span>
          <span className="text-xs text-muted">{t("data.upload.formats")}</span>
        </button>
        <input
          ref={input}
          type="file"
          accept=".xlsx,.xlsm,.csv,.json"
          className="hidden"
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        {error && (
          <p role="alert" className="mt-3 flex items-center gap-2 text-sm text-danger">
            <XCircle className="size-4 shrink-0" /> {error}
          </p>
        )}
        <p className="mt-4 text-xs leading-relaxed text-muted">{t("data.upload.hint")}</p>
      </div>
    </Card>
  );
}

// ---------- preview and run ----------
function useIssueText() {
  const { t } = useTranslation();
  return (i: ImportIssue) =>
    t(`data.issues.${i.code}`, {
      defaultValue: i.code,
      column: i.column ?? "",
      value: i.value == null ? "" : String(i.value),
      first_row: i.first_row ?? "",
      new: i.new ?? "",
    });
}

function ImportWizard({ jobId, onClose }: { jobId: number; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const changed = useLeadsChanged();
  const job = useQuery({ queryKey: ["import", jobId], queryFn: () => api.get<ImportJob>(`/data/import/${jobId}`) });
  const update = useMutation({
    mutationFn: (body: { policy: ImportPolicy; sheets?: Record<string, { table?: string | null; mapping?: Record<string, string | null> }> }) =>
      api.put<ImportJob>(`/data/import/${jobId}`, body),
    onSuccess: (j) => qc.setQueryData(["import", jobId], j),
    onError: toastError,
  });
  const run = useMutation({
    mutationFn: () => api.post<ImportJob>(`/data/import/${jobId}/run`),
    onSuccess: (j) => {
      qc.setQueryData(["import", jobId], j);
      void qc.invalidateQueries({ queryKey: ["imports"] });
      void qc.invalidateQueries({ queryKey: ["checklist"] });
      void qc.invalidateQueries({ queryKey: ["products"] });
      void changed();
      toast.success(t("data.run.done"));
    },
    onError: (e) => {
      toastError(e);
      void qc.invalidateQueries({ queryKey: ["import", jobId] });
    },
  });

  if (job.isLoading) return <Spinner />;
  if (!job.data) return null;
  const j = job.data;
  const sheets = j.summary.sheets ?? [];
  const used = sheets.filter((s) => s.table);
  const total = (k: keyof ImportSheet["counts"]) => used.reduce((n, s) => n + s.counts[k], 0);
  const policy = j.summary.policy ?? j.options.policy ?? "fill";
  const done = j.status !== "preview";

  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <FileSpreadsheet className="size-5 text-primary" /> {j.filename}
          </span>
        }
        subtitle={done ? t(`data.status.${j.status}`) + (j.finished_at ? ` · ${fmtDateTime(j.finished_at)}` : "") : t("data.preview.subtitle")}
        action={
          <Button variant="ghost" size="sm" onClick={onClose}>
            {done ? t("common.close") : t("common.cancel")}
          </Button>
        }
      />
      <div className="space-y-5 p-5">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label={t("data.counts.new")} value={total("new")} tone="success" />
          <Stat label={t("data.counts.update")} value={total("update")} tone="primary" />
          <Stat label={t("data.counts.same")} value={total("same")} />
          <Stat label={t("data.counts.error")} value={total("error")} tone={total("error") ? "danger" : undefined} />
        </div>

        {j.status === "failed" && (
          <p className="flex items-center gap-2 rounded-xl bg-danger-soft px-4 py-3 text-sm text-danger">
            <XCircle className="size-4" /> {t("data.run.failed")}
          </p>
        )}

        {j.status === "done" && (
          <div className="flex flex-wrap items-center gap-3 rounded-xl bg-success-soft px-4 py-3 text-sm">
            <CheckCircle2 className="size-5 text-success" />
            <span className="flex-1">{t("data.run.summary", { added: total("new"), updated: total("update") })}</span>
            {j.summary.has_error_file && <ErrorFileButton jobId={j.id} />}
            <Link to="/leads" className="font-medium text-primary hover:underline">
              {t("data.run.openLeads")}
            </Link>
          </div>
        )}

        {!done && (
          <fieldset>
            <legend className="mb-2 text-sm font-medium">{t("data.policy.title")}</legend>
            <div className="grid gap-2 sm:grid-cols-3">
              {(["fill", "overwrite", "skip"] as const).map((p) => (
                <label
                  key={p}
                  className={cn(
                    "flex cursor-pointer gap-3 rounded-xl border px-3 py-2.5 transition-colors",
                    policy === p ? "border-primary bg-primary-soft/40" : "border-border hover:bg-surface-2",
                  )}
                >
                  <input
                    type="radio"
                    name="policy"
                    className="mt-1 accent-[var(--primary)]"
                    checked={policy === p}
                    disabled={update.isPending}
                    onChange={() => update.mutate({ policy: p })}
                  />
                  <span>
                    <span className="block text-sm font-medium">{t(`data.policy.${p}`)}</span>
                    <span className="block text-xs text-muted">{t(`data.policy.${p}Desc`)}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )}

        <div className="space-y-3">
          {sheets.map((s) => (
            <SheetPanel
              key={s.sheet}
              sheet={s}
              locked={done || update.isPending}
              onTable={(table) => update.mutate({ policy, sheets: { [s.sheet]: { table } } })}
              onMapping={(mapping) => update.mutate({ policy, sheets: { [s.sheet]: { mapping } } })}
            />
          ))}
        </div>

        {!done && (
          <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border pt-4">
            {update.isPending && <Spinner className="size-4" />}
            <p className="mr-auto text-xs text-muted">{t("data.run.note")}</p>
            <Button
              size="lg"
              loading={run.isPending}
              disabled={update.isPending || total("new") + total("update") + used.reduce((n, s) => n + s.counts.secret, 0) === 0}
              onClick={() => run.mutate()}
            >
              {t("data.run.button", { count: total("new") + total("update") })}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "success" | "primary" | "danger" }) {
  return (
    <div className="rounded-xl border border-border px-4 py-3">
      <p className="text-xs text-muted">{label}</p>
      <p
        className={cn(
          "mt-0.5 font-display text-2xl font-semibold tabular-nums",
          tone === "success" && "text-success",
          tone === "primary" && "text-primary",
          tone === "danger" && "text-danger",
        )}
      >
        {fmtNumber(value)}
      </p>
    </div>
  );
}

function ErrorFileButton({ jobId }: { jobId: number }) {
  const { t } = useTranslation();
  const toastError = useToastError();
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={() => api.download(`/data/import/${jobId}/errors`, `import-${jobId}-errors.xlsx`).catch(toastError)}
    >
      <Download /> {t("data.run.errorFile")}
    </Button>
  );
}

function SheetPanel({
  sheet: s,
  locked,
  onTable,
  onMapping,
}: {
  sheet: ImportSheet;
  locked: boolean;
  onTable: (table: string | null) => void;
  onMapping: (mapping: Record<string, string | null>) => void;
}) {
  const { t } = useTranslation();
  const issueText = useIssueText();
  const [open, setOpen] = useState(false);
  const errors = s.issues.filter((i) => i.level === "error");
  const warnings = s.issues.filter((i) => i.level === "warning");
  const infos = s.issues.filter((i) => i.level === "info");
  const fixedSkip = s.skip_reason === "not_data" || s.skip_reason === "empty";

  const setColumn = (header: string, value: string) => {
    const next: Record<string, string | null> = { ...s.mapping };
    if (value === SKIP) delete next[header];
    else if (value === EXTRA) next[header] = null;
    else {
      // A column takes one header: whichever had it before lets it go.
      for (const [h, c] of Object.entries(next)) if (c === value) delete next[h];
      next[header] = value;
    }
    onMapping(next);
  };

  return (
    <div className={cn("rounded-xl border border-border", !s.table && "bg-surface-2/40")}>
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <span className="min-w-0">
          <span className="block font-medium">{s.sheet}</span>
          <span className="block text-xs text-muted">{t("data.sheet.rows", { count: s.rows })}</span>
        </span>
        <ArrowRight className="size-4 text-muted" />
        {fixedSkip ? (
          <Badge>{t(`data.skip.${s.skip_reason}`)}</Badge>
        ) : (
          <Select
            value={s.table ?? SKIP}
            disabled={locked}
            onChange={(e) => onTable(e.target.value === SKIP ? null : e.target.value)}
            className="h-9 w-auto min-w-40"
            aria-label={t("data.sheet.table", { sheet: s.sheet })}
          >
            <option value={SKIP}>{t("data.sheet.dontImport")}</option>
            {TABLES.map((tb) => (
              <option key={tb} value={tb}>
                {t(`data.tables.${tb}`)}
              </option>
            ))}
          </Select>
        )}
        {s.table && (
          <span className="flex flex-wrap gap-1.5">
            {s.counts.new > 0 && <Badge tone="success">{t("data.counts.newN", { count: s.counts.new })}</Badge>}
            {s.counts.update > 0 && <Badge tone="primary">{t("data.counts.updateN", { count: s.counts.update })}</Badge>}
            {s.counts.same > 0 && <Badge>{t("data.counts.sameN", { count: s.counts.same })}</Badge>}
            {s.counts.error > 0 && <Badge tone="danger">{t("data.counts.errorN", { count: s.counts.error })}</Badge>}
            {s.counts.secret > 0 && <Badge tone="warning">{t("data.counts.secretN", { count: s.counts.secret })}</Badge>}
            {s.warnings > 0 && <Badge tone="warning">{t("data.counts.warningN", { count: s.warnings })}</Badge>}
          </span>
        )}
        {s.skip_reason === "unknown" && <span className="text-xs text-warning">{t("data.skip.unknown")}</span>}
        {s.table && (
          <button
            onClick={() => setOpen((o) => !o)}
            className="ml-auto inline-flex items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-primary hover:bg-primary-soft"
            aria-expanded={open}
          >
            {t("data.sheet.details")}
            <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} />
          </button>
        )}
      </div>

      {open && s.table && (
        <div className="space-y-4 border-t border-border px-4 py-4">
          {s.table === "settings" && (
            <p className="flex items-start gap-2 rounded-lg bg-surface-2 px-3 py-2 text-xs text-muted">
              <Info className="mt-0.5 size-3.5 shrink-0" /> {t("data.sheet.secretsNote")}
            </p>
          )}
          <div>
            <p className="mb-2 text-sm font-medium">{t("data.sheet.columns")}</p>
            <div className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
              {s.header
                .filter((h) => h.trim())
                .map((h) => {
                  const value = h in s.mapping ? s.mapping[h] ?? EXTRA : SKIP;
                  return (
                    <label key={h} className="flex items-center gap-2 text-sm">
                      <span className="w-40 shrink-0 truncate font-mono text-xs" title={h}>
                        {h}
                      </span>
                      <ArrowRight className="size-3 shrink-0 text-muted" />
                      <Select value={value} disabled={locked} onChange={(e) => setColumn(h, e.target.value)} className="h-8 text-xs">
                        <option value={SKIP}>{t("data.sheet.skipColumn")}</option>
                        {s.table === "leads" && <option value={EXTRA}>{t("data.sheet.extraColumn")}</option>}
                        {s.columns.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </Select>
                    </label>
                  );
                })}
            </div>
          </div>

          {[
            { list: errors, icon: <XCircle className="size-4 text-danger" />, title: t("data.sheet.errors") },
            { list: warnings, icon: <AlertTriangle className="size-4 text-warning" />, title: t("data.sheet.warnings") },
            { list: infos, icon: <Info className="size-4 text-muted" />, title: t("data.sheet.notes") },
          ]
            .filter((g) => g.list.length)
            .map((g) => (
              <IssueGroup key={g.title} icon={g.icon} title={g.title} issues={g.list} text={issueText} />
            ))}

          {s.sample.length > 0 && (
            <div>
              <p className="mb-2 text-sm font-medium">{t("data.sheet.sample")}</p>
              <ul className="divide-y divide-border rounded-lg border border-border text-sm">
                {s.sample.map((r) => (
                  <li key={r.row} className="flex items-center gap-3 px-3 py-1.5">
                    <span className="w-14 shrink-0 font-mono text-xs text-muted">#{r.row}</span>
                    <span className="flex-1 truncate">{r.label || "—"}</span>
                    <Badge tone={r.action === "new" ? "success" : r.action === "update" ? "primary" : r.action === "error" ? "danger" : "neutral"}>
                      {t(`data.actions.${r.action}`, { defaultValue: r.action })}
                    </Badge>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function IssueGroup({ icon, title, issues, text }: { icon: ReactNode; title: string; issues: ImportIssue[]; text: (i: ImportIssue) => string }) {
  const { t } = useTranslation();
  const [all, setAll] = useState(false);
  const shown = all ? issues : issues.slice(0, 8);
  return (
    <div>
      <p className="mb-1.5 flex items-center gap-2 text-sm font-medium">
        {icon} {title} <span className="text-muted">({issues.length})</span>
      </p>
      <ul className="space-y-1 text-sm">
        {shown.map((i, n) => (
          <li key={n} className="flex gap-3">
            <span className="w-14 shrink-0 font-mono text-xs leading-5 text-muted">{i.row ? `#${i.row}` : ""}</span>
            <span className="min-w-0 break-words">{text(i)}</span>
          </li>
        ))}
      </ul>
      {issues.length > shown.length && (
        <button className="mt-1 text-xs font-medium text-primary hover:underline" onClick={() => setAll(true)}>
          {t("data.sheet.showAll", { count: issues.length })}
        </button>
      )}
    </div>
  );
}

// ---------- export ----------
function ExportCard() {
  const { t } = useTranslation();
  const can = usePerm();
  const toastError = useToastError();
  const tables = TABLES.filter((tb) => !CONFIG_TABLES.has(tb) || can("agents.configure"));
  const [table, setTable] = useState<string>("leads");
  const [busy, setBusy] = useState<string | null>(null);
  const go = async (key: string, path: string, name: string) => {
    setBusy(key);
    try {
      await api.download(path, name);
    } catch (e) {
      toastError(e);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Card>
      <CardHeader title={t("data.export.title")} subtitle={t("data.export.subtitle")} />
      <div className="grid gap-6 p-5 md:grid-cols-2">
        <div className="space-y-3">
          <p className="text-sm font-medium">{t("data.export.oneTable")}</p>
          <div className="flex flex-wrap gap-2">
            <Select value={table} onChange={(e) => setTable(e.target.value)} className="w-48" aria-label={t("data.export.oneTable")}>
              {tables.map((tb) => (
                <option key={tb} value={tb}>
                  {t(`data.tables.${tb}`)}
                </option>
              ))}
            </Select>
            <Button variant="outline" loading={busy === "xlsx"} onClick={() => go("xlsx", `/data/export/${table}?format=xlsx`, `${table}.xlsx`)}>
              <Download /> Excel
            </Button>
            <Button variant="outline" loading={busy === "csv"} onClick={() => go("csv", `/data/export/${table}?format=csv`, `${table}.csv`)}>
              <Download /> CSV
            </Button>
          </div>
          <p className="text-xs text-muted">{t("data.export.leadsNote")}</p>
        </div>
        {can("leads.read.all") && (
          <div className="space-y-3">
            <p className="text-sm font-medium">{t("data.export.workbook")}</p>
            <Button loading={busy === "wb"} onClick={() => go("wb", "/data/export-workbook", "lead-engine-workbook.xlsx")}>
              <CloudDownload /> {t("data.export.workbookButton")}
            </Button>
            <p className="text-xs text-muted">{t("data.export.workbookNote")}</p>
          </div>
        )}
      </div>
    </Card>
  );
}

// ---------- history ----------
function HistoryCard({ onOpen }: { onOpen: (id: number) => void }) {
  const { t } = useTranslation();
  const history = useQuery({ queryKey: ["imports"], queryFn: () => api.get<ImportJob[]>("/data/imports") });
  const rows = history.data ?? [];
  return (
    <Card>
      <CardHeader title={t("data.history.title")} />
      {history.isLoading ? (
        <div className="grid place-items-center py-10">
          <Spinner />
        </div>
      ) : !rows.length ? (
        <EmptyState icon={<History />} title={t("data.history.empty")} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted">
                <th className="px-5 py-2.5 font-medium">{t("data.history.when")}</th>
                <th className="px-3 py-2.5 font-medium">{t("data.history.file")}</th>
                <th className="px-3 py-2.5 font-medium">{t("data.history.by")}</th>
                <th className="px-3 py-2.5 font-medium">{t("data.history.result")}</th>
                <th className="px-3 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((j) => {
                const sheets = (j.summary.sheets ?? []).filter((s) => s.table);
                const sum = (k: keyof ImportSheet["counts"]) => sheets.reduce((n, s) => n + s.counts[k], 0);
                return (
                  <tr key={j.id}>
                    <td className="px-5 py-2.5 whitespace-nowrap text-muted" title={fmtDateTime(j.finished_at ?? j.created_at)}>
                      {fmtRelative(j.finished_at ?? j.created_at)}
                    </td>
                    <td className="max-w-64 truncate px-3 py-2.5">{j.filename}</td>
                    <td className="px-3 py-2.5">{j.user_name ?? t("common.system")}</td>
                    <td className="px-3 py-2.5">
                      {j.status === "failed" ? (
                        <Badge tone="danger">{t("data.status.failed")}</Badge>
                      ) : (
                        <span className="flex flex-wrap gap-1.5">
                          <Badge tone="success">{t("data.counts.newN", { count: sum("new") })}</Badge>
                          {sum("update") > 0 && <Badge tone="primary">{t("data.counts.updateN", { count: sum("update") })}</Badge>}
                          {sum("error") > 0 && <Badge tone="danger">{t("data.counts.errorN", { count: sum("error") })}</Badge>}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right whitespace-nowrap">
                      {j.summary.has_error_file && <ErrorFileButton jobId={j.id} />}
                      <Button variant="ghost" size="sm" onClick={() => onOpen(j.id)}>
                        {t("data.history.report")}
                      </Button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
