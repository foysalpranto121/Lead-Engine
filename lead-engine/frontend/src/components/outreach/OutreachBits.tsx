import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Check, Copy, Flame, Lightbulb, MessageCircle, Search, ShieldAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button, buttonStyles } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { useToastError } from "@/lib/hooks";
import { CATEGORY_TONE, catKey, useOutreachChanged, type Guide, type OutMessage, type ReplyRow } from "@/lib/outreach";
import type { LeadRow } from "@/lib/types";
import { cn, waLink } from "@/lib/utils";

/** WhatsApp's own green (twMerge drops the primary blue it replaces). */
export const WA_GREEN = "bg-[#25D366] text-white hover:bg-[#1fb457]";

/** Opens WhatsApp (app or web) with the text ready; the person presses Send there. */
export function WhatsAppButton({ to, text, size = "sm", label }: { to: string | null; text: string; size?: "sm" | "md"; label?: ReactNode }) {
  const { t } = useTranslation();
  const href = waLink(to, text);
  if (!href) return null;
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={cn(buttonStyles({ size }), WA_GREEN)}
    >
      <MessageCircle /> {label ?? t("outreach.openWhatsApp")}
    </a>
  );
}

export function CopyButton({ text, label }: { text: string; label?: string }) {
  const { t } = useTranslation();
  const [done, setDone] = useState(false);
  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        });
      }}
    >
      {done ? <Check /> : <Copy />} {label ?? (done ? t("common.copied") : t("common.copy"))}
    </Button>
  );
}

const STATUS_TONE: Record<OutMessage["status"], "neutral" | "primary" | "success" | "warning" | "danger"> = {
  draft: "warning",
  held: "neutral",
  approved: "primary",
  sent: "success",
  failed: "danger",
  skipped: "neutral",
  cancelled: "neutral",
};

export function MessageStatus({ m }: { m: Pick<OutMessage, "status"> }) {
  const { t } = useTranslation();
  return <Badge tone={STATUS_TONE[m.status]}>{t(`outreach.status.${m.status}`)}</Badge>;
}

/** "First message", "Follow-up 1", "Answer". */
export function useKindText() {
  const { t } = useTranslation();
  return (m: Pick<OutMessage, "kind" | "step">) => (m.kind === "followup" ? t("outreach.kind.followup", { n: m.step }) : t(`outreach.kind.${m.kind}`));
}

/** What Sadia's self-check still found, and what a person should know before approving. */
export function Checks({ m }: { m: OutMessage }) {
  const { t } = useTranslation();
  const problems = m.meta.problems ?? [];
  const warnings = m.meta.warnings ?? [];
  if (!problems.length && !warnings.length) return null;
  return (
    <ul className="space-y-1">
      {warnings.map((w) => (
        <li key={w} className="flex items-start gap-1.5 text-xs text-warning">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" /> {t(`outreach.warning.${w}`, { defaultValue: w })}
        </li>
      ))}
      {problems.map((p) => (
        <li key={p} className="flex items-start gap-1.5 text-xs text-danger">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0" /> {p}
        </li>
      ))}
    </ul>
  );
}

/** Who wrote the draft: Sadia (model, fixes), n8n, or a person's edit. */
export function WrittenBy({ m }: { m: OutMessage }) {
  const { t } = useTranslation();
  const bits: string[] = [];
  if (m.meta.source === "n8n") bits.push(t("outreach.fromN8n"));
  else if (m.agent) bits.push(t(`agents.${m.agent}.name`, { defaultValue: m.agent }) + (m.meta.model ? ` · ${m.meta.model.split("/").pop()}` : ""));
  if (m.meta.fixes) bits.push(t("outreach.fixes", { count: m.meta.fixes }));
  if (m.meta.edited) bits.push(t("outreach.editedBy", { name: m.meta.edited }));
  if (m.meta.feedback) bits.push(t("outreach.feedbackWas", { text: m.meta.feedback }));
  return bits.length ? <p className="text-xs text-muted">{bits.join(" · ")}</p> : null;
}

export function CategoryBadge({ r }: { r: Pick<ReplyRow, "category" | "hot" | "status"> }) {
  const { t } = useTranslation();
  if (!r.category) return <Badge tone="warning">{t("inbox.unread")}</Badge>;
  return (
    <Badge tone={CATEGORY_TONE[r.category] ?? "neutral"}>
      {r.hot && <Flame className="size-3" />}
      {t(`inbox.cat.${catKey(r.category)}`, { defaultValue: r.category })}
    </Badge>
  );
}

