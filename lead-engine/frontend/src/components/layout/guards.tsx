import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation } from "react-router";

import { FullPageSpinner } from "@/components/ui/misc";
import { refreshToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useMe } from "@/lib/hooks";
import { useTheme } from "@/lib/theme";

let bootstrapped = false;

/** On first page load, trade the refresh cookie for an access token (if there is one). Runs once per tab. */
export function useBootstrap() {
  const ready = useAuth((s) => s.ready);
  useEffect(() => {
    if (bootstrapped) return;
    bootstrapped = true;
    void refreshToken().finally(() => useAuth.getState().setReady());
  }, []);
  return ready;
}

/** Applies the language and theme saved in the profile once, after sign-in. */
function useProfilePrefs() {
  const { data: me } = useMe();
  const { i18n } = useTranslation();
  const applied = useRef<number | null>(null);
  useEffect(() => {
    if (!me || applied.current === me.user.id) return;
    applied.current = me.user.id;
    if (me.user.language && me.user.language !== i18n.resolvedLanguage) void i18n.changeLanguage(me.user.language);
    if (me.user.theme && me.user.theme !== useTheme.getState().theme) useTheme.getState().setTheme(me.user.theme);
  }, [me, i18n]);
}

/** Signed-in area. Sends people who still owe a password change or 2FA setup to finish that first. */
export function RequireAuth() {
  const ready = useBootstrap();
  const token = useAuth((s) => s.token);
  const location = useLocation();
  const { data: me, isLoading, isError } = useMe();
  useProfilePrefs();

  if (!ready || (token && isLoading)) return <FullPageSpinner />;
  if (!token || isError || !me) {
    const next = location.pathname + location.search;
    return <Navigate to={next === "/" ? "/login" : `/login?next=${encodeURIComponent(next)}`} replace />;
  }
  if (me.needs_password_change) return <Navigate to="/setup/password" replace />;
  if (me.needs_2fa_setup) return <Navigate to="/setup/2fa" replace />;
  return <Outlet />;
}

/** The forced first-login steps: signed in, but not finished. */
export function RequireSetup({ step }: { step: "password" | "2fa" }) {
  const ready = useBootstrap();
  const token = useAuth((s) => s.token);
  const { data: me, isLoading } = useMe();
  if (!ready || (token && isLoading)) return <FullPageSpinner />;
  if (!token || !me) return <Navigate to="/login" replace />;
  if (step === "password" && !me.needs_password_change) return <Navigate to={me.needs_2fa_setup ? "/setup/2fa" : "/"} replace />;
  if (step === "2fa" && me.needs_password_change) return <Navigate to="/setup/password" replace />;
  if (step === "2fa" && !me.needs_2fa_setup) return <Navigate to="/" replace />;
  return <Outlet />;
}

/** Sign-in pages: someone already signed in goes straight to the office. */
export function GuestOnly() {
  const ready = useBootstrap();
  const token = useAuth((s) => s.token);
  if (!ready) return <FullPageSpinner />;
  if (token) return <Navigate to="/" replace />;
  return <Outlet />;
}

/** Pages that need a permission: others get the not-found page, not a hint that it exists. */
export function RequirePerm({ perm, children }: { perm: string; children: React.ReactNode }) {
  const { data: me } = useMe();
  if (!me?.permissions.includes(perm)) return <Navigate to="/404" replace />;
  return <>{children}</>;
}
