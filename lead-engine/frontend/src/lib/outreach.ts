import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import { usePerm } from "./hooks";

type Tone = "neutral" | "primary" | "live" | "success" | "warning" | "danger";

export interface OutMessage {
  id: number;
  lead_id: number;
  channel: "email" | "whatsapp";
  kind: "first" | "followup" | "answer";
  step: number;
  status: "draft" | "held" | "approved" | "sent" | "failed" | "skipped" | "cancelled";
  to: string | null;
  to_name: string | null;
  subject: string | null;
  body: string;
  language: string | null;
  template: string | null;
  agent: string | null;
  meta: {
    source?: "ai" | "n8n";
    model?: string;
    fixes?: number;
    problems?: string[];
    warnings?: string[];
    feedback?: string;
    auto?: boolean;
    cancelled?: string;
    edited?: string;
    personal_line?: string;
    cost?: number;
    format?: "plain" | "html";
    compliance?: { region: string; law: string; issues: string[]; block: boolean };
    compliance_override?: boolean;
    review?: { score: number; grounded?: boolean; unsupported?: string[]; issues?: string[]; strengths?: string[]; summary?: string; at?: string };
    review_round?: number;
    previous_review?: number;
    verify?: "valid" | "invalid" | "risky";
    deliverability?: { score: number; issues: string[] };
    design_model?: string;
    design_at?: string;
    reply_id?: number;
  };
  created_at: string;
  approved_at: string | null;
  due_at: string | null;
  sent_at: string | null;
  error: string | null;
}

export interface LeadBrief {
  id: number;
  ref: string;
  name: string;
  type: string | null;
  city: string | null;
  country: string | null;
  stage: string;
  source: string | null;
  intent_label: string | null;
  intent_score: number | null;
  need: number | null;
  urgency: number | null;
  who: number | null;
  contact_name: string | null;
  contact_role: string | null;
  contact_priority: string | null;
  email: string | null;
  email_status: string | null;
  phone: string | null;
  whatsapp: string | null;
  website: string | null;
  fb_page_url: string | null;
  product: string | null;
  product_reason: string | null;
  pain_summary: string | null;
  ai_reason: string | null;
  noticed: string[];
  call_line: string | null;
  student_count: number | null;
  owner_id: number | null;
  followup_count: number;
  sent_at: string | null;
  reply_at: string | null;
}

export interface GuideContent {
  summary: string;
  angle: string;
  best_channel: "email" | "whatsapp" | "call";
  channel_reason?: string;
  talking_points: string[];
  questions: string[];
  objections: { objection: string; answer: string }[];
  next_step: string;
  avoid: string[];
}

export interface Guide {
  content: GuideContent;
  language: string | null;
  model: string | null;
  updated_at: string;
}

export interface SenderState {
  email_set: boolean;
  source: "smtp" | "brevo" | "settings" | "";
  name: string;
  title: string;
  brevo_ready: boolean;
}

export interface ApprovalItem {
  lead: LeadBrief;
  drafts: OutMessage[];
  kind: OutMessage["kind"];
  step: number;
  guide: Guide | null;
}

export interface ApprovalsData {
  items: ApprovalItem[];
  total: number;
  drafts: number;
  sender: SenderState;
  auto_send: boolean;
}

export const CATEGORIES = ["Interested", "Question", "Not now", "Not interested", "Unsubscribe"] as const;
export type Category = (typeof CATEGORIES)[number];

export const CATEGORY_TONE: Record<string, Tone> = {
  Interested: "success",
  Question: "primary",
  "Not now": "warning",
  "Not interested": "neutral",
  Unsubscribe: "danger",
};

/** i18n key part for a category ("Not now" -> not_now). */
export const catKey = (c: string) => c.toLowerCase().replace(/\s+/g, "_");

export interface ReplyRow {
  id: number;
  lead_id: number;
  lead: LeadBrief | null;
  channel: "email" | "whatsapp" | "call" | "other";
  source: "paste" | "mailbox";
  from: string | null;
  from_name: string | null;
  subject: string | null;
  text: string;
  received_at: string;
  status: "new" | "read" | "handled" | "ignored";
  category: Category | null;
  summary: string | null;
  confidence: number | null;
  answer: string | null;
  hot: boolean;
  timeline_months: number | null;
  student_count: number | null;
  classified_at: string | null;
  handled_at: string | null;
  error: string | null;
  attempts: number;
  answer_message_id: number | null;
  ai_error?: string | null;
}

export interface LeadOutreach {
  messages: OutMessage[];
  replies: ReplyRow[];
  guide: Guide | null;
  guide_error: string | null;
  suppressed: string | null;
  can_write: boolean;
}

export interface TemplateRow {
  id: number;
  ref: string;
  channel: string | null;
  language: string | null;
  subject: string | null;
  body: string;
  is_html: boolean;
  format?: "plain" | "html";
  active: boolean;
  version: number;
  updated_at: string;
}

export interface SequenceStep {
  step: number;
  day: number;
  channel: "email";
  template: TemplateRow | null;
  sent: number;
  replied: number;
}

export interface SequencesData {
  settings: Record<string, string>;
  steps: SequenceStep[];
  sender: SenderState;
  window: { hours: string; days: string[]; open_now: boolean };
  today: { sent: number; cap: number };
  waiting: { approved: number; due: number };
  templates: TemplateRow[];
  unsubscribe_link: boolean;
  can_edit: boolean;
}

export interface SuppressionRow {
  id: number;
  kind: "email" | "phone" | "domain";
  value: string;
  reason: string;
  note: string | null;
  lead_id: number | null;
  lead_name: string | null;
  created_at: string;
}

export interface InboxCounts {
  open: number;
  hot: number;
  approvals: number;
}

/** Badges in the menu: open replies and leads waiting for approval. */
export function useInboxCounts() {
  const can = usePerm();
  return useQuery({
    queryKey: ["inbox-counts"],
    queryFn: () => api.get<InboxCounts>("/inbox/counts"),
    enabled: can("inbox.reply") || can("outreach.approve"),
    refetchInterval: 30_000,
  });
}

/** After any outreach change: the queues, the inbox, the lead and the Tower are read again. */
export function useOutreachChanged() {
  const qc = useQueryClient();
  return () =>
    Promise.all(
      ["approvals", "inbox", "inbox-counts", "lead-outreach", "lead", "leads", "pipeline", "agents", "sequences", "overview", "whatsapp", "calls-today", "calls"].map((k) =>
        qc.invalidateQueries({ queryKey: [k] }),
      ),
    );
}

export const WA_MAX = 450;

/** True while the person is typing, so single-key shortcuts leave the text alone. */
export function isTyping(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable || !!el.closest("[role=dialog]");
}
