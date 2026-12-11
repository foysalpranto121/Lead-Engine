import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, ClipboardCheck, ExternalLink, Mail, MessageCircle, Phone, RefreshCw, SkipForward, Sparkles } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { Checks, CopyButton, GuideView, MessageStatus, useKindText, WhatsAppButton, WrittenBy } from "@/components/outreach/OutreachBits";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import { useToastError } from "@/lib/hooks";
import { intentTone, STAGE_TONE } from "@/lib/leads";
import { isTyping, useOutreachChanged, WA_MAX, type ApprovalItem, type ApprovalsData, type OutMessage } from "@/lib/outreach";
import type { Stage } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Sadia's drafts, one lead at a time: read, edit, approve or skip. Nothing is sent from here. */
export function ApprovalsPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["approvals"], queryFn: () => api.get<ApprovalsData>("/approvals"), refetchInterval: 30_000 });
  const [selected, setSelected] = useState<number | null>(null);
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const index = Math.max(0, items.findIndex((i) => i.lead.id === selected));
  const current = items[index] ?? null;

  const go = useCallback(
    (step: number) => {
      if (!items.length) return;
      const next = items[Math.min(items.length - 1, Math.max(0, index + step))];
      setSelected(next.lead.id);
    },
    [items, index],
  );

  if (q.isLoading) return <FullPageSpinner />;
  if (q.isError || !q.data) return <EmptyState title={t("errors.unknown")} />;
  const data = q.data;

  return (
    <div>
      <PageHeader
        title={t("approvals.title")}
        subtitle={t("approvals.subtitle")}
        action={
          items.length > 0 && (
            <p className="text-xs text-muted">
              <Kbd>A</Kbd> {t("approvals.approve")} · <Kbd>S</Kbd> {t("approvals.skip")} · <Kbd>R</Kbd> {t("approvals.rewrite")} · <Kbd>→</Kbd>{" "}
              {t("approvals.next")}
            </p>
          )
        }
      />
      {!data.sender.email_set && (
        <div className="mb-4 rounded-xl border border-warning/40 bg-warning-soft px-4 py-3 text-sm">
          <p className="font-medium text-warning">{t("approvals.noSender")}</p>
          <p className="mt-0.5 text-muted">
            {t("approvals.noSenderHint")}{" "}
            <Link to="/settings/integrations" className="text-primary hover:underline">
              {t("nav.integrations")}
            </Link>
          </p>
        </div>
      )}
      {!items.length ? (
        <Card>
          <EmptyState icon={<ClipboardCheck />} title={t("approvals.empty")}>
            {t("approvals.emptyHint")}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)] xl:grid-cols-[20rem_minmax(0,1fr)]">
          <Card className="hidden overflow-hidden lg:sticky lg:top-4 lg:block">
            <div className="border-b border-border px-4 py-3 text-sm font-semibold">
              {t("approvals.waiting", { count: data.total })}
            </div>
            <ul className="max-h-[70vh] divide-y divide-border overflow-y-auto">
              {items.map((it) => (
                <QueueRow key={it.lead.id} item={it} active={it.lead.id === current?.lead.id} onClick={() => setSelected(it.lead.id)} />
              ))}
            </ul>
          </Card>
          {current && (
            <Detail
              key={current.lead.id + ":" + current.drafts.map((d) => d.id).join(",")}
              item={current}
              position={index + 1}
              total={items.length}
              onNext={() => go(1)}
              onPrev={() => go(-1)}
              onDone={() => {
                const next = items[index + 1] ?? items[index - 1];
                setSelected(next ? next.lead.id : null);
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}

function Kbd({ children }: { children: string }) {
  return <kbd className="rounded border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-text">{children}</kbd>;
}

function QueueRow({ item, active, onClick }: { item: ApprovalItem; active: boolean; onClick: () => void }) {
  const { t } = useTranslation();
  const kind = useKindText();
  const l = item.lead;
  const problems = item.drafts.some((d) => (d.meta.problems ?? []).length > 0);
  return (
    <li>
      <button
        type="button"
        onClick={onClick}
        aria-current={active || undefined}
        className={cn("w-full px-4 py-3 text-left transition-colors hover:bg-surface-2", active && "bg-primary-soft/60 hover:bg-primary-soft/60")}
      >
        <span className="flex items-center gap-2">
          <span className="min-w-0 flex-1 truncate text-sm font-medium">{l.name}</span>
          {l.intent_label && <Badge tone={intentTone(l.intent_label)}>{l.intent_score ?? l.intent_label}</Badge>}
        </span>
        <span className="mt-1 flex items-center gap-1.5 text-xs text-muted">
          {item.drafts.some((d) => d.channel === "email") && <Mail className="size-3.5" aria-label="email" />}
          {item.drafts.some((d) => d.channel === "whatsapp") && <MessageCircle className="size-3.5" aria-label="WhatsApp" />}
          <span className="truncate">{[kind(item.drafts[0]), l.city].filter(Boolean).join(" · ")}</span>
          {problems && <span className="ml-auto size-2 shrink-0 rounded-full bg-danger" title={t("approvals.hasProblems")} />}
        </span>
      </button>
    </li>
  );
}

function Detail({
  item,
  position,
  total,
  onNext,
  onPrev,
  onDone,
}: {
  item: ApprovalItem;
  position: number;
  total: number;
  onNext: () => void;
  onPrev: () => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const kind = useKindText();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const l = item.lead;
  const email = item.drafts.find((d) => d.channel === "email") ?? null;
  const wa = item.drafts.find((d) => d.channel === "whatsapp") ?? null;
  const [subject, setSubject] = useState(email?.subject ?? "");
  const [body, setBody] = useState(email?.body ?? "");
  const [waText, setWaText] = useState(wa?.body ?? "");
  const [rewriteOpen, setRewriteOpen] = useState(false);
  const isFirst = item.kind === "first";

  const approve = useMutation({
    mutationFn: () => {
      const edits = [];
      if (email && (subject !== (email.subject ?? "") || body !== email.body)) edits.push({ id: email.id, subject, body });
      if (wa && waText !== wa.body) edits.push({ id: wa.id, body: waText });
      return api.post(`/approvals/${l.id}/approve`, { edits });
    },
    onSuccess: () => {
      toast.success(t("approvals.approved", { name: l.name }));
      onDone();
      void changed();
    },
    onError: toastError,
  });
  const skip = useMutation({
    mutationFn: () => api.post(`/approvals/${l.id}/skip`, {}),
    onSuccess: () => {
      toast(isFirst ? t("approvals.skipped", { name: l.name }) : t("approvals.stopped", { name: l.name }));
      onDone();
      void changed();
    },
    onError: toastError,
  });
  const waSent = useMutation({
    mutationFn: async () => {
      if (wa && waText !== wa.body) await api.patch(`/messages/${wa.id}`, { body: waText });
      return api.post(`/messages/${wa!.id}/sent`);
    },
    onSuccess: () => {
      toast.success(t("approvals.waRecorded"));
      void changed();
    },
    onError: toastError,
  });

  const askSkip = useCallback(
    () => ask(isFirst ? t("approvals.skipConfirm", { name: l.name }) : t("approvals.stopConfirm", { name: l.name }), () => skip.mutateAsync()),
    [ask, isFirst, l.name, skip, t],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e)) return;
      const k = e.key.toLowerCase();
      if (k === "a" && !approve.isPending) {
        e.preventDefault();
        approve.mutate();
      } else if (k === "s") {
        e.preventDefault();
        askSkip();
      } else if (k === "r" && isFirst) {
        e.preventDefault();
        setRewriteOpen(true);
      } else if (e.key === "ArrowRight" || k === "j") {
        e.preventDefault();
        onNext();
      } else if (e.key === "ArrowLeft" || k === "k") {
        e.preventDefault();
        onPrev();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [approve, askSkip, isFirst, onNext, onPrev]);

  return (
    <div className="min-w-0 space-y-4">
      <Card>
        <div className="flex flex-wrap items-start gap-3 px-5 py-4">
          <div className="w-full min-w-0 sm:w-auto sm:flex-1">
            <h2 className="text-lg leading-snug font-semibold">{l.name}</h2>
            <p className="mt-0.5 text-sm text-muted">{[l.type?.replace(/_/g, " "), l.city, l.contact_name && `${l.contact_name}${l.contact_role ? `, ${l.contact_role}` : ""}`].filter(Boolean).join(" · ")}</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge tone="primary">{kind(item.drafts[0])}</Badge>
              <Badge tone={STAGE_TONE[l.stage as Stage] ?? "neutral"}>{t(`stages.${l.stage}`)}</Badge>
              {l.intent_label && (
                <Badge tone={intentTone(l.intent_label)}>
                  {l.intent_label}
                  {l.intent_score != null && ` · ${l.intent_score}`}
                </Badge>
              )}
            </div>
          </div>
          <div className="flex items-center gap-1">
            <span className="mr-1 text-xs text-muted tabular-nums">
              {position} / {total}
            </span>
            <Button variant="ghost" size="icon" onClick={onPrev} aria-label={t("approvals.prev")} disabled={position <= 1}>
              <ArrowLeft />
            </Button>
            <Button variant="ghost" size="icon" onClick={onNext} aria-label={t("approvals.next")} disabled={position >= total}>
              <ArrowRight />
            </Button>
            <Link to={`?lead=${l.id}`} className="ml-1 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">
              {t("approvals.openLead")} <ExternalLink className="size-3" />
            </Link>
          </div>
        </div>
        {(l.noticed.length > 0 || l.pain_summary) && (
          <div className="border-t border-border px-5 py-3 text-sm">
            <p className="text-xs font-semibold text-muted">{t("approvals.noticed")}</p>
            <p className="mt-0.5">{l.noticed.length ? l.noticed.join(" · ") : l.pain_summary}</p>
          </div>
        )}
      </Card>

      {email && (
        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <Mail className="size-4 text-muted" /> {t("approvals.email")}
              </span>
            }
            subtitle={t("approvals.to", { to: `${email.to_name ? `${email.to_name} ` : ""}<${email.to}>` })}
            action={<MessageStatus m={email} />}
          />
          <div className="space-y-3 px-5 py-4">
            <Field label={t("approvals.subject")}>{(id) => <Input id={id} value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={300} />}</Field>
            <Field label={t("approvals.body")}>
              {(id) => <Textarea id={id} value={body} onChange={(e) => setBody(e.target.value)} className="min-h-72 font-[inherit] leading-relaxed" maxLength={20000} />}
            </Field>
            <Checks m={email} />
            <Quality m={email} dirty={subject !== (email.subject ?? "") || body !== email.body} />
            <Compliance m={email} />
            <EmailFormat m={email} dirty={subject !== (email.subject ?? "") || body !== email.body} />
            <WrittenBy m={email} />
          </div>
        </Card>
      )}

      {wa && (
        <Card>
          <CardHeader
            title={
              <span className="flex items-center gap-2">
                <MessageCircle className="size-4 text-[#25D366]" /> WhatsApp
              </span>
            }
            subtitle={t("approvals.waTo", { to: wa.to })}
            action={<MessageStatus m={wa} />}
          />
          <div className="space-y-3 px-5 py-4">
            <Textarea value={waText} onChange={(e) => setWaText(e.target.value)} className="min-h-36" maxLength={4000} aria-label="WhatsApp" />
            <div className="flex flex-wrap items-center gap-2">
              <span className={cn("text-xs tabular-nums", waText.length > WA_MAX + 60 ? "text-danger" : "text-muted")}>
                {t("approvals.chars", { n: waText.length })}
              </span>
              <span className="flex-1" />
              <WhatsAppButton to={wa.to} text={waText} />
              <Button variant="outline" size="sm" loading={waSent.isPending} onClick={() => waSent.mutate()}>
                <Check /> {t("approvals.iSentIt")}
              </Button>
            </div>
            <p className="text-xs text-muted">{t("approvals.waHint")}</p>
            {!email && <Checks m={wa} />}
          </div>
        </Card>
      )}

      {l.call_line && (
        <Card>
          <div className="flex flex-wrap items-center gap-3 px-5 py-3">
            <Phone className="size-4 shrink-0 text-muted" />
            <p className="min-w-0 flex-1 text-sm">
              <span className="text-xs font-semibold text-muted">{t("approvals.callLine")}: </span>
              {l.call_line}
            </p>
            <CopyButton text={l.call_line} />
          </div>
        </Card>
      )}

      {item.guide && (
        <Card>
          <CardHeader title={t("guide.title")} subtitle={t("guide.by")} />
          <div className="px-5 py-4">
            <GuideView guide={item.guide} compact />
          </div>
        </Card>
      )}

      <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center gap-2 rounded-2xl border border-border bg-surface/95 px-4 py-3 shadow-card backdrop-blur">
        <Button onClick={() => approve.mutate()} loading={approve.isPending}>
          <Check /> {t("approvals.approve")} <Kbd>A</Kbd>
        </Button>
        <Button variant="outline" onClick={askSkip} disabled={skip.isPending}>
          <SkipForward /> {isFirst ? t("approvals.skip") : t("approvals.stop")} <Kbd>S</Kbd>
        </Button>
        {isFirst && (
          <Button variant="outline" onClick={() => setRewriteOpen(true)}>
            <RefreshCw /> {t("approvals.rewrite")} <Kbd>R</Kbd>
          </Button>
        )}
        <span className="flex-1" />
        <p className="text-xs text-muted">
          {email ? t("approvals.approveHint") : t("approvals.approveHintWa")} · {fmtRelative(item.drafts[0].created_at)}
        </p>
      </div>
      <RewriteDialog open={rewriteOpen} onOpenChange={setRewriteOpen} leadId={l.id} name={l.name} drafts={item.drafts} />
      {confirmEl}
    </div>
  );
}

function scoreTone(n: number) {
  return n >= 80 ? "success" : n >= 60 ? "warning" : "danger";
}

/** Before a person reads it: Rumi's review, how likely it is to reach the inbox, and whether the address exists. */
function Quality({ m, dirty }: { m: OutMessage; dirty: boolean }) {
  const { t } = useTranslation();
  const r = m.meta.review;
  const inbox = m.meta.deliverability;
  const verify = m.meta.verify;
  if (!r && !inbox && !verify) return null;
  const notes = [...(r?.unsupported ?? []).map((x) => ({ text: t("quality.unsupported", { claim: x }), bad: true })),
    ...(r?.issues ?? []).map((x) => ({ text: x, bad: false }))];
  const inboxNotes = (inbox?.issues ?? []).map((x) => x.replace(/^-\d+:\s*/, ""));
  return (
    <div className="rounded-tile border border-border bg-surface-2/60 px-3 py-2.5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {r ? (
          <Badge tone={r.grounded === false ? "danger" : scoreTone(r.score)}>
            {t("quality.review", { name: t("agents.rumi.name"), score: r.score })}
          </Badge>
        ) : (
          <Badge>{t("quality.notReviewed", { name: t("agents.rumi.name") })}</Badge>
        )}
        {inbox && <Badge tone={scoreTone(inbox.score)}>{t("quality.inbox", { score: inbox.score })}</Badge>}
        {verify && (
          <Badge tone={verify === "valid" ? "success" : verify === "invalid" ? "danger" : "warning"}>{t(`quality.verify.${verify}`)}</Badge>
        )}
        {m.meta.review_round ? (
          <span className="text-xs text-muted">{t("quality.rewritten", { score: m.meta.previous_review ?? "?" })}</span>
        ) : null}
      </div>
      {r?.summary && <p className="mt-1.5 text-[13px] text-text">{r.summary}</p>}
      {notes.length > 0 && (
        <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px]">
          {notes.map((n) => (
            <li key={n.text} className={n.bad ? "text-danger" : "text-text"}>
              {n.text}
            </li>
          ))}
        </ul>
      )}
      {inboxNotes.length > 0 && (
        <p className="mt-1.5 text-[13px] text-muted">
          {t("quality.inboxNotes")} {inboxNotes.join("; ")}
        </p>
      )}
      {dirty && <p className="mt-1.5 text-xs text-muted">{t("quality.dirty")}</p>}
    </div>
  );
}

