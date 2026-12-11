import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useErrorText, useMeta } from "@/lib/hooks";
import type { LoginResult } from "@/lib/types";

import { AuthLayout } from "./AuthLayout";

/** Only same-site paths, so a crafted ?next= can't bounce people to another site. */
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

export function LoginPage() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { data: meta } = useMeta();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const finish = (res: LoginResult) => {
    if (res.mfa_required && res.mfa_token) {
      setMfaToken(res.mfa_token);
      setCode("");
      return;
    }
    if (res.access_token) {
      useAuth.getState().setToken(res.access_token);
      navigate(safeNext(params.get("next")), { replace: true });
    }
  };

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    // A browser that filled in saved details may not have told React yet: read what the fields hold now.
    const form = new FormData(e.currentTarget);
    const typedEmail = String(form.get("email") ?? email).trim();
    const typedPassword = String(form.get("password") ?? password);
    if (!mfaToken && (!typedEmail || !typedPassword)) {
      setError(t("auth.login.missing"));
      return;
    }
    setBusy(true);
    try {
      if (mfaToken) finish(await api.post<LoginResult>("/auth/login/mfa", { mfa_token: mfaToken, code: code.trim() }, false));
      else finish(await api.post<LoginResult>("/auth/login", { email: typedEmail, password: typedPassword }, false));
    } catch (err) {
      const text = errorText(err);
      if (mfaToken && (err as { code?: string }).code === "mfa_expired") setMfaToken(null);
      setError(text);
    } finally {
      setBusy(false);
    }
  };

  if (mfaToken) {
    return (
      <AuthLayout title={t("auth.mfa.title")} subtitle={t("auth.mfa.subtitle")}>
        <form onSubmit={submit} className="space-y-5" noValidate>
          <Field label={t("auth.mfa.code")} error={error ?? undefined}>
            {(id) => (
              <Input
                id={id}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/[^\d]/g, "").slice(0, 8))}
                inputMode="numeric"
                autoComplete="one-time-code"
                autoFocus
                placeholder="000000"
                className="h-12 text-center font-mono text-xl tracking-[0.4em]"
                aria-invalid={!!error}
              />
            )}
          </Field>
          <Button type="submit" size="lg" className="w-full" loading={busy} disabled={code.length < 6}>
            {t("auth.mfa.submit")}
          </Button>
          <button type="button" className="w-full text-sm text-muted hover:text-text" onClick={() => setMfaToken(null)}>
            {t("common.back")}
          </button>
        </form>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title={t("auth.login.title")}
      subtitle={t("auth.login.subtitle", { org: meta?.org_name ?? "LEAD ENGINE" })}
      footer={
        meta?.registration_open !== false && (
          <>
            {t("auth.login.noAccount")}{" "}
            <Link to="/request-access" className="font-medium text-primary hover:underline">
              {t("auth.login.requestAccess")}
            </Link>
          </>
        )
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label={t("auth.email")}>
          {(id) => (
            <Input
              id={id}
              type="email"
              name="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
              autoFocus
              required
            />
          )}
        </Field>
        <Field
          label={
            <span className="flex w-full items-baseline justify-between">
              {t("auth.password")}
              <Link to="/forgot-password" className="text-xs font-normal text-primary hover:underline">
                {t("auth.login.forgot")}
              </Link>
            </span>
          }
        >
          {(id) => (
            <PasswordInput
              id={id}
              name="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
            />
          )}
        </Field>
        {error && (
          <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" size="lg" className="w-full" loading={busy}>
          {t("auth.login.submit")}
        </Button>
      </form>
    </AuthLayout>
  );
}
