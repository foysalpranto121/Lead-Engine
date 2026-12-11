import { useMutation } from "@tanstack/react-query";
import { Copy, Smartphone } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { toast } from "sonner";

import { useLogout } from "@/components/layout/AppShell";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Spinner } from "@/components/ui/misc";
import { api } from "@/lib/api";
import { useErrorText, useRefreshMe } from "@/lib/hooks";
import type { Me } from "@/lib/types";

import { AuthLayout } from "./AuthLayout";

/** QR + code entry, shared by the forced first-login step and the profile's security tab. */
export function TotpEnroll({ onDone }: { onDone: (me: Me) => void }) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const setup = useMutation({ mutationFn: () => api.post<{ secret: string; otpauth_uri: string }>("/me/2fa/setup") });
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    setup.mutate();
  }, [setup]);

  const enable = useMutation({
    mutationFn: () => api.post<Me>("/me/2fa/enable", { code }),
    onSuccess: (me) => {
      toast.success(t("auth.setup2fa.done"));
      onDone(me);
    },
    onError: (e) => setError(errorText(e)),
  });

  if (setup.isError) return <p className="text-sm text-danger">{errorText(setup.error)}</p>;
  if (!setup.data) return <Spinner />;
  const secret = setup.data.secret;

  return (
    <ol className="space-y-6 text-sm">
      <li className="flex gap-3">
        <Step n={1} />
        <p className="pt-0.5 text-muted">{t("auth.setup2fa.step1")}</p>
      </li>
      <li className="flex gap-3">
        <Step n={2} />
        <div className="min-w-0 flex-1 space-y-3 pt-0.5">
          <p className="text-muted">{t("auth.setup2fa.step2")}</p>
          <div className="inline-block rounded-xl border border-border bg-white p-3">
            <QRCodeSVG value={setup.data.otpauth_uri} size={168} marginSize={0} />
          </div>
          <details className="text-xs text-muted">
            <summary className="cursor-pointer hover:text-text">{t("auth.setup2fa.manual")}</summary>
            <div className="mt-2 flex items-center gap-2">
              <code className="rounded-md bg-surface-2 px-2 py-1 font-mono text-[13px] tracking-wider break-all text-text">
                {secret.match(/.{1,4}/g)?.join(" ")}
              </code>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={t("common.copy")}
                onClick={() => navigator.clipboard.writeText(secret).then(() => toast.success(t("common.copied")))}
              >
                <Copy />
              </Button>
            </div>
          </details>
        </div>
      </li>
      <li className="flex gap-3">
        <Step n={3} />
        <form
          className="min-w-0 flex-1 space-y-3 pt-0.5"
          onSubmit={(e) => {
            e.preventDefault();
            setError(null);
            enable.mutate();
          }}
        >
          <Field label={t("auth.setup2fa.step3")} error={error ?? undefined}>
            {(id) => (
              <Input
                id={id}
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="000000"
                className="h-11 max-w-48 text-center font-mono text-lg tracking-[0.35em]"
                aria-invalid={!!error}
              />
            )}
          </Field>
          <Button type="submit" loading={enable.isPending} disabled={code.length !== 6}>
            {t("auth.setup2fa.submit")}
          </Button>
        </form>
      </li>
    </ol>
  );
}

function Step({ n }: { n: number }) {
  return <span className="grid size-6 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary">{n}</span>;
}

export function Setup2faPage() {
  const { t } = useTranslation();
  const refreshMe = useRefreshMe();
  const navigate = useNavigate();
  const logout = useLogout();
  return (
    <AuthLayout
      title={
        <span className="flex items-center gap-2">
          <Smartphone className="size-6 text-primary" /> {t("auth.setup2fa.title")}
        </span>
      }
      subtitle={t("auth.setup2fa.body")}
      footer={
        <button className="text-muted hover:text-text" onClick={logout}>
          {t("topbar.logout")}
        </button>
      }
    >
      <TotpEnroll
        onDone={(me) => {
          void refreshMe(me);
          navigate("/", { replace: true });
        }}
      />
    </AuthLayout>
  );
}
