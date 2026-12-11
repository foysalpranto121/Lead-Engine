import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, ListPlus, MessageCircle, Phone, PhoneCall } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { CopyButton } from "@/components/outreach/OutreachBits";
import { Button, buttonStyles } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Badge, Card, EmptyState, FullPageSpinner, PageHeader } from "@/components/ui/misc";
import { TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { fmtPhone, intentTone, STAGE_TONE } from "@/lib/leads";
import { useOutreachChanged } from "@/lib/outreach";
import type { Stage } from "@/lib/types";
import { cn } from "@/lib/utils";
import { CallsHistory } from "@/pages/CatalogPages";

interface TodayCall {
  id: number;
  ref: string;
  date: string;
  lead_id: number;
  institution: string | null;
  contact: string | null;
  role: string | null;
  phone: string | null;
  whatsapp_link: string | null;
  product: string | null;
  reason: string | null;
  script: string | null;
  outcome: string | null;
  callback_date: string | null;
  notes: string | null;
  caller: string | null;
  lead: {
    id: number;
    name: string;
    stage: string;
    intent_label: string | null;
    intent_score: number | null;
    call_count: number;
    last_call_outcome: string | null;
    city: string | null;
  } | null;
}

interface TodayData {
  date: string;
  calls: TodayCall[];
  outcomes: string[];
}

const GOOD = new Set(["interested", "demo_booked", "send_whatsapp"]);
const BAD = new Set(["not_interested", "wrong_number"]);

/** Today's call list (Rakib's), with the script, and the outcome of every call; plus all earlier lists. */
export function CallsPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState("today");
  return (
    <div>
      <PageHeader title={t("nav.calls")} subtitle={t("callsPage.subtitle")} action={<MakeList />} />
      <Tabs
        value={tab}
        onValueChange={setTab}
        tabs={[
          { value: "today", label: t("callsPage.today") },
          { value: "all", label: t("callsPage.all") },
        ]}
      >
        <TabPanel value="today">
          <Today />
        </TabPanel>
        <TabPanel value="all">
          <CallsHistory />
        </TabPanel>
      </Tabs>
    </div>
  );
}

/** Runs Rakib once now (free: it only writes the list). */
function MakeList() {
  const { t } = useTranslation();
  const can = usePerm();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const run = useMutation({
    mutationFn: () => api.post<{ summary: string | null; status: string }>("/agents/rakib/run?wait=true", { mode: "live" }),
    onSuccess: (r) => {
      toast(r.summary ?? t("callsPage.made"));
      void changed();
    },
    onError: toastError,
  });
  if (!can("agents.control")) return null;
  return (
    <>
      <Button variant="outline" loading={run.isPending} onClick={() => ask(t("callsPage.makeConfirm"), () => run.mutateAsync(), false)}>
        <ListPlus /> {t("callsPage.make")}
      </Button>
      {confirmEl}
    </>
  );
}

function Today() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["calls-today"], queryFn: () => api.get<TodayData>("/calls/today"), refetchInterval: 60_000 });
  if (q.isLoading) return <FullPageSpinner />;
  if (q.isError || !q.data) return <EmptyState title={t("errors.unknown")} />;
  const { calls, outcomes } = q.data;
  const done = calls.filter((c) => c.outcome).length;
  if (!calls.length) {
    return (
      <Card>
        <EmptyState icon={<PhoneCall />} title={t("callsPage.empty")}>
          {t("callsPage.emptyHint")}
        </EmptyState>
      </Card>
    );
  }
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{t("callsPage.progress", { done, total: calls.length, date: fmtDate(q.data.date) })}</p>
      {calls.map((c) => (
        <CallCard key={c.id} c={c} outcomes={outcomes} />
      ))}
    </div>
  );
}

