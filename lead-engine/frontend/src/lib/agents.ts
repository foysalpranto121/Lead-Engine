import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { api } from "./api";

export type AgentMode = "off" | "dry_run" | "live";

/** Agents whose default batch is their own, not the settings' batch_size. */
export const OWN_BATCH: Record<string, number> = { imran: 20, nusrat: 20 };

export interface AgentInfo {
  code: string;
  floor: string;
  phase: number;
  implemented: boolean;
  paid: string[];
  sends: boolean; // a live run contacts leads (emails go out)
  mode: AgentMode;
  interval_minutes: number;
  batch_size: number | null;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_summary: string | null;
  running: boolean;
  model: string | null;
  queue: number | null;
  today: { runs: number; items: number; cost_usd: number };
}

export interface AgentsData {
  halted: boolean;
  halted_at: string | null;
  scheduler: boolean;
  agents: AgentInfo[];
  stages: Record<string, number>;
  ai_today_usd: number;
  ai_budget_usd: number;
  repeat_days: number;
  batch_default: number;
}

export interface LogLine {
  t: string;
  level: "info" | "warning" | "error" | string;
  msg: string;
  data?: Record<string, unknown>;
}

export interface AgentRun {
  id: number;
  agent: string;
  trigger: string;
  mode: AgentMode;
  status: "running" | "ok" | "error" | "skipped" | string;
  started_at: string;
  finished_at: string | null;
  items_in: number;
  items_out: number;
  cost_usd: number;
  summary: string | null;
  error: string | null;
  plan?: Record<string, unknown>;
  log?: LogLine[];
}

export interface ActivityItem {
  type: "event" | "run";
  id: string;
  at: string;
  agent: string | null;
  kind: string;
  data: Record<string, unknown> | null;
  lead_id?: number;
  lead_name?: string | null;
  lead_ref?: string | null;
  run_id?: number;
  summary?: string | null;
}

export interface AlertRow {
  id: number;
  key: string;
  level: "critical" | "warning" | string;
  title: string;
  detail: string | null;
  data: Record<string, unknown> | null;
  status: "open" | "resolved";
  count: number;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at: string | null;
}

export type ModelGroup = "classify" | "write" | "analysis";
export const MODEL_GROUPS: ModelGroup[] = ["classify", "write", "analysis"];
export type Profile = "quality" | "balanced" | "economy";
export const PROFILES: Profile[] = ["quality", "balanced", "economy"];

export interface ModelsState {
  profile: Profile;
  profiles: Record<Profile, Record<ModelGroup, string>>;
  groups: Record<ModelGroup, { model: string; pinned: boolean; tasks: string[] }>;
  fallback: string;
  prices: Record<string, { input: number; output: number }>;
  daily_budget_usd: number;
  spent_today_usd: number;
  week: {
    cost_usd: number;
    calls: number;
    failed: number;
    leads_scored: number;
    by_model: { model: string; calls: number; cost_usd: number; tokens_in: number; tokens_out: number }[];
    by_agent: { agent: string; calls: number; cost_usd: number }[];
  };
}

export interface CatalogModel {
  id: string;
  name: string;
  prompt: number;
  completion: number;
  context: number | null;
}

/** Which agent does each AI task (backend app/services/ai.py TASKS). */
export const TASK_AGENT: Record<string, string> = {
  score: "mithila",
  classify_reply: "nusrat",
  write: "sadia",
  guide: "arif",
  reply: "nusrat",
  strategy: "nadia",
  analyze: "farhan",
  chief: "maya",
};

/** Agent colours: one hue per floor band, so the roster reads like the building. */
export const AGENT_HUES: Record<string, string> = {
  maya: "from-[#3B5BFD] to-[#7C3AED]",
  farhan: "from-[#0EA5E9] to-[#3B5BFD]",
  rakib: "from-[#F59E0B] to-[#EF4444]",
  imran: "from-[#10B981] to-[#0EA5E9]",
  sadia: "from-[#EC4899] to-[#8B5CF6]",
  tania: "from-[#D946EF] to-[#F97316]",
  zara: "from-[#0D9488] to-[#2563EB]",
  kabir: "from-[#CA8A04] to-[#16A34A]",
  laila: "from-[#BE123C] to-[#7C3AED]",
  sumon: "from-[#475569] to-[#0891B2]",
  rumi: "from-[#7C3AED] to-[#059669]",
  arif: "from-[#6366F1] to-[#06B6D4]",
  mithila: "from-[#14B8A6] to-[#22C55E]",
  tanvir: "from-[#64748B] to-[#3B5BFD]",
  nadia: "from-[#8B5CF6] to-[#EC4899]",
  rafi: "from-[#06B6D4] to-[#3B5BFD]",
  nusrat: "from-[#F97316] to-[#EC4899]",
  sentinel: "from-[#334155] to-[#0F172A]",
};

/** The Tower's numbers. Polls while the page is open (agents run in the background). */
export function useAgents(enabled = true, idleEvery = 6_000) {
  return useQuery({
    queryKey: ["agents"],
    queryFn: () => api.get<AgentsData>("/agents"),
    enabled,
    refetchInterval: (q) => (q.state.data?.agents.some((a) => a.running) ? 2_500 : idleEvery),
  });
}

export type AgentState = "soon" | "running" | "halted" | "off" | "error" | "idle";

export function agentState(a: AgentInfo, halted: boolean): AgentState {
  if (!a.implemented) return "soon";
  if (a.running) return "running";
  if (a.mode === "off") return "off";
  if (halted && a.mode === "live") return "halted";
  if (a.last_status === "error") return "error";
  return "idle";
}

/** "30 min", "6 h", "a week": the way the run interval is written. */
export function useIntervalText() {
  const { t } = useTranslation();
  return (minutes: number) => {
    if (minutes === 10080) return t("intervals.w");
    if (minutes >= 1440 && minutes % 1440 === 0) return t("intervals.d", { n: minutes / 1440, count: minutes / 1440 });
    if (minutes >= 60 && minutes % 60 === 0) return t("intervals.h", { n: minutes / 60, count: minutes / 60 });
    return t("intervals.m", { n: minutes, count: minutes });
  };
}

/** US dollars, with more digits for the small sums AI calls cost. */
export function fmtUsd(n: number | null | undefined) {
  const v = Number(n ?? 0);
  if (v === 0) return "$0";
  if (Math.abs(v) < 0.01) return `$${v.toFixed(4)}`;
  if (Math.abs(v) < 10) return `$${v.toFixed(2)}`;
  return `$${v.toFixed(0)}`;
}

/** The agent room lives in the URL as ?agent=code, so a link can open it. */
export function useAgentParam() {
  const [params, setParams] = useSearchParams();
  const code = params.get("agent");
  const open = (next: string | null) =>
    setParams(
      (prev) => {
        const p = new URLSearchParams(prev);
        if (next) p.set("agent", next);
        else p.delete("agent");
        return p;
      },
      { replace: !next },
    );
  return [code, open] as const;
}
