import { useMutation, useQuery } from "@tanstack/react-query";
import { Ban, Bot, Check, ClipboardPaste, Lightbulb, Mail, MessageCircle, PenLine, Phone, PhoneCall, RefreshCw, Send, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { Button, buttonStyles } from "@/components/ui/button";
import { Badge, EmptyState, Spinner } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtDateTime, fmtRelative } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { useOutreachChanged, type LeadOutreach, type OutMessage, type ReplyRow } from "@/lib/outreach";
import type { Lead } from "@/lib/types";
import { cn } from "@/lib/utils";

import { CategoryBadge, Checks, CopyButton, GuideView, MessageStatus, PasteReplyDialog, useKindText, WhatsAppButton, WrittenBy } from "./OutreachBits";

export function useLeadOutreach(leadId: number) {
  return useQuery({ queryKey: ["lead-outreach", leadId], queryFn: () => api.get<LeadOutreach>(`/leads/${leadId}/outreach`) });
}

type Item = { at: string; m?: OutMessage; r?: ReplyRow };

/** Everything said with the lead, oldest first: our messages (drafts too) and their replies. */
export function OutreachTab({ lead }: { lead: Lead }) {
  const { t } = useTranslation();
  const can = usePerm();
  const q = useLeadOutreach(lead.id);
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [pasteOpen, setPasteOpen] = useState(false);
  const addCall = useMutation({
    mutationFn: () => api.post(`/calls`, { lead_id: lead.id }),
    onSuccess: () => {
      toast.success(t("outreach.onCallList"));
      void changed();
    },
    onError: toastError,
  });
  const write = useMutation({
    mutationFn: () => api.post<{ problems: string[] }>(`/leads/${lead.id}/write`, {}),
    onSuccess: () => {
      toast.success(t("outreach.written"));
      void changed();
    },
    onError: toastError,
  });
  if (q.isLoading || !q.data) return <div className="grid place-items-center py-10">{q.isError ? t("errors.unknown") : <Spinner />}</div>;
  const d = q.data;
  const items: Item[] = [
    ...d.messages.filter((m) => m.status !== "cancelled" || m.sent_at).map((m) => ({ at: m.sent_at ?? m.created_at, m })),
    ...d.replies.map((r) => ({ at: r.received_at, r })),
  ].sort((a, b) => a.at.localeCompare(b.at));
  const hasFirst = d.messages.some((m) => m.kind === "first" && m.status !== "cancelled");
  const canWrite = d.can_write && !hasFirst && ["qualified", "approval", "needs_check", "nurture"].includes(lead.stage);

  return (
    <div className="space-y-4">
      {d.suppressed && (
        <p className="flex items-center gap-2 rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
          <Ban className="size-4" /> {t("outreach.suppressed", { reason: t(`sequences.reason.${d.suppressed}`, { defaultValue: d.suppressed }) })}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {can("inbox.reply") && (
          <Button size="sm" variant="outline" onClick={() => setPasteOpen(true)}>
            <ClipboardPaste /> {t("inbox.paste")}
          </Button>
        )}
        {canWrite && (
          <Button size="sm" variant="outline" loading={write.isPending} onClick={() => write.mutate()}>
            <PenLine /> {t("outreach.writeNow")}
          </Button>
        )}
        {can("calls.log") && (lead.phone || lead.whatsapp) && (
          <Button size="sm" variant="outline" loading={addCall.isPending} onClick={() => addCall.mutate()}>
            <PhoneCall /> {t("outreach.callToday")}
          </Button>
        )}
        {d.messages.some((m) => m.status === "draft") && can("outreach.approve") && (
          <Link to="/approvals" className={buttonStyles({ size: "sm" })}>
            <Check /> {t("outreach.toApprovals")}
          </Link>
        )}
      </div>
      {!items.length ? (
        <OldSheetMessage lead={lead} />
      ) : (
        <ol className="space-y-3">
          {items.map((it) => (it.m ? <MessageItem key={`m${it.m.id}`} m={it.m} lead={lead} /> : <ReplyItem key={`r${it.r!.id}`} r={it.r!} />))}
        </ol>
      )}
      {lead.call_line && (
        <div className="flex items-center gap-2 rounded-xl border border-border px-3 py-2 text-sm">
          <Phone className="size-4 shrink-0 text-muted" />
          <span className="min-w-0 flex-1">{lead.call_line}</span>
          <CopyButton text={lead.call_line} />
        </div>
      )}
      <PasteReplyDialog open={pasteOpen} onOpenChange={setPasteOpen} lead={{ id: lead.id, name: lead.institution_name }} />
    </div>
  );
}

function MessageItem({ m, lead }: { m: OutMessage; lead: Lead }) {
  const { t } = useTranslation();
  const can = usePerm();
  const kind = useKindText();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [open, setOpen] = useState(m.status !== "sent");
  const sent = useMutation({
    mutationFn: () => api.post(`/messages/${m.id}/sent`),
    onSuccess: () => {
      toast.success(t("approvals.waRecorded"));
      void changed();
    },
    onError: toastError,
  });
  const cancel = useMutation({
    mutationFn: () => api.post(`/messages/${m.id}/cancel`),
    onSuccess: () => void changed(),
    onError: toastError,
  });
  const Icon = m.channel === "email" ? Mail : MessageCircle;
  return (
    <li className="rounded-xl border border-border">
      <button type="button" className="flex w-full items-center gap-2 px-3 py-2 text-left" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <Icon className={cn("size-4 shrink-0", m.channel === "whatsapp" ? "text-[#25D366]" : "text-muted")} />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{m.subject || kind(m)}</span>
        <MessageStatus m={m} />
        <span className="shrink-0 text-[11px] text-muted" title={fmtDateTime(m.sent_at ?? m.created_at)}>
          {fmtRelative(m.sent_at ?? m.created_at)}
        </span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-border px-3 py-3">
          <p className="text-xs text-muted">
            {kind(m)} · {m.to}
          </p>
          <p className="text-sm leading-relaxed whitespace-pre-wrap">{m.body}</p>
          {m.error && <p className="text-xs text-danger">{m.error}</p>}
          <Checks m={m} />
          <WrittenBy m={m} />
          {m.channel === "whatsapp" && m.status === "held" && <p className="text-xs text-warning">{t("outreach.heldNote")}</p>}
          {m.channel === "whatsapp" && ["approved", "draft", "held"].includes(m.status) && (can("outreach.approve") || (m.status === "approved" && can("inbox.reply"))) && (
            <div className="flex flex-wrap gap-2 pt-1">
              <WhatsAppButton to={m.to ?? lead.whatsapp} text={m.body} />
              <Button size="sm" variant="outline" loading={sent.isPending} onClick={() => sent.mutate()}>
                <Check /> {t("approvals.iSentIt")}
              </Button>
            </div>
          )}
          {m.status === "approved" && m.channel === "email" && can("outreach.approve") && (
            <div className="flex items-center gap-2 pt-1 text-xs text-muted">
              <Send className="size-3.5" /> {t("outreach.waitsForImran")}
              <Button size="sm" variant="ghost" onClick={() => ask(t("outreach.cancelConfirm"), () => cancel.mutateAsync())}>
                <X /> {t("common.cancel")}
              </Button>
            </div>
          )}
        </div>
      )}
      {confirmEl}
    </li>
  );
}

