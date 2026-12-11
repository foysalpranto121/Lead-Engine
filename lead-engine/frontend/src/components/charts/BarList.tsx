import type { ReactNode } from "react";
import { Link } from "react-router";

import { fmtNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface BarItem {
  key: string;
  label: ReactNode;
  value: number;
  note?: ReactNode;
  /** De-emphasised (gray) bar, e.g. parked stages. */
  muted?: boolean;
  href?: string;
}

/**
 * A name, a bar and a figure per row (a meter list). Bars grow from one baseline, square there and
 * rounded at the data end; every figure is printed, so nothing hides behind a hover.
 */
export function BarList({
  items,
  total,
  label,
  format = fmtNumber,
}: {
  items: BarItem[];
  total?: number;
  label: string;
  /** How a figure is written (default: a plain number). */
  format?: (n: number) => string;
}) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="space-y-1" aria-label={label}>
      {items.map((it) => {
        const share = total ? Math.round((it.value / total) * 100) : null;
        const body = (
          <>
            <span className="flex items-baseline justify-between gap-3 text-sm">
              <span className="min-w-0 truncate">{it.label}</span>
              <span className="shrink-0 tabular-nums">
                <span className="font-medium">{format(it.value)}</span>
                {share != null && <span className="ml-1.5 text-xs text-muted">{share}%</span>}
              </span>
            </span>
            <span className="mt-1 block h-2.5">
              {it.value > 0 && (
                <span
                  className={cn("block h-full rounded-r-[4px] transition-[width,opacity] group-hover:opacity-80", it.muted ? "bg-viz-muted" : "bg-series-1")}
                  style={{ width: `${Math.max(1.5, (it.value / max) * 100)}%` }}
                />
              )}
            </span>
            {it.note && <span className="mt-0.5 block text-xs text-muted">{it.note}</span>}
          </>
        );
        return (
          <li key={it.key}>
            {it.href ? (
              <Link to={it.href} className="group -mx-2 block rounded-lg px-2 py-1.5 hover:bg-surface-2">
                {body}
              </Link>
            ) : (
              <div className="group py-1.5">{body}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
