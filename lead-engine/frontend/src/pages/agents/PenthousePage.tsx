import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Lightbulb, Rocket, Send, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { toast } from "sonner";

import { AgentAvatar } from "@/components/agents/AgentBits";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, PageHeader, Spinner } from "@/components/ui/misc";
import { useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { cn } from "@/lib/utils";

interface ChatLine {
  id: number;
  role: "user" | "assistant";
  content: string;
  data: { tools?: string[]; actions?: { type: string; agent?: string; id?: number }[]; cost?: number };
  created_at: string;
}

export interface ProposalRow {
  id: number;
  agent: string;
  kind: "source_add" | "setting" | "note";
  title: string;
  detail: string | null;
  payload: Record<string, unknown>;
  status: string;
  result: string | null;
  created_at: string;
}

export interface Briefing {
  found: number;
  qualified: number;
  sent: number;
  replies: number;
  hot: number;
  approvals: number;
  calls: number;
  errors: number;
}

/** The owner's floor: Maya's chat, the agents' proposals waiting for a decision, and the briefing. */
export function PenthousePage() {
  const { t } = useTranslation();
  const can = usePerm();
  return (
    <div>
      <PageHeader title={t("penthouse.title")} subtitle={t("penthouse.subtitle")} />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <MayaChat />
        <div className="space-y-6">
          <BriefingCard />
          {can("agents.configure") && <Proposals />}
        </div>
      </div>
    </div>
  );
}

const PROMPTS = ["today", "hot", "dry", "search"] as const;

function MayaChat() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const q = useQuery({ queryKey: ["maya"], queryFn: () => api.get<ChatLine[]>("/maya/messages") });
  const ask = useMutation({
    mutationFn: (question: string) => api.post<ChatLine>("/maya/chat", { text: question }),
    onMutate: (question) => {
      qc.setQueryData<ChatLine[]>(["maya"], (old) => [
        ...(old ?? []),
        { id: -Date.now(), role: "user", content: question, data: {}, created_at: new Date().toISOString() },
      ]);
      setText("");
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["maya"] }),
    onError: (e) => {
      toastError(e);
      void qc.invalidateQueries({ queryKey: ["maya"] });
    },
  });
  const forget = useMutation({ mutationFn: () => api.del("/maya/messages"), onSuccess: () => void qc.invalidateQueries({ queryKey: ["maya"] }) });
  const lines = q.data ?? [];
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [lines.length, ask.isPending]);
  const send = (s: string) => s.trim() && !ask.isPending && ask.mutate(s.trim());

  return (
    <Card className="flex min-h-[32rem] flex-col">
      <div className="flex items-center gap-3 border-b border-border px-5 py-4">
        <AgentAvatar code="maya" />
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{t("agents.maya.name")}</p>
          <p className="text-xs text-muted">{t("penthouse.mayaHint")}</p>
        </div>
        {lines.length > 0 && (
          <Button variant="ghost" size="sm" onClick={() => forget.mutate()} loading={forget.isPending}>
            <Trash2 /> {t("penthouse.clear")}
          </Button>
        )}
      </div>
      <div className="max-h-[60vh] flex-1 space-y-3 overflow-y-auto px-5 py-4">
        {q.isLoading ? (
          <Spinner />
        ) : !lines.length ? (
          <div className="py-6 text-center">
            <p className="text-sm text-muted">{t("penthouse.empty")}</p>
            <div className="mt-3 flex flex-wrap justify-center gap-2">
              {PROMPTS.map((p) => (
                <button key={p} type="button" onClick={() => send(t(`penthouse.prompts.${p}`))} className="rounded-full border border-border px-3 py-1.5 text-sm hover:bg-surface-2">
                  {t(`penthouse.prompts.${p}`)}
                </button>
              ))}
            </div>
          </div>
        ) : (
          lines.map((m) => <Line key={m.id} m={m} />)
        )}
        {ask.isPending && (
          <p className="flex items-center gap-2 text-sm text-muted">
            <Spinner className="size-4" /> {t("penthouse.thinking")}
          </p>
        )}
        <div ref={end} />
      </div>
      <form
        className="flex items-end gap-2 border-t border-border p-3"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <Textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send(text);
            }
          }}
          placeholder={t("penthouse.placeholder")}
          className="max-h-40 min-h-11 flex-1 resize-none"
          maxLength={2000}
          aria-label={t("penthouse.placeholder")}
        />
        <Button type="submit" loading={ask.isPending} disabled={!text.trim()} aria-label={t("penthouse.send")}>
          <Send />
        </Button>
      </form>
      <p className="px-4 pb-3 text-[11px] text-muted">{t("penthouse.costNote")}</p>
    </Card>
  );
}