function ReplyItem({ r }: { r: ReplyRow }) {
  const { t } = useTranslation();
  return (
    <li className="rounded-xl border border-primary/25 bg-primary-soft/30 px-3 py-2.5">
      <div className="flex items-center gap-2">
        <Bot className="size-4 shrink-0 text-muted" />
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{t("outreach.theyReplied", { channel: t(`inbox.channels.${r.channel}`) })}</span>
        <CategoryBadge r={r} />
        <span className="shrink-0 text-[11px] text-muted" title={fmtDateTime(r.received_at)}>
          {fmtRelative(r.received_at)}
        </span>
      </div>
      <p className="mt-2 text-sm leading-relaxed whitespace-pre-wrap">{r.text}</p>
      {r.summary && <p className="mt-1 text-xs text-muted">{r.summary}</p>}
      <Link to={`/inbox?reply=${r.id}`} className="mt-1 inline-block text-xs font-medium text-primary hover:underline">
        {t("outreach.openInInbox")}
      </Link>
    </li>
  );
}

/** Leads imported from the old Sheet: their message columns, as they were. */
function OldSheetMessage({ lead }: { lead: Lead }) {
  const { t } = useTranslation();
  if (!lead.message_text && !lead.reply_text) {
    return (
      <EmptyState icon={<Send />} title={t("leads.drawer.noMessage")}>
        {t("outreach.noMessageHint")}
      </EmptyState>
    );
  }
  return (
    <div className="space-y-3">
      {lead.message_text && (
        <div className="rounded-xl border border-dashed border-border px-3 py-2.5">
          <p className="text-xs text-muted">{t("outreach.oldSheet")}</p>
          {lead.message_subject && <p className="mt-1 text-sm font-medium">{lead.message_subject}</p>}
          <p className="mt-1 text-sm leading-relaxed whitespace-pre-wrap">{lead.message_text}</p>
        </div>
      )}
      {lead.reply_text && (
        <div className="rounded-xl border border-dashed border-border px-3 py-2.5">
          <p className="text-xs text-muted">
            {t("leads.drawer.reply")} {lead.reply_category ? `· ${lead.reply_category}` : ""}
          </p>
          <p className="mt-1 text-sm leading-relaxed whitespace-pre-wrap">{lead.reply_text}</p>
        </div>
      )}
    </div>
  );
}

/** Arif's playbook for the lead, with a button to write (or rewrite) it. */
export function GuideTab({ lead }: { lead: Lead }) {
  const { t } = useTranslation();
  const can = usePerm();
  const q = useLeadOutreach(lead.id);
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const make = useMutation({
    mutationFn: () => api.post(`/leads/${lead.id}/guide`),
    onSuccess: () => {
      toast.success(t("guide.ready"));
      void changed();
    },
    onError: toastError,
  });
  if (q.isLoading || !q.data) return <div className="grid place-items-center py-10">{q.isError ? t("errors.unknown") : <Spinner />}</div>;
  const g = q.data.guide;
  return (
    <div className="space-y-4">
      {g ? (
        <>
          <GuideView guide={g} />
          <p className="text-xs text-muted">
            {t("guide.by")} · {g.model?.split("/").pop()} · {fmtRelative(g.updated_at)}
          </p>
        </>
      ) : (
        <EmptyState icon={<Lightbulb />} title={t("guide.none")}>
          {q.data.guide_error ? t("guide.failed", { error: q.data.guide_error }) : t("guide.noneHint")}
        </EmptyState>
      )}
      {can("leads.edit") && (
        <div className="flex items-center gap-2">
          <Button size="sm" variant={g ? "outline" : "primary"} loading={make.isPending} onClick={() => make.mutate()}>
            <RefreshCw /> {g ? t("guide.rewrite") : t("guide.write")}
          </Button>
          <Badge>{t("guide.cost")}</Badge>
        </div>
      )}
    </div>
  );
}
