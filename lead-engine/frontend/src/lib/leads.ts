import { useSearchParams } from "react-router";

import type { Stage } from "./types";

/** Kanban order: the working flow first, then the leads parked for now (same as the backend). */
export const STAGES: Stage[] = [
  "new",
  "needs_check",
  "qualified",
  "approval",
  "contacted",
  "replied",
  "meeting",
  "won",
  "lost",
  "nurture",
  "cold",
];
export const PARKED: Stage[] = ["lost", "nurture", "cold"];
export const WORKING: Stage[] = STAGES.filter((s) => !PARKED.includes(s));

export type Tone = "neutral" | "primary" | "live" | "success" | "warning" | "danger";

export const STAGE_TONE: Record<Stage, Tone> = {
  new: "neutral",
  needs_check: "warning",
  qualified: "primary",
  approval: "warning",
  contacted: "live",
  replied: "success",
  meeting: "success",
  won: "success",
  lost: "danger",
  nurture: "neutral",
  cold: "neutral",
};

/** The dot beside a stage name (kanban headers, charts). */
export const STAGE_DOT: Record<Stage, string> = {
  new: "bg-muted",
  needs_check: "bg-warning",
  qualified: "bg-primary",
  approval: "bg-warning",
  contacted: "bg-live",
  replied: "bg-success",
  meeting: "bg-success",
  won: "bg-success",
  lost: "bg-danger",
  nurture: "bg-muted/60",
  cold: "bg-muted/40",
};

/** Hot / Warm / Cold as the Qualifier writes them. */
export function intentTone(label: string | null | undefined): Tone {
  const l = (label ?? "").toLowerCase();
  if (l === "hot") return "danger";
  if (l === "warm") return "warning";
  if (l === "cold") return "live";
  return "neutral";
}

/** Opens (or closes) the lead drawer from any page: it lives in the URL as ?lead=ID. */
export function useOpenLead() {
  const [, setParams] = useSearchParams();
  return (id: number | null) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (id) next.set("lead", String(id));
        else next.delete("lead");
        return next;
      },
      { replace: !id },
    );
}

/** A website as a link that opens: "alpha.edu.bd" -> "https://alpha.edu.bd". */
export function siteUrl(raw: string | null | undefined): string | null {
  if (!raw) return null;
  const v = raw.trim();
  if (!v) return null;
  if (/^https?:\/\//i.test(v)) return v;
  if (/^[\w.-]+\.[a-z]{2,}(\/.*)?$/i.test(v)) return `https://${v}`;
  return null;
}

/** Only http(s) links are ever opened from data that came from a file or the web. */
export function safeUrl(raw: string | null | undefined): string | null {
  const url = siteUrl(raw);
  return url && /^https?:\/\//i.test(url) ? url : null;
}

/** 8801711000001 -> 01711-000001, the way people in Bangladesh write it. */
export function fmtPhone(raw: string | null | undefined): string {
  if (!raw) return "";
  const d = raw.replace(/\D/g, "");
  if (/^8801\d{9}$/.test(d)) return `0${d.slice(3, 7)}-${d.slice(7)}`;
  // Dhaka land lines (880 2 …) read as 02-…; other area codes as 0 + the rest.
  if (/^8802\d{7,8}$/.test(d)) return `02-${d.slice(4)}`;
  if (/^880[3-9]\d{6,9}$/.test(d)) return `0${d.slice(3)}`;
  return raw;
}