/** Arif's playbook for a lead. */
export function GuideView({ guide, compact }: { guide: Guide; compact?: boolean }) {
  const { t } = useTranslation();
  const g = guide.content;
  return (
    <div className="space-y-3 text-sm">
      <p className="leading-relaxed">{g.summary}</p>
      <div className="rounded-xl border border-primary/25 bg-primary-soft/50 px-3 py-2">
        <p className="flex items-center gap-1.5 text-xs font-semibold text-primary">
          <Lightbulb className="size-3.5" /> {t("guide.angle")}
        </p>
        <p className="mt-0.5">{g.angle}</p>
      </div>
      <p className="text-xs text-muted">
        {t("guide.channel")}: <span className="font-medium text-text">{t(`guide.channels.${g.best_channel}`)}</span>
        {g.channel_reason ? ` · ${g.channel_reason}` : ""}
      </p>
      <GuideList title={t("guide.points")} items={g.talking_points} />
      {!compact && <GuideList title={t("guide.questions")} items={g.questions} />}
      {!compact && g.objections?.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-semibold text-muted">{t("guide.objections")}</p>
          <dl className="space-y-1.5">
            {g.objections.map((o, i) => (
              <div key={i} className="rounded-lg bg-surface-2 px-3 py-2">
                <dt className="text-xs font-medium">“{o.objection}”</dt>
                <dd className="mt-0.5 text-xs text-muted">{o.answer}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      <p className="text-xs">
        <span className="font-semibold">{t("guide.next")}:</span> {g.next_step}
      </p>
      {!compact && g.avoid?.length > 0 && <GuideList title={t("guide.avoid")} items={g.avoid} />}
    </div>
  );
}

function GuideList({ title, items }: { title: string; items: string[] }) {
  if (!items?.length) return null;
  return (
    <div>
      <p className="mb-1 text-xs font-semibold text-muted">{title}</p>
      <ul className="list-disc space-y-0.5 pl-5 text-sm marker:text-muted">
        {items.map((x, i) => (
          <li key={i}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

/** Finds a lead by name, for pasting a reply that is not tied to a lead yet. */
export function LeadPicker({ value, onChange }: { value: { id: number; name: string } | null; onChange: (v: { id: number; name: string } | null) => void }) {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const found = useQuery({
    queryKey: ["lead-search", q],
    queryFn: () => api.get<{ items: LeadRow[] }>(`/leads?q=${encodeURIComponent(q)}&page_size=8&sort=institution_name&dir=asc`),
    enabled: q.trim().length >= 2 && !value,
  });
  if (value) {
    return (
      <div className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-sm">
        <span className="truncate font-medium">{value.name}</span>
        <Button variant="ghost" size="sm" onClick={() => onChange(null)}>
          {t("common.change")}
        </Button>
      </div>
    );
  }
  return (
    <div>
      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("inbox.findLead")} className="pl-9" autoFocus />
      </div>
      {found.data && (
        <ul className="mt-1 max-h-48 overflow-y-auto rounded-lg border border-border">
          {found.data.items.length === 0 && <li className="px-3 py-2 text-sm text-muted">{t("common.noResults")}</li>}
          {found.data.items.map((l) => (
            <li key={l.id}>
              <button
                type="button"
                className="w-full px-3 py-2 text-left text-sm hover:bg-surface-2"
                onClick={() => onChange({ id: l.id, name: l.institution_name })}
              >
                <span className="font-medium">{l.institution_name}</span>
                <span className="ml-2 text-xs text-muted">{[l.city, t(`stages.${l.stage}`)].filter(Boolean).join(" · ")}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A reply that came by WhatsApp, phone or another mailbox: pasted, then (by default) read by Nusrat at once. */
export function PasteReplyDialog({
  open,
  onOpenChange,
  lead,
  onDone,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  lead?: { id: number; name: string } | null;
  onDone?: (r: ReplyRow) => void;
}) {
  const { t } = useTranslation();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [picked, setPicked] = useState<{ id: number; name: string } | null>(lead ?? null);
  const [channel, setChannel] = useState("whatsapp");
  const [text, setText] = useState("");
  const [readNow, setReadNow] = useState(true);
  const target = lead ?? picked;
  const save = useMutation({
    mutationFn: () => api.post<ReplyRow>("/replies", { lead_id: target!.id, channel, text, read_now: readNow }),
    onSuccess: (r) => {
      if (r.ai_error) toast.warning(t(`errors.${r.ai_error}`, { defaultValue: t("inbox.savedNotRead") }));
      else toast.success(r.category ? t("inbox.savedRead", { cat: t(`inbox.cat.${catKey(r.category)}`) }) : t("inbox.saved"));
      setText("");
      onOpenChange(false);
      void changed();
      onDone?.(r);
    },
    onError: toastError,
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("inbox.paste")}
      description={t("inbox.pasteHint")}
      className="w-[min(94vw,34rem)]"
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            {t("common.cancel")}
          </Button>
          <Button loading={save.isPending} disabled={!target || !text.trim()} onClick={() => save.mutate()}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {!lead && <Field label={t("inbox.lead")}>{() => <LeadPicker value={picked} onChange={setPicked} />}</Field>}
        <Field label={t("inbox.channel")}>
          {(id) => (
            <Select id={id} value={channel} onChange={(e) => setChannel(e.target.value)}>
              {["whatsapp", "email", "call", "other"].map((c) => (
                <option key={c} value={c}>
                  {t(`inbox.channels.${c}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("inbox.theirWords")}>
          {(id) => <Textarea id={id} value={text} onChange={(e) => setText(e.target.value)} className="min-h-32" maxLength={8000} />}
        </Field>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 accent-[var(--color-primary)]" checked={readNow} onChange={(e) => setReadNow(e.target.checked)} />
          <span>
            {t("inbox.readNow")}
            <span className="block text-xs text-muted">{t("inbox.readNowHint")}</span>
          </span>
        </label>
      </div>
    </Dialog>
  );
}

export function HotIcon({ className }: { className?: string }) {
  return <Flame className={cn("size-4 text-danger", className)} aria-hidden />;
}
