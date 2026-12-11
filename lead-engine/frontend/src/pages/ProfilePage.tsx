import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, Laptop, ShieldCheck, ShieldOff, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";
import { toast } from "sonner";

import { useSetLanguage, useSetTheme } from "@/components/layout/toggles";
import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput, Select, Textarea } from "@/components/ui/form";
import { Avatar, Badge, Card, CardHeader, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog, TabPanel, Tabs, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { deviceName, fmtDateTime, fmtRelative } from "@/lib/format";
import { useErrorText, useMe, useRefreshMe, useToastError } from "@/lib/hooks";
import { useTheme } from "@/lib/theme";
import type { AuditRow, Lang, Me, SessionRow, Theme } from "@/lib/types";

import { TotpEnroll } from "./auth/Setup2faPage";

const TABS = ["profile", "preferences", "security", "activity"] as const;
type Tab = (typeof TABS)[number];

export function ProfilePage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "profile";
  const { data: me } = useMe();
  if (!me) return null;
  return (
    <>
      <PageHeader title={t("profile.title")} />
      <Tabs
        value={tab}
        onValueChange={(v) => setParams(v === "profile" ? {} : { tab: v }, { replace: true })}
        tabs={TABS.map((v) => ({ value: v, label: t(`profile.tabs.${v}`) }))}
      >
        <TabPanel value="profile">
          <ProfileTab me={me} />
        </TabPanel>
        <TabPanel value="preferences">
          <PreferencesTab me={me} />
        </TabPanel>
        <TabPanel value="security" className="space-y-6">
          <PasswordCard />
          <TwoFactorCard me={me} />
          <SessionsCard />
        </TabPanel>
        <TabPanel value="activity">
          <ActivityTab />
        </TabPanel>
      </Tabs>
    </>
  );
}

