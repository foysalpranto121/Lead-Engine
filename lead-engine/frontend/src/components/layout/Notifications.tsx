import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck, ClipboardCheck, FileInput, Flame, KeyRound, LineChart, PartyPopper, Phone, ShieldAlert, Sunrise, UserPlus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuTrigger } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import type { NotificationRow } from "@/lib/types";
import { cn } from "@/lib/utils";

const ICONS: Record<string, typeof Bell> = {
  access_request: UserPlus,
  reset_request: KeyRound,
  welcome: PartyPopper,
  alert: ShieldAlert,
  "lead.inbound": FileInput,
  "approvals.ready": ClipboardCheck,
  "reply.hot": Flame,
  "calls.ready": Phone,
  "report.ready": LineChart,
  briefing: Sunrise,
};

export function NotificationsBell() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data } = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api.get<{ unread: number; items: NotificationRow[] }>("/notifications"),
    refetchInterval: 30_000,
  });
  const readAll = useMutation({
    mutationFn: () => api.post("/notifications/read-all"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const open = async (n: NotificationRow) => {
    if (!n.read_at) await api.post(`/notifications/${n.id}/read`).catch(() => undefined);
    void qc.invalidateQueries({ queryKey: ["notifications"] });
    if (n.link) navigate(n.link);
  };
  const unread = data?.unread ?? 0;

  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="icon" className="relative rounded-full" aria-label={t("topbar.notifications")}>
          <Bell />
          {unread > 0 && (
            <span className="absolute top-1 right-1 grid min-w-4 place-items-center rounded-full bg-danger px-1 text-[10px] leading-4 font-semibold text-white">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </MenuTrigger>
      <MenuContent className="w-[22rem] p-0">
        <div className="flex items-center justify-between border-b border-border px-4 py-3">
          <span className="text-sm font-semibold">{t("topbar.notifications")}</span>
          {unread > 0 && (
            <button
              className="flex items-center gap-1 text-xs text-primary hover:underline"
              onClick={() => readAll.mutate()}
            >
              <CheckCheck className="size-3.5" /> {t("topbar.markAllRead")}
            </button>
          )}
        </div>
        <div className="max-h-96 overflow-y-auto p-1">
          {!data?.items.length ? (
            <p className="px-4 py-8 text-center text-sm text-muted">{t("topbar.noNotifications")}</p>
          ) : (
            data.items.map((n) => {
              const Icon = ICONS[n.kind] ?? Bell;
              return (
                <button
                  key={n.id}
                  onClick={() => open(n)}
                  className="flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left hover:bg-surface-2"
                >
                  <span className={cn("mt-0.5 rounded-lg p-1.5", n.read_at ? "bg-surface-2 text-muted" : "bg-primary-soft text-primary")}>
                    <Icon className="size-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className={cn("block text-sm", !n.read_at && "font-medium")}>
                      {t(`notif.${n.kind}`, { ...n.data, defaultValue: n.kind })}
                    </span>
                    <span className="text-xs text-muted">{fmtRelative(n.created_at)}</span>
                  </span>
                  {!n.read_at && <span className="mt-2 size-2 rounded-full bg-primary" />}
                </button>
              );
            })
          )}
        </div>
      </MenuContent>
    </Menu>
  );
}
