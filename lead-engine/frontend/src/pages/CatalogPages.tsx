import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, MessageCircle, Pencil, Phone, Plus, Radar, ScrollText, SlidersHorizontal, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { toast } from "sonner";

import { AgentAvatar } from "@/components/agents/AgentBits";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog, TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api, ApiError } from "@/lib/api";
import { fmtDate, fmtRelative } from "@/lib/format";
import { useMe, useToastError } from "@/lib/hooks";
import { fmtPhone, useOpenLead } from "@/lib/leads";
import type { CallLine, Rules, Source, Template } from "@/lib/types";
import { cn, waLink } from "@/lib/utils";
import { GuideTab, LookTab, Material, useKb } from "@/pages/outreach/EmailStudioPage";
import { TemplateDialog } from "@/pages/outreach/SequencesPage";

import { pretty } from "./leads/LeadsPage";

function Loading() {
  return (
    <div className="grid place-items-center py-16">
      <Spinner />
    </div>
  );
}

const SOURCE_TYPES = ["maps_query", "fb_search", "bdjobs_query", "global_query", "octoparse_task", "webscraper_sitemap", "maps_country", "maps_max_per_query"];
// sources that belong to a country: searches abroad (Zara) and the scraping-tool feeds (Rafi for BD, Zara abroad)
const WITH_COUNTRY = ["global_query", "octoparse_task", "webscraper_sitemap"];
const FEEDS = ["octoparse_task", "webscraper_sitemap"];

/** Every country, named in the reader's language (the browser knows the names). */
function useCountries(): [string, string][] {
  const { i18n } = useTranslation();
  const codes = "AE AF AL AM AO AR AT AU AZ BA BB BD BE BF BG BH BJ BN BO BR BS BT BW BY BZ CA CD CF CG CH CI CL CM CN CO CR CU CY CZ DE DJ DK DO DZ EC EE EG ER ES ET FI FJ FR GA GB GE GH GM GN GQ GR GT GY HK HN HR HT HU ID IE IL IN IQ IR IS IT JM JO JP KE KG KH KM KR KW KZ LA LB LK LR LS LT LU LV LY MA MD ME MG MK ML MM MN MO MR MT MU MV MW MX MY MZ NA NE NG NI NL NO NP NZ OM PA PE PG PH PK PL PS PT PY QA RO RS RU RW SA SB SC SD SE SG SI SK SL SN SO SR SS SV SY SZ TD TG TH TJ TL TM TN TR TT TW TZ UA UG US UY UZ VE VN YE ZA ZM ZW".split(" ");
  const names = new Intl.DisplayNames([i18n.resolvedLanguage === "en" ? "en" : "bn"], { type: "region" });
  return codes.map((c) => [c, names.of(c) ?? c] as [string, string]).sort((a, b) => a[1].localeCompare(b[1]));
}

