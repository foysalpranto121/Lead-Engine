import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  AtSign,
  Ban,
  Bot,
  CheckCheck,
  ClipboardPaste,
  Building2,
  ExternalLink,
  FileInput,
  Gauge,
  Globe,
  Lightbulb,
  Mail,
  MessageCircle,
  Pencil,
  PenLine,
  Phone,
  PhoneCall,
  Radar,
  Repeat,
  Reply,
  Send,
  SkipForward,
  Trash2,
  Upload,
  User as UserIcon,
  X,
} from "lucide-react";
import { Dialog as D } from "radix-ui";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";
import { toast } from "sonner";

import { GuideTab, OutreachTab } from "@/components/outreach/LeadOutreach";
import { WA_GREEN } from "@/components/outreach/OutreachBits";
import { Button, buttonStyles } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, EmptyState, Spinner } from "@/components/ui/misc";
import { Dialog, TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, fmtRelative } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { fmtPhone, intentTone, safeUrl, STAGE_TONE, STAGES, useOpenLead } from "@/lib/leads";
import type { CallLine, Contact, Lead, LeadDetail, LeadEvent, Stage, User } from "@/lib/types";
import { cn, waLink, waNumber } from "@/lib/utils";

/** The lead drawer lives in the URL (?lead=ID), so any page can open it and a link can be shared. */
export function LeadDrawerHost() {
  const [params] = useSearchParams();
  const id = Number(params.get("lead")) || null;
  const openLead = useOpenLead();
  return <LeadDrawer id={id} onClose={() => openLead(null)} />;
}

/** Everything that shows leads is refreshed after a change. */
export function useLeadsChanged() {
  const qc = useQueryClient();
  // `gone`: a lead that was just deleted. Its own query is left alone, so it isn't fetched again (a 404).
  return (gone?: number) =>
    Promise.all(
      ["lead", "leads", "facets", "pipeline", "overview", "contacts", "calls"].map((k) =>
        qc.invalidateQueries({ queryKey: [k], predicate: (q) => !(k === "lead" && gone != null && q.queryKey[1] === gone) }),
      ),
    );
}

