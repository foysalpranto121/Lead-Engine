import { useMutation, useQuery } from "@tanstack/react-query";
import { Ban, CalendarClock, Mail, Pencil, Phone, Plus, Send, Trash2 } from "lucide-react";
import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, PageHeader } from "@/components/ui/misc";
import { Dialog, useConfirm } from "@/components/ui/overlays";
import { api, ApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { useOutreachChanged, type SequencesData, type SequenceStep, type SuppressionRow, type TemplateRow } from "@/lib/outreach";
import { cn } from "@/lib/utils";

const DAYS = ["sat", "sun", "mon", "tue", "wed", "thu", "fri"];
// Switching these on lets messages leave without a person's approval: they ask first.
const RISKY = new Set(["auto_send", "followup_auto", "auto_reply"]);

/** The follow-up sequence, the sending rules, the templates of each step and the do-not-contact list. */
export function SequencesPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["sequences"], queryFn: () => api.get<SequencesData>("/sequences") });
  if (q.isLoading) return <FullPageSpinner />;
  if (q.isError || !q.data) return <EmptyState title={t("errors.unknown")} />;
  const d = q.data;
  return (
    <div className="space-y-6">
      <PageHeader title={t("sequences.title")} subtitle={t("sequences.subtitle")} />
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label={t("sequences.today")} value={`${d.today.sent} / ${d.today.cap}`} />
        <Stat label={t("sequences.waiting")} value={String(d.waiting.approved)} hint={d.waiting.due ? t("sequences.due", { count: d.waiting.due }) : undefined} />
        <Stat
          label={t("sequences.window")}
          value={`${d.window.hours.replace("-", ":00–")}:00`}
          hint={d.window.open_now ? t("sequences.openNow") : t("sequences.closedNow")}
          tone={d.window.open_now ? "success" : "neutral"}
        />
      </div>
      <SenderCard d={d} />
      <Steps d={d} />
      <SettingsForm d={d} />
      <SuppressionCard />
    </div>
  );
}

function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "success" | "neutral" }) {
  return (
    <Card className="px-5 py-4">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {hint && <p className={cn("mt-0.5 text-xs", tone === "success" ? "text-success" : "text-muted")}>{hint}</p>}
    </Card>
  );
}

function SenderCard({ d }: { d: SequencesData }) {
  const { t } = useTranslation();
  const s = d.sender;
  return (
    <Card className={cn("px-5 py-4", !s.email_set && "border-warning/50")}>
      <div className="flex flex-wrap items-start gap-3">
        <Send className={cn("mt-0.5 size-5 shrink-0", s.email_set ? "text-success" : "text-warning")} />
        <div className="min-w-0 flex-1 text-sm">
          <p className="font-medium">{s.email_set ? t("sequences.senderSet", { name: s.name || "—" }) : t("sequences.senderMissing")}</p>
          <p className="mt-0.5 text-muted">
            {s.email_set
              ? t(s.brevo_ready ? "sequences.senderOk" : "sequences.senderUntested", { source: s.source === "smtp" ? t("sequences.ownMailbox") : s.source === "brevo" ? "Brevo" : t("sequences.settingsWord") })
              : t("sequences.senderHint")}
          </p>
          <p className="mt-1 text-xs text-muted">{d.unsubscribe_link ? t("sequences.unsubLink") : t("sequences.unsubReply")}</p>
        </div>
        <Link to="/settings/integrations" className="text-sm font-medium text-primary hover:underline">
          {t("nav.integrations")}
        </Link>
      </div>
    </Card>
  );
}

function Steps({ d }: { d: SequencesData }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<TemplateRow | null>(null);
  const callAfter = Number(d.settings.call_after_days || 0);
  return (
    <Card>
      <CardHeader title={t("sequences.steps")} subtitle={t("sequences.stepsHint")} />
      <ol className="grid gap-3 p-4 md:grid-cols-[repeat(auto-fit,minmax(14rem,1fr))]">
        {d.steps.map((s, i) => (
          <Fragment key={s.step}>
            <StepCard s={s} canEdit={d.can_edit} onEdit={setEditing} />
            {i === 0 && callAfter > 0 && (
              <li className="flex flex-col justify-center rounded-2xl border border-dashed border-border px-4 py-3 text-sm">
                <p className="text-[12px] font-semibold text-muted">{t("sequences.dayN", { n: callAfter })}</p>
                <p className="mt-1 flex items-center gap-2 font-medium">
                  <Phone className="size-4 text-muted" /> {t("sequences.call")}
                </p>
                <p className="mt-1 text-xs text-muted">{t("sequences.callHint")}</p>
              </li>
            )}
          </Fragment>
        ))}
      </ol>
      <p className="border-t border-border px-5 py-3 text-xs text-muted">{t("sequences.stopRule")}</p>
      {editing && <TemplateDialog tpl={editing} onClose={() => setEditing(null)} />}
    </Card>
  );
}

