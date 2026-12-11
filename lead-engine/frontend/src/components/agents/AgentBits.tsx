import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/misc";
import { AGENT_HUES, agentState, type AgentInfo, type AgentMode } from "@/lib/agents";
import { fmtRelative } from "@/lib/format";
import { cn } from "@/lib/utils";

/** The agent's initial on its floor colour. */
export function AgentAvatar({ code, className }: { code: string; className?: string }) {
  const { t } = useTranslation();
  return (
    <span
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br font-display text-sm font-semibold text-white shadow-sm select-none",
        AGENT_HUES[code] ?? "from-slate-500 to-slate-700",
        className,
      )}
      aria-hidden
    >
      {t(`agents.${code}.name`, { defaultValue: code }).slice(0, 1)}
    </span>
  );
}

/** Off / Dry run / Live on a normal (light or dark theme) surface; "Phase n" for agents still to come. */
export function ModeBadge({ agent }: { agent: Pick<AgentInfo, "mode" | "implemented" | "phase"> }) {
  const { t } = useTranslation();
  if (!agent.implemented) {
    return <Badge className="border-dashed">{t("common.phase", { n: agent.phase })}</Badge>;
  }
  const tone = ({ off: "neutral", dry_run: "primary", live: "success" } as const)[agent.mode as AgentMode] ?? "neutral";
  return <Badge tone={tone}>{t(`agent.mode.${agent.mode}`)}</Badge>;
}

/** One line on what the agent is doing now. */
export function useAgentStatusText() {
  const { t } = useTranslation();
  return (a: AgentInfo, halted: boolean) => {
    const state = agentState(a, halted);
    switch (state) {
      case "soon":
        return t("agent.status.soon", { n: a.phase });
      case "running":
        return t("agent.status.running");
      case "off":
        // the mode badge beside it already says "Off"
        return a.last_run_at ? t("agent.lastRun", { when: fmtRelative(a.last_run_at) }) : t("room.never");
      case "halted":
        return t("agent.status.halted");
      case "error":
        return [t("agent.status.error"), a.last_run_at ? fmtRelative(a.last_run_at) : null].filter(Boolean).join(" · ");
      default:
        return a.next_run_at ? t("agent.nextRun", { when: fmtRelative(a.next_run_at) }) : t("agent.status.idle");
    }
  };
}

/** "12 websites to read" for the agents that have a queue. */
export function useQueueText() {
  const { t } = useTranslation();
  return (a: Pick<AgentInfo, "code" | "queue">) =>
    a.queue == null ? null : t(`agent.queue.${a.code}`, { n: a.queue, count: a.queue });
}
