import i18n, { type FormatterModule } from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";

import bn from "@/locales/bn.json";
import en from "@/locales/en.json";

// Numbers put into a text take the language's digits ("১০৯টা", "109 leads"), the same as fmtNumber.
// IDs keep their plain form. The texts use no {{x, format}} options, so this replaces i18next's own formatter.
const PLAIN = new Set(["job", "id", "year"]);
const numbers: FormatterModule = {
  type: "formatter",
  init: () => {},
  add: () => {},
  addCached: () => {},
  format: (value, _format, lng, options) => {
    if (typeof value !== "number") return value;
    const key = (options as { interpolationkey?: string } | undefined)?.interpolationkey ?? "";
    return new Intl.NumberFormat(lng?.startsWith("en") ? "en-GB" : "bn-BD", { useGrouping: !PLAIN.has(key) }).format(value);
  },
};

void i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .use(numbers)
  .init({
    resources: { bn: { translation: bn }, en: { translation: en } },
    supportedLngs: ["bn", "en"],
    nonExplicitSupportedLngs: true,
    fallbackLng: "bn",
    interpolation: { escapeValue: false, alwaysFormat: true },
    // a company can rename its agents (applyAgentNames): the pages re-render when the texts change
    react: { bindI18nStore: "added" },
    // Bengali unless the person picked English (saved here and in their profile); the browser's language is ignored.
    detection: { order: ["localStorage"], lookupLocalStorage: "le_lang", caches: ["localStorage"] },
  });

i18n.on("languageChanged", (lng) => {
  document.documentElement.lang = lng.startsWith("en") ? "en" : "bn";
});
document.documentElement.lang = i18n.resolvedLanguage ?? "bn";

export function currentLang(): "bn" | "en" {
  return i18n.resolvedLanguage === "en" ? "en" : "bn";
}

export default i18n;

type AgentNames = Record<string, { name?: string; role?: string } | undefined>;
const BUILT_IN = { en: en.agents, bn: bn.agents } as Record<"en" | "bn", Record<string, { name: string; role: string }>>;
let applied = "";

/** Puts the company's own agent names and job titles into both languages; every text that names an agent follows. */
export function applyAgentNames(names: AgentNames | null | undefined) {
  const key = JSON.stringify(names ?? {});
  if (key === applied) return;
  applied = key;
  for (const lng of ["en", "bn"] as const) {
    const agents: Record<string, { name: string; role: string }> = {};
    for (const [code, base] of Object.entries(BUILT_IN[lng])) {
      const own = names?.[code];
      agents[code] = { name: own?.name?.trim() || base.name, role: own?.role?.trim() || base.role };
    }
    i18n.addResourceBundle(lng, "translation", { agents }, true, true);
  }
}

