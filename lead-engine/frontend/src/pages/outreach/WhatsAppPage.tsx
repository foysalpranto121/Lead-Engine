import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, ChevronDown, ExternalLink, MessageCircle, ShieldAlert, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { CategoryBadge, WA_GREEN } from "@/components/outreach/OutreachBits";
import { Button, buttonStyles } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, PageHeader } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import { useToastError } from "@/lib/hooks";
import { intentTone } from "@/lib/leads";
import { useOutreachChanged, type LeadBrief, type OutMessage, type ReplyRow } from "@/lib/outreach";
import { cn, waLink } from "@/lib/utils";

interface WaItem {
  message: OutMessage;
  lead: LeadBrief;
  reason: "replied" | "call" | "inbound" | null;
}

interface NeedText {
  lead: LeadBrief;
  reason: "replied" | "call" | "inbound";
  to: string;
  text: string;
}

interface WaData {
  ready: WaItem[];
  cold: WaItem[];
  replies: ReplyRow[];
  need_text: NeedText[];
  can_send_cold: boolean;
}

/** WhatsApp work list: texts a person sends from the company phone, and WhatsApp replies that need an answer. */
export function WhatsAppPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["whatsapp"], queryFn: () => api.get<WaData>("/whatsapp"), refetchInterval: 30_000 });
  const [showCold, setShowCold] = useState(false);
  if (q.isLoading) return <FullPageSpinner />;
  if (q.isError || !q.data) return <EmptyState title={t("errors.unknown")} />;
  const d = q.data;
  return (
    <div className="space-y-6">
      <PageHeader title={t("whatsapp.title")} subtitle={t("whatsapp.subtitle")} />
      <p className="flex items-start gap-2 rounded-xl border border-border bg-surface px-4 py-3 text-sm text-muted">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warning" /> {t("whatsapp.rule")}
      </p>

      {d.replies.length > 0 && (
        <Card>
          <CardHeader title={t("whatsapp.replies", { count: d.replies.length })} subtitle={t("whatsapp.repliesHint")} />
          <ul className="divide-y divide-border">
            {d.replies.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-2 text-sm font-medium">
                    {r.lead?.name} <CategoryBadge r={r} />
                  </p>
                  <p className="mt-0.5 line-clamp-2 text-xs text-muted">{r.summary ?? r.text}</p>
                </div>
                <Link to={`/inbox?reply=${r.id}`} className={buttonStyles({ size: "sm", variant: "outline" })}>
                  {t("whatsapp.answerIn")} <ExternalLink />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card>
        <CardHeader title={t("whatsapp.ready", { count: d.ready.length + d.need_text.length })} subtitle={t("whatsapp.readyHint")} />
        {!d.ready.length && !d.need_text.length ? (
          <EmptyState icon={<MessageCircle />} title={t("whatsapp.readyEmpty")}>
            {t("whatsapp.readyEmptyHint")}
          </EmptyState>
        ) : (
          <ul className="divide-y divide-border">
            {d.ready.map((it) => (
              <WaRow key={it.message.id} item={it} canSend />
            ))}
            {d.need_text.map((n) => (
              <WaRow
                key={`lead-${n.lead.id}`}
                item={{ message: { id: 0, body: n.text, to: n.to, created_at: "" } as OutMessage, lead: n.lead, reason: n.reason }}
                canSend
                suggested
              />
            ))}
          </ul>
        )}
      </Card>

      {d.cold.length > 0 && (
        <Card>
          <button
            type="button"
            className="flex w-full items-center gap-3 px-5 py-4 text-left"
            onClick={() => setShowCold((s) => !s)}
            aria-expanded={showCold}
          >
            <span className="min-w-0 flex-1">
              <span className="block text-base font-semibold">{t("whatsapp.cold", { count: d.cold.length })}</span>
              <span className="mt-0.5 block text-sm text-muted">{t("whatsapp.coldHint")}</span>
            </span>
            <ChevronDown className={cn("size-5 text-muted transition-transform", showCold && "rotate-180")} />
          </button>
          {showCold && (
            <ul className="divide-y divide-border border-t border-border">
              {d.cold.map((it) => (
                <WaRow key={it.message.id} item={it} canSend={d.can_send_cold} cold />
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  );
}

function WaRow({ item, canSend, cold, suggested }: { item: WaItem; canSend: boolean; cold?: boolean; suggested?: boolean }) {
  const { t } = useTranslation();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [text, setText] = useState(item.message.body);
  const [opened, setOpened] = useState(false);
  const l = item.lead;
  const link = waLink(item.message.to ?? l.whatsapp, text);

  const save = async () => {
    if (!suggested && text !== item.message.body) await api.patch(`/messages/${item.message.id}`, { body: text });
  };
  const open = useMutation({
    mutationFn: async () => {
      if (suggested) return null; // nothing stored yet: "I sent it" records it
      await save();
      return api.post(`/messages/${item.message.id}/opened`);
    },
    onError: toastError,
  });
  const sent = useMutation({
    mutationFn: async () => {
      if (suggested) return api.post(`/leads/${l.id}/whatsapp`, { text });
      await save();
      return api.post(`/messages/${item.message.id}/sent`);
    },
    onSuccess: () => {
      toast.success(t("approvals.waRecorded"));
      void changed();
    },
    onError: toastError,
  });
  const notSent = useMutation({
    mutationFn: () => api.post(`/messages/${item.message.id}/not-sent`),
    onSuccess: () => {
      setOpened(false);
      toast(t("whatsapp.keptOnList"));
    },
    onError: toastError,
  });

  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-start gap-2">
        <div className="min-w-0 flex-1">
          <Link to={`?lead=${l.id}`} className="text-sm font-semibold hover:text-primary">
            {l.name}
          </Link>
          <p className="mt-0.5 text-xs text-muted">
            {[l.contact_name, l.city, `+${item.message.to ?? ""}`, suggested ? t("whatsapp.suggested") : fmtRelative(item.message.created_at)]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>
        {item.reason && <Badge tone="success">{t(`whatsapp.reason.${item.reason}`)}</Badge>}
        {cold && <Badge tone="warning">{t("whatsapp.coldBadge")}</Badge>}
        {l.intent_label && <Badge tone={intentTone(l.intent_label)}>{l.intent_score ?? l.intent_label}</Badge>}
      </div>
      <Textarea value={text} onChange={(e) => setText(e.target.value)} className="mt-3 min-h-28" maxLength={4000} aria-label={t("whatsapp.text")} />
      {canSend && link && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <a
            href={link}
            target="_blank"
            rel="noreferrer"
            onClick={(e) => {
              if (cold && !opened) {
                e.preventDefault();
                ask(t("whatsapp.coldConfirm", { name: l.name }), () => {
                  window.open(link, "_blank", "noreferrer");
                  setOpened(true);
                  open.mutate();
                });
                return;
              }
              setOpened(true);
              open.mutate();
            }}
            className={cn(buttonStyles({ size: "sm" }), WA_GREEN)}
          >
            <MessageCircle /> {t("outreach.openWhatsApp")}
          </a>
          {opened && !suggested && (
            <>
              <Button size="sm" variant="outline" loading={sent.isPending} onClick={() => sent.mutate()}>
                <Check /> {t("approvals.iSentIt")}
              </Button>
              <Button size="sm" variant="ghost" loading={notSent.isPending} onClick={() => notSent.mutate()}>
                <X /> {t("whatsapp.notSent")}
              </Button>
            </>
          )}
          {opened && suggested && (
            <Button size="sm" variant="outline" loading={sent.isPending} onClick={() => sent.mutate()}>
              <Check /> {t("approvals.iSentIt")}
            </Button>
          )}
        </div>
      )}
      {!link && <p className="mt-2 text-xs text-danger">{t("whatsapp.badNumber")}</p>}
      {confirmEl}
    </li>
  );
}
