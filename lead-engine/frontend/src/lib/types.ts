export type Role = "admin" | "supervisor" | "user";
export type Lang = "bn" | "en";
export type Theme = "light" | "dark" | "system";

export interface User {
  id: number;
  email: string;
  full_name: string;
  title: string | null;
  department: string | null;
  phone: string | null;
  whatsapp: string | null;
  avatar_url: string | null;
  role: Role;
  status: "pending" | "active" | "rejected" | "disabled";
  is_org_owner: boolean;
  is_platform_owner: boolean;
  supervisor_id: number | null;
  language: Lang | null;
  theme: Theme;
  timezone: string | null;
  totp_enabled: boolean;
  request_note: string | null;
  last_login_at: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface Org {
  id: number;
  slug: string;
  name: string;
  status: string;
  plan: string;
  website: string | null;
  email: string | null;
  phone: string | null;
  whatsapp_number: string | null;
  address: string | null;
  logo_url: string | null;
  default_language: Lang;
  timezone: string;
  description: string | null;
  industry: string | null;
  profile: CompanyProfile;
  agent_names: Record<string, { name?: string; role?: string }>;
}

/** Who the company sells to: what the agents search for, skip, look for and how they score (backend services/profile.py). */
export interface CompanyProfile {
  location: string;
  customer: string;
  kinds: string[];
  match_words: string[];
  skip_words: string[];
  job_skip_words: string[];
  systems: string[];
  size_unit: string;
  people: string;
  guide: string;
  season: string;
  salutation_en: string;
  salutation_bn: string;
}

export interface Me {
  user: User;
  org: Org;
  email_signature: string | null;
  notify_prefs: Record<string, unknown>;
  permissions: string[];
  needs_password_change: boolean;
  needs_2fa_setup: boolean;
}

export interface LoginResult {
  mfa_required: boolean;
  mfa_token: string | null;
  access_token: string | null;
  expires_in: number | null;
}

export interface SessionRow {
  id: number;
  user_agent: string | null;
  ip: string | null;
  created_at: string;
  last_used_at: string;
  current: boolean;
}

export interface AuditRow {
  id: number;
  action: string;
  entity: string | null;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  ip: string | null;
  created_at: string;
  user_id: number | null;
  user_name: string | null;
}

export interface NotificationRow {
  id: number;
  kind: string;
  data: Record<string, string>;
  link: string | null;
  read_at: string | null;
  created_at: string;
}

export interface Integration {
  kind: string;
  group: "ai" | "leads" | "email" | "alerts";
  phase: number;
  available: boolean;
  secret_label: string | null;
  config_fields: { key: string; kind: string }[];
  docs_url: string | null;
  configured: boolean;
  secret_hint: string | null;
  config: Record<string, string>;
  status: "untested" | "ok" | "error" | null;
  last_test_at: string | null;
  last_test_message: string | null;
  updated_at: string | null;
}

export interface ChecklistItem {
  key: string;
  done: boolean;
  link: string;
  phase: number;
}

export interface AppMeta {
  app_name: string;
  version: string;
  org_name: string | null;
  org_logo_url: string | null;
  default_language: Lang;
  registration_open: boolean;
}

// ---------- Phase 1: sales data ----------
export type Stage =
  | "new"
  | "needs_check"
  | "qualified"
  | "approval"
  | "contacted"
  | "replied"
  | "meeting"
  | "won"
  | "lost"
  | "nurture"
  | "cold";

/** A lead as the table shows it (the long texts are left out). */
export interface LeadRow {
  id: number;
  ref: string;
  dedupe_key: string | null;
  stage: Stage;
  owner_id: number | null;
  source: string | null;
  signal_type: string | null;
  signal_count: number | null;
  post_date: string | null;
  author_name: string | null;
  author_title: string | null;
  institution_name: string;
  institution_type: string | null;
  country: string | null;
  city: string | null;
  website: string | null;
  email: string | null;
  email_status: string | null;
  phone: string | null;
  whatsapp: string | null;
  fb_page_url: string | null;
  student_count: number | null;
  top_contact_name: string | null;
  top_contact_role: string | null;
  top_contact_priority: string | null;
  need_score: number | null;
  urgency_score: number | null;
  who_score: number | null;
  stack_bonus: number | null;
  decay_penalty: number | null;
  size_bonus: number | null;
  intent_score: number | null;
  intent_label: string | null;
  is_qualified: string | null;
  qualified_at: string | null;
  approved: string | null;
  channel: string | null;
  message_subject: string | null;
  sent_at: string | null;
  delivery_status: string | null;
  followup_count: number | null;
  reply_category: string | null;
  reply_at: string | null;
  handoff: string | null;
  handoff_at: string | null;
  captured_at: string;
  updated_at: string;
  product: string | null;
  call_count: number | null;
  last_call_at: string | null;
  last_call_outcome: string | null;
  next_call_at: string | null;
  digest_sent_at: string | null;
}

export interface Lead extends LeadRow {
  post_text: string | null;
  ai_reason: string | null;
  pain_summary: string | null;
  message_text: string | null;
  reply_text: string | null;
  product_reason: string | null;
  call_line: string | null;
  notes: string | null;
  source_url: string | null;
  gate_fail_reason: string | null;
  extra: Record<string, string> | null;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Contact {
  id: number;
  ref: string;
  lead_id: number | null;
  lead_ref: string | null;
  institution_name: string | null;
  full_name: string | null;
  role: string | null;
  priority: string | null;
  email: string | null;
  email_status: string | null;
  phone: string | null;
  whatsapp: string | null;
  linkedin_url: string | null;
  fb_profile_url: string | null;
  source: string | null;
  is_signal_author: boolean;
  contacted: boolean;
  captured_at: string;
  lead_name?: string | null;
}

export interface LeadEvent {
  id: number;
  kind: string;
  actor: "user" | "agent" | "system" | "import" | "n8n";
  user_id: number | null;
  user_name: string | null;
  agent: string | null;
  data: Record<string, unknown>;
  created_at: string;
}

export interface CallLine {
  id: number;
  ref: string;
  date: string | null;
  lead_id: number | null;
  lead_ref: string | null;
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
  synced: string | null;
  created_at: string;
  lead_name?: string | null;
}

export interface LeadDetail {
  lead: Lead;
  owner_name: string | null;
  contacts: Contact[];
  events: LeadEvent[];
  calls: CallLine[];
}

export interface Facets {
  total: number;
  stages: Record<string, number>;
  sources: Record<string, number>;
  intents: Record<string, number>;
  types: Record<string, number>;
  products: Record<string, number>;
  owners: { id: number | null; name: string | null; count: number }[];
}

export interface PipelineCard {
  id: number;
  institution_name: string;
  city: string | null;
  institution_type: string | null;
  source: string | null;
  intent_label: string | null;
  intent_score: number | null;
  owner_id: number | null;
  has_email: boolean;
  has_phone: boolean;
  updated_at: string;
}

export interface PipelineColumn {
  stage: Stage;
  count: number;
  items: PipelineCard[];
}

export interface Product {
  id: number;
  ref: string;
  name: string;
  active: boolean;
  website: string | null;
  for_whom: string | null;
  problems_solved: string | null;
  buying_signals: string | null;
  one_liner_en: string | null;
  one_liner_bn: string | null;
  pitch_en: string | null;
  pitch_bn: string | null;
  proof: string | null;
  demo_link: string | null;
  updated_at: string;
}

export interface Source {
  id: number;
  type: string;
  value: string;
  active: boolean;
  note: string | null;
  country: string | null;
  options: { start?: boolean; start_urls?: string[]; last_job_id?: number } | null;
  last_run_at: string | null;
  last_result: string | null;
  created_at: string;
}

export interface Template {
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

export interface Rules {
  dm_roles: { id: number; role: string; priority: string | null; keywords: string | null }[];
  settings: { id: number; key: string; value: string | null; description: string | null; updated_at: string }[];
}

export interface ImportIssue {
  row: number;
  level: "error" | "warning" | "info";
  code: string;
  column: string | null;
  value: unknown;
  [more: string]: unknown;
}

export interface ImportSheet {
  sheet: string;
  header: string[];
  table: string | null;
  detected: string | null;
  skip_reason: "not_data" | "empty" | "unknown" | "excluded" | null;
  mapping: Record<string, string | null>;
  columns: string[];
  rows: number;
  counts: { new: number; update: number; same: number; error: number; secret: number };
  warnings: number;
  issues: ImportIssue[];
  sample: { row: number; action: string; label: string }[];
}

export type ImportPolicy = "fill" | "overwrite" | "skip";

export interface ImportJob {
  id: number;
  kind: "sheet" | "xlsx" | "csv";
  filename: string;
  status: "preview" | "done" | "failed";
  options: { policy: ImportPolicy; sheets: Record<string, { table: string | null; mapping: Record<string, string | null> }> };
  summary: { policy: ImportPolicy; sheets: ImportSheet[]; has_error_file?: boolean };
  error: string | null;
  created_at: string;
  finished_at: string | null;
  user_id: number | null;
  user_name: string | null;
}

export interface Snapshot {
  name: string;
  taken_at: string | null;
  size: number;
  tabs: Record<string, number>;
}

export interface Overview {
  kpis: Record<
    "total" | "new_today" | "new_week" | "qualified" | "approval" | "contacted" | "replied" | "hot" | "meetings" | "won" | "needs_check",
    number
  >;
  stages: { stage: Stage; count: number }[];
  trend: { day: string; new: number; qualified: number }[];
  sources: { source: string; total: number; qualified: number }[];
  types: { type: string; total: number }[];
  activity: (LeadEvent & { lead_id: number; lead_name: string })[];
}