function ProfileTab({ me }: { me: Me }) {
  const { t } = useTranslation();
  const refreshMe = useRefreshMe();
  const toastError = useToastError();
  const file = useRef<HTMLInputElement>(null);
  const u = me.user;
  const [form, setForm] = useState({
    full_name: u.full_name,
    title: u.title ?? "",
    department: u.department ?? "",
    phone: u.phone ?? "",
    whatsapp: u.whatsapp ?? "",
    email_signature: me.email_signature ?? "",
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  const save = useMutation({
    mutationFn: () => api.patch<Me>("/me", form),
    onSuccess: (data) => {
      refreshMe(data);
      toast.success(t("common.saved"));
    },
    onError: toastError,
  });
  const upload = useMutation({
    mutationFn: (f: File) => api.upload<Me>("/me/avatar", f),
    onSuccess: (data) => refreshMe(data),
    onError: toastError,
  });
  const removeAvatar = useMutation({
    mutationFn: () => api.del<Me>("/me/avatar"),
    onSuccess: (data) => refreshMe(data),
    onError: toastError,
  });

  return (
    <div className="grid gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
      <Card className="flex flex-col items-center p-6 text-center">
        <div className="relative">
          <Avatar name={u.full_name} src={u.avatar_url} size={104} />
          {upload.isPending && (
            <span className="absolute inset-0 grid place-items-center rounded-full bg-black/40">
              <Spinner className="text-white" />
            </span>
          )}
        </div>
        <p className="mt-4 font-semibold">{u.full_name}</p>
        <p className="text-sm text-muted">{u.title || u.email}</p>
        <div className="mt-2 flex flex-wrap justify-center gap-1">
          <Badge tone="primary">{t(`roles.${u.role}`)}</Badge>
          {u.is_org_owner && <Badge tone="live">{t("common.owner")}</Badge>}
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
        <div className="mt-5 flex gap-2">
          <Button variant="outline" size="sm" onClick={() => file.current?.click()}>
            <Camera /> {t("profile.avatarUpload")}
          </Button>
          {u.avatar_url && (
            <Button variant="ghost" size="icon" onClick={() => removeAvatar.mutate()} aria-label={t("profile.avatarRemove")}>
              <Trash2 />
            </Button>
          )}
        </div>
        <p className="mt-2 text-xs text-muted">{t("profile.avatarHint")}</p>
      </Card>

      <Card>
        <form
          className="grid gap-4 p-6 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label={t("profile.fullName")} className="sm:col-span-2">
            {(id) => <Input id={id} value={form.full_name} onChange={set("full_name")} autoComplete="name" />}
          </Field>
          <Field label={t("profile.email")} hint={t("profile.emailLocked")} className="sm:col-span-2">
            {(id) => <Input id={id} value={u.email} disabled />}
          </Field>
          <Field label={t("profile.jobTitle")}>{(id) => <Input id={id} value={form.title} onChange={set("title")} />}</Field>
          <Field label={t("profile.department")} optional>
            {(id) => <Input id={id} value={form.department} onChange={set("department")} />}
          </Field>
          <Field label={t("profile.phone")}>
            {(id) => <Input id={id} type="tel" value={form.phone} onChange={set("phone")} placeholder="01XXXXXXXXX" />}
          </Field>
          <Field label={t("profile.whatsapp")} optional>
            {(id) => <Input id={id} type="tel" value={form.whatsapp} onChange={set("whatsapp")} placeholder="01XXXXXXXXX" />}
          </Field>
          <Field label={t("profile.signature")} hint={t("profile.signatureHint")} optional className="sm:col-span-2">
            {(id) => <Textarea id={id} rows={4} value={form.email_signature} onChange={set("email_signature")} />}
          </Field>
          <div className="flex justify-end sm:col-span-2">
            <Button type="submit" loading={save.isPending} disabled={form.full_name.trim().length < 2}>
              {t("common.save")}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

const TIMEZONES = ["Asia/Dhaka", "Asia/Kolkata", "Asia/Dubai", "Asia/Singapore", "Europe/London", "America/New_York", "UTC"];

function PreferencesTab({ me }: { me: Me }) {
  const { t, i18n } = useTranslation();
  const refreshMe = useRefreshMe();
  const setLang = useSetLanguage();
  const setTheme = useSetTheme();
  const theme = useTheme((s) => s.theme);
  const tz = me.user.timezone ?? "Asia/Dhaka";
  const saveTz = useMutation({
    mutationFn: (timezone: string) => api.patch<Me>("/me", { timezone }),
    onSuccess: (data) => {
      refreshMe(data);
      toast.success(t("common.saved"));
    },
  });
  return (
    <Card className="max-w-xl">
      <div className="space-y-5 p-6">
        <Field label={t("profile.language")}>
          {(id) => (
            <Select id={id} value={i18n.resolvedLanguage === "en" ? "en" : "bn"} onChange={(e) => setLang(e.target.value as Lang)}>
              <option value="bn">বাংলা</option>
              <option value="en">English</option>
            </Select>
          )}
        </Field>
        <Field label={t("profile.theme")}>
          {(id) => (
            <Select id={id} value={theme} onChange={(e) => setTheme(e.target.value as Theme)}>
              <option value="light">{t("topbar.theme.light")}</option>
              <option value="dark">{t("topbar.theme.dark")}</option>
              <option value="system">{t("topbar.theme.system")}</option>
            </Select>
          )}
        </Field>
        <Field label={t("profile.timezone")}>
          {(id) => (
            <Select id={id} value={tz} onChange={(e) => saveTz.mutate(e.target.value)}>
              {(TIMEZONES.includes(tz) ? TIMEZONES : [tz, ...TIMEZONES]).map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
    </Card>
  );
}

function PasswordCard() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const qc = useQueryClient();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<string | null>(null);
  const change = useMutation({
    mutationFn: () => api.post("/me/password", { current_password: current, new_password: next }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setError(null);
      toast.success(t("profile.passwordChanged"));
      void qc.invalidateQueries({ queryKey: ["sessions"] });
    },
    onError: (e) => setError(errorText(e)),
  });
  return (
    <Card>
      <CardHeader title={t("profile.passwordTitle")} />
      <form
        className="grid gap-4 p-6 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          change.mutate();
        }}
      >
        <Field label={t("profile.currentPassword")}>
          {(id) => <PasswordInput id={id} autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />}
        </Field>
        <Field label={t("profile.newPassword")} hint={t("auth.passwordHint")} error={error ?? undefined}>
          {(id) => <PasswordInput id={id} meter autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />}
        </Field>
        <div className="flex justify-end sm:col-span-2">
          <Button type="submit" loading={change.isPending} disabled={!current || next.length < 8}>
            {t("profile.passwordTitle")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function TwoFactorCard({ me }: { me: Me }) {
  const { t } = useTranslation();
  const refreshMe = useRefreshMe();
  const errorText = useErrorText();
  const [enrolling, setEnrolling] = useState(false);
  const [disabling, setDisabling] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const required = me.user.role === "admin" || me.user.is_platform_owner;
  const on = me.user.totp_enabled;

  const disable = useMutation({
    mutationFn: () => api.post<Me>("/me/2fa/disable", { password, code }),
    onSuccess: (data) => {
      refreshMe(data);
      setDisabling(false);
      setPassword("");
      setCode("");
      toast.success(t("common.saved"));
    },
    onError: (e) => setError(errorText(e)),
  });

  return (
    <Card className={on && required ? "[&>div:first-child]:border-b-0" : undefined}>
      <CardHeader
        title={t("profile.twofaTitle")}
        subtitle={required ? t("profile.twofaRequired") : undefined}
        action={
          <Badge tone={on ? "success" : "warning"}>
            {on ? <ShieldCheck className="size-3" /> : <ShieldOff className="size-3" />}
            {on ? t("profile.twofaOn") : t("profile.twofaOff")}
          </Badge>
        }
      />
      {/* An admin with 2FA on has nothing to do here: no body, just the header. */}
      {!(on && required) && (
      <div className="p-6">
        {on ? (
          <Button variant="danger-ghost" onClick={() => setDisabling(true)}>
            {t("profile.twofaDisable")}
          </Button>
        ) : enrolling ? (
          <TotpEnroll
            onDone={(data) => {
              refreshMe(data);
              setEnrolling(false);
            }}
          />
        ) : (
          <Button onClick={() => setEnrolling(true)}>
            <ShieldCheck /> {t("profile.twofaEnable")}
          </Button>
        )}
      </div>
      )}
      <Dialog
        open={disabling}
        onOpenChange={(o) => {
          setDisabling(o);
          setError(null);
        }}
        title={t("profile.twofaDisable")}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDisabling(false)}>
              {t("common.cancel")}
            </Button>
            <Button variant="danger" loading={disable.isPending} disabled={!password || code.length < 6} onClick={() => disable.mutate()}>
              {t("profile.twofaDisable")}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label={t("profile.currentPassword")}>
            {(id) => <PasswordInput id={id} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />}
          </Field>
          <Field label={t("profile.twofaCode")} error={error ?? undefined}>
            {(id) => (
              <Input
                id={id}
                inputMode="numeric"
                autoComplete="one-time-code"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                className="font-mono tracking-[0.3em]"
              />
            )}
          </Field>
        </div>
      </Dialog>
    </Card>
  );
}

function SessionsCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, ask] = useConfirm();
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api.get<SessionRow[]>("/me/sessions") });
  const refresh = () => qc.invalidateQueries({ queryKey: ["sessions"] });
  const revoke = (id: number) => api.del(`/me/sessions/${id}`).then(refresh).catch(toastError);
  const revokeOthers = () => api.post("/me/sessions/revoke-others").then(refresh).catch(toastError);
  const others = (sessions.data ?? []).filter((s) => !s.current).length;

  return (
    <Card>
      <CardHeader
        title={t("profile.sessionsTitle")}
        action={
          others > 0 && (
            <Button variant="outline" size="sm" onClick={() => ask(t("profile.revokeOthers") + "?", revokeOthers)}>
              {t("profile.revokeOthers")}
            </Button>
          )
        }
      />
      <ul className="divide-y divide-border">
        {sessions.isLoading && (
          <li className="grid place-items-center py-8">
            <Spinner />
          </li>
        )}
        {sessions.data?.map((s) => (
          <li key={s.id} className="flex items-center gap-4 px-5 py-3.5">
            <Laptop className="size-5 shrink-0 text-muted" />
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-2 text-sm font-medium">
                {deviceName(s.user_agent)}
                {s.current && <Badge tone="success">{t("profile.thisDevice")}</Badge>}
              </p>
              <p className="text-xs text-muted">
                {s.ip ?? "—"} · {t("profile.lastUsed", { when: fmtRelative(s.last_used_at) })}
              </p>
            </div>
            {!s.current && (
              <Button variant="ghost" size="sm" onClick={() => revoke(s.id)}>
                {t("profile.revoke")}
              </Button>
            )}
          </li>
        ))}
      </ul>
      {confirmEl}
    </Card>
  );
}

function ActivityTab() {
  const { t } = useTranslation();
  const rows = useQuery({ queryKey: ["my-activity"], queryFn: () => api.get<AuditRow[]>("/me/activity") });
  if (rows.isLoading) return <Spinner />;
  return (
    <Card>
      {!rows.data?.length ? (
        <EmptyState title={t("profile.activityEmpty")} />
      ) : (
        <ul className="divide-y divide-border">
          {rows.data.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-4 px-5 py-3 text-sm">
              <span>{t(`audit.actions.${r.action}`, { defaultValue: r.action })}</span>
              <span className="shrink-0 text-xs text-muted">
                {fmtDateTime(r.created_at)}
                {r.ip ? ` · ${r.ip}` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
