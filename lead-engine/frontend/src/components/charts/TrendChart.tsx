import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useTranslation } from "react-i18next";

import { fmtNumber } from "@/lib/format";

export interface TrendSeries {
  key: string;
  label: string;
  /** A CSS color, normally a token such as var(--series-1). */
  color: string;
  values: number[];
}

/** Clean axis steps (1, 2, 5 × 10^k) with at most `count` intervals. */
function niceTicks(max: number, count = 4) {
  const raw = Math.max(1, max) / count;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * pow).find((s) => s >= raw) ?? 10 * pow);
  const top = Math.max(step, Math.ceil(max / step) * step);
  const ticks: number[] = [];
  for (let v = 0; v <= top + 1e-9; v += step) ticks.push(v);
  return { ticks, top };
}

/**
 * Lines over days (one shared y axis). Hairline grid, 2px lines, end dots with a surface ring, values at
 * the line ends, a crosshair tooltip on hover and keyboard (arrow keys), and a table view underneath.
 */
export function TrendChart({
  days,
  series,
  formatDay,
  height = 190,
  title,
}: {
  days: string[];
  series: TrendSeries[];
  formatDay: (iso: string) => string;
  height?: number;
  title: string;
}) {
  const { t } = useTranslation();
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [hover, setHover] = useState<number | null>(null);

  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.max(260, Math.round(entry.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const n = days.length;
  const pad = { top: 10, right: 40, bottom: 26, left: 34 };
  const plotW = Math.max(10, width - pad.left - pad.right);
  const max = Math.max(0, ...series.flatMap((s) => s.values));
  const { ticks, top } = niceTicks(max);
  const x = (i: number) => pad.left + (n <= 1 ? plotW / 2 : (i * plotW) / (n - 1));
  const y = (v: number) => pad.top + height - (v / top) * height;
  const path = (vals: number[]) => vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  // A date every 7 days, counted back from the last day, so the newest day is always labelled and never crowded.
  const xTicks = n ? Array.from({ length: Math.floor((n - 1) / 7) + 1 }, (_, k) => n - 1 - k * 7).reverse() : [];
  // Direct labels at the line ends, unless they would sit on top of each other (then legend + tooltip carry them).
  const ends = series.map((s) => y(s.values[n - 1] ?? 0));
  const endsCollide = ends.some((a, i) => ends.some((b, j) => i < j && Math.abs(a - b) < 13));

  const pick = (e: PointerEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * plotW;
    setHover(Math.min(n - 1, Math.max(0, Math.round((px / plotW) * (n - 1)))));
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      setHover((h) => Math.min(n - 1, Math.max(0, (h ?? n - 1) + (e.key === "ArrowLeft" ? -1 : 1))));
    } else if (e.key === "Escape") setHover(null);
  };

  const hx = hover != null ? x(hover) : 0;
  const tipLeft = hover != null && hx > width - 170;

  return (
    <div>
      <div className="mb-3 flex flex-wrap gap-x-5 gap-y-1">
        {series.map((s) => (
          <span key={s.key} className="inline-flex items-center gap-2 text-xs text-muted">
            <span className="h-0.5 w-4 rounded-full" style={{ background: s.color }} aria-hidden />
            {s.label}
          </span>
        ))}
      </div>
      <div
        ref={wrap}
        className="relative rounded-lg outline-offset-4 focus-visible:outline-2 focus-visible:outline-primary"
        tabIndex={0}
        role="group"
        aria-label={`${title}. ${t("charts.keys")}`}
        onKeyDown={onKey}
        onFocus={() => setHover((h) => h ?? n - 1)}
        onBlur={() => setHover(null)}
      >
        <svg width={width} height={height + pad.top + pad.bottom} className="block overflow-visible" aria-hidden>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={pad.left} x2={pad.left + plotW} y1={y(v)} y2={y(v)} stroke={v === 0 ? "var(--viz-axis)" : "var(--border)"} strokeWidth={1} shapeRendering="crispEdges" />
              <text x={pad.left - 8} y={y(v) + 3.5} textAnchor="end" className="fill-muted text-[11px] tabular-nums">
                {fmtNumber(v)}
              </text>
            </g>
          ))}
          {xTicks.map((i) => (
            <text key={i} x={x(i)} y={pad.top + height + 18} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"} className="fill-muted text-[11px]">
              {formatDay(days[i])}
            </text>
          ))}
          {hover != null && (
            <line x1={hx} x2={hx} y1={pad.top} y2={pad.top + height} stroke="var(--viz-axis)" strokeWidth={1} shapeRendering="crispEdges" />
          )}
          {series.map((s) => (
            <path key={s.key} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          ))}
          {series.map((s, k) => {
            const i = hover ?? n - 1;
            const v = s.values[i] ?? 0;
            return (
              <g key={s.key}>
                <circle cx={x(i)} cy={y(v)} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={2} paintOrder="stroke" />
                {hover == null && !endsCollide && (
                  <text x={x(n - 1) + 9} y={ends[k] + 4} className="fill-text text-xs font-medium tabular-nums">
                    {fmtNumber(v)}
                  </text>
                )}
              </g>
            );
          })}
          <rect
            x={pad.left}
            y={pad.top}
            width={plotW}
            height={height}
            fill="transparent"
            onPointerMove={pick}
            onPointerLeave={() => setHover(null)}
            style={{ touchAction: "pan-y" }}
          />
        </svg>
        {hover != null && (
          <div
            className="pointer-events-none absolute top-1 z-10 min-w-36 rounded-lg border border-border bg-surface px-3 py-2 text-xs shadow-card"
            style={tipLeft ? { right: width - hx + 12 } : { left: hx + 12 }}
            role="status"
          >
            <p className="mb-1 text-muted">{formatDay(days[hover])}</p>
            {series.map((s) => (
              <p key={s.key} className="flex items-center gap-2">
                <span className="h-0.5 w-3 rounded-full" style={{ background: s.color }} aria-hidden />
                <span className="font-semibold text-text tabular-nums">{fmtNumber(s.values[hover] ?? 0)}</span>
                <span className="text-muted">{s.label}</span>
              </p>
            ))}
          </div>
        )}
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs font-medium text-muted hover:text-text">{t("charts.asTable")}</summary>
        <div className="mt-2 max-h-64 overflow-y-auto rounded-lg border border-border">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-surface">
              <tr className="border-b border-border text-left text-muted">
                <th className="px-3 py-1.5 font-medium">{t("charts.day")}</th>
                {series.map((s) => (
                  <th key={s.key} className="px-3 py-1.5 text-right font-medium">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {days.map((d, i) => (
                <tr key={d}>
                  <td className="px-3 py-1">{formatDay(d)}</td>
                  {series.map((s) => (
                    <td key={s.key} className="px-3 py-1 text-right tabular-nums">
                      {fmtNumber(s.values[i] ?? 0)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