function StepCard({ s, canEdit, onEdit }: { s: SequenceStep; canEdit: boolean; onEdit: (t: TemplateRow) => void }) {
  const { t } = useTranslation();
  const rate = s.sent ? Math.round((s.replied / s.sent) * 100) : null;
  return (
    <li className="flex flex-col rounded-2xl border border-border px-4 py-3">
      <p className="text-[12px] font-semibold text-muted">{t("sequences.dayN", { n: s.day })}</p>
      <p className="mt-1 flex items-center gap-2 text-sm font-medium">
        <Mail className="size-4 text-muted" /> {s.step === 0 ? t("outreach.kind.first") : t("outreach.kind.followup", { n: s.step })}
      </p>
      {s.template ? (
        <div className="mt-2 min-h-0 flex-1 rounded-lg bg-surface-2 px-3 py-2 text-xs">
          <p className="font-medium">{s.template.subject || t("sequences.subjectByAi")}</p>
          <p className="mt-1 line-clamp-4 whitespace-pre-wrap text-muted">{s.template.body}</p>
        </div>
      ) : (
        <p className="mt-2 flex-1 text-xs text-warning">{t("sequences.noTemplate")}</p>
      )}
      <div className="mt-3 flex items-center gap-3 text-xs text-muted">
        <span>{t("sequences.sent", { n: s.sent })}</span>
        <span>{t("sequences.replied", { n: s.replied })}</span>
        {rate != null && <Badge tone={rate > 0 ? "success" : "neutral"}>{rate}%</Badge>}
        <span className="flex-1" />
        {canEdit && s.template && (
          <Button variant="ghost" size="sm" onClick={() => onEdit(s.template!)}>
            <Pencil /> {t("common.edit")}
          </Button>
        )}
      </div>
    </li>
  );
}

export function TemplateDialog({ tpl, onClose }: { tpl: TemplateRow; onClose: () => void }) {
  const { t } = useTranslation();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [subject, setSubject] = useState(tpl.subject ?? "");
  const [body, setBody] = useState(tpl.body);
  const [format, setFormat] = useState<"plain" | "html">(tpl.format ?? "plain");
  const save = useMutation({
    mutationFn: () => api.put(`/templates/${tpl.id}`, { subject, body, ...(tpl.channel === "email" ? { format } : {}) }),
    onSuccess: () => {
      toast.success(t("common.saved"));
      void changed();
      onClose();
    },
    onError: toastError,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("sequences.editTemplate", { ref: tpl.ref })}
      description={t("sequences.vars", { example: "{{name}}" })}
      className="w-[min(94vw,40rem)]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={save.isPending} disabled={!body.trim()} onClick={() => save.mutate()}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        <Field label={t("approvals.subject")} hint={tpl.ref.startsWith("followup") ? undefined : t("sequences.subjectEmpty")}>
          {(id) => <Input id={id} value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={300} />}
        </Field>
        <Field label={t("approvals.body")}>{(id) => <Textarea id={id} value={body} onChange={(e) => setBody(e.target.value)} className="min-h-64 font-mono text-xs" />}</Field>
        {tpl.channel === "email" && (
          <Field label={t("email.format.label")} hint={t("email.format.templateHint")}>
            {(id) => (
              <Select id={id} value={format} onChange={(e) => setFormat(e.target.value as "plain" | "html")}>
                <option value="plain">{t("email.format.plain")}</option>
                <option value="html">{t("email.format.html")}</option>
              </Select>
            )}
          </Field>
        )}
      </div>
    </Dialog>
  );
}

type FieldDef = { key: string; type: "text" | "number" | "yesno" | "days" | "lang"; step?: string; min?: number; max?: number; wide?: boolean };

