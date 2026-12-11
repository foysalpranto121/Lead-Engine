import { Command } from "cmdk";
import { Languages, LogOut, Search, SunMoon } from "lucide-react";
import { Dialog as D } from "radix-ui";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { usePerm } from "@/lib/hooks";
import { currentLang } from "@/lib/i18n";
import { ALL_ITEMS } from "@/lib/nav";
import { isDark } from "@/lib/theme";

import { useSetLanguage, useSetTheme } from "./toggles";

export function CommandPalette({ open, onOpenChange, onLogout }: { open: boolean; onOpenChange: (o: boolean) => void; onLogout: () => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const can = usePerm();
  const setLang = useSetLanguage();
  const setTheme = useSetTheme();

  const run = (fn: () => void) => {
    onOpenChange(false);
    fn();
  };

  const item =
    "flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm text-text data-[selected=true]:bg-surface-2 [&_svg]:size-4 [&_svg]:text-muted";

  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <D.Content className="fixed top-[14vh] left-1/2 z-50 w-[min(92vw,36rem)] -translate-x-1/2 overflow-hidden rounded-2xl border border-border bg-surface shadow-card">
          <D.Title className="sr-only">{t("topbar.search")}</D.Title>
          <D.Description className="sr-only">{t("cmd.placeholder")}</D.Description>
          <Command loop>
            <div className="flex items-center gap-2.5 border-b border-border px-4">
              <Search className="size-4 shrink-0 text-muted" aria-hidden />
              <Command.Input
                placeholder={t("cmd.placeholder")}
                className="h-12 w-full bg-transparent text-[14px] outline-none placeholder:text-muted"
              />
            </div>
            <Command.List className="max-h-80 overflow-y-auto p-2">
              <Command.Empty className="py-8 text-center text-sm text-muted">{t("cmd.empty")}</Command.Empty>
              <Command.Group heading={t("cmd.pages")} className="[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-muted">
                {ALL_ITEMS.filter((i) => !i.perm || can(i.perm)).map((i) => (
                  <Command.Item key={i.path} value={`${t(`nav.${i.key}`)} ${i.key}`} className={item} onSelect={() => run(() => navigate(i.path))}>
                    <i.icon />
                    <span className="flex-1">{t(`nav.${i.key}`)}</span>
                    {i.phase ? <span className="text-xs text-muted">{t("common.phase", { n: i.phase })}</span> : null}
                  </Command.Item>
                ))}
                <Command.Item value={`${t("nav.profile")} profile`} className={item} onSelect={() => run(() => navigate("/profile"))}>
                  <span className="size-4" />
                  {t("nav.profile")}
                </Command.Item>
              </Command.Group>
              <Command.Group heading={t("cmd.actions")} className="[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-muted">
                <Command.Item className={item} onSelect={() => run(() => setTheme(isDark() ? "light" : "dark"))}>
                  <SunMoon /> {t("cmd.toggleTheme")}
                </Command.Item>
                <Command.Item className={item} onSelect={() => run(() => setLang(currentLang() === "bn" ? "en" : "bn"))}>
                  <Languages /> {t("cmd.switchLang")}
                </Command.Item>
                <Command.Item className={item} onSelect={() => run(onLogout)}>
                  <LogOut /> {t("topbar.logout")}
                </Command.Item>
              </Command.Group>
            </Command.List>
          </Command>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

export function useCommandShortcut(setOpen: (fn: (o: boolean) => boolean) => void) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setOpen]);
}

export function useCommandPalette() {
  const [open, setOpen] = useState(false);
  useCommandShortcut(setOpen);
  return { open, setOpen };
}
