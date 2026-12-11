import { useMutation } from "@tanstack/react-query";
import { Building2, ExternalLink, MessageCircle, RotateCcw, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { AgentAvatar } from "@/components/agents/AgentBits";
import { Card, CardHeader, PageHeader } from "@/components/ui/misc";
import { TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import bn from "@/locales/bn.json";
import en from "@/locales/en.json";
import { useMe, useRefreshMe, useToastError } from "@/lib/hooks";
import type { CompanyProfile, Lang, Org } from "@/lib/types";
import { waLink, waNumber } from "@/lib/utils";

export function CompanyPage() {
  const { t } = useTranslation();
  const { data: me } = useMe();
  const [tab, setTab] = useState("details");
  if (!me) return null;
  return (
    <>
      <PageHeader title={t("company.title")} subtitle={t("company.subtitle")} />
      <Tabs
        value={tab}
        onValueChange={setTab}
        tabs={[
          { value: "details", label: t("company.tabs.details") },
          { value: "customers", label: t("company.tabs.customers") },
          { value: "agents", label: t("company.tabs.agents") },
        ]}
      >
        <TabPanel value="details">
          <CompanyForm org={me.org} key={me.org.id} />
        </TabPanel>
        <TabPanel value="customers">
          <ProfileForm org={me.org} key={JSON.stringify(me.org.profile)} />
        </TabPanel>
        <TabPanel value="agents">
          <AgentNamesForm org={me.org} key={JSON.stringify(me.org.agent_names)} />
        </TabPanel>
      </Tabs>
    </>
  );
}

function CompanyForm({ org }: { org: Org }) {
  const { t } = useTranslation();
  const refreshMe = useRefreshMe();
  const toastError = useToastError();
  const file = useRef<HTMLInputElement>(null);
  const [form, setForm] = useState({
    name: org.name,
    website: org.website ?? "",
    email: org.email ?? "",
    phone: org.phone ?? "",
    whatsapp_number: org.whatsapp_number ?? "",
    address: org.address ?? "",
    default_language: org.default_language,
    timezone: org.timezone,
    description: org.description ?? "",
    industry: org.industry ?? "",
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  const waInvalid = form.whatsapp_number.trim() !== "" && !waNumber(form.whatsapp_number);
  const link = waLink(form.whatsapp_number);

  const save = useMutation({
    mutationFn: () =>
      api.patch<Org>("/org", {
        ...form,
        website: form.website.trim() || null,
        email: form.email.trim() || null,
        phone: form.phone.trim() || null,
        whatsapp_number: form.whatsapp_number.trim() || null,
        address: form.address.trim() || null,
        description: form.description.trim() || null,
        industry: form.industry.trim() || null,
      }),
    onSuccess: () => {
      void refreshMe();
      toast.success(t("common.saved"));
    },
    onError: toastError,
  });
  const upload = useMutation({
    mutationFn: (f: File) => api.upload<Org>("/org/logo", f),
    onSuccess: () => refreshMe(),
    onError: toastError,
  });

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <Card>
        <form
          className="grid gap-4 p-6 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label={t("company.name")} className="sm:col-span-2">
            {(id) => <Input id={id} value={form.name} onChange={set("name")} autoComplete="organization" />}
          </Field>
          <Field label={t("company.industry")}>
            {(id) => <Input id={id} value={form.industry} onChange={set("industry")} placeholder={t("company.industryPh")} maxLength={200} />}
          </Field>
          <Field label={t("company.description")} hint={t("company.descriptionHint")} className="sm:col-span-2">
            {(id) => <Textarea id={id} rows={3} value={form.description} onChange={set("description")} maxLength={2000} />}
          </Field>
          <Field label={t("company.website")}>
            {(id) => <Input id={id} type="url" value={form.website} onChange={set("website")} placeholder="https://" />}
          </Field>
          <Field label={t("company.email")}>
            {(id) => <Input id={id} type="email" value={form.email} onChange={set("email")} />}
          </Field>
          <Field label={t("company.phone")}>
            {(id) => <Input id={id} type="tel" value={form.phone} onChange={set("phone")} placeholder="01XXXXXXXXX" />}
          </Field>
          <Field label={t("company.whatsapp")} error={waInvalid ? t("company.whatsappInvalid") : undefined}>
            {(id) => (
              <Input id={id} type="tel" value={form.whatsapp_number} onChange={set("whatsapp_number")} placeholder="01XXXXXXXXX" aria-invalid={waInvalid} />
            )}
          </Field>
          {link && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg bg-success-soft px-3 py-2.5 text-sm sm:col-span-2">
              <MessageCircle className="size-4 text-success" />
              <span className="text-muted">{t("company.whatsappHint")}</span>
              <a href={link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-mono text-xs font-medium text-success hover:underline">
                {link} <ExternalLink className="size-3" />
              </a>
            </div>
          )}
          <Field label={t("company.address")} optional className="sm:col-span-2">
            {(id) => <Textarea id={id} rows={2} value={form.address} onChange={set("address")} />}
          </Field>
          <Field label={t("company.defaultLanguage")}>
            {(id) => (
              <Select id={id} value={form.default_language} onChange={(e) => setForm((f) => ({ ...f, default_language: e.target.value as Lang }))}>
                <option value="bn">বাংলা</option>
                <option value="en">English</option>
              </Select>
            )}
          </Field>
          <Field label={t("company.timezone")}>
            {(id) => <Input id={id} value={form.timezone} onChange={set("timezone")} />}
          </Field>
          <div className="flex justify-end sm:col-span-2">
            <Button type="submit" loading={save.isPending} disabled={form.name.trim().length < 2 || waInvalid}>
              {t("common.save")}
            </Button>
          </div>
        </form>
      </Card>

      <Card className="self-start">
        <CardHeader title={t("company.logo")} />
        <div className="flex flex-col items-center gap-4 p-6">
          <div className="grid size-28 place-items-center overflow-hidden rounded-2xl border border-border bg-surface-2">
            {org.logo_url ? (
              <img src={org.logo_url} alt="" className="size-full object-contain p-2" />
            ) : (
              <Building2 className="size-10 text-muted" />
            )}
          </div>
          <input
            ref={file}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) upload.mutate(f);
              e.target.value = "";
            }}
          />
          <Button variant="outline" size="sm" onClick={() => file.current?.click()} loading={upload.isPending}>
            <Upload /> {t("company.logoUpload")}
          </Button>
          <p className="text-center text-xs text-muted">{t("profile.avatarHint")}</p>
        </div>
      </Card>
    </div>
  );
}