// ---------- Sources ----------
export function SourcesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [type, setType] = useState("maps_query");
  const [value, setValue] = useState("");
  const [country, setCountry] = useState("AE");
  const [startRun, setStartRun] = useState(false);
  const countryList = useCountries();
  const countryName = (c: string | null) => countryList.find(([k]) => k === c)?.[1] ?? c ?? "";
  const needsCountry = WITH_COUNTRY.includes(type);
  const q = useQuery({ queryKey: ["sources"], queryFn: () => api.get<Source[]>("/sources") });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["sources"] });
  const add = useMutation({
    mutationFn: () =>
      api.post<Source>("/sources", {
        type,
        value,
        ...(needsCountry ? { country: type === "global_query" && country === "BD" ? "" : country } : {}),
        ...(FEEDS.includes(type) ? { options: { start: startRun } } : {}),
      }),
    onSuccess: () => {
      setValue("");
      toast.success(t("catalog.sources.added"));
      refresh();
    },
    onError: (e) => (e instanceof ApiError && e.code === "exists" ? toast.error(t("catalog.sources.exists")) : toastError(e)),
  });
  const patch = useMutation({
    mutationFn: ({ id, active }: { id: number; active: boolean }) => api.patch(`/sources/${id}`, { active }),
    onSuccess: refresh,
    onError: toastError,
  });
  const remove = useMutation({ mutationFn: (id: number) => api.del(`/sources/${id}`), onSuccess: refresh, onError: toastError });
  const rows = q.data ?? [];
  const groups = [...new Set(rows.map((r) => r.type))];
  const { data: me } = useMe();
  // the examples speak of the company's own customers
  const kind = (me?.org.profile.kinds[0] ?? me?.org.profile.customer ?? "").replace(/_/g, " ");
  return (
    <>
      <PageHeader title={t("nav.sources")} subtitle={t("catalog.sources.subtitle")} />
      <Card className="mb-5">
        <form
          className="flex flex-wrap items-end gap-2 px-5 py-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (value.trim()) add.mutate();
          }}
        >
          <Field label={t("catalog.sources.type")} className="w-56">
            {(id) => (
              <Select id={id} value={type} onChange={(e) => setType(e.target.value)}>
                {SOURCE_TYPES.map((x) => (
                  <option key={x} value={x}>
                    {t(`catalog.sources.types.${x}`, { defaultValue: pretty(x) })}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {needsCountry && (
            <Field label={t("catalog.sources.country")} className="w-56">
              {(id) => (
                <Select id={id} value={country} onChange={(e) => setCountry(e.target.value)}>
                  {countryList
                    .filter(([c]) => type !== "global_query" || c !== "BD")
                    .map(([c, n]) => (
                      <option key={c} value={c}>
                        {n}
                      </option>
                    ))}
                </Select>
              )}
            </Field>
          )}
          <Field label={t("catalog.sources.value")} className="min-w-56 flex-1">
            {(id) => <Input id={id} value={value} onChange={(e) => setValue(e.target.value)} placeholder={kind ? t(`catalog.sources.ph.${type}`, { defaultValue: "", kind }) : ""} maxLength={300} />}
          </Field>
          <Button type="submit" loading={add.isPending} disabled={!value.trim()}>
            <Plus /> {t("catalog.sources.add")}
          </Button>
          {FEEDS.includes(type) && (
            <label className="flex w-full items-center gap-2 text-xs text-muted">
              <input type="checkbox" className="accent-[var(--primary)]" checked={startRun} onChange={(e) => setStartRun(e.target.checked)} />
              {t("catalog.sources.startRun")}
            </label>
          )}
        </form>
        <p className="border-t border-border px-5 py-2.5 text-xs text-muted">
          {t(`catalog.sources.help.${type}`, { defaultValue: t("catalog.sources.hint") })}
        </p>
      </Card>
      {q.isLoading ? (
        <Loading />
      ) : !rows.length ? (
        <Card>
          <EmptyState icon={<Radar />} title={t("catalog.empty")}>
            {t("catalog.emptyHint")}
          </EmptyState>
        </Card>
      ) : (
        <div className="space-y-5">
          {groups.map((g) => (
            <Card key={g}>
              <CardHeader title={t(`catalog.sources.types.${g}`, { defaultValue: pretty(g) })} subtitle={<span className="font-mono text-xs">{g}</span>} />
              <ul className="divide-y divide-border">
                {rows
                  .filter((r) => r.type === g)
                  .map((r) => (
                    <li key={r.id} className={cn("flex flex-wrap items-center gap-3 px-5 py-2.5 text-sm", !r.active && "opacity-60")}>
                      <span className="min-w-0 flex-1 break-words">
                        {r.value}
                        {r.country && <span className="ml-2 rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-semibold text-muted">{countryName(r.country)}</span>}
                        {r.last_result && <span className={cn("block text-xs", /fail|none|no /i.test(r.last_result) ? "text-warning" : "text-muted")}>{r.last_result}</span>}
                      </span>
                      {r.note && <span className="text-xs text-muted">{r.note}</span>}
                      {r.last_run_at && <span className="text-xs text-muted">{t("catalog.sources.lastRun", { when: fmtRelative(r.last_run_at) })}</span>}
                      <button
                        type="button"
                        role="switch"
                        aria-checked={r.active}
                        onClick={() => patch.mutate({ id: r.id, active: !r.active })}
                        className={cn("rounded-full border px-2.5 py-0.5 text-xs font-medium", r.active ? "border-success/40 bg-success-soft text-success" : "border-border text-muted")}
                      >
                        {r.active ? t("catalog.on") : t("catalog.off")}
                      </button>
                      <Button
                        variant="danger-ghost"
                        size="icon"
                        aria-label={t("common.delete")}
                        onClick={() => ask(t("catalog.sources.deleteConfirm", { value: r.value }), () => remove.mutateAsync(r.id))}
                      >
                        <Trash2 />
                      </Button>
                    </li>
                  ))}
              </ul>
            </Card>
          ))}
        </div>
      )}
      {confirmEl}
    </>
  );
}

// ---------- Templates ----------
/** The templates, and Tania's email desk: the company's material, her style guide, and the designed look. */
export function TemplatesPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = ["material", "guide", "look"].includes(params.get("tab") ?? "") ? params.get("tab")! : "templates";
  const q = useQuery({ queryKey: ["templates"], queryFn: () => api.get<Template[]>("/templates") });
  const kb = useKb();
  const rows = q.data ?? [];
  const tania = t("agents.tania.name");
  return (
    <>
      <PageHeader
        title={t("nav.templates")}
        subtitle={t("catalog.templates.subtitleTania", { name: tania })}
        action={
          <Link to="/tower?agent=tania" className="flex items-center gap-2.5 rounded-full border border-border bg-surface py-1 pr-3.5 pl-1 shadow-card transition-colors hover:border-primary/40">
            <AgentAvatar code="tania" className="size-8 rounded-full text-xs" />
            <span className="leading-tight">
              <span className="block text-[13px] font-semibold">{tania}</span>
              <span className="block text-[11.5px] text-muted">{t("agents.tania.role")}</span>
            </span>
          </Link>
        }
      />
      <Tabs
        value={tab}
        onValueChange={(v) => setParams(v === "templates" ? {} : { tab: v }, { replace: true })}
        tabs={[
          { value: "templates", label: t("catalog.templates.tab", { count: rows.length }) },
          { value: "material", label: t("email.tabs.material", { count: kb.data?.items.length ?? 0 }) },
          { value: "guide", label: t("email.tabs.guide") },
          { value: "look", label: t("email.tabs.look") },
        ]}
      >
        <TabPanel value="templates">
          {q.isLoading ? (
            <Loading />
          ) : !rows.length ? (
            <Card>
              <EmptyState icon={<ScrollText />} title={t("catalog.empty")}>
                {t("catalog.emptyHint")}
              </EmptyState>
            </Card>
          ) : (
            <div className="grid gap-4 lg:grid-cols-2">
              {rows.map((tpl) => (
                <TemplateCard key={tpl.id} tpl={tpl} />
              ))}
            </div>
          )}
        </TabPanel>
        {(["material", "guide", "look"] as const).map((v) => (
          <TabPanel key={v} value={v}>
            {!kb.data ? (
              <Loading />
            ) : v === "material" ? (
              <Material data={kb.data} />
            ) : v === "guide" ? (
              <GuideTab data={kb.data} key={kb.data.guide?.updated_at ?? "none"} />
            ) : (
              <LookTab data={kb.data} key={`${kb.data.guide?.brand_color}-${kb.data.guide?.logo_id}`} />
            )}
          </TabPanel>
        ))}
      </Tabs>
    </>
  );
}

/** A template's own text in the company's designed layout ({{name}} and the other blanks stay as they are). */
function TemplatePreview({ tpl, onClose }: { tpl: Template; onClose: () => void }) {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["template-preview", tpl.id, tpl.version],
    queryFn: () => api.post<{ html: string }>("/knowledge/preview", { text: tpl.body }),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("catalog.templates.previewTitle", { ref: tpl.ref })} description={t("catalog.templates.previewHint")} className="w-[min(94vw,46rem)]">
      {q.data ? (
        <iframe title={tpl.ref} sandbox="" srcDoc={q.data.html} className="h-[65vh] w-full rounded-lg border border-border bg-[#f4f5f6]" />
      ) : (
        <div className="grid h-40 place-items-center">
          <Spinner />
        </div>
      )}
    </Dialog>
  );
}