const GROUPS: { key: string; fields: FieldDef[] }[] = [
  {
    key: "followups",
    fields: [
      { key: "followup_days", type: "text" },
      { key: "max_followups", type: "number", min: 0, max: 5 },
      { key: "followup_auto", type: "yesno" },
      { key: "call_after_days", type: "number", min: 0, max: 30 },
    ],
  },
  {
    key: "sending",
    fields: [
      { key: "daily_email_cap", type: "number", min: 1, max: 500 },
      { key: "send_hours", type: "text" },
      { key: "send_days", type: "days", wide: true },
      { key: "auto_send", type: "yesno" },
    ],
  },
  {
    key: "replies",
    fields: [
      { key: "auto_reply", type: "yesno" },
      { key: "auto_reply_min_confidence", type: "number", step: "0.05", min: 0.5, max: 1 },
    ],
  },
  {
    key: "quality",
    fields: [
      { key: "review_min", type: "number", min: 0, max: 100 },
      { key: "review_autofix", type: "yesno" },
      { key: "review_rewrites", type: "number", min: 0, max: 3 },
      { key: "verify_emails", type: "yesno" },
      { key: "warmup", type: "yesno" },
      { key: "warmup_start", type: "number", min: 1, max: 500 },
      { key: "warmup_step", type: "number", min: 0, max: 100 },
    ],
  },
  {
    key: "words",
    fields: [
      { key: "sender_name", type: "text" },
      { key: "sender_title", type: "text" },
      { key: "default_salutation", type: "text" },
      { key: "language_bd", type: "lang" },
      { key: "guide_language", type: "lang" },
      { key: "booking_link", type: "text" },
      { key: "campaign_note", type: "text", wide: true },
    ],
  },
];

function SettingsForm({ d }: { d: SequencesData }) {
  const { t } = useTranslation();
  const can = usePerm();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [values, setValues] = useState<Record<string, string>>(d.settings);
  const [bad, setBad] = useState<string | null>(null);
  const dirty = Object.keys(values).filter((k) => (values[k] ?? "") !== (d.settings[k] ?? ""));
  const editable = can("agents.configure");
  const save = useMutation({
    mutationFn: () => api.put<SequencesData>("/sequences", { settings: Object.fromEntries(dirty.map((k) => [k, values[k] ?? ""])) }),
    onSuccess: (x) => {
      setBad(null);
      setValues(x.settings);
      toast.success(t("common.saved"));
      void changed();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "invalid_value") setBad(String(e.data.field ?? ""));
      toastError(e);
    },
  });
  const set = (k: string, v: string) => {
    if (RISKY.has(k) && v === "yes" && d.settings[k] !== "yes") {
      ask(t(`sequences.risky.${k}`), () => setValues((s) => ({ ...s, [k]: v })), true);
      return;
    }
    setValues((s) => ({ ...s, [k]: v }));
  };

  return (
    <Card>
      <CardHeader
        title={t("sequences.rules")}
        subtitle={editable ? t("sequences.rulesHint") : t("sequences.readOnly")}
        action={
          editable && (
            <Button size="sm" disabled={!dirty.length} loading={save.isPending} onClick={() => save.mutate()}>
              {t("common.save")}
            </Button>
          )
        }
      />
      <div className="space-y-6 px-5 py-5">
        {GROUPS.map((g) => (
          <fieldset key={g.key} disabled={!editable}>
            <legend className="mb-3 text-sm font-semibold">{t(`sequences.group.${g.key}`)}</legend>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {g.fields.map((f) => (
                <div key={f.key} className={cn(f.wide && "sm:col-span-2")}>
                  <Field label={t(`sequences.f.${f.key}`)} hint={t(`sequences.h.${f.key}`, { defaultValue: "" }) || undefined} error={bad === f.key ? t("errors.invalid_value") : undefined}>
                    {(id) => <Control id={id} f={f} value={values[f.key] ?? ""} onChange={(v) => set(f.key, v)} />}
                  </Field>
                </div>
              ))}
            </div>
          </fieldset>
        ))}
      </div>
      {confirmEl}
    </Card>
  );
}