function LeadDrawer({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["lead", id],
    queryFn: () => api.get<LeadDetail>(`/leads/${id}`),
    enabled: !!id,
  });
  const missing = q.error instanceof ApiError && q.error.status === 404;

  return (
    <D.Root open={!!id} onOpenChange={(o) => !o && onClose()}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[1px]" />
        <D.Content className="fixed inset-y-0 right-0 z-50 flex w-full max-w-2xl flex-col border-l border-border bg-surface shadow-card focus:outline-none">
          {q.data ? (
            <DrawerBody detail={q.data} onClose={onClose} />
          ) : (
            <>
              <D.Title className="sr-only">{t("leads.drawer.title")}</D.Title>
              <D.Description className="sr-only">{t("leads.drawer.title")}</D.Description>
              <div className="flex justify-end p-3">
                <D.Close className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text" aria-label={t("common.close")}>
                  <X className="size-5" />
                </D.Close>
              </div>
              <div className="grid flex-1 place-items-center">
                {missing ? <EmptyState title={t("leads.drawer.missing")} /> : q.isError ? <EmptyState title={t("errors.unknown")} /> : <Spinner />}
              </div>
            </>
          )}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

function DrawerBody({ detail, onClose }: { detail: LeadDetail; onClose: () => void }) {
  const { t } = useTranslation();
  const can = usePerm();
  const lead = detail.lead;
  const [tab, setTab] = useState("overview");
  const [editing, setEditing] = useState(false);
  const changed = useLeadsChanged();
  const toastError = useToastError();
  const [confirmEl, confirm] = useConfirm();

  const patch = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch<Lead>(`/leads/${lead.id}`, body),
    onSuccess: () => void changed(),
    onError: toastError,
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/leads/${lead.id}`),
    onSuccess: () => {
      toast(t("leads.deleted"));
      onClose();
      void changed(lead.id);
    },
    onError: toastError,
  });

  const wa = waLink(lead.whatsapp || lead.phone);
  const tel = waNumber(lead.phone || lead.whatsapp);
  const site = safeUrl(lead.website);
  const fb = safeUrl(lead.fb_page_url);

  return (
    <>
      <div className="border-b border-border px-5 pt-4 pb-4">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 grid size-10 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary">
            <Building2 className="size-5" />
          </span>
          <div className="min-w-0 flex-1">
            <D.Title className="text-lg leading-snug font-semibold break-words">{lead.institution_name}</D.Title>
            <D.Description className="mt-0.5 text-sm text-muted">
              {[lead.city, lead.institution_type, lead.ref].filter(Boolean).join(" · ")}
            </D.Description>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <Badge tone={STAGE_TONE[lead.stage]}>{t(`stages.${lead.stage}`)}</Badge>
              {lead.intent_label && (
                <Badge tone={intentTone(lead.intent_label)}>
                  {lead.intent_label}
                  {lead.intent_score != null && ` · ${lead.intent_score}`}
                </Badge>
              )}
              {lead.source && <Badge>{lead.source}</Badge>}
            </div>
          </div>
          <D.Close className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text" aria-label={t("common.close")}>
            <X className="size-5" />
          </D.Close>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {wa && (
            <a href={wa} target="_blank" rel="noreferrer" className={cn(buttonStyles({ size: "sm" }), WA_GREEN)}>
              <MessageCircle /> WhatsApp
            </a>
          )}
          {tel && (
            <a href={`tel:+${tel}`} className={buttonStyles({ size: "sm", variant: "outline" })}>
              <Phone /> {t("leads.drawer.call")}
            </a>
          )}
          {lead.email && (
            <a href={`mailto:${lead.email}`} className={buttonStyles({ size: "sm", variant: "outline" })}>
              <Mail /> {t("leads.drawer.email")}
            </a>
          )}
          {site && (
            <a href={site} target="_blank" rel="noreferrer noopener" className={buttonStyles({ size: "sm", variant: "ghost" })}>
              <Globe /> {t("leads.drawer.website")}
            </a>
          )}
          {fb && (
            <a href={fb} target="_blank" rel="noreferrer noopener" className={buttonStyles({ size: "sm", variant: "ghost" })}>
              <ExternalLink /> Facebook
            </a>
          )}
        </div>

        {(can("leads.edit") || can("leads.assign")) && (
          <div className="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
            {can("leads.edit") && (
              <Field label={t("leads.col.stage")}>
                {(fid) => (
                  <Select
                    id={fid}
                    value={lead.stage}
                    disabled={patch.isPending}
                    onChange={(e) => patch.mutate({ stage: e.target.value as Stage })}
                  >
                    {STAGES.map((s) => (
                      <option key={s} value={s}>
                        {t(`stages.${s}`)}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            )}
            {can("leads.assign") ? (
              <OwnerSelect
                value={lead.owner_id}
                ownerName={detail.owner_name}
                disabled={patch.isPending}
                onChange={(v) => patch.mutate(v == null ? { clear_owner: true } : { owner_id: v })}
              />
            ) : (
              <Field label={t("leads.col.owner")}>
                {() => <p className="flex h-10 items-center text-sm">{detail.owner_name ?? t("leads.unassigned")}</p>}
              </Field>
            )}
            <div className="flex items-end gap-1">
              {can("leads.edit") && (
                <Button variant="outline" onClick={() => setEditing(true)}>
                  <Pencil /> {t("common.edit")}
                </Button>
              )}
              {can("data.delete") && (
                <Button
                  variant="danger-ghost"
                  size="icon"
                  aria-label={t("leads.delete")}
                  title={t("leads.delete")}
                  onClick={() => confirm(t("leads.confirmDelete", { name: lead.institution_name }), () => remove.mutateAsync())}
                >
                  <Trash2 />
                </Button>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-5 pt-3 pb-8">
        <Tabs
          value={tab}
          onValueChange={setTab}
          tabs={[
            { value: "overview", label: t("leads.drawer.tabs.overview") },
            { value: "contacts", label: `${t("leads.drawer.tabs.contacts")} (${detail.contacts.length})` },
            { value: "timeline", label: t("leads.drawer.tabs.timeline") },
            { value: "message", label: t("leads.drawer.tabs.message") },
            { value: "guide", label: t("leads.drawer.tabs.guide") },
            { value: "calls", label: `${t("leads.drawer.tabs.calls")} (${detail.calls.length})` },
          ]}
        >
          <TabPanel value="overview">
            <Overview lead={lead} />
          </TabPanel>
          <TabPanel value="contacts">
            <Contacts contacts={detail.contacts} />
          </TabPanel>
          <TabPanel value="timeline">
            <Timeline lead={lead} events={detail.events} />
          </TabPanel>
          <TabPanel value="message">
            <OutreachTab lead={lead} />
          </TabPanel>
          <TabPanel value="guide">
            <GuideTab lead={lead} />
          </TabPanel>
          <TabPanel value="calls">
            <Calls calls={detail.calls} />
          </TabPanel>
        </Tabs>
      </div>
      {editing && <EditLead lead={lead} onClose={() => setEditing(false)} />}
      {confirmEl}
    </>
  );
}

export function useTeam(enabled = true) {
  const can = usePerm();
  return useQuery({
    queryKey: ["users"],
    queryFn: () => api.get<User[]>("/users"),
    enabled: enabled && can("users.read"),
    staleTime: 60_000,
    select: (users) => users.filter((u) => u.status === "active"),
  });
}

function OwnerSelect({
  value,
  ownerName,
  disabled,
  onChange,
}: {
  value: number | null;
  ownerName: string | null;
  disabled?: boolean;
  onChange: (v: number | null) => void;
}) {
  const { t } = useTranslation();
  const team = useTeam();
  const users = team.data ?? [];
  const known = value == null || users.some((u) => u.id === value);
  return (
    <Field label={t("leads.col.owner")}>
      {(fid) => (
        <Select
          id={fid}
          value={value ?? ""}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">{t("leads.unassigned")}</option>
          {!known && <option value={value ?? ""}>{ownerName ?? `#${value}`}</option>}
          {users.map((u) => (
            <option key={u.id} value={u.id}>
              {u.full_name}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}

// ---------- Overview ----------
function Row({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[9rem_1fr] gap-3 py-1.5 text-sm">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

function Section({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <section className="mt-5 first:mt-0">
      <h3 className="mb-1.5 text-[13px] font-semibold text-muted">{title}</h3>
      <div className="rounded-xl border border-border bg-bg/40 px-4 py-2">{children}</div>
    </section>
  );
}

function Long({ text }: { text: string }) {
  const [open, setOpen] = useState(text.length < 360);
  const { t } = useTranslation();
  return (
    <div>
      <p className={cn("text-sm leading-relaxed whitespace-pre-wrap", !open && "line-clamp-4")}>{text}</p>
      {!open && (
        <button className="mt-1 text-xs font-medium text-primary hover:underline" onClick={() => setOpen(true)}>
          {t("leads.drawer.more")}
        </button>
      )}
    </div>
  );
}

function LinkOut({ href, children }: { href: string | null; children: ReactNode }) {
  return href ? (
    <a href={href} target="_blank" rel="noreferrer noopener" className="text-primary hover:underline">
      {children}
    </a>
  ) : (
    <>{children}</>
  );
}

function Overview({ lead }: { lead: Lead }) {
  const { t } = useTranslation();
  const scores: [string, number | null][] = [
    ["need_score", lead.need_score],
    ["urgency_score", lead.urgency_score],
    ["who_score", lead.who_score],
    ["stack_bonus", lead.stack_bonus],
    ["size_bonus", lead.size_bonus],
    ["decay_penalty", lead.decay_penalty],
  ];
  const extra = Object.entries(lead.extra ?? {});
  const tel = (raw: string | null) =>
    raw ? (
      <span className="text-[13px] tabular-nums">
        {fmtPhone(raw)}
        {waLink(raw) && (
          <a href={waLink(raw) ?? undefined} target="_blank" rel="noreferrer" className="ml-2 font-sans text-xs text-success hover:underline">
            WhatsApp
          </a>
        )}
      </span>
    ) : null;
  const rows = (pairs: [string, ReactNode][]) =>
    pairs.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => <Row key={k} label={t(`leads.field.${k}`)}>{v}</Row>);

  return (
    <div>
      <Section title={t("leads.drawer.institution")}>
        {rows([
          ["institution_type", lead.institution_type],
          ["city", [lead.city, lead.country].filter(Boolean).join(", ")],
          ["website", lead.website && <LinkOut href={safeUrl(lead.website)}>{lead.website}</LinkOut>],
          ["email", lead.email && (
            <span>
              {lead.email} {lead.email_status && <Badge className="ml-1">{lead.email_status}</Badge>}
            </span>
          )],
          ["phone", tel(lead.phone)],
          ["whatsapp", lead.whatsapp !== lead.phone ? tel(lead.whatsapp) : null],
          ["fb_page_url", lead.fb_page_url && <LinkOut href={safeUrl(lead.fb_page_url)}>{lead.fb_page_url}</LinkOut>],
          ["student_count", lead.student_count],
          ["top_contact", [lead.top_contact_name, lead.top_contact_role, lead.top_contact_priority].filter(Boolean).join(" · ")],
        ])}
        {!lead.institution_type && !lead.city && !lead.website && !lead.email && !lead.phone && (
          <p className="py-2 text-sm text-muted">{t("leads.drawer.noDetails")}</p>
        )}
      </Section>

      {(lead.intent_score != null || lead.ai_reason || lead.pain_summary || lead.gate_fail_reason) && (
        <Section title={t("leads.drawer.why")}>
          {lead.intent_score != null && (
            <div className="flex flex-wrap items-center gap-3 py-2">
              <span className="font-display text-3xl font-semibold tabular-nums">{lead.intent_score}</span>
              {lead.intent_label && <Badge tone={intentTone(lead.intent_label)}>{lead.intent_label}</Badge>}
              <span className="flex flex-wrap gap-1.5">
                {scores
                  .filter(([, v]) => v != null && v !== 0)
                  .map(([k, v]) => (
                    <span key={k} className="rounded-md bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-muted">
                      {t(`leads.field.${k}`)} {v! > 0 && k !== "decay_penalty" ? `+${v}` : v}
                    </span>
                  ))}
              </span>
            </div>
          )}
          {rows([
            ["is_qualified", lead.is_qualified],
            ["gate_fail_reason", lead.gate_fail_reason],
            ["ai_reason", lead.ai_reason && <Long text={lead.ai_reason} />],
            ["pain_summary", lead.pain_summary && <Long text={lead.pain_summary} />],
            ["qualified_at", lead.qualified_at && fmtDateTime(lead.qualified_at)],
          ])}
        </Section>
      )}

      <Section title={t("leads.drawer.source")}>
        {rows([
          ["source", lead.source],
          ["signal_type", [lead.signal_type, lead.signal_count && lead.signal_count > 1 ? `×${lead.signal_count}` : null].filter(Boolean).join(" ")],
          ["source_url", lead.source_url && <LinkOut href={safeUrl(lead.source_url)}>{lead.source_url.slice(0, 80)}</LinkOut>],
          ["author", [lead.author_name, lead.author_title].filter(Boolean).join(" · ")],
          ["post_date", lead.post_date && fmtDate(lead.post_date)],
          ["post_text", lead.post_text && <Long text={lead.post_text} />],
          ["captured_at", fmtDateTime(lead.captured_at)],
          ["updated_at", fmtRelative(lead.updated_at)],
        ])}
      </Section>

      {(lead.product || lead.product_reason) && (
        <Section title={t("leads.drawer.product")}>
          {rows([
            ["product", lead.product],
            ["product_reason", lead.product_reason && <Long text={lead.product_reason} />],
          ])}
        </Section>
      )}

      {lead.notes && (
        <Section title={t("leads.field.notes")}>
          <div className="py-2">
            <Long text={lead.notes} />
          </div>
        </Section>
      )}

      {extra.length > 0 && (
        <Section title={t("leads.drawer.extra")}>
          {extra.map(([k, v]) => (
            <Row key={k} label={k}>
              {String(v)}
            </Row>
          ))}
        </Section>
      )}
    </div>
  );
}

// ---------- Contacts ----------
function Contacts({ contacts }: { contacts: Contact[] }) {
  const { t } = useTranslation();
  if (!contacts.length) return <EmptyState icon={<UserIcon />} title={t("leads.drawer.noContacts")} />;
  return (
    <ul className="space-y-2.5">
      {contacts.map((c) => {
        const wa = waLink(c.whatsapp || c.phone);
        const tel = waNumber(c.phone || c.whatsapp);
        return (
          <li key={c.id} className="rounded-xl border border-border px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{c.full_name || c.email || t("leads.drawer.unnamed")}</span>
              {c.priority && <Badge tone="primary">{c.priority}</Badge>}
              {c.is_signal_author && <Badge tone="live">{t("leads.drawer.signalAuthor")}</Badge>}
              {c.contacted && <Badge tone="success">{t("leads.drawer.contacted")}</Badge>}
            </div>
            {c.role && <p className="mt-0.5 text-sm text-muted">{c.role}</p>}
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
              {c.email && (
                <a href={`mailto:${c.email}`} className="inline-flex items-center gap-1.5 text-primary hover:underline">
                  <Mail className="size-3.5" /> {c.email}
                  {c.email_status && <span className="text-xs text-muted">({c.email_status})</span>}
                </a>
              )}
              {tel && (
                <a href={`tel:+${tel}`} className="inline-flex items-center gap-1.5 text-[13px] tabular-nums hover:underline">
                  <Phone className="size-3.5" /> {fmtPhone(c.phone || c.whatsapp)}
                </a>
              )}
              {wa && (
                <a href={wa} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-success hover:underline">
                  <MessageCircle className="size-3.5" /> WhatsApp
                </a>
              )}
              {safeUrl(c.linkedin_url) && (
                <a href={safeUrl(c.linkedin_url)!} target="_blank" rel="noreferrer noopener" className="text-primary hover:underline">
                  LinkedIn
                </a>
              )}
              {safeUrl(c.fb_profile_url) && (
                <a href={safeUrl(c.fb_profile_url)!} target="_blank" rel="noreferrer noopener" className="text-primary hover:underline">
                  Facebook
                </a>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

// ---------- Timeline ----------
const EVENT_ICON: Record<string, typeof Bot> = {
  imported: Upload,
  import_updated: Upload,
  note: Pencil,
  sent: Send,
  call: Phone,
  captured: Radar,
  researched: Globe,
  hunter: AtSign,
  scored: Gauge,
  form: FileInput,
  drafted: PenLine,
  approved: CheckCheck,
  skipped: SkipForward,
  send_failed: AlertTriangle,
  followup_ready: Repeat,
  followups_stopped: Ban,
  replied: Reply,
  reply_pasted: ClipboardPaste,
  guide: Lightbulb,
  suppressed: Ban,
  write_failed: AlertTriangle,
  message_cancelled: X,
  call_listed: PhoneCall,
  wa_opened: MessageCircle,
  wa_not_sent: X,
};

export function useEventText() {
  const { t } = useTranslation();
  return (e: Pick<LeadEvent, "kind" | "data">) => {
    const d = e.data ?? {};
    const stage = (s: unknown) => (typeof s === "string" ? t(`stages.${s}`, { defaultValue: s }) : "—");
    // The base text, then whatever details the event carries (n8n's history often has none).
    const join = (...parts: unknown[]) => parts.filter((p) => p !== null && p !== undefined && p !== "").map(String).join(" · ");
    switch (e.kind) {
      case "stage_changed":
        return t("events.stage_changed", { from: stage(d.from), to: stage(d.to) });
      case "assigned":
        return d.to ? t("events.assigned", { name: d.to_name ?? `#${String(d.to)}` }) : t("events.unassigned");
      case "edited":
        return t("events.edited", {
          fields: (Array.isArray(d.fields) ? d.fields : []).map((f) => t(`leads.field.${String(f)}`, { defaultValue: String(f) })).join(", "),
        });
      case "imported":
        return join(t("events.imported", { stage: stage(d.stage) }), d.file);
      case "import_updated":
        return t("events.import_updated", { job: d.job ?? "" });
      case "qualified":
        return join(t("events.qualified"), d.intent_score, d.intent_label);
      case "captured":
        return join(t("events.captured"), typeof d.source === "string" ? d.source.replace(/_/g, " ") : null);
      case "researched":
        return d.ok
          ? join(t("events.researched"), t("events.pages", { n: Number(d.pages ?? 0), count: Number(d.pages ?? 0) }), Number(d.emails) ? t("events.emails", { n: Number(d.emails), count: Number(d.emails) }) : null)
          : join(t("events.researchedFailed"), d.error);
      case "hunter":
        return t("events.hunter", { n: Number(d.found ?? 0), count: Number(d.found ?? 0) });
      case "scored":
        return join(t("events.scored", { intent: d.intent ?? "—", label: d.label ?? "—" }), d.product);
      case "form":
        return d.again ? t("events.formAgain") : t("events.form");
      case "sent":
        return join(
          t("events.sent"),
          d.channel,
          d.kind === "followup" ? t("outreach.kind.followup", { n: Number(d.step ?? 1) }) : d.kind === "answer" ? t("outreach.kind.answer") : null,
        );
      case "replied":
        return join(
          t("events.replied"),
          typeof d.category === "string" ? t(`inbox.cat.${d.category.toLowerCase().replace(/\s+/g, "_")}`, { defaultValue: d.category }) : null,
          d.summary,
        );
      case "drafted":
        return Array.isArray(d.channels) && d.channels.length
          ? join(
              t("events.drafted", { channels: d.channels.join(" + ") }),
              d.source === "n8n" ? t("outreach.fromN8n") : null,
              Number(d.fixes) ? t("outreach.fixes", { count: Number(d.fixes) }) : null,
            )
          : t("events.draftedCallOnly");
      case "approved":
        return join(t("events.approved"), Array.isArray(d.channels) ? d.channels.join(" + ") : null, d.edited ? t("events.editedShort") : null);
      case "skipped":
        return join(t("events.skipped"), d.reason);
      case "send_failed":
        return join(t("events.send_failed"), d.channel, d.error);
      case "followup_ready":
        return t(d.auto ? "events.followup_auto" : "events.followup_ready", { n: Number(d.step ?? 1) });
      case "followups_stopped":
        return join(t("events.followups_stopped"), d.reason);
      case "reply_pasted":
        return join(t("events.reply_pasted"), typeof d.channel === "string" ? t(`inbox.channels.${d.channel}`) : null);
      case "guide":
        return join(t("events.guide"), typeof d.channel === "string" ? t(`guide.channels.${d.channel}`, { defaultValue: d.channel }) : null);
      case "suppressed":
        return join(t("events.suppressed"), typeof d.reason === "string" ? t(`sequences.reason.${d.reason}`, { defaultValue: d.reason }) : null);
      case "write_failed":
        return join(t("events.write_failed"), d.error);
      case "message_cancelled":
        return join(t("events.message_cancelled"), d.channel);
      case "call_listed":
        return join(t("events.call_listed"), d.why === "by hand" ? t("events.byHand") : d.why);
      case "handoff":
        return join(t("events.handoff"), d.to);
      case "call":
        return join(t("events.call"), d.outcome);
      case "note":
        return String(d.text ?? "");
      default:
        return t(`events.${e.kind}`, { defaultValue: e.kind });
    }
  };
}

export function useActorName() {
  const { t } = useTranslation();
  return (e: Pick<LeadEvent, "actor" | "agent" | "user_name">) => {
    if (e.actor === "agent" && e.agent) return t(`agents.${e.agent}.name`, { defaultValue: e.agent });
    if (e.actor === "user") return e.user_name ?? t("common.system");
    if (e.actor === "n8n") return "n8n";
    if (e.actor === "import") return e.user_name ?? t("events.actor.import");
    return t("common.system");
  };
}

function Timeline({ lead, events }: { lead: Lead; events: LeadEvent[] }) {
  const { t } = useTranslation();
  const can = usePerm();
  const text = useEventText();
  const actor = useActorName();
  const changed = useLeadsChanged();
  const toastError = useToastError();
  const [note, setNote] = useState("");
  const add = useMutation({
    mutationFn: () => api.post(`/leads/${lead.id}/notes`, { text: note }),
    onSuccess: () => {
      setNote("");
      void changed();
    },
    onError: toastError,
  });

  return (
    <div>
      {can("leads.edit") && (
        <form
          className="mb-5 space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (note.trim()) add.mutate();
          }}
        >
          <Textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t("leads.drawer.notePlaceholder")}
            className="min-h-20"
            maxLength={4000}
          />
          <div className="flex justify-end">
            <Button type="submit" size="sm" loading={add.isPending} disabled={!note.trim()}>
              {t("leads.drawer.addNote")}
            </Button>
          </div>
        </form>
      )}
      {!events.length ? (
        <EmptyState title={t("leads.drawer.noEvents")} />
      ) : (
        <ol className="relative space-y-4 border-l border-border pl-5">
          {events.map((e) => {
            const Icon = EVENT_ICON[e.kind] ?? (e.actor === "agent" || e.actor === "n8n" ? Bot : UserIcon);
            return (
              <li key={e.id} className="relative">
                <span
                  className={cn(
                    "absolute top-0.5 -left-[31px] grid size-5 place-items-center rounded-full border border-border bg-surface",
                    e.kind === "note" && "border-primary text-primary",
                  )}
                >
                  <Icon className="size-3" />
                </span>
                <p className={cn("text-sm", e.kind === "note" && "rounded-lg bg-surface-2 px-3 py-2 whitespace-pre-wrap")}>{text(e)}</p>
                <p className="mt-0.5 text-xs text-muted">
                  {actor(e)} · <time title={fmtDateTime(e.created_at)}>{fmtRelative(e.created_at)}</time>
                </p>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

// ---------- Calls ----------
function Calls({ calls }: { calls: CallLine[] }) {
  const { t } = useTranslation();
  if (!calls.length) return <EmptyState icon={<Phone />} title={t("leads.drawer.noCalls")} />;
  return (
    <ul className="space-y-2.5">
      {calls.map((c) => (
        <li key={c.id} className="rounded-xl border border-border px-4 py-3 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{c.date ? fmtDate(c.date) : "—"}</span>
            {c.outcome && <Badge tone="primary">{c.outcome}</Badge>}
            {c.callback_date && <Badge tone="warning">{t("calls.callback", { date: fmtDate(c.callback_date) })}</Badge>}
          </div>
          <p className="mt-1 text-muted">{[c.contact, c.role, c.phone && fmtPhone(c.phone)].filter(Boolean).join(" · ")}</p>
          {c.reason && <p className="mt-2">{c.reason}</p>}
          {c.script && (
            <details className="mt-2">
              <summary className="cursor-pointer text-xs font-medium text-primary">{t("calls.script")}</summary>
              <p className="mt-1.5 rounded-lg bg-surface-2 px-3 py-2 leading-relaxed whitespace-pre-wrap">{c.script}</p>
            </details>
          )}
          {c.notes && <p className="mt-2 text-muted">{c.notes}</p>}
        </li>
      ))}
    </ul>
  );
}

// ---------- Edit ----------
const EDIT_FIELDS = [
  "institution_name",
  "institution_type",
  "city",
  "website",
  "email",
  "phone",
  "whatsapp",
  "fb_page_url",
  "top_contact_name",
  "top_contact_role",
  "student_count",
  "product",
] as const;

function EditLead({ lead, onClose }: { lead: Lead; onClose: () => void }) {
  const { t } = useTranslation();
  const changed = useLeadsChanged();
  const toastError = useToastError();
  const [form, setForm] = useState<Record<string, string>>(() =>
    Object.fromEntries([...EDIT_FIELDS, "notes"].map((f) => [f, lead[f as keyof Lead] == null ? "" : String(lead[f as keyof Lead])])),
  );
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(form)) {
        const before = lead[k as keyof Lead] == null ? "" : String(lead[k as keyof Lead]);
        if (v.trim() === before.trim()) continue;
        body[k] = k === "student_count" ? (v.trim() ? Number(v) : null) : v.trim() || null;
      }
      return api.patch<Lead>(`/leads/${lead.id}`, body);
    },
    onSuccess: () => {
      toast.success(t("common.saved"));
      void changed();
      onClose();
    },
    onError: toastError,
  });
  const products = useQuery({ queryKey: ["products"], queryFn: () => api.get<{ id: number; name: string; ref: string }[]>("/products") });

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("leads.editTitle")}
      className="w-[min(94vw,42rem)]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={save.isPending} onClick={() => save.mutate()} disabled={form.institution_name.trim().length < 2}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="grid max-h-[60vh] gap-3 overflow-y-auto pr-1 sm:grid-cols-2">
        {EDIT_FIELDS.map((f) => (
          <Field key={f} label={t(`leads.field.${f}`)} className={f === "institution_name" ? "sm:col-span-2" : undefined}>
            {(id) =>
              f === "product" ? (
                <Select id={id} value={form.product} onChange={(e) => setForm({ ...form, product: e.target.value })}>
                  <option value="">—</option>
                  {form.product && !products.data?.some((p) => p.ref === form.product || p.name === form.product) && (
                    <option value={form.product}>{form.product}</option>
                  )}
                  {products.data?.map((p) => (
                    <option key={p.id} value={p.ref}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              ) : (
                <Input
                  id={id}
                  value={form[f]}
                  inputMode={f === "student_count" ? "numeric" : f === "phone" || f === "whatsapp" ? "tel" : undefined}
                  type={f === "email" ? "email" : "text"}
                  onChange={(e) => setForm({ ...form, [f]: e.target.value })}
                />
              )
            }
          </Field>
        ))}
        <Field label={t("leads.field.notes")} className="sm:col-span-2">
          {(id) => <Textarea id={id} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />}
        </Field>
      </div>
    </Dialog>
  );
}
