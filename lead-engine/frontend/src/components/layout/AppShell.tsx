import { useQueryClient } from "@tanstack/react-query";
import { LogOut, Menu as MenuIcon, Search, Sparkles, UserRound } from "lucide-react";
import { Dialog as D } from "radix-ui";
import { Suspense, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Outlet, useLocation, useMatches, useNavigate } from "react-router";

import { LeadDrawerHost } from "@/components/leads/LeadDrawer";
import { Button } from "@/components/ui/button";
import { Avatar, Badge, FullPageSpinner } from "@/components/ui/misc";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { applyAgentNames } from "@/lib/i18n";
import { useMe } from "@/lib/hooks";
import { cn } from "@/lib/utils";

import { CommandPalette, useCommandPalette } from "./CommandPalette";
import { NotificationsBell } from "./Notifications";
import { Sidebar } from "./Sidebar";
import { LanguageToggle, ThemeToggle } from "./toggles";

export function useLogout() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return async () => {
    await api.post("/auth/logout").catch(() => undefined);
    useAuth.getState().clear();
    qc.clear();
    applyAgentNames({});
    navigate("/login", { replace: true });
  };
}

/** Maya is one tap away on every page (the Penthouse holds her chat). */
function AskMaya() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  // The Penthouse holds the chat itself; Approvals keeps its action bar at the bottom edge.
  if (pathname.startsWith("/penthouse") || pathname.startsWith("/approvals")) return null;
  return (
    <Link
      to="/penthouse"
      className="fixed right-4 bottom-4 z-30 inline-flex items-center gap-2.5 rounded-full bg-gradient-to-r from-[#5b4cf0] to-[#7c4dff] p-1.5 text-[14px] font-semibold text-white shadow-[0_18px_40px_-14px_rgb(91_76_240/0.75)] ring-1 ring-white/25 transition-[filter,transform] hover:brightness-110 active:scale-[0.98] sm:right-6 sm:bottom-6 sm:pr-5"
      aria-label={t("shell.askMaya")}
    >
      <span className="grid size-9 place-items-center rounded-full bg-white/20">
        <Sparkles className="size-[18px]" />
      </span>
      <span className="hidden sm:inline">{t("shell.askMaya")}</span>
    </Link>
  );
}

export function AppShell() {
  const { t } = useTranslation();
  const { data: me } = useMe();
  const navigate = useNavigate();
  const logout = useLogout();
  const palette = useCommandPalette();
  const [mobileNav, setMobileNav] = useState(false);
  // Tables and the kanban board use the full width; reading pages keep a comfortable line length.
  const wide = useMatches().some((m) => (m.handle as { wide?: boolean } | undefined)?.wide);
  const agentNames = me?.org.agent_names;
  useEffect(() => applyAgentNames(agentNames), [agentNames]);
  if (!me) return null;

  return (
    <div className="flex h-full">
      <aside className="hidden w-[264px] shrink-0 border-r border-border bg-surface/85 backdrop-blur-xl lg:block">
        <Sidebar />
      </aside>

      {/* mobile drawer */}
      <D.Root open={mobileNav} onOpenChange={setMobileNav}>
        <D.Portal>
          <D.Overlay className="fixed inset-0 z-40 bg-[#0b0f1e]/40 backdrop-blur-[2px] lg:hidden" />
          <D.Content className="fixed inset-y-0 left-0 z-50 w-72 border-r border-border bg-surface shadow-lift lg:hidden">
            <D.Title className="sr-only">Menu</D.Title>
            <D.Description className="sr-only">Navigation</D.Description>
            <Sidebar onNavigate={() => setMobileNav(false)} />
          </D.Content>
        </D.Portal>
      </D.Root>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 shrink-0 items-center gap-2 border-b border-border/70 bg-bg/70 px-4 backdrop-blur-xl lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setMobileNav(true)} aria-label="Menu">
            <MenuIcon />
          </Button>
          <button
            onClick={() => palette.setOpen(true)}
            className="flex h-10 w-full max-w-md items-center gap-2.5 rounded-full border border-border bg-surface px-4 text-[13.5px] text-muted shadow-[0_1px_2px_rgb(15_23_42/0.04)] transition-colors hover:border-primary/40 hover:text-text"
          >
            <Search className="size-4" />
            <span className="flex-1 truncate text-left">{t("topbar.search")}</span>
            <kbd className="hidden rounded-md border border-border bg-surface-2 px-1.5 py-0.5 font-sans text-[11px] font-semibold text-muted sm:inline">Ctrl K</kbd>
          </button>
          <div className="ml-auto flex items-center gap-1">
            <LanguageToggle className="hidden sm:inline-flex" />
            <ThemeToggle />
            <NotificationsBell />
            <Menu>
              <MenuTrigger asChild>
                <button className="ml-1.5 rounded-full ring-2 ring-surface focus-visible:outline-2 focus-visible:outline-primary" aria-label={t("nav.profile")}>
                  <Avatar name={me.user.full_name} src={me.user.avatar_url} size={36} />
                </button>
              </MenuTrigger>
              <MenuContent className="w-60">
                <MenuLabel>
                  <span className="block truncate text-sm font-semibold text-text">{me.user.full_name}</span>
                  <span className="block truncate">{me.user.email}</span>
                  <span className="mt-1.5 flex gap-1">
                    <Badge tone="primary">{t(`roles.${me.user.role}`)}</Badge>
                    {me.user.is_org_owner && <Badge tone="live">{t("common.owner")}</Badge>}
                  </span>
                </MenuLabel>
                <MenuSeparator />
                <MenuItem onSelect={() => navigate("/profile")}>
                  <UserRound /> {t("nav.profile")}
                </MenuItem>
                <MenuItem onSelect={logout} danger>
                  <LogOut /> {t("topbar.logout")}
                </MenuItem>
              </MenuContent>
            </Menu>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto">
          <div className={cn("mx-auto w-full px-4 pt-6 pb-24 sm:px-6 lg:px-10 lg:pt-9", wide ? "max-w-[1700px]" : "max-w-[1240px]")}>
            <Suspense fallback={<FullPageSpinner />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
      <AskMaya />
      <CommandPalette open={palette.open} onOpenChange={palette.setOpen} onLogout={logout} />
      <LeadDrawerHost />
    </div>
  );
}