function CallCard({ c, outcomes }: { c: TodayCall; outcomes: string[] }) {
  const { t } = useTranslation();
  const can = usePerm();
  const changed = useOutreachChanged();
  const toastError = useToastError();
  const [outcome, setOutcome] = useState(c.outcome ?? "");
  const [callback, setCallback] = useState(c.callback_date ?? "");
  const [notes, setNotes] = useState(c.notes ?? "");
  const [open, setOpen] = useState(!c.outcome);
  const save = useMutation({
    mutationFn: () => api.patch(`/calls/${c.id}`, { outcome, callback_date: outcome === "call_back" && callback ? callback : null, notes: notes || null }),
    onSuccess: () => {
      toast.success(t("callsPage.saved", { name: c.lead?.name ?? c.institution }));
      setOpen(false);
      void changed();
    },
    onError: toastError,
  });
  const l = c.lead;
  return (
    <Card className={cn("overflow-hidden", c.outcome && "opacity-80")}>
      <div className="flex flex-wrap items-start gap-3 px-5 py-4">
        <span className={cn("mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl", c.outcome ? "bg-success-soft text-success" : "bg-primary-soft text-primary")}>
          {c.outcome ? <Check className="size-4" /> : <Phone className="size-4" />}
        </span>
        <div className="min-w-[12rem] flex-1">
          <Link to={`?lead=${c.lead_id}`} className="font-semibold hover:text-primary">
            {l?.name ?? c.institution}
          </Link>
          <p className="mt-0.5 text-sm text-muted">
            {[c.contact === "Principal / office" && c.role ? null : c.contact, c.role, l?.city].filter(Boolean).join(" · ")}
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {l && <Badge tone={STAGE_TONE[l.stage as Stage] ?? "neutral"}>{t(`stages.${l.stage}`)}</Badge>}
            {l?.intent_label && <Badge tone={intentTone(l.intent_label)}>{l.intent_score ?? l.intent_label}</Badge>}
            {l && l.call_count > 0 && <Badge>{t("callsPage.calledBefore", { count: l.call_count })}</Badge>}
            {c.outcome && <Badge tone={GOOD.has(c.outcome) ? "success" : BAD.has(c.outcome) ? "danger" : "primary"}>{t(`callsPage.outcome.${c.outcome}`, { defaultValue: c.outcome })}</Badge>}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {c.phone && (
            <a href={`tel:+${c.phone}`} className={buttonStyles({ size: "sm" })}>
              <Phone /> {fmtPhone(c.phone)}
            </a>
          )}
          {c.whatsapp_link && (
            <a href={c.whatsapp_link} target="_blank" rel="noreferrer" className={buttonStyles({ size: "sm", variant: "outline" })} aria-label="WhatsApp">
              <MessageCircle className="text-[#25D366]" />
            </a>
          )}
        </div>
      </div>
      {c.reason && <p className="border-t border-border px-5 py-2.5 text-sm"><span className="text-xs font-semibold text-muted">{t("callsPage.why")}: </span>{c.reason}</p>}
      {c.script && (
        <div className="border-t border-border px-5 py-3">
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs font-semibold text-muted">{t("calls.script")}</p>
            <CopyButton text={c.script} />
          </div>
          <p className="mt-1 rounded-lg bg-surface-2 px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap">{c.script}</p>
        </div>
      )}
      {can("calls.log") && (
        <div className="border-t border-border px-5 py-3">
          {!open ? (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-muted">
                {t("callsPage.loggedBy", { name: c.caller ?? "—" })}
                {c.callback_date && ` · ${t("calls.callback", { date: fmtDate(c.callback_date) })}`}
                {c.notes && ` · ${c.notes}`}
              </span>
              <Button variant="ghost" size="sm" onClick={() => setOpen(true)}>
                {t("common.change")}
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <p className="text-xs font-semibold text-muted">{t("callsPage.howWent")}</p>
              <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={t("callsPage.howWent")}>
                {outcomes.map((o) => (
                  <button
                    key={o}
                    type="button"
                    role="radio"
                    aria-checked={outcome === o}
                    onClick={() => setOutcome(o)}
                    className={cn(
                      "rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors",
                      outcome === o
                        ? GOOD.has(o)
                          ? "border-success bg-success-soft text-success"
                          : BAD.has(o)
                            ? "border-danger bg-danger-soft text-danger"
                            : "border-primary bg-primary-soft text-primary"
                        : "border-border text-muted hover:text-text",
                    )}
                  >
                    {t(`callsPage.outcome.${o}`)}
                  </button>
                ))}
              </div>
              <div className="grid gap-3 sm:grid-cols-[12rem_1fr]">
                {outcome === "call_back" && (
                  <Field label={t("callsPage.callbackDate")}>
                    {(id) => <Input id={id} type="date" value={callback} onChange={(e) => setCallback(e.target.value)} />}
                  </Field>
                )}
                <Field label={t("callsPage.notes")} optional className={outcome === "call_back" ? "" : "sm:col-span-2"}>
                  {(id) => <Input id={id} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} placeholder={t("callsPage.notesPlaceholder")} />}
                </Field>
              </div>
              <div className="flex items-center gap-2">
                <Button size="sm" disabled={!outcome} loading={save.isPending} onClick={() => save.mutate()}>
                  {t("common.save")}
                </Button>
                <p className="text-xs text-muted">{outcome ? t(`callsPage.effect.${outcome}`, { defaultValue: "" }) : ""}</p>
              </div>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