const LISTS = ["kinds", "match_words", "skip_words", "job_skip_words", "systems"] as const;
type ListKey = (typeof LISTS)[number];
type ProfileDraft = Omit<CompanyProfile, ListKey> & Record<ListKey, string>;

/** Who the company sells to: the words the agents search with, skip and look for, and how they score. */
function ProfileForm({ org }: { org: Org }) {
  const { t } = useTranslation();
  const refreshMe = useRefreshMe();
  const toastError = useToastError();
  const [confirmEl, confirm] = useConfirm();
  const p = org.profile;
  const [form, setForm] = useState<ProfileDraft>({
    ...p,
    ...(Object.fromEntries(LISTS.map((k) => [k, (p[k] ?? []).join(", ")])) as Record<ListKey, string>),
  });
  const text = (k: keyof ProfileDraft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  const save = useMutation({
    mutationFn: () =>
      api.patch<Org>("/org", {
        profile: {
          ...form,
          ...Object.fromEntries(LISTS.map((k) => [k, form[k].split(",").map((w) => w.trim()).filter(Boolean)])),
        },
      }),
    onSuccess: () => {
      void refreshMe();
      toast.success(t("common.saved"));
    },
    onError: toastError,
  });
  const useTemplate = useMutation({
    mutationFn: (name: string) => api.post<Org>(`/org/templates/${name}`),
    onSuccess: () => {
      void refreshMe();
      toast.success(t("company.profile.applied"));
    },
    onError: toastError,
  });

  const list = (k: ListKey, rows = 2) => (
    <Field label={t(`company.profile.${k}`)} hint={t(`company.profile.${k}Hint`)} className="sm:col-span-2">
      {(id) => <Textarea id={id} rows={rows} value={form[k]} onChange={text(k)} />}
    </Field>
  );
  const line = (k: "location" | "customer" | "size_unit" | "salutation_en" | "salutation_bn", hint = true) => (
    <Field label={t(`company.profile.${k}`)} hint={hint ? t(`company.profile.${k}Hint`) : undefined}>
      {(id) => <Input id={id} value={form[k]} onChange={text(k)} maxLength={k === "location" ? 120 : 80} />}
    </Field>
  );
  const group = (title: string) => <h3 className="pt-2 font-display text-[15px] font-semibold sm:col-span-2">{title}</h3>;

  return (
    <div className="space-y-6">
      {confirmEl}
      <Card>
        <CardHeader title={t("company.profile.template")} subtitle={t("company.profile.templateHint")} />
        <div className="flex flex-wrap gap-2 p-5">
          {(["education", "general"] as const).map((name) => (
            <Button
              key={name}
              variant="outline"
              loading={useTemplate.isPending && useTemplate.variables === name}
              onClick={() =>
                confirm(t("company.profile.templateConfirm", { name: t(`company.profile.tpl.${name}`) }), () =>
                  useTemplate.mutateAsync(name),
                )
              }
            >
              {t(`company.profile.tpl.${name}`)}
            </Button>
          ))}
        </div>
      </Card>
      <Card>
        <CardHeader title={t("company.tabs.customers")} subtitle={t("company.profile.subtitle")} />
        <form
          className="grid gap-4 p-6 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          {group(t("company.profile.groupWho"))}
          {line("location")}
          {line("customer")}
          {list("kinds")}
          {line("size_unit")}
          <Field label={t("company.profile.people")} hint={t("company.profile.peopleHint")}>
            {(id) => <Input id={id} value={form.people} onChange={text("people")} maxLength={600} />}
          </Field>
          {group(t("company.profile.groupSearch"))}
          {list("match_words", 3)}
          {list("skip_words")}
          {list("job_skip_words")}
          {list("systems", 3)}
          {group(t("company.profile.groupWrite"))}
          <Field label={t("company.profile.guide")} hint={t("company.profile.guideHint")} className="sm:col-span-2">
            {(id) => <Textarea id={id} rows={10} value={form.guide} onChange={text("guide")} maxLength={6000} className="text-[13px]" />}
          </Field>
          {line("salutation_en", false)}
          {line("salutation_bn", false)}
          <label className="flex items-center gap-2.5 text-sm sm:col-span-2">
            <input
              type="checkbox"
              className="size-4 accent-[var(--primary)]"
              checked={form.season === "bd_school_year"}
              onChange={(e) => setForm((f) => ({ ...f, season: e.target.checked ? "bd_school_year" : "" }))}
            />
            {t("company.profile.season")}
          </label>
          <div className="flex justify-end sm:col-span-2">
            <Button type="submit" loading={save.isPending} disabled={!form.customer.trim()}>
              {t("common.save")}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

const AGENT_CODES = ["maya", "farhan", "rakib", "laila", "imran", "tania", "sadia", "arif", "mithila", "kabir", "tanvir", "nadia", "zara", "rafi", "nusrat", "sentinel", "sumon", "rumi"];

/** Each company names its own agents; the built-in name shows as the hint. */
function AgentNamesForm({ org }: { org: Org }) {
  const { t, i18n } = useTranslation();
  const refreshMe = useRefreshMe();
  const toastError = useToastError();
  // the built-in names (the live texts already carry the company's own)
  const builtIn = (code: string, f: "name" | "role") => (i18n.resolvedLanguage === "en" ? en : bn).agents[code as keyof typeof en.agents]?.[f] ?? code;
  const [names, setNames] = useState<Record<string, { name: string; role: string }>>(() =>
    Object.fromEntries(AGENT_CODES.map((c) => [c, { name: org.agent_names[c]?.name ?? "", role: org.agent_names[c]?.role ?? "" }])),
  );
  const save = useMutation({
    mutationFn: (body: Record<string, { name: string; role: string }>) => api.patch<Org>("/org", { agent_names: body }),
    onSuccess: () => {
      void refreshMe();
      toast.success(t("common.saved"));
    },
    onError: toastError,
  });
  const edit = (code: string, f: "name" | "role") => (e: React.ChangeEvent<HTMLInputElement>) =>
    setNames((n) => ({ ...n, [code]: { ...n[code], [f]: e.target.value } }));

  return (
    <Card>
      <CardHeader
        title={t("company.tabs.agents")}
        subtitle={t("company.agents.subtitle")}
        action={
          <Button variant="ghost" size="sm" onClick={() => save.mutate({})} disabled={!Object.keys(org.agent_names).length}>
            <RotateCcw /> {t("company.agents.reset")}
          </Button>
        }
      />
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(names);
        }}
      >
        <ul className="divide-y divide-border">
          {AGENT_CODES.map((code) => (
            <li key={code} className="grid items-center gap-3 px-5 py-3 sm:grid-cols-[2.5rem_minmax(0,1fr)_minmax(0,1fr)]">
              <AgentAvatar code={code} />
              <Input
                aria-label={`${t("company.agents.name")}: ${builtIn(code, "name")}`}
                value={names[code].name}
                onChange={edit(code, "name")}
                placeholder={builtIn(code, "name")}
                maxLength={40}
              />
              <Input
                aria-label={`${t("company.agents.role")}: ${builtIn(code, "name")}`}
                value={names[code].role}
                onChange={edit(code, "role")}
                placeholder={builtIn(code, "role")}
                maxLength={60}
              />
            </li>
          ))}
        </ul>
        <div className="flex justify-end border-t border-border p-4">
          <Button type="submit" loading={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