function Line({ m }: { m: ChatLine }) {
  const { t } = useTranslation();
  const mine = m.role === "user";
  return (
    <div className={cn("flex", mine ? "justify-end" : "justify-start")}>
      <div className={cn("max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap", mine ? "bg-primary text-primary-fg" : "bg-surface-2")}>
        {m.content}
        {!mine && (m.data.actions?.length ?? 0) > 0 && (
          <div className="mt-2 flex flex-wrap gap-2">
            {m.data.actions!.map((a, i) => (
              <Action key={i} a={a} />
            ))}
          </div>
        )}
        {!mine && m.data.tools?.length ? (
          <p className="mt-1.5 text-[11px] text-muted">
            {t("penthouse.used", { tools: m.data.tools.map((x) => t(`penthouse.tools.${x}`, { defaultValue: x })).join(", ") })}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function Action({ a }: { a: { type: string; agent?: string; id?: number } }) {
  const { t } = useTranslation();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [done, setDone] = useState(false);
  const run = useMutation({
    mutationFn: () => api.post(`/agents/${a.agent}/run`, { mode: "live" }),
    onSuccess: () => {
      setDone(true);
      toast.success(t("room.started"));
    },
    onError: toastError,
  });
  const name = a.agent ? t(`agents.${a.agent}.name`, { defaultValue: a.agent }) : "";
  if (a.type === "run_live") {
    return (
      <>
        <Button size="sm" variant="outline" disabled={done} loading={run.isPending} onClick={() => ask(t("room.liveConfirmFree", { name }), () => run.mutateAsync())}>
          <Rocket /> {t("penthouse.runLive", { name })}
        </Button>
        {confirmEl}
      </>
    );
  }
  if (a.type === "dry_run_started") {
    return (
      <Link to={`/tower?agent=${a.agent}`} className="text-xs font-medium text-primary hover:underline">
        {t("penthouse.seeDry", { name })}
      </Link>
    );
  }
  if (a.type === "proposal") return <Badge tone="primary">{t("penthouse.proposalMade")}</Badge>;
  return null;
}

export function BriefingCard({ compact }: { compact?: boolean }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["briefing"], queryFn: () => api.get<Briefing>("/briefing"), refetchInterval: 60_000 });
  const b = q.data;
  if (!b) return null;
  const items: { key: keyof Briefing; to: string; tone?: string }[] = [
    { key: "found", to: "/leads" },
    { key: "qualified", to: "/leads?stage=qualified" },
    { key: "approvals", to: "/approvals" },
    { key: "hot", to: "/inbox", tone: b.hot ? "text-danger" : undefined },
    { key: "calls", to: "/calls" },
    { key: "replies", to: "/inbox" },
  ];
  return (
    <Card className="overflow-hidden">
      <div className="flex items-center gap-3 border-b border-border px-5 py-4">
        <AgentAvatar code="maya" />
        <div className="min-w-0">
          <p className="font-display text-[15px] font-semibold">{t("penthouse.briefing")}</p>
          <p className="text-xs text-muted">{t("penthouse.briefingHint")}</p>
        </div>
      </div>
      <div className={cn("grid gap-px bg-border", compact ? "grid-cols-3 sm:grid-cols-6" : "grid-cols-3")}>
        {items.map((it) => (
          <Link key={it.key} to={it.to} className="bg-surface px-4 py-3.5 transition-colors hover:bg-surface-2">
            <p className={cn("font-display text-[22px] leading-7 font-semibold tabular-nums", it.tone)}>{b[it.key]}</p>
            <p className="text-[12px] text-muted">{t(`penthouse.b.${it.key}`)}</p>
          </Link>
        ))}
      </div>
      {b.errors > 0 && (
        <Link to="/tower" className="block px-5 py-2.5 text-xs font-medium text-danger hover:underline">
          {t("penthouse.errors", { count: b.errors })}
        </Link>
      )}
    </Card>
  );
}

function Proposals() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const q = useQuery({ queryKey: ["proposals"], queryFn: () => api.get<ProposalRow[]>("/proposals") });
  const decide = useMutation({
    mutationFn: ({ id, yes }: { id: number; yes: boolean }) => api.post<ProposalRow>(`/proposals/${id}/${yes ? "approve" : "dismiss"}`),
    onSuccess: (p) => {
      toast(p.status === "approved" ? t("penthouse.approved", { result: p.result ?? "" }) : t("penthouse.dismissed"));
      void qc.invalidateQueries({ queryKey: ["proposals"] });
      void qc.invalidateQueries({ queryKey: ["agents"] });
    },
    onError: toastError,
  });
  const rows = q.data ?? [];
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <Lightbulb className="size-4 text-muted" /> {t("penthouse.proposals")}
          </span>
        }
        subtitle={t("penthouse.proposalsHint")}
      />
      {!rows.length ? (
        <p className="px-5 py-6 text-center text-sm text-muted">{t("penthouse.noProposals")}</p>
      ) : (
        <ul className="divide-y divide-border">
          {rows.map((p) => (
            <li key={p.id} className="px-5 py-3">
              <div className="flex items-start gap-2">
                <AgentAvatar code={p.agent} className="size-7 text-[10px]" />
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{p.title}</p>
                  {p.detail && <p className="mt-0.5 text-xs text-muted">{p.detail}</p>}
                  <p className="mt-0.5 text-[11px] text-muted">
                    {t(`agents.${p.agent}.name`, { defaultValue: p.agent })} · {t(`penthouse.kind.${p.kind}`)} · {fmtRelative(p.created_at)}
                  </p>
                </div>
              </div>
              <div className="mt-2 flex gap-2 pl-9">
                <Button size="sm" loading={decide.isPending && decide.variables?.id === p.id && decide.variables.yes} onClick={() => decide.mutate({ id: p.id, yes: true })}>
                  <Check /> {p.kind === "note" ? t("penthouse.accept") : t("penthouse.approve")}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => decide.mutate({ id: p.id, yes: false })}>
                  <X /> {t("penthouse.dismiss")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