function TemplateCard({ tpl }: { tpl: Template }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [preview, setPreview] = useState(false);
  const toggle = useMutation({
    mutationFn: () => api.put(`/templates/${tpl.id}`, { active: !tpl.active }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["templates"] }),
    onError: toastError,
  });
  return (
    <Card className={cn("flex flex-col p-5", !tpl.active && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm font-medium">{tpl.ref}</span>
        {tpl.channel && <Badge tone="primary">{tpl.channel}</Badge>}
        {tpl.language && <Badge>{tpl.language === "bn" ? "বাংলা" : tpl.language === "en" ? "English" : tpl.language}</Badge>}
        {tpl.channel === "email" && (
          <Badge tone={tpl.format === "html" ? "live" : "neutral"}>{t(`email.format.${tpl.format === "html" ? "html" : "plain"}`)}</Badge>
        )}
        <span className="text-xs text-muted">v{tpl.version}</span>
        <span className="flex-1" />
        <button
          type="button"
          role="switch"
          aria-checked={tpl.active}
          onClick={() => toggle.mutate()}
          className={cn("rounded-full border px-2.5 py-0.5 text-xs font-medium", tpl.active ? "border-success/40 bg-success-soft text-success" : "border-border text-muted")}
        >
          {tpl.active ? t("catalog.on") : t("catalog.off")}
        </button>
        {tpl.channel === "email" && (
          <Button variant="ghost" size="icon" onClick={() => setPreview(true)} aria-label={t("catalog.templates.preview")} title={t("catalog.templates.preview")}>
            <Eye />
          </Button>
        )}
        <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>
          <Pencil /> {t("common.edit")}
        </Button>
      </div>
      {tpl.subject && <p className="mt-3 text-sm font-medium">{tpl.subject}</p>}
      {/* Shown as plain text, never as HTML: what is in a template is not run here. */}
      <p className={cn("mt-2 text-sm leading-relaxed whitespace-pre-wrap text-muted", !open && "line-clamp-6")}>{tpl.body}</p>
      {tpl.body.length > 300 && (
        <button className="mt-2 self-start text-xs font-medium text-primary hover:underline" onClick={() => setOpen((o) => !o)}>
          {open ? t("common.hide") : t("leads.drawer.more")}
        </button>
      )}
      {preview && <TemplatePreview tpl={tpl} onClose={() => setPreview(false)} />}
      {editing && (
        <TemplateDialog
          tpl={tpl}
          onClose={() => {
            setEditing(false);
            void qc.invalidateQueries({ queryKey: ["templates"] });
          }}
        />
      )}
    </Card>
  );
}

// ---------- Calls: every call list line so far (the Calls page's history tab) ----------
export function CallsHistory() {
  const { t } = useTranslation();
  const openLead = useOpenLead();
  const q = useQuery({ queryKey: ["calls"], queryFn: () => api.get<CallLine[]>("/calls") });
  const rows = q.data ?? [];
  return (
    <>
      <Card>
        {q.isLoading ? (
          <Loading />
        ) : !rows.length ? (
          <EmptyState icon={<Phone />} title={t("catalog.calls.empty")} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted">
                  <th className="px-5 py-2.5 font-medium">{t("catalog.calls.date")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("catalog.calls.institution")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("catalog.calls.contact")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("leads.field.phone")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("catalog.calls.reason")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("catalog.calls.outcome")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((c) => {
                  const wa = waLink(c.phone);
                  const leadId = c.lead_id;
                  return (
                    <tr key={c.id} className="align-top">
                      <td className="px-5 py-2.5 whitespace-nowrap">{c.date ? fmtDate(c.date) : "—"}</td>
                      <td className="max-w-60 px-3 py-2.5">
                        {leadId ? (
                          <button className="text-left font-medium hover:text-primary" onClick={() => openLead(leadId)}>
                            {c.lead_name ?? c.institution}
                          </button>
                        ) : (
                          c.institution
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-muted">{[c.contact, c.role].filter(Boolean).join(" · ")}</td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        {c.phone && (
                          <span className="inline-flex items-center gap-1.5 font-mono text-[13px]">
                            <a href={`tel:+${c.phone}`} className="hover:underline">
                              {fmtPhone(c.phone)}
                            </a>
                            {wa && (
                              <a href={wa} target="_blank" rel="noreferrer" className="rounded p-0.5 text-success hover:bg-success-soft" aria-label="WhatsApp">
                                <MessageCircle className="size-3.5" />
                              </a>
                            )}
                          </span>
                        )}
                      </td>
                      <td className="max-w-md px-3 py-2.5">
                        <span className="line-clamp-2">{c.reason}</span>
                      </td>
                      <td className="px-3 py-2.5">
                        {c.outcome ? <Badge tone="primary">{c.outcome}</Badge> : <span className="text-muted">—</span>}
                        {c.callback_date && <span className="mt-1 block text-xs text-warning">{t("calls.callback", { date: fmtDate(c.callback_date) })}</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

// ---------- Rules ----------
const KEYISH = /key|token|secret|password/i;

export function RulesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const [edit, setEdit] = useState<{ key: string; value: string } | null>(null);
  const [role, setRole] = useState<{ id?: number; role: string; priority: string; keywords: string } | null>(null);
  const q = useQuery({ queryKey: ["rules"], queryFn: () => api.get<Rules>("/rules") });
  const saveSetting = useMutation({
    mutationFn: (x: { key: string; value: string }) => api.put<Rules>("/rules/settings", { settings: { [x.key]: x.value } }),
    onSuccess: (r) => {
      qc.setQueryData(["rules"], r);
      setEdit(null);
      toast.success(t("common.saved"));
    },
    onError: toastError,
  });
  const saveRole = useMutation({
    mutationFn: (x: { id?: number; role: string; priority: string; keywords: string }) =>
      x.id ? api.put(`/rules/roles/${x.id}`, x) : api.post("/rules/roles", x),
    onSuccess: () => {
      setRole(null);
      void qc.invalidateQueries({ queryKey: ["rules"] });
      toast.success(t("common.saved"));
    },
    onError: toastError,
  });
  const removeRole = useMutation({
    mutationFn: (id: number) => api.del(`/rules/roles/${id}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["rules"] }),
    onError: toastError,
  });
  return (
    <>
      <PageHeader title={t("nav.rules")} subtitle={t("catalog.rules.subtitle")} />
      {q.isLoading ? (
        <Loading />
      ) : !q.data ? (
        <EmptyState icon={<SlidersHorizontal />} title={t("errors.unknown")} />
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader
              title={t("catalog.rules.roles")}
              subtitle={t("catalog.rules.rolesHint")}
              action={
                <Button size="sm" variant="outline" onClick={() => setRole({ role: "", priority: "P1", keywords: "" })}>
                  <Plus /> {t("catalog.rules.addRole")}
                </Button>
              }
            />
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted">
                    <th className="px-5 py-2.5 font-medium">{t("catalog.rules.role")}</th>
                    <th className="px-3 py-2.5 font-medium">{t("catalog.rules.priority")}</th>
                    <th className="px-3 py-2.5 font-medium">{t("catalog.rules.keywords")}</th>
                    <th />
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {q.data.dm_roles.map((r) => (
                    <tr key={r.id}>
                      <td className="px-5 py-2.5 font-medium">{r.role}</td>
                      <td className="px-3 py-2.5">{r.priority && <Badge tone="primary">{r.priority}</Badge>}</td>
                      <td className="px-3 py-2.5 text-muted">{r.keywords}</td>
                      <td className="px-3 py-1.5 text-right whitespace-nowrap">
                        <Button variant="ghost" size="icon" aria-label={t("common.edit")} onClick={() => setRole({ id: r.id, role: r.role, priority: r.priority ?? "P1", keywords: r.keywords ?? "" })}>
                          <Pencil />
                        </Button>
                        <Button variant="danger-ghost" size="icon" aria-label={t("common.delete")} onClick={() => ask(t("catalog.rules.deleteRole", { role: r.role }), () => removeRole.mutateAsync(r.id))}>
                          <Trash2 />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card>
            <CardHeader title={t("catalog.rules.settings")} subtitle={t("catalog.rules.settingsHint")} />
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-muted">
                    <th className="px-5 py-2.5 font-medium">{t("catalog.rules.key")}</th>
                    <th className="px-3 py-2.5 font-medium">{t("catalog.rules.value")}</th>
                    <th className="px-3 py-2.5 font-medium">{t("catalog.rules.description")}</th>
                    <th />
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {q.data.settings.map((s) => (
                    <tr key={s.id} className="align-top">
                      <td className="px-5 py-2.5 font-mono text-xs">{s.key}</td>
                      <td className="max-w-xs px-3 py-2.5 break-words">{KEYISH.test(s.key) ? "•••" : s.value}</td>
                      <td className="px-3 py-2.5 text-muted">{s.description}</td>
                      <td className="px-3 py-1.5 text-right">
                        {!KEYISH.test(s.key) && (
                          <Button variant="ghost" size="icon" aria-label={t("common.edit")} onClick={() => setEdit({ key: s.key, value: s.value ?? "" })}>
                            <Pencil />
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
      <Dialog
        open={!!edit}
        onOpenChange={(o) => !o && setEdit(null)}
        title={edit?.key ?? ""}
        description={t("catalog.rules.editHint")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setEdit(null)}>
              {t("common.cancel")}
            </Button>
            <Button loading={saveSetting.isPending} onClick={() => edit && saveSetting.mutate(edit)}>
              {t("common.save")}
            </Button>
          </>
        }
      >
        {edit && (edit.value.length > 60 ? (
          <Textarea value={edit.value} onChange={(e) => setEdit({ ...edit, value: e.target.value })} className="min-h-32" aria-label={edit.key} />
        ) : (
          <Input value={edit.value} onChange={(e) => setEdit({ ...edit, value: e.target.value })} aria-label={edit.key} autoFocus />
        ))}
      </Dialog>
      <Dialog
        open={!!role}
        onOpenChange={(o) => !o && setRole(null)}
        title={role?.id ? t("catalog.rules.editRole") : t("catalog.rules.addRole")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRole(null)}>
              {t("common.cancel")}
            </Button>
            <Button loading={saveRole.isPending} disabled={!role?.role.trim()} onClick={() => role && saveRole.mutate(role)}>
              {t("common.save")}
            </Button>
          </>
        }
      >
        {role && (
          <div className="space-y-3">
            <Field label={t("catalog.rules.role")}>{(id) => <Input id={id} value={role.role} onChange={(e) => setRole({ ...role, role: e.target.value })} maxLength={200} />}</Field>
            <Field label={t("catalog.rules.priority")} hint={t("catalog.rules.priorityHint")}>
              {(id) => (
                <Select id={id} value={role.priority} onChange={(e) => setRole({ ...role, priority: e.target.value })}>
                  {["P1", "P2", "P3"].map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t("catalog.rules.keywords")} hint={t("catalog.rules.keywordsHint")}>
              {(id) => <Input id={id} value={role.keywords} onChange={(e) => setRole({ ...role, keywords: e.target.value })} maxLength={1000} />}
            </Field>
          </div>
        )}
      </Dialog>
      {confirmEl}
    </>
  );
}
