import { useInfiniteQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/form";
import { Card, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { api } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import type { AuditRow } from "@/lib/types";

const PAGE = 50;
const GROUPS = ["auth", "user", "me", "org", "integration", "lead", "data", "product", "agent", "models"] as const;

/** Short, readable summary of what changed. Secrets never reach the log, so everything here is safe to show. */
function details(r: AuditRow) {
  const after = r.after ?? {};
  const before = r.before ?? {};
  const keys = Object.keys(after);
  // What the change was about (a lead's or product's name), when the log keeps it.
  const subject = typeof before.name === "string" && !("name" in after) ? before.name : "";
  if (!keys.length) return subject || (r.entity ? `${r.entity}${r.entity_id ? ` #${r.entity_id}` : ""}` : "");
  const text = keys
    .slice(0, 4)
    .map((k) => (k in before ? `${k}: ${String(before[k] ?? "—")} → ${String(after[k] ?? "—")}` : `${k}: ${String(after[k] ?? "—")}`))
    .join(" · ");
  return subject ? `${subject} — ${text}` : text;
}

export function AuditPage() {
  const { t } = useTranslation();
  const [action, setAction] = useState("");
  const q = useInfiniteQuery({
    queryKey: ["audit", action],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ limit: String(PAGE) });
      if (action) params.set("action", `${action}.`);
      if (pageParam) params.set("before_id", String(pageParam));
      return api.get<AuditRow[]>(`/audit?${params}`);
    },
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].id : undefined),
  });
  const rows = q.data?.pages.flat() ?? [];

  return (
    <>
      <PageHeader
        title={t("audit.title")}
        subtitle={t("audit.subtitle")}
        action={
          <Select aria-label={t("audit.filter")} value={action} onChange={(e) => setAction(e.target.value)} className="w-48">
            <option value="">{t("audit.all")}</option>
            {GROUPS.map((g) => (
              <option key={g} value={g}>
                {t(`audit.groups.${g}`)}
              </option>
            ))}
          </Select>
        }
      />
      <Card>
        {q.isLoading ? (
          <div className="grid place-items-center py-14">
            <Spinner />
          </div>
        ) : !rows.length ? (
          <EmptyState icon={<ScrollText />} title={t("audit.empty")} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted">
                  <th className="px-5 py-3 font-medium">{t("audit.colTime")}</th>
                  <th className="px-3 py-3 font-medium">{t("audit.colWho")}</th>
                  <th className="px-3 py-3 font-medium">{t("audit.colAction")}</th>
                  <th className="px-3 py-3 font-medium">{t("audit.colDetails")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {rows.map((r) => (
                  <tr key={r.id} className="align-top">
                    <td className="px-5 py-3 whitespace-nowrap text-muted">{fmtDateTime(r.created_at)}</td>
                    <td className="px-3 py-3 whitespace-nowrap">{r.user_name ?? t("common.system")}</td>
                    <td className="px-3 py-3">
                      <span className={r.action === "auth.login_failed" || r.action === "auth.locked" ? "text-danger" : undefined}>
                        {t(`audit.actions.${r.action}`, { defaultValue: r.action })}
                      </span>
                    </td>
                    <td className="max-w-md px-3 py-3 text-xs break-words text-muted">
                      {details(r)}
                      {r.ip && <span className="block font-mono text-[11px] opacity-70">{r.ip}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {q.hasNextPage && (
          <div className="border-t border-border p-3 text-center">
            <Button variant="ghost" onClick={() => q.fetchNextPage()} loading={q.isFetchingNextPage}>
              {t("audit.loadMore")}
            </Button>
          </div>
        )}
      </Card>
    </>
  );
}
