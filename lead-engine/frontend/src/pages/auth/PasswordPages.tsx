import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, MailCheck, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { useLogout } from "@/components/layout/AppShell";
import { Button, buttonStyles } from "@/components/ui/button";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { FullPageSpinner } from "@/components/ui/misc";
import { api } from "@/lib/api";
import { useErrorText, useRefreshMe } from "@/lib/hooks";

import { AuthLayout } from "./AuthLayout";

function ErrorBox({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
      {text}
    </p>
  );
}

/** Two matching password fields with a strength meter; returns the new password once both agree. */
function NewPasswordFields({ value, onChange, confirm, onConfirm, label }: { value: string; onChange: (v: string) => void; confirm: string; onConfirm: (v: string) => void; label: string }) {
  const { t } = useTranslation();
  const mismatch = confirm.length > 0 && confirm !== value;
  return (
    <>
      <Field label={label} hint={t("auth.passwordHint")}>
        {(id) => <PasswordInput id={id} meter autoComplete="new-password" value={value} onChange={(e) => onChange(e.target.value)} />}
      </Field>
      <Field label={t("auth.confirmPassword")} error={mismatch ? t("auth.mismatch") : undefined}>
        {(id) => (
          <PasswordInput id={id} autoComplete="new-password" value={confirm} aria-invalid={mismatch} onChange={(e) => onConfirm(e.target.value)} />
        )}
      </Field>
    </>
  );
}

export function ForgotPasswordPage() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<null | boolean>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<{ ok: boolean; email_sent: boolean }>("/auth/forgot", { email: email.trim() }, false);
      setSent(res.email_sent);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      title={t("auth.forgot.title")}
      subtitle={sent === null ? t("auth.forgot.subtitle") : undefined}
      footer={
        <Link to="/login" className="font-medium text-primary hover:underline">
          {t("auth.pending.back")}
        </Link>
      }
    >
      {sent !== null ? (
        <div className="flex items-start gap-3 rounded-xl bg-success-soft p-4 text-sm text-text">
          <MailCheck className="mt-0.5 size-5 shrink-0 text-success" />
          <p>{sent ? t("auth.forgot.sentEmail") : t("auth.forgot.sentAdmin")}</p>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field label={t("auth.email")}>
            {(id) => <Input id={id} type="email" autoComplete="email" autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />}
          </Field>
          <ErrorBox text={error} />
          <Button type="submit" size="lg" className="w-full" loading={busy} disabled={!email.includes("@")}>
            {t("auth.forgot.submit")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const check = useQuery({
    queryKey: ["reset", token],
    queryFn: () => api.get<{ valid: boolean }>(`/auth/reset/${encodeURIComponent(token)}`, false),
    enabled: !!token,
    retry: false,
  });

  if (token && check.isLoading) return <FullPageSpinner />;

  if (!token || check.isError || !check.data?.valid) {
    return (
      <AuthLayout title={t("auth.reset.title")}>
        <div className="flex items-start gap-3 rounded-xl bg-danger-soft p-4 text-sm">
          <ShieldAlert className="mt-0.5 size-5 shrink-0 text-danger" />
          <p>{t("auth.reset.invalid")}</p>
        </div>
        <Link to="/forgot-password" className={buttonStyles({ variant: "outline", className: "mt-6 w-full" })}>
          {t("auth.forgot.submit")}
        </Link>
      </AuthLayout>
    );
  }

  if (done) {
    return (
      <AuthLayout title={t("auth.reset.title")}>
        <div className="flex items-start gap-3 rounded-xl bg-success-soft p-4 text-sm">
          <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-success" />
          <p>{t("auth.reset.done")}</p>
        </div>
        <Link to="/login" className={buttonStyles({ className: "mt-6 w-full" })}>
          {t("auth.login.submit")}
        </Link>
      </AuthLayout>
    );
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/reset", { token, password }, false);
      setDone(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout title={t("auth.reset.title")}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        <NewPasswordFields label={t("auth.reset.newPassword")} value={password} onChange={setPassword} confirm={confirm} onConfirm={setConfirm} />
        <ErrorBox text={error} />
        <Button type="submit" size="lg" className="w-full" loading={busy} disabled={password.length < 8 || password !== confirm}>
          {t("auth.reset.submit")}
        </Button>
      </form>
    </AuthLayout>
  );
}

/** First sign-in with a temporary password: choose your own before anything else. */
export function SetupPasswordPage() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const refreshMe = useRefreshMe();
  const navigate = useNavigate();
  const logout = useLogout();
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/me/password", { current_password: current, new_password: password });
      await refreshMe();
      navigate("/setup/2fa", { replace: true });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthLayout
      title={t("auth.setupPassword.title")}
      subtitle={t("auth.setupPassword.body")}
      footer={
        <button className="text-muted hover:text-text" onClick={logout}>
          {t("topbar.logout")}
        </button>
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label={t("auth.setupPassword.current")}>
          {(id) => <PasswordInput id={id} autoComplete="current-password" autoFocus value={current} onChange={(e) => setCurrent(e.target.value)} />}
        </Field>
        <NewPasswordFields label={t("auth.setupPassword.new")} value={password} onChange={setPassword} confirm={confirm} onConfirm={setConfirm} />
        <ErrorBox text={error} />
        <Button type="submit" size="lg" className="w-full" loading={busy} disabled={!current || password.length < 8 || password !== confirm}>
          {t("auth.setupPassword.submit")}
        </Button>
      </form>
    </AuthLayout>
  );
}
