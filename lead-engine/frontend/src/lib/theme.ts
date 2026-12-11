import { create } from "zustand";

import type { Theme } from "./types";

const media = window.matchMedia("(prefers-color-scheme: dark)");

function apply(theme: Theme) {
  const dark = theme === "dark" || (theme === "system" && media.matches);
  document.documentElement.classList.toggle("dark", dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#0A0F1E" : "#F6F7FB");
}

interface ThemeState {
  theme: Theme;
  setTheme: (t: Theme) => void;
}

export const useTheme = create<ThemeState>((set) => ({
  theme: (localStorage.getItem("le_theme") as Theme) || "system",
  setTheme: (theme) => {
    localStorage.setItem("le_theme", theme);
    apply(theme);
    set({ theme });
  },
}));

media.addEventListener("change", () => apply(useTheme.getState().theme));
apply(useTheme.getState().theme);

export function isDark() {
  return document.documentElement.classList.contains("dark");
}
