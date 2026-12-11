import { Languages, Monitor, Moon, Sun } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { currentLang } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";
import type { Lang, Theme } from "@/lib/types";

/** Saves the choice to the profile when signed in, so it follows the user to other devices. */
function savePref(body: { language?: Lang; theme?: Theme }) {
  if (useAuth.getState().token) void api.patch("/me", body).catch(() => undefined);
}

export function useSetLanguage() {
  const { i18n } = useTranslation();
  return (lang: Lang) => {
    void i18n.changeLanguage(lang);
    savePref({ language: lang });
  };
}

export function LanguageToggle({ className }: { className?: string }) {
  const setLang = useSetLanguage();
  const lang = currentLang();
  return (
    <Button
      variant="ghost"
      size="sm"
      className={className}
      onClick={() => setLang(lang === "bn" ? "en" : "bn")}
      aria-label="Language / ভাষা"
    >
      <Languages />
      {lang === "bn" ? "English" : "বাংলা"}
    </Button>
  );
}

export function useSetTheme() {
  const setTheme = useTheme((s) => s.setTheme);
  return (theme: Theme) => {
    setTheme(theme);
    savePref({ theme });
  };
}

export function ThemeToggle() {
  const { t } = useTranslation();
  const theme = useTheme((s) => s.theme);
  const setTheme = useSetTheme();
  const Icon = theme === "dark" ? Moon : theme === "light" ? Sun : Monitor;
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="icon" className="rounded-full" aria-label={t("topbar.theme.label")} title={t("topbar.theme.label")}>
          <Icon />
        </Button>
      </MenuTrigger>
      <MenuContent className="min-w-36">
        <MenuItem onSelect={() => setTheme("light")}>
          <Sun /> {t("topbar.theme.light")}
        </MenuItem>
        <MenuItem onSelect={() => setTheme("dark")}>
          <Moon /> {t("topbar.theme.dark")}
        </MenuItem>
        <MenuItem onSelect={() => setTheme("system")}>
          <Monitor /> {t("topbar.theme.system")}
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
