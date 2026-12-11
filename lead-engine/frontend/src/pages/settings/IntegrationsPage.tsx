import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Bot, Copy, ExternalLink, KeyRound, Lock, Mail, PlugZap, Radar, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { Badge, Card, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import { useErrorText, useMe, usePerm, useToastError } from "@/lib/hooks";
import type { Integration } from "@/lib/types";

const NAMES: Record<string, string> = {
  openrouter: "OpenRouter",
  apify: "Apify",
  hunter: "Hunter.io",
  smtp: "Your mailbox (Gmail / Outlook)",
  brevo: "Brevo",
  telegram: "Telegram",
  imap: "Mailbox (IMAP)",
  website_form: "Website form",
  google_places: "Google Places API",
  octoparse: "Octoparse",
  webscraper: "Web Scraper Cloud",
};
const GROUP_ICONS = { ai: Bot, leads: Radar, email: Mail, alerts: Bell } as const;
const GROUP_ORDER = ["ai", "leads", "email", "alerts"] as const;

function StatusBadge({ i }: { i: Integration }) {
  const { t } = useTranslation();
  if (!i.configured) return <Badge>{t("integrations.status.notSet")}</Badge>;
  if (i.status === "ok") return <Badge tone="success">{t("integrations.status.ok")}</Badge>;
  if (i.status === "error") return <Badge tone="danger">{t("integrations.status.error")}</Badge>;
  return <Badge tone="warning">{t("integrations.status.untested")}</Badge>;
}

export function IntegrationsPage() {
  const { t } = useTranslation();
  const can = usePerm();
  const manage = can("integrations.manage");
  const list = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<Integration[]>("/integrations") });
  const [editing, setEditing] = useState<Integration | null>(null);

  return (
    <>
      <PageHeader title={t("integrations.title")} subtitle={t("integrations.subtitle")} />
      {!manage && (
        <p className="mb-5 flex items-center gap-2 rounded-lg bg-surface-2 px-4 py-2.5 text-sm text-muted">
          <Lock className="size-4" /> {t("integrations.readOnly")}
        </p>
      )}
      {list.isLoading ? (
        <Spinner />
      ) : (
        <div className="space-y-8">
          {GROUP_ORDER.map((g) => {
            const items = (list.data ?? []).filter((i) => i.group === g);
            if (!items.length) return null;
            const Icon = GROUP_ICONS[g];
            return (
              <section key={g}>
                <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-muted">
                  <Icon className="size-4" /> {t(`integrations.groups.${g}`)}
                </h2>
                <div className="grid gap-4 md:grid-cols-2">
                  {items.map((i) => (
                    <IntegrationCard key={i.kind} i={i} manage={manage} onEdit={() => setEditing(i)} />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
      {editing && <KeyDialog i={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function IntegrationCard({ i, manage, onEdit }: { i: Integration; manage: boolean; onEdit: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const name = NAMES[i.kind] ?? i.kind;
  const refresh = () => qc.invalidateQueries({ queryKey: ["integrations"] });

  const test = useMutation({
    mutationFn: () => api.post<Integration>(`/integrations/${i.kind}/test`),
    onSuccess: (r) => {
      if (r.status === "ok") toast.success(t("integrations.testOk", { msg: r.last_test_message ?? "" }));
      else toast.error(t("integrations.testFail", { msg: r.last_test_message ?? "" }));
      void refresh();
      void qc.invalidateQueries({ queryKey: ["checklist"] });
    },
    onError: toastError,
  });

  return (
    <Card className={i.available ? "p-5" : "p-5 opacity-60"}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 font-semibold">
            <PlugZap className="size-4 text-primary" /> {name}
          </p>
          <p className="mt-1 text-sm text-muted">{t(`integrations.desc.${i.kind}`, { defaultValue: "" })}</p>
        </div>
        {i.available ? <StatusBadge i={i} /> : <Badge>{t("integrations.notYet", { n: i.phase })}</Badge>}
      </div>

      {i.available && (
        <>
          <div className="mt-4 space-y-1 text-xs text-muted">
            {i.configured && i.secret_hint && (
              <p>
                {i.secret_label}: <span className="font-mono text-text">{i.secret_hint}</span>
              </p>
            )}
            {i.config_fields.map((f) =>
              i.config[f.key] ? (
                <p key={f.key}>
                  {t(`integrations.fields.${f.key}`, { defaultValue: f.key })}: <span className="text-text">{i.config[f.key]}</span>
                </p>
              ) : null,
            )}
            {i.last_test_at && (
              <p className={i.status === "error" ? "text-danger" : undefined}>
                {t("integrations.lastTest", { when: fmtRelative(i.last_test_at) })}
                {i.last_test_message ? ` · ${i.last_test_message}` : ""}
              </p>
            )}
            {!i.configured && <p>{t("integrations.neededFrom", { n: i.phase })}</p>}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            {manage && (
              <Button size="sm" variant={i.configured ? "outline" : "primary"} onClick={onEdit}>
                {i.configured ? t("integrations.replaceKey") : t("integrations.setKey")}
              </Button>
            )}
            {manage && i.configured && (
              <Button size="sm" variant="ghost" onClick={() => test.mutate()} loading={test.isPending}>
                {test.isPending ? t("integrations.testing") : t("integrations.test")}
              </Button>
            )}
            {i.docs_url && (
              <a href={i.docs_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
                {t("integrations.whereKey")} <ExternalLink className="size-3" />
              </a>
            )}
            {manage && i.configured && (
              <Button
                size="icon"
                variant="danger-ghost"
                className="ml-auto"
                aria-label={t("common.remove")}
                onClick={() =>
                  ask(t("integrations.confirmRemove", { name }), () =>
                    api
                      .del(`/integrations/${i.kind}`)
                      .then(() => {
                        toast(t("integrations.removed"));
                        return refresh();
                      })
                      .catch(toastError),
                  )
                }
              >
                <Trash2 />
              </Button>
            )}
          </div>
        </>
      )}
      {confirmEl}
    </Card>
  );
}

function KeyDialog({ i, onClose }: { i: Integration; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const errorText = useErrorText();
  const [secret, setSecret] = useState("");
  const [config, setConfig] = useState<Record<string, string>>(() =>
    Object.fromEntries(i.config_fields.map((f) => [f.key, i.config[f.key] ?? ""])),
  );
  const [error, setError] = useState<string | null>(null);
  const name = NAMES[i.kind] ?? i.kind;

  const save = useMutation({
    mutationFn: () =>
      api.put<Integration>(`/integrations/${i.kind}`, {
        secret: secret.trim() || null,
        config: i.config_fields.length ? config : null,
      }),
    onSuccess: () => {
      toast.success(t("common.saved"));
      void qc.invalidateQueries({ queryKey: ["integrations"] });
      void qc.invalidateQueries({ queryKey: ["checklist"] });
      onClose();
    },
    onError: (e) => setError(errorText(e)),
  });

  const canSave = i.configured ? secret.trim().length >= 8 || i.config_fields.length > 0 : secret.trim().length >= 8;

  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("integrations.dialogTitle", { name })}
      description={t(`integrations.desc.${i.kind}`, { defaultValue: "" })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={save.isPending} disabled={!canSave} onClick={() => save.mutate()}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (canSave) save.mutate();
        }}
      >
        <Field
          label={i.secret_label ?? "API key"}
          hint={i.configured ? `${t("integrations.keepSecret")} (${i.secret_hint ?? ""})` : undefined}
          error={error ?? undefined}
        >
          {(id) => (
            <PasswordInput id={id} autoComplete="off" spellCheck={false} value={secret} onChange={(e) => setSecret(e.target.value)} className="font-mono" />
          )}
        </Field>
        {i.kind === "website_form" && <FormTokenHelp token={secret} onToken={setSecret} />}
        {i.config_fields.map((f) => (
          <Field key={f.key} label={t(`integrations.fields.${f.key}`, { defaultValue: f.key })}>
            {(id) => (
              <Input
                id={id}
                type={f.kind === "email" ? "email" : "text"}
                value={config[f.key] ?? ""}
                onChange={(e) => setConfig((c) => ({ ...c, [f.key]: e.target.value }))}
              />
            )}
          </Field>
        ))}
        {i.docs_url && (
          <a href={i.docs_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-primary hover:underline">
            {t("integrations.whereKey")} <ExternalLink className="size-3" />
          </a>
        )}
      </form>
    </Dialog>
  );
}

/** A random token for the website form: 32 bytes, URL-safe. */
function newToken() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function CopyButton({ text }: { text: string }) {
  const { t } = useTranslation();
  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() => navigator.clipboard.writeText(text).then(() => toast.success(t("integrations.formToken.copied")))}
    >
      <Copy /> {t("integrations.formToken.copy")}
    </Button>
  );
}

/** The website form needs a token the site sends with each post, and the address it posts to. */
function FormTokenHelp({ token, onToken }: { token: string; onToken: (v: string) => void }) {
  const { t } = useTranslation();
  const { data: me } = useMe();
  const url = me ? `${window.location.origin}/api/v1/webhooks/form/${me.org.slug}` : "";
  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface-2 p-3">
      <Button size="sm" variant="secondary" onClick={() => onToken(newToken())}>
        <KeyRound /> {t("integrations.formToken.generate")}
      </Button>
      {token && (
        <>
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 rounded-md bg-surface px-2 py-1.5 font-mono text-xs break-all">{token}</code>
            <CopyButton text={token} />
          </div>
          <p className="text-xs text-warning">{t("integrations.formToken.note")}</p>
        </>
      )}
      {url && (
        <div>
          <p className="text-xs text-muted">{t("integrations.formToken.endpoint")}</p>
          <div className="mt-1 flex items-center gap-2">
            <code className="min-w-0 flex-1 rounded-md bg-surface px-2 py-1.5 font-mono text-xs break-all">{url}</code>
            <CopyButton text={url} />
          </div>
          <p className="mt-1.5 text-[11px] text-muted">{t("integrations.formToken.how")}</p>
        </div>
      )}
    </div>
  );
}
