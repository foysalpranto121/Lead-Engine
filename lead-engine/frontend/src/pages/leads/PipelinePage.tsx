import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, MoreHorizontal, Phone, Search, SquareKanban } from "lucide-react";
import { useMemo, useState, type DragEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { useLeadsChanged } from "@/components/leads/LeadDrawer";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form";
import { Avatar, Badge, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtNumber, fmtRelative } from "@/lib/format";
import { usePerm, useToastError } from "@/lib/hooks";
import { intentTone, PARKED, STAGE_DOT, STAGES, useOpenLead, WORKING } from "@/lib/leads";
import type { Facets, PipelineCard, PipelineColumn, Stage } from "@/lib/types";
import { cn } from "@/lib/utils";

import { pretty, useDebounced } from "./LeadsPage";

const LIMIT = 40;

export function PipelinePage() {
  const { t } = useTranslation();
  const can = usePerm();
  const qc = useQueryClient();
  const openLead = useOpenLead();
  const changed = useLeadsChanged();
  const toastError = useToastError();
  const [search, setSearch] = useState("");
  const q = useDebounced(search);
  const [owner, setOwner] = useState("");
  const [showParked, setShowParked] = useState(false);
  const [dragging, setDragging] = useState<{ id: number; from: Stage } | null>(null);
  const [over, setOver] = useState<Stage | null>(null);

  const params = new URLSearchParams({ limit: String(LIMIT) });
  if (q) params.set("q", q);
  if (owner) params.set("owner", owner);
  const key = ["pipeline", params.toString()];
  const board = useQuery({ queryKey: key, queryFn: () => api.get<PipelineColumn[]>(`/pipeline?${params}`) });
  const facets = useQuery({ queryKey: ["facets"], queryFn: () => api.get<Facets>("/leads/facets") });
  const owners = useMemo(() => {
    const m = new Map<number, string>();
    facets.data?.owners.forEach((o) => o.id != null && m.set(o.id, o.name ?? `#${o.id}`));
    return m;
  }, [facets.data]);

  const move = useMutation({
    mutationFn: ({ id, to }: { id: number; from: Stage; to: Stage }) => api.patch(`/leads/${id}`, { stage: to }),
    // The card moves at once; if the server says no, it goes back.
    onMutate: async ({ id, from, to }) => {
      await qc.cancelQueries({ queryKey: key });
      const before = qc.getQueryData<PipelineColumn[]>(key);
      if (before) {
        const card = before.find((c) => c.stage === from)?.items.find((i) => i.id === id);
        qc.setQueryData<PipelineColumn[]>(
          key,
          before.map((col) => {
            if (col.stage === from) return { ...col, count: col.count - 1, items: col.items.filter((i) => i.id !== id) };
            if (col.stage === to && card) return { ...col, count: col.count + 1, items: [card, ...col.items] };
            return col;
          }),
        );
      }
      return { before };
    },
    onError: (e, _v, ctx) => {
      if (ctx?.before) qc.setQueryData(key, ctx.before);
      toastError(e);
    },
    onSettled: () => void changed(),
  });

  const moveCard = (card: PipelineCard, from: Stage, to: Stage) => {
    if (from !== to) move.mutate({ id: card.id, from, to });
  };

  const columns = board.data ?? [];
  const visible = columns.filter((c) => (showParked ? true : WORKING.includes(c.stage)));
  const parkedTotal = columns.filter((c) => PARKED.includes(c.stage)).reduce((n, c) => n + c.count, 0);
  const editable = can("leads.edit");

  const onDrop = (e: DragEvent, to: Stage) => {
    e.preventDefault();
    setOver(null);
    const data = dragging;
    setDragging(null);
    if (!data) return;
    const card = columns.find((c) => c.stage === data.from)?.items.find((i) => i.id === data.id);
    if (card) moveCard(card, data.from, to);
  };

  return (
    <>
      <PageHeader
        title={t("pipeline.title")}
        subtitle={editable ? t("pipeline.subtitle") : t("pipeline.subtitleReadOnly")}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
              <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("leads.searchPlaceholder")} className="h-9 w-60 pl-9" />
            </div>
            {can("leads.read.all") && (
              <Select value={owner} onChange={(e) => setOwner(e.target.value)} className="h-9 w-auto" aria-label={t("leads.col.owner")}>
                <option value="">{t("pipeline.everyone")}</option>
                <option value="me">{t("leads.ownerMe")}</option>
                <option value="none">{t("leads.unassigned")}</option>
                {[...owners].map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
            <Button variant={showParked ? "secondary" : "outline"} size="sm" className="h-9" onClick={() => setShowParked((s) => !s)}>
              {showParked ? t("pipeline.hideParked") : t("pipeline.showParked", { count: parkedTotal })}
            </Button>
          </div>
        }
      />

      {board.isLoading ? (
        <div className="grid place-items-center py-20">
          <Spinner />
        </div>
      ) : !columns.some((c) => c.count) && !q && !owner ? (
        <EmptyState icon={<SquareKanban />} title={t("leads.empty")}>
          {t("leads.emptyHint")}
        </EmptyState>
      ) : (
        <div className="-mx-4 overflow-x-auto px-4 pb-4 lg:-mx-8 lg:px-8">
          {/* The board fits the screen and each column scrolls on its own, so a drag never scrolls the page. */}
          <div className="flex h-[calc(100dvh-15rem)] min-h-96 gap-3">
            {visible.map((col) => (
              <section
                key={col.stage}
                aria-label={t(`stages.${col.stage}`)}
                onDragOver={(e) => {
                  if (!dragging || !editable) return;
                  e.preventDefault();
                  e.dataTransfer.dropEffect = "move";
                  if (over !== col.stage) setOver(col.stage);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver((o) => (o === col.stage ? null : o));
                }}
                onDrop={(e) => onDrop(e, col.stage)}
                className={cn(
                  "flex w-72 shrink-0 flex-col rounded-2xl border border-border bg-surface-2/50 transition-colors",
                  over === col.stage && dragging?.from !== col.stage && "border-primary bg-primary-soft/40",
                  PARKED.includes(col.stage) && "bg-surface-2/25",
                )}
              >
                <header className="flex items-center gap-2 px-3 pt-3 pb-2">
                  <span className={cn("size-2 rounded-full", STAGE_DOT[col.stage])} aria-hidden />
                  <h2 className="flex-1 truncate font-sans text-sm font-semibold">{t(`stages.${col.stage}`)}</h2>
                  <span className="rounded-md bg-surface px-1.5 text-xs font-medium text-muted tabular-nums">{fmtNumber(col.count)}</span>
                </header>
                <ul className="min-h-0 flex-1 space-y-2 overflow-y-auto px-2 pb-2">
                  {col.items.map((card) => (
                    <li
                      key={card.id}
                      draggable={editable}
                      onDragStart={(e) => {
                        e.dataTransfer.effectAllowed = "move";
                        e.dataTransfer.setData("text/plain", String(card.id));
                        setDragging({ id: card.id, from: col.stage });
                      }}
                      onDragEnd={() => {
                        setDragging(null);
                        setOver(null);
                      }}
                      className={cn(
                        "group rounded-xl border border-border bg-surface p-3 shadow-sm transition-shadow hover:shadow-card",
                        editable && "cursor-grab active:cursor-grabbing",
                        dragging?.id === card.id && "opacity-50",
                      )}
                    >
                      <div className="flex items-start gap-2">
                        <button className="min-w-0 flex-1 text-left" onClick={() => openLead(card.id)}>
                          <span className="line-clamp-2 text-sm leading-snug font-medium group-hover:text-primary">{card.institution_name}</span>
                          <span className="mt-0.5 block truncate text-xs text-muted">
                            {[card.city, card.institution_type && pretty(card.institution_type)].filter(Boolean).join(" · ") || "—"}
                          </span>
                        </button>
                        {editable && (
                          <Menu>
                            <MenuTrigger asChild>
                              <button
                                className="-mt-1 -mr-1 rounded-md p-1 text-muted opacity-60 hover:bg-surface-2 hover:text-text group-hover:opacity-100 focus-visible:opacity-100"
                                aria-label={t("leads.moveTo")}
                              >
                                <MoreHorizontal className="size-4" />
                              </button>
                            </MenuTrigger>
                            <MenuContent>
                              <MenuLabel>{t("leads.moveTo")}</MenuLabel>
                              {STAGES.filter((s) => s !== col.stage).map((s) => (
                                <MenuItem key={s} onSelect={() => moveCard(card, col.stage, s)}>
                                  <span className={cn("size-2 rounded-full", STAGE_DOT[s])} />
                                  {t(`stages.${s}`)}
                                </MenuItem>
                              ))}
                            </MenuContent>
                          </Menu>
                        )}
                      </div>
                      <div className="mt-2.5 flex items-center gap-1.5">
                        {card.intent_label && (
                          <Badge tone={intentTone(card.intent_label)}>
                            {card.intent_label}
                            {card.intent_score != null && <span className="tabular-nums opacity-80">{card.intent_score}</span>}
                          </Badge>
                        )}
                        {card.has_phone && <Phone className="size-3.5 text-muted" aria-label={t("leads.field.phone")} />}
                        {card.has_email && <Mail className="size-3.5 text-muted" aria-label={t("leads.field.email")} />}
                        <span className="ml-auto flex items-center gap-1.5">
                          <span className="text-[11px] text-muted">{fmtRelative(card.updated_at)}</span>
                          {card.owner_id && <Avatar name={owners.get(card.owner_id) ?? "?"} size={20} />}
                        </span>
                      </div>
                    </li>
                  ))}
                  {!col.items.length && (
                    <li className="rounded-xl border border-dashed border-border px-3 py-6 text-center text-xs text-muted">{t("pipeline.emptyColumn")}</li>
                  )}
                </ul>
                {col.count > col.items.length && (
                  <Link
                    to={`/leads?stage=${col.stage}`}
                    className="mx-2 mb-2 rounded-lg px-2 py-1.5 text-center text-xs font-medium text-primary hover:bg-primary-soft"
                  >
                    {t("pipeline.more", { count: col.count - col.items.length })}
                  </Link>
                )}
              </section>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