/** Laila's check of an email to a lead abroad: the law that applies, what it asks, and a person's override. */
function Compliance({ m }: { m: OutMessage }) {
  const { t } = useTranslation();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const c = m.meta.compliance;
  const override = useMutation({
    mutationFn: (v: boolean) => api.patch(`/messages/${m.id}`, { compliance_override: v }),
    onSuccess: () => void changed(),
    onError: toastError,
  });
  if (!c || c.region === "bd" || (!c.issues.length && !c.block)) return null;
  return (
    <div className={cn("rounded-tile border px-3 py-2.5 text-sm", c.block ? "border-danger/30 bg-danger-soft" : "border-warning/30 bg-warning-soft")}>
      <p className={cn("font-semibold", c.block ? "text-danger" : "text-warning")}>
        {c.block ? t("compliance.held", { law: c.law, name: t("agents.laila.name") }) : t("compliance.notes", { law: c.law })}
      </p>
      <ul className="mt-1 list-disc space-y-0.5 pl-5 text-[13px] text-text">
        {c.issues.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
      {c.block && (
        <label className="mt-2 flex items-center gap-2 text-[13px]">
          <input type="checkbox" className="accent-[var(--primary)]" checked={!!m.meta.compliance_override} disabled={override.isPending} onChange={(e) => override.mutate(e.target.checked)} />
          {t("compliance.override")}
        </label>
      )}
    </div>
  );
}

/** Plain text or Tania's designed HTML: the person picks what goes out, and sees the designed one first. */
function EmailFormat({ m, dirty }: { m: OutMessage; dirty: boolean }) {
  const { t } = useTranslation();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const format = m.meta.format ?? "plain";
  const designed = !!m.meta.design_at;
  const tania = t("agents.tania.name");
  const preview = useQuery({
    queryKey: ["message-html", m.id, m.meta.design_at ?? "", m.body, m.subject],
    queryFn: () => api.get<{ html: string; designed: boolean }>(`/messages/${m.id}/html`),
    enabled: format === "html",
  });
  const setFormat = useMutation({
    mutationFn: (f: "plain" | "html") => api.patch(`/messages/${m.id}`, { format: f }),
    onSuccess: () => void changed(),
    onError: toastError,
  });
  const design = useMutation({
    mutationFn: () => api.post(`/messages/${m.id}/design`),
    onSuccess: () => {
      toast.success(t("email.designed", { name: tania }));
      void changed();
    },
    onError: toastError,
  });
  return (
    <div className="overflow-hidden rounded-tile border border-border">
      <div className="flex flex-wrap items-center gap-2 bg-surface-2/60 px-3 py-2">
        <span className="text-[13px] font-semibold">{t("email.format.label")}</span>
        <div className="inline-flex rounded-[10px] border border-border bg-surface p-0.5" role="group" aria-label={t("email.format.label")}>
          {(["plain", "html"] as const).map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={format === f}
              disabled={setFormat.isPending}
              onClick={() => format !== f && setFormat.mutate(f)}
              className={cn(
                "rounded-lg px-3 py-1 text-[13px] font-semibold transition-colors",
                format === f ? "bg-primary-soft text-primary" : "text-muted hover:text-text",
              )}
            >
              {t(`email.format.${f}`)}
            </button>
          ))}
        </div>
        {format === "html" && (
          <Button size="sm" variant="outline" className="ml-auto" loading={design.isPending} onClick={() => design.mutate()}>
            <Sparkles /> {designed ? t("email.redesign", { name: tania }) : t("email.design", { name: tania })}
          </Button>
        )}
      </div>
      {format === "html" && (
        <div className="border-t border-border">
          {dirty && <p className="px-3 pt-2 text-xs text-warning">{t("email.dirty")}</p>}
          {!designed && <p className="px-3 pt-2 text-xs text-muted">{t("email.simple", { name: tania })}</p>}
          {preview.data ? (
            <iframe title={t("email.preview")} sandbox="" srcDoc={preview.data.html} className="mt-2 h-[560px] w-full bg-[#f4f5f6]" />
          ) : (
            <div className="grid h-40 place-items-center">
              <Spinner />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function RewriteDialog({ open, onOpenChange, leadId, name, drafts }: { open: boolean; onOpenChange: (o: boolean) => void; leadId: number; name: string; drafts: OutMessage[] }) {
  const { t } = useTranslation();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [feedback, setFeedback] = useState("");
  const run = useMutation({
    mutationFn: () => api.post<{ problems: string[]; cost: number }>(`/approvals/${leadId}/regenerate`, { feedback: feedback.trim() || null }),
    onSuccess: (r) => {
      toast.success(r.problems.length ? t("approvals.rewrittenProblems", { count: r.problems.length }) : t("approvals.rewritten"));
      setFeedback("");
      onOpenChange(false);
      void changed();
    },
    onError: toastError,
  });
  const fromN8n = drafts.some((d) => d.meta.source === "n8n");
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !run.isPending && onOpenChange(o)}
      title={t("approvals.rewriteTitle", { name })}
      description={t("approvals.rewriteHint")}
      footer={
        <>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={run.isPending}>
            {t("common.cancel")}
          </Button>
          <Button loading={run.isPending} onClick={() => run.mutate()}>
            <RefreshCw /> {t("approvals.rewriteGo")}
          </Button>
        </>
      }
    >
      <Field label={t("approvals.feedback")} optional>
        {(id) => (
          <Textarea
            id={id}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            className="min-h-24"
            maxLength={600}
            placeholder={t("approvals.feedbackPlaceholder")}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) run.mutate();
            }}
          />
        )}
      </Field>
      {fromN8n && <p className="mt-2 text-xs text-muted">{t("approvals.rewriteN8n")}</p>}
    </Dialog>
  );
}
