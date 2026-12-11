import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Bot, Check, ClipboardPaste, ExternalLink, Inbox, Mail, MessageCircle, Phone, RotateCcw, Search, Send } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { toast } from "sonner";

import { CategoryBadge, HotIcon, PasteReplyDialog, WhatsAppButton } from "@/components/outreach/OutreachBits";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, FullPageSpinner, PageHeader } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtDateTime, fmtRelative } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { STAGE_TONE } from "@/lib/leads";
import { CATEGORIES, catKey, useInboxCounts, useOutreachChanged, type ReplyRow } from "@/lib/outreach";
import type { Stage } from "@/lib/types";
import { cn } from "@/lib/utils";

const VIEWS = ["open", "hot", "handled", "all"] as const;
const CHANNEL_ICON = { email: Mail, whatsapp: MessageCircle, call: Phone, other: Inbox } as const;

/** Replies from leads, read by Nusrat: what kind, a summary and a suggested answer. A person answers. */
export function InboxPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [view, setView] = useState<(typeof VIEWS)[number]>("open");
  const [q, setQ] = useState("");
  const [pasteOpen, setPasteOpen] = useState(false);
  const counts = useInboxCounts();
  const list = useQuery({
    queryKey: ["inbox", view, q],
    queryFn: () => api.get<ReplyRow[]>(`/inbox?view=${view}${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`),
    refetchInterval: 30_000,
  });
  const rows = useMemo(() => list.data ?? [], [list.data]);
  const wanted = Number(params.get("reply")) || null;
  const current = rows.find((r) => r.id === wanted) ?? rows[0] ?? null;

  useEffect(() => {
    // a link to a reply that is not in this view (e.g. already handled): show everything
    if (wanted && list.data && !list.data.some((r) => r.id === wanted) && view !== "all") setView("all");
  }, [wanted, list.data, view]);

  const select = (id: number) => {
    const next = new URLSearchParams(params);
    next.set("reply", String(id));
    setParams(next, { replace: true });
  };

  return (
    <div>
      <PageHeader
        title={t("inbox.title")}
        subtitle={t("inbox.subtitle")}
        action={
          <Button onClick={() => setPasteOpen(true)}>
            <ClipboardPaste /> {t("inbox.paste")}
          </Button>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-border bg-surface p-0.5" role="tablist">
          {VIEWS.map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={cn(
                "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                view === v ? "bg-primary-soft text-primary" : "text-muted hover:text-text",
              )}
            >
              {t(`inbox.views.${v}`)}
              {v === "open" && counts.data ? ` (${counts.data.open})` : ""}
              {v === "hot" && counts.data?.hot ? ` (${counts.data.hot})` : ""}
            </button>
          ))}
        </div>
        <div className="relative ml-auto w-full sm:w-64">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("inbox.search")} className="pl-9" />
        </div>
      </div>

      {list.isLoading ? (
        <FullPageSpinner />
      ) : !rows.length ? (
        <Card>
          <EmptyState icon={<Inbox />} title={t(view === "open" ? "inbox.emptyOpen" : "inbox.empty")}>
            {t("inbox.emptyHint")}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid items-start gap-5 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <Card className={cn("overflow-hidden lg:sticky lg:top-4", wanted && "hidden lg:block")}>
            <ul className="max-h-[72vh] divide-y divide-border overflow-y-auto">
              {rows.map((r) => {
                const Icon = CHANNEL_ICON[r.channel] ?? Inbox;
                return (
                  <li key={r.id}>
                    <button
                      type="button"
                      onClick={() => select(r.id)}
                      aria-current={r.id === current?.id || undefined}
                      className={cn("w-full px-4 py-3 text-left hover:bg-surface-2", r.id === current?.id && "bg-primary-soft/60 hover:bg-primary-soft/60")}
                    >
                      <span className="flex items-center gap-2">
                        {r.hot && <HotIcon className="size-3.5" />}
                        <span className={cn("min-w-0 flex-1 truncate text-sm", r.status === "new" || r.status === "read" ? "font-semibold" : "text-muted")}>
                          {r.lead?.name ?? r.from}
                        </span>
                        <span className="shrink-0 text-[11px] text-muted">{fmtRelative(r.received_at)}</span>
                      </span>
                      <span className="mt-1 flex items-center gap-1.5">
                        <Icon className="size-3.5 shrink-0 text-muted" />
                        <span className="min-w-0 flex-1 truncate text-xs text-muted">{r.summary ?? r.text}</span>
                        <CategoryBadge r={r} />
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </Card>
          {current && (
            <div className={cn("min-w-0", !wanted && "hidden lg:block")}>
              <Button
                variant="ghost"
                size="sm"
                className="mb-2 lg:hidden"
                onClick={() => {
                  const next = new URLSearchParams(params);
                  next.delete("reply");
                  setParams(next, { replace: true });
                }}
              >
                <ArrowLeft /> {t("inbox.back")}
              </Button>
              <ReplyDetail key={current.id} r={current} />
            </div>
          )}
        </div>
      )}
      <PasteReplyDialog open={pasteOpen} onOpenChange={setPasteOpen} onDone={(r) => select(r.id)} />
    </div>
  );
}

function ReplyDetail({ r }: { r: ReplyRow }) {
  const { t } = useTranslation();
  const can = usePerm();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [answer, setAnswer] = useState(r.answer ?? "");
  const lead = r.lead;
  const Icon = CHANNEL_ICON[r.channel] ?? Inbox;
  const done = r.status === "handled" || r.status === "ignored";

  const read = useMutation({
    mutationFn: () => api.post<ReplyRow>(`/replies/${r.id}/read`),
    onSuccess: (x) => {
      toast.success(t("inbox.savedRead", { cat: t(`inbox.cat.${catKey(x.category ?? "")}`, { defaultValue: x.category ?? "" }) }));
      void changed();
    },
    onError: toastError,
  });
  const setCategory = useMutation({
    mutationFn: (category: string) => api.patch<ReplyRow>(`/replies/${r.id}`, { category }),
    onSuccess: () => void changed(),
    onError: toastError,
  });
  const handled = useMutation({
    mutationFn: (h: boolean) => api.post(`/replies/${r.id}/handled`, { handled: h }),
    onSuccess: () => void changed(),
    onError: toastError,
  });
  const send = useMutation({
    mutationFn: (channel: "email" | "whatsapp") => api.post(`/replies/${r.id}/answer`, { channel, text: answer }),
    onSuccess: (_x, channel) => {
      toast.success(channel === "email" ? t("inbox.emailSent") : t("inbox.waRecorded"));
      void changed();
    },
    onError: toastError,
  });

  return (
    <div className="min-w-0 space-y-4">
      <Card>
        <div className="flex flex-wrap items-start gap-3 px-5 py-4">
          <div className="min-w-0 flex-1">
            <h2 className="flex items-center gap-2 text-lg font-semibold">
              {r.hot && <HotIcon />}
              {lead?.name ?? r.from}
            </h2>
            <p className="mt-0.5 text-sm text-muted">
              {[lead?.contact_name && `${lead.contact_name}${lead.contact_role ? `, ${lead.contact_role}` : ""}`, lead?.city].filter(Boolean).join(" · ")}
            </p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <CategoryBadge r={r} />
              {lead && <Badge tone={STAGE_TONE[lead.stage as Stage] ?? "neutral"}>{t(`stages.${lead.stage}`)}</Badge>}
              {done && <Badge tone="success">{t("inbox.handled")}</Badge>}
            </div>
          </div>
          {lead && (
            <Link to={`?lead=${lead.id}`} className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">
              {t("approvals.openLead")} <ExternalLink className="size-3" />
            </Link>
          )}
        </div>
      </Card>

      <Card>
        <CardHeader
          title={
            <span className="flex items-center gap-2">
              <Icon className="size-4 text-muted" /> {t("inbox.theirReply")}
            </span>
          }
          subtitle={`${t(`inbox.channels.${r.channel}`)} · ${fmtDateTime(r.received_at)}${r.from ? ` · ${r.from}` : ""}`}
        />
        <div className="px-5 py-4">
          {r.subject && <p className="mb-2 text-sm font-medium">{r.subject}</p>}
          <p className="text-sm leading-relaxed whitespace-pre-wrap">{r.text}</p>
        </div>
      </Card>

      <Card>
        <CardHeader
          title={
            <span className="flex items-center gap-2">
              <Bot className="size-4 text-muted" /> {t("inbox.nusratRead")}
            </span>
          }
          action={
            !r.classified_at ? (
              <Button size="sm" onClick={() => read.mutate()} loading={read.isPending}>
                {t("inbox.readWithAi")}
              </Button>
            ) : undefined
          }
        />
        <div className="space-y-3 px-5 py-4 text-sm">
          {r.classified_at ? (
            <>
              {r.summary && <p>{r.summary}</p>}
              <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted">
                {r.confidence != null && <span>{t("inbox.confidence", { n: Math.round(r.confidence * 100) })}</span>}
                {r.timeline_months != null && <span>{t("inbox.timeline", { n: r.timeline_months })}</span>}
                {r.student_count != null && <span>{t("inbox.students", { n: r.student_count })}</span>}
              </div>
            </>
          ) : (
            <p className="text-muted">{r.error ? t("inbox.readFailed", { error: r.error }) : t("inbox.notReadYet")}</p>
          )}
          <Field label={t("inbox.category")} hint={t("inbox.categoryHint")}>
            {(id) => (
              <Select
                id={id}
                value={r.category ?? ""}
                disabled={setCategory.isPending}
                onChange={(e) => e.target.value && setCategory.mutate(e.target.value)}
                className="sm:w-64"
              >
                {!r.category && <option value="">—</option>}
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {t(`inbox.cat.${catKey(c)}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
      </Card>

      <Card>
        <CardHeader title={t("inbox.answer")} subtitle={r.answer ? t("inbox.answerByNusrat") : t("inbox.answerOwn")} />
        <div className="space-y-3 px-5 py-4">
          <Textarea value={answer} onChange={(e) => setAnswer(e.target.value)} className="min-h-32" maxLength={8000} placeholder={t("inbox.answerPlaceholder")} />
          <div className="flex flex-wrap items-center gap-2">
            {lead?.email && can("inbox.reply") && (
              <Button
                size="sm"
                disabled={!answer.trim()}
                loading={send.isPending && send.variables === "email"}
                onClick={() => ask(t("inbox.sendConfirm", { to: r.channel === "email" && r.from ? r.from : lead.email }), () => send.mutateAsync("email"), false)}
              >
                <Send /> {t("inbox.sendEmail")}
              </Button>
            )}
            {(lead?.whatsapp || lead?.phone) && answer.trim() && (
              <>
                <WhatsAppButton to={lead.whatsapp || lead.phone} text={answer} />
                <Button size="sm" variant="outline" loading={send.isPending && send.variables === "whatsapp"} onClick={() => send.mutate("whatsapp")}>
                  <Check /> {t("approvals.iSentIt")}
                </Button>
              </>
            )}
            <span className="flex-1" />
            {done ? (
              <Button size="sm" variant="ghost" onClick={() => handled.mutate(false)} loading={handled.isPending}>
                <RotateCcw /> {t("inbox.reopen")}
              </Button>
            ) : (
              <Button size="sm" variant="outline" onClick={() => handled.mutate(true)} loading={handled.isPending}>
                <Check /> {t("inbox.markHandled")}
              </Button>
            )}
          </div>
          <p className="text-xs text-muted">{t("inbox.answerHint")}</p>
        </div>
      </Card>
      {confirmEl}
    </div>
  );
}
