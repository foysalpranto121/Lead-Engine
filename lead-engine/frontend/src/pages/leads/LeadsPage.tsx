import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Check, ChevronLeft, ChevronRight, Columns3, Download, MessageCircle, Plus, Search, Trash2, UserPlus, UsersRound, X } from "lucide-react";
import { DropdownMenu as M } from "radix-ui";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";
import { toast } from "sonner";

import { useLeadsChanged, useTeam } from "@/components/leads/LeadDrawer";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api, ApiError } from "@/lib/api";
import { fmtNumber, fmtRelative } from "@/lib/format";
import { useErrorText, usePerm, useToastError } from "@/lib/hooks";
import { fmtPhone, intentTone, STAGE_TONE, STAGES, useOpenLead } from "@/lib/leads";
import type { Contact, Facets, LeadRow, Page, Product } from "@/lib/types";
import { cn, waLink } from "@/lib/utils";

const PAGE_SIZE = 50;

export function pretty(v: string) {
  return v.replace(/_/g, " ");
}

export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

/** Filters live in the URL, so the back button and a copied link keep them. */
function useUrlState() {
  const [params, setParams] = useSearchParams();
  const set = (changes: Record<string, string | string[] | null>) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          next.delete(k);
          if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
          else if (v) next.set(k, v);
        }
        if (!("page" in changes)) next.delete("page");
        return next;
      },
      { replace: true },
    );
  return { params, set };
}

const FILTER_KEYS = ["q", "stage", "source", "intent", "type", "owner", "has"] as const;

function filterQuery(params: URLSearchParams) {
  const out = new URLSearchParams();
  for (const k of FILTER_KEYS) params.getAll(k).forEach((v) => v && out.append(k, v));
  return out;
}

export function LeadsPage() {
  const { t } = useTranslation();
  const { params, set } = useUrlState();
  const view = params.get("view") === "contacts" ? "contacts" : "leads";
  return (
    <>
      <PageHeader title={t("leads.title")} subtitle={t("leads.subtitle")} />
      <Tabs
        value={view}
        onValueChange={(v) => set({ view: v === "contacts" ? "contacts" : null, q: null })}
        tabs={[
          { value: "leads", label: t("leads.tabLeads") },
          { value: "contacts", label: t("leads.tabContacts") },
        ]}
      >
        <TabPanel value="leads">
          <LeadsTable />
        </TabPanel>
        <TabPanel value="contacts">
          <ContactsTable />
        </TabPanel>
      </Tabs>
    </>
  );
}

// ---------- columns ----------
interface Col {
  key: string;
  sort?: string;
  always?: boolean;
  render: (l: LeadRow) => ReactNode;
  className?: string;
}

const DEFAULT_COLS = ["stage", "intent", "source", "phone", "email", "owner", "captured_at"];
const COLS_KEY = "le_lead_cols";

function useColumns() {
  const [cols, setCols] = useState<string[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(COLS_KEY) ?? "null") as unknown;
      return Array.isArray(saved) ? saved.map(String) : DEFAULT_COLS;
    } catch {
      return DEFAULT_COLS;
    }
  });
  const toggle = (key: string) =>
    setCols((c) => {
      const next = c.includes(key) ? c.filter((k) => k !== key) : [...c, key];
      localStorage.setItem(COLS_KEY, JSON.stringify(next));
      return next;
    });
  const reset = () => {
    localStorage.removeItem(COLS_KEY);
    setCols(DEFAULT_COLS);
  };
  return { cols, toggle, reset };
}