function Control({ id, f, value, onChange }: { id: string; f: FieldDef; value: string; onChange: (v: string) => void }) {
  const { t } = useTranslation();
  if (f.type === "yesno") {
    return (
      <Select id={id} value={value || "no"} onChange={(e) => onChange(e.target.value)}>
        <option value="no">{t(`sequences.no.${f.key}`, { defaultValue: t("common.no") })}</option>
        <option value="yes">{t(`sequences.yes.${f.key}`, { defaultValue: t("common.yes") })}</option>
      </Select>
    );
  }
  if (f.type === "lang") {
    return (
      <Select id={id} value={value || "en"} onChange={(e) => onChange(e.target.value)}>
        <option value="en">English</option>
        <option value="bn">বাংলা</option>
      </Select>
    );
  }
  if (f.type === "days") {
    const chosen = new Set(value.split(",").map((x) => x.trim()).filter(Boolean));
    return (
      <div id={id} className="flex flex-wrap gap-1.5">
        {DAYS.map((day) => {
          const on = chosen.has(day);
          return (
            <button
              key={day}
              type="button"
              aria-pressed={on}
              onClick={() => {
                const next = new Set(chosen);
                if (on) next.delete(day);
                else next.add(day);
                onChange(DAYS.filter((x) => next.has(x)).join(","));
              }}
              className={cn(
                "rounded-lg border px-2.5 py-1.5 text-xs font-medium",
                on ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text",
              )}
            >
              {t(`sequences.day.${day}`)}
            </button>
          );
        })}
      </div>
    );
  }
  return (
    <Input
      id={id}
      type={f.type === "number" ? "number" : "text"}
      step={f.step}
      min={f.min}
      max={f.max}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function SuppressionCard() {
  const { t } = useTranslation();
  const can = usePerm();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [kind, setKind] = useState<"email" | "phone" | "domain">("email");
  const [value, setValue] = useState("");
  const list = useQuery({ queryKey: ["suppressions"], queryFn: () => api.get<SuppressionRow[]>("/suppressions") });
  const add = useMutation({
    mutationFn: () => api.post("/suppressions", { kind, value }),
    onSuccess: () => {
      setValue("");
      toast.success(t("sequences.blocked"));
      void list.refetch();
      void changed();
    },
    onError: toastError,
  });
  const remove = useMutation({
    mutationFn: (id: number) => api.del(`/suppressions/${id}`),
    onSuccess: () => void list.refetch(),
    onError: toastError,
  });
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Ban className="size-4 text-muted" /> {t("sequences.dnc")}
          </span>
        }
        subtitle={t("sequences.dncHint")}
      />
      <form
        className="flex flex-wrap items-end gap-2 border-b border-border px-5 py-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) add.mutate();
        }}
      >
        <Select value={kind} onChange={(e) => setKind(e.target.value as typeof kind)} className="w-36" aria-label={t("sequences.kind")}>
          {(["email", "phone", "domain"] as const).map((k) => (
            <option key={k} value={k}>
              {t(`sequences.kinds.${k}`)}
            </option>
          ))}
        </Select>
        <Input value={value} onChange={(e) => setValue(e.target.value)} placeholder={t(`sequences.ph.${kind}`)} className="min-w-48 flex-1" aria-label={t("sequences.value")} />
        <Button type="submit" variant="outline" loading={add.isPending} disabled={!value.trim()}>
          <Plus /> {t("sequences.block")}
        </Button>
      </form>
      {!list.data?.length ? (
        <p className="px-5 py-6 text-center text-sm text-muted">{t("sequences.dncEmpty")}</p>
      ) : (
        <ul className="max-h-80 divide-y divide-border overflow-y-auto">
          {list.data.map((s) => (
            <li key={s.id} className="flex items-center gap-3 px-5 py-2.5 text-sm">
              <Badge>{t(`sequences.kinds.${s.kind}`)}</Badge>
              <span className="min-w-0 flex-1 truncate font-mono text-xs">{s.value}</span>
              <span className="hidden text-xs text-muted sm:inline">
                {t(`sequences.reason.${s.reason}`, { defaultValue: s.reason })}
                {s.lead_name ? ` · ${s.lead_name}` : ""} · {fmtDate(s.created_at)}
              </span>
              {can("agents.configure") && (
                <Button
                  variant="danger-ghost"
                  size="icon"
                  aria-label={t("common.delete")}
                  onClick={() => ask(t("sequences.unblockConfirm", { value: s.value }), () => remove.mutateAsync(s.id))}
                >
                  <Trash2 />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {confirmEl}
      <p className="flex items-center gap-1.5 border-t border-border px-5 py-3 text-xs text-muted">
        <CalendarClock className="size-3.5" /> {t("sequences.dncFoot")}
      </p>
    </Card>
  );
}