function LeadsTable() {
  const { t } = useTranslation();
  const can = usePerm();
  const { params, set } = useUrlState();
  const openLead = useOpenLead();
  const changed = useLeadsChanged();
  const toastError = useToastError();
  const [confirmEl, confirm] = useConfirm();
  const { cols, toggle, reset } = useColumns();
  const [adding, setAdding] = useState(false);
  const [search, setSearch] = useState(params.get("q") ?? "");
  const debounced = useDebounced(search);
  const [selected, setSelected] = useState<Set<number>>(new Set());

  useEffect(() => {
    if ((params.get("q") ?? "") !== debounced) set({ q: debounced || null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);

  const sort = params.get("sort") ?? "captured_at";
  const dir = params.get("dir") === "asc" ? "asc" : "desc";
  const page = Math.max(1, Number(params.get("page")) || 1);
  const filters = filterQuery(params);
  const query = new URLSearchParams(filters);
  query.set("sort", sort);
  query.set("dir", dir);
  query.set("page", String(page));
  query.set("page_size", String(PAGE_SIZE));
  const qs = query.toString();

  const leads = useQuery({
    queryKey: ["leads", qs],
    queryFn: () => api.get<Page<LeadRow>>(`/leads?${qs}`),
    placeholderData: keepPreviousData,
  });
  const facets = useQuery({ queryKey: ["facets"], queryFn: () => api.get<Facets>("/leads/facets") });
  const team = useTeam(can("leads.assign"));

  useEffect(() => setSelected(new Set()), [qs]);

  const owners = useMemo(() => {
    const m = new Map<number, string>();
    facets.data?.owners.forEach((o) => o.id != null && m.set(o.id, o.name ?? `#${o.id}`));
    team.data?.forEach((u) => m.set(u.id, u.full_name));
    return m;
  }, [facets.data, team.data]);

  const bulk = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<{ changed: number }>("/leads/bulk", { ids: [...selected], ...body }),
    onSuccess: (r) => {
      toast.success(t("leads.bulkDone", { count: r.changed }));
      setSelected(new Set());
      void changed();
    },
    onError: toastError,
  });

  const stages = params.getAll("stage");
  const toggleStage = (s: string) => set({ stage: stages.includes(s) ? stages.filter((x) => x !== s) : [...stages, s] });
  const has = params.getAll("has");
  const anyFilter = FILTER_KEYS.some((k) => params.getAll(k).some(Boolean));

  const ALL_COLS: Record<string, Col> = {
    stage: { key: "stage", sort: "stage", render: (l) => <Badge tone={STAGE_TONE[l.stage]}>{t(`stages.${l.stage}`)}</Badge> },
    intent: {
      key: "intent",
      sort: "intent_score",
      render: (l) =>
        l.intent_label || l.intent_score != null ? (
          <Badge tone={intentTone(l.intent_label)}>
            {l.intent_label ?? "—"}
            {l.intent_score != null && <span className="tabular-nums opacity-80">{l.intent_score}</span>}
          </Badge>
        ) : null,
    },
    source: { key: "source", render: (l) => (l.source ? <span className="text-muted">{pretty(l.source)}</span> : null) },
    phone: {
      key: "phone",
      render: (l) => {
        const raw = l.phone || l.whatsapp;
        const wa = waLink(raw);
        return raw ? (
          <span className="inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap tabular-nums">
            {fmtPhone(raw)}
            {wa && (
              <a
                href={wa}
                target="_blank"
                rel="noreferrer"
                onClick={(e) => e.stopPropagation()}
                className="rounded p-0.5 text-success hover:bg-success-soft"
                aria-label="WhatsApp"
              >
                <MessageCircle className="size-3.5" />
              </a>
            )}
          </span>
        ) : null;
      },
    },
    email: { key: "email", render: (l) => (l.email ? <span className="block max-w-36 truncate" title={l.email}>{l.email}</span> : null) },
    owner: {
      key: "owner",
      render: (l) => (l.owner_id ? owners.get(l.owner_id) ?? `#${l.owner_id}` : <span className="text-muted">—</span>),
    },
    captured_at: {
      key: "captured_at",
      sort: "captured_at",
      render: (l) => <span className="whitespace-nowrap text-muted">{fmtRelative(l.captured_at)}</span>,
    },
    updated_at: {
      key: "updated_at",
      sort: "updated_at",
      render: (l) => <span className="whitespace-nowrap text-muted">{fmtRelative(l.updated_at)}</span>,
    },
    city: { key: "city", sort: "city", render: (l) => l.city },
    institution_type: { key: "institution_type", render: (l) => l.institution_type && pretty(l.institution_type) },
    website: { key: "website", render: (l) => (l.website ? <span className="block max-w-48 truncate text-muted">{l.website}</span> : null) },
    top_contact: { key: "top_contact", render: (l) => [l.top_contact_name, l.top_contact_role].filter(Boolean).join(" · ") },
    student_count: { key: "student_count", render: (l) => (l.student_count != null ? fmtNumber(l.student_count) : null) },
    product: { key: "product", render: (l) => l.product },
    channel: { key: "channel", render: (l) => l.channel },
    last_call: { key: "last_call", render: (l) => [l.last_call_outcome, l.last_call_at && fmtRelative(l.last_call_at)].filter(Boolean).join(" · ") },
    ref: { key: "ref", render: (l) => <span className="font-mono text-xs text-muted">{l.ref}</span> },
  };
  const shown = Object.values(ALL_COLS).filter((c) => cols.includes(c.key));

  const items = leads.data?.items ?? [];
  const total = leads.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const allOnPage = items.length > 0 && items.every((l) => selected.has(l.id));

  const sortBy = (key: string) => {
    if (sort === key) set({ dir: dir === "asc" ? "desc" : "asc", page: String(page) });
    else set({ sort: key, dir: key === "institution_name" || key === "city" ? "asc" : "desc" });
  };
  const SortIcon = ({ k }: { k: string }) => (sort === k ? dir === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" /> : null);

  const exportLeads = async (format: "xlsx" | "csv") => {
    const q = filterQuery(params);
    q.set("format", format);
    try {
      await api.download(`/data/export/leads?${q}`, `leads.${format}`);
    } catch (e) {
      toastError(e);
    }
  };

  const facetSelect = (key: "source" | "intent" | "type", values: Record<string, number> | undefined, label: string) => {
    const entries = Object.entries(values ?? {}).filter(([k]) => k);
    if (!entries.length) return null;
    return (
      <Select
        aria-label={label}
        value={params.get(key) ?? ""}
        onChange={(e) => set({ [key]: e.target.value || null })}
        className="h-9 min-w-32 flex-1 sm:w-auto sm:flex-none"
      >
        <option value="">{label}</option>
        {entries.map(([k, n]) => (
          <option key={k} value={k}>
            {pretty(k)} ({n})
          </option>
        ))}
      </Select>
    );
  };

  return (
    <div className="space-y-4">
      {/* Stage strip: one click filters, more clicks combine. */}
      <div className="-mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0 sm:pb-0" role="group" aria-label={t("leads.col.stage")}>
        <button
          onClick={() => set({ stage: null })}
          className={cn(
            "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-[13px] font-semibold whitespace-nowrap transition-colors",
            !stages.length ? "border-primary/30 bg-primary-soft text-primary" : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
          )}
        >
          {t("leads.allStages")} <span className="font-medium tabular-nums opacity-70">{fmtNumber(facets.data?.total ?? 0)}</span>
        </button>
        {STAGES.map((s) => {
          const n = facets.data?.stages[s] ?? 0;
          const on = stages.includes(s);
          if (!n && !on) return null;
          return (
            <button
              key={s}
              onClick={() => toggleStage(s)}
              aria-pressed={on}
              className={cn(
                "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-[13px] font-semibold whitespace-nowrap transition-colors",
                on ? "border-primary/30 bg-primary-soft text-primary" : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
              )}
            >
              {t(`stages.${s}`)} <span className="font-medium tabular-nums opacity-70">{fmtNumber(n)}</span>
            </button>
          );
        })}
      </div>

      <Card>
        <div className="space-y-2.5 border-b border-border p-3 sm:p-4">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-52 flex-1 sm:max-w-md">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t("leads.searchPlaceholder")}
                className="h-9 pl-9"
                aria-label={t("common.search")}
              />
            </div>
            <div className="ml-auto flex items-center gap-1.5">
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="ghost" size="sm" className="h-9" aria-label={t("leads.columns")}>
                    <Columns3 /> <span className="hidden sm:inline">{t("leads.columns")}</span>
                  </Button>
                </MenuTrigger>
                <MenuContent className="max-h-96 overflow-y-auto">
                  <MenuLabel>{t("leads.columns")}</MenuLabel>
                  {Object.keys(ALL_COLS).map((k) => (
                    <M.CheckboxItem
                      key={k}
                      checked={cols.includes(k)}
                      onSelect={(e) => e.preventDefault()}
                      onCheckedChange={() => toggle(k)}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none data-[highlighted]:bg-surface-2"
                    >
                      <span className="grid size-4 place-items-center rounded border border-border">
                        <M.ItemIndicator>
                          <Check className="size-3" />
                        </M.ItemIndicator>
                      </span>
                      {t(`leads.col.${k}`)}
                    </M.CheckboxItem>
                  ))}
                  <MenuSeparator />
                  <MenuItem onSelect={reset}>{t("leads.resetColumns")}</MenuItem>
                </MenuContent>
              </Menu>
              {can("data.export") && (
                <Menu>
                  <MenuTrigger asChild>
                    <Button variant="outline" size="sm" className="h-9">
                      <Download /> <span className="hidden sm:inline">{t("leads.export")}</span>
                    </Button>
                  </MenuTrigger>
                  <MenuContent>
                    <MenuLabel>{anyFilter ? t("leads.exportFiltered", { count: total }) : t("leads.exportAll", { count: total })}</MenuLabel>
                    <MenuItem onSelect={() => void exportLeads("xlsx")}>Excel (.xlsx)</MenuItem>
                    <MenuItem onSelect={() => void exportLeads("csv")}>CSV</MenuItem>
                  </MenuContent>
                </Menu>
              )}
              {can("leads.edit") && (
                <Button size="sm" className="h-9" onClick={() => setAdding(true)}>
                  <Plus /> {t("leads.add")}
                </Button>
              )}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {facetSelect("source", facets.data?.sources, t("leads.col.source"))}
            {facetSelect("intent", facets.data?.intents, t("leads.col.intent"))}
            {facetSelect("type", facets.data?.types, t("leads.col.institution_type"))}
            {can("leads.read.all") && (
              <Select
                aria-label={t("leads.col.owner")}
                value={params.get("owner") ?? ""}
                onChange={(e) => set({ owner: e.target.value || null })}
                className="h-9 min-w-32 flex-1 sm:w-auto sm:flex-none"
              >
                <option value="">{t("leads.col.owner")}</option>
                <option value="me">{t("leads.ownerMe")}</option>
                <option value="none">{t("leads.unassigned")}</option>
                {[...owners].map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
            <Menu>
              <MenuTrigger asChild>
                <Button variant="outline" size="sm" className={cn("h-9", has.length && "border-primary text-primary")}>
                  {t("leads.has")}
                  {has.length ? ` (${has.length})` : ""}
                </Button>
              </MenuTrigger>
              <MenuContent align="start">
                {(["phone", "whatsapp", "email", "website"] as const).map((h) => (
                  <M.CheckboxItem
                    key={h}
                    checked={has.includes(h)}
                    onSelect={(e) => e.preventDefault()}
                    onCheckedChange={(c) => set({ has: c ? [...has, h] : has.filter((x) => x !== h) })}
                    className="flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-sm outline-none select-none data-[highlighted]:bg-surface-2"
                  >
                    <span className="grid size-4 place-items-center rounded border border-border">
                      <M.ItemIndicator>
                        <Check className="size-3" />
                      </M.ItemIndicator>
                    </span>
                    {t(`leads.field.${h}`)}
                  </M.CheckboxItem>
                ))}
              </MenuContent>
            </Menu>
            {anyFilter && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setSearch("");
                  set(Object.fromEntries(FILTER_KEYS.map((k) => [k, null])));
                }}
              >
                <X /> {t("leads.clearFilters")}
              </Button>
            )}
          </div>
        </div>

        {selected.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-border bg-primary-soft/50 px-3 py-2 text-sm">
            <span className="font-medium">{t("leads.selected", { count: selected.size })}</span>
            {can("leads.edit") && (
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="outline" size="sm" loading={bulk.isPending && bulk.variables?.action === "stage"}>
                    {t("leads.moveTo")}
                  </Button>
                </MenuTrigger>
                <MenuContent align="start">
                  {STAGES.map((s) => (
                    <MenuItem key={s} onSelect={() => bulk.mutate({ action: "stage", stage: s })}>
                      {t(`stages.${s}`)}
                    </MenuItem>
                  ))}
                </MenuContent>
              </Menu>
            )}
            {can("leads.assign") && (
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="outline" size="sm" loading={bulk.isPending && bulk.variables?.action === "assign"}>
                    <UserPlus /> {t("leads.assign")}
                  </Button>
                </MenuTrigger>
                <MenuContent align="start" className="max-h-80 overflow-y-auto">
                  <MenuItem onSelect={() => bulk.mutate({ action: "assign", owner_id: null })}>{t("leads.unassigned")}</MenuItem>
                  <MenuSeparator />
                  {(team.data ?? []).map((u) => (
                    <MenuItem key={u.id} onSelect={() => bulk.mutate({ action: "assign", owner_id: u.id })}>
                      {u.full_name}
                    </MenuItem>
                  ))}
                </MenuContent>
              </Menu>
            )}
            {can("data.delete") && (
              <Button
                variant="danger-ghost"
                size="sm"
                onClick={() =>
                  confirm(t("leads.confirmBulkDelete", { count: selected.size }), () => bulk.mutateAsync({ action: "delete" }))
                }
              >
                <Trash2 /> {t("common.remove")}
              </Button>
            )}
            <Button variant="ghost" size="sm" className="ml-auto" onClick={() => setSelected(new Set())}>
              {t("leads.clearSelection")}
            </Button>
          </div>
        )}

        {leads.isLoading ? (
          <div className="grid place-items-center py-16">
            <Spinner />
          </div>
        ) : !items.length ? (
          <EmptyState icon={<UsersRound />} title={anyFilter ? t("leads.noMatch") : t("leads.empty")}>
            {!anyFilter && t("leads.emptyHint")}
          </EmptyState>
        ) : (
          <div className={cn("overflow-x-auto", leads.isFetching && "opacity-70 transition-opacity")}>
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border bg-surface-2/70 text-left text-[12.5px] text-muted">
                  <th className="w-10 px-3 py-2.5">
                    <input
                      type="checkbox"
                      className="size-4 cursor-pointer accent-[var(--primary)]"
                      checked={allOnPage}
                      aria-label={t("leads.selectPage")}
                      onChange={() =>
                        setSelected((s) => {
                          const next = new Set(s);
                          items.forEach((l) => (allOnPage ? next.delete(l.id) : next.add(l.id)));
                          return next;
                        })
                      }
                    />
                  </th>
                  <th className="px-2.5 py-2.5 font-semibold">
                    <button className="inline-flex items-center gap-1 hover:text-text" onClick={() => sortBy("institution_name")}>
                      {t("leads.col.name")} <SortIcon k="institution_name" />
                    </button>
                  </th>
                  {shown.map((c) => (
                    <th key={c.key} className="px-2.5 py-2.5 font-semibold whitespace-nowrap">
                      {c.sort ? (
                        <button className="inline-flex items-center gap-1 hover:text-text" onClick={() => sortBy(c.sort!)}>
                          {t(`leads.col.${c.key}`)} <SortIcon k={c.sort} />
                        </button>
                      ) : (
                        t(`leads.col.${c.key}`)
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((l) => (
                  <tr
                    key={l.id}
                    onClick={() => openLead(l.id)}
                    className={cn("cursor-pointer align-middle hover:bg-surface-2/60", selected.has(l.id) && "bg-primary-soft/40")}
                  >
                    <td className="px-3 py-2.5" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        className="size-4 cursor-pointer accent-[var(--primary)]"
                        checked={selected.has(l.id)}
                        aria-label={l.institution_name}
                        onChange={() =>
                          setSelected((s) => {
                            const next = new Set(s);
                            if (next.has(l.id)) next.delete(l.id);
                            else next.add(l.id);
                            return next;
                          })
                        }
                      />
                    </td>
                    <td className="max-w-52 px-2.5 py-2.5">
                      <button
                        className="block max-w-full truncate text-left font-medium hover:text-primary"
                        onClick={(e) => {
                          e.stopPropagation();
                          openLead(l.id);
                        }}
                      >
                        {l.institution_name}
                      </button>
                      <span className="block truncate text-xs text-muted">
                        {[l.city, l.institution_type && pretty(l.institution_type)].filter(Boolean).join(" · ")}
                      </span>
                    </td>
                    {shown.map((c) => (
                      <td key={c.key} className="px-2.5 py-2.5">
                        {c.render(l)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {total > 0 && (
          <div className="flex items-center justify-between gap-3 border-t border-border px-4 py-2.5 text-sm text-muted">
            <span>
              {t("leads.range", {
                from: fmtNumber((page - 1) * PAGE_SIZE + 1),
                to: fmtNumber(Math.min(page * PAGE_SIZE, total)),
                total: fmtNumber(total),
              })}
            </span>
            <span className="flex items-center gap-1">
              <Button variant="ghost" size="icon" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })} aria-label={t("common.back")}>
                <ChevronLeft />
              </Button>
              <span className="tabular-nums">
                {page}/{pages}
              </span>
              <Button variant="ghost" size="icon" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })} aria-label={t("common.next")}>
                <ChevronRight />
              </Button>
            </span>
          </div>
        )}
      </Card>
      {adding && <AddLead onClose={() => setAdding(false)} />}
      {confirmEl}
    </div>
  );
}

// ---------- add ----------
function AddLead({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const changed = useLeadsChanged();
  const openLead = useOpenLead();
  const errorText = useErrorText();
  const fields = ["institution_name", "institution_type", "city", "phone", "whatsapp", "email", "website", "fb_page_url"] as const;
  const [form, setForm] = useState<Record<string, string>>({ notes: "", product: "" });
  const products = useQuery({ queryKey: ["products"], queryFn: () => api.get<Product[]>("/products") });
  const add = useMutation({
    mutationFn: () => {
      const body: Record<string, string> = {};
      for (const [k, v] of Object.entries(form)) if (v.trim()) body[k] = v.trim();
      return api.post<LeadRow>("/leads", body);
    },
    onSuccess: (lead) => {
      toast.success(t("leads.added"));
      void changed();
      onClose();
      openLead(lead.id);
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "duplicate_lead" && typeof e.data.lead_id === "number") {
        const id = e.data.lead_id;
        toast.error(t("errors.duplicate_lead"), { action: { label: t("leads.openExisting"), onClick: () => openLead(id) } });
      } else toast.error(errorText(e));
    },
  });
  const name = (form.institution_name ?? "").trim();
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("leads.addTitle")}
      description={t("leads.addHint")}
      className="w-[min(94vw,40rem)]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={add.isPending} disabled={name.length < 2} onClick={() => add.mutate()}>
            {t("leads.add")}
          </Button>
        </>
      }
    >
      <form
        className="grid max-h-[60vh] gap-3 overflow-y-auto pr-1 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.length >= 2) add.mutate();
        }}
      >
        {fields.map((f) => (
          <Field key={f} label={t(`leads.field.${f}`)} optional={f !== "institution_name"} className={f === "institution_name" ? "sm:col-span-2" : undefined}>
            {(id) => (
              <Input
                id={id}
                autoFocus={f === "institution_name"}
                value={form[f] ?? ""}
                type={f === "email" ? "email" : "text"}
                inputMode={f === "phone" || f === "whatsapp" ? "tel" : undefined}
                onChange={(e) => setForm({ ...form, [f]: e.target.value })}
              />
            )}
          </Field>
        ))}
        {(products.data?.length ?? 0) > 0 && (
          <Field label={t("leads.field.product")} optional>
            {(id) => (
              <Select id={id} value={form.product} onChange={(e) => setForm({ ...form, product: e.target.value })}>
                <option value="">—</option>
                {products.data?.map((p) => (
                  <option key={p.id} value={p.ref}>
                    {p.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <Field label={t("leads.field.notes")} optional className="sm:col-span-2">
          {(id) => <Textarea id={id} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className="min-h-20" />}
        </Field>
        <button type="submit" className="hidden" />
      </form>
    </Dialog>
  );
}

// ---------- contacts ----------
function ContactsTable() {
  const { t } = useTranslation();
  const { params, set } = useUrlState();
  const openLead = useOpenLead();
  const [search, setSearch] = useState(params.get("q") ?? "");
  const debounced = useDebounced(search);
  const page = Math.max(1, Number(params.get("page")) || 1);
  useEffect(() => {
    if ((params.get("q") ?? "") !== debounced) set({ q: debounced || null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);
  const qs = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE), ...(debounced ? { q: debounced } : {}) }).toString();
  const contacts = useQuery({
    queryKey: ["contacts", qs],
    queryFn: () => api.get<Page<Contact>>(`/contacts?${qs}`),
    placeholderData: keepPreviousData,
  });
  const items = contacts.data?.items ?? [];
  const total = contacts.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Card>
      <div className="border-b border-border p-3">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("leads.contactSearch")} className="h-9 pl-9" />
        </div>
      </div>
      {contacts.isLoading ? (
        <div className="grid place-items-center py-16">
          <Spinner />
        </div>
      ) : !items.length ? (
        <EmptyState icon={<UsersRound />} title={t("leads.noContacts")} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border bg-surface-2/70 text-left text-[12.5px] text-muted">
                <th className="px-4 py-2.5 font-medium">{t("leads.contact.name")}</th>
                <th className="px-3 py-2.5 font-semibold">{t("leads.contact.role")}</th>
                <th className="px-3 py-2.5 font-semibold">{t("leads.contact.lead")}</th>
                <th className="px-3 py-2.5 font-semibold">{t("leads.field.phone")}</th>
                <th className="px-3 py-2.5 font-semibold">{t("leads.field.email")}</th>
                <th className="px-3 py-2.5 font-semibold">{t("leads.col.captured_at")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((c) => {
                const raw = c.phone || c.whatsapp;
                const wa = waLink(raw);
                return (
                  <tr key={c.id} className="align-middle">
                    <td className="px-4 py-2.5">
                      <span className="font-medium">{c.full_name || "—"}</span>
                      <span className="ml-2 inline-flex gap-1">
                        {c.priority && <Badge tone="primary">{c.priority}</Badge>}
                        {c.is_signal_author && <Badge tone="live">{t("leads.drawer.signalAuthor")}</Badge>}
                      </span>
                    </td>
                    <td className="max-w-48 truncate px-3 py-2.5 text-muted">{c.role}</td>
                    <td className="max-w-64 px-3 py-2.5">
                      {c.lead_id ? (
                        <button className="block max-w-full truncate text-left hover:text-primary" onClick={() => openLead(c.lead_id)}>
                          {c.lead_name ?? c.institution_name}
                        </button>
                      ) : (
                        <span className="text-muted">{c.institution_name ?? c.lead_ref ?? "—"}</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      {raw && (
                        <span className="inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap tabular-nums">
                          {fmtPhone(raw)}
                          {wa && (
                            <a href={wa} target="_blank" rel="noreferrer" className="rounded p-0.5 text-success hover:bg-success-soft" aria-label="WhatsApp">
                              <MessageCircle className="size-3.5" />
                            </a>
                          )}
                        </span>
                      )}
                    </td>
                    <td className="max-w-56 truncate px-3 py-2.5">{c.email}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap text-muted">{fmtRelative(c.captured_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {total > PAGE_SIZE && (
        <div className="flex items-center justify-end gap-1 border-t border-border px-4 py-2.5 text-sm text-muted">
          <Button variant="ghost" size="icon" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })} aria-label={t("common.back")}>
            <ChevronLeft />
          </Button>
          <span className="tabular-nums">
            {page}/{pages}
          </span>
          <Button variant="ghost" size="icon" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })} aria-label={t("common.next")}>
            <ChevronRight />
          </Button>
        </div>
      )}
    </Card>
  );
}
