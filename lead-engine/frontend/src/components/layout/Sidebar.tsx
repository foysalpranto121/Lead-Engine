import { useTranslation } from "react-i18next";
import { NavLink } from "react-router";

import { Logo } from "@/components/brand/Logo";
import { usePerm } from "@/lib/hooks";
import { NAV } from "@/lib/nav";
import { useInboxCounts } from "@/lib/outreach";
import { cn } from "@/lib/utils";

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useTranslation();
  const can = usePerm();
  const counts = useInboxCounts();
  return (
    <nav className="flex h-full flex-col">
      <div className="flex h-[68px] shrink-0 items-center px-5">
        <Logo size={30} />
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto px-3 pt-1 pb-6">
        {NAV.map((group) => {
          const items = group.items.filter((i) => !i.perm || can(i.perm));
          if (!items.length) return null;
          return (
            <div key={group.key}>
              <p className="mb-1 px-3 text-[12px] font-semibold text-muted">{t(`nav.${group.key}`)}</p>
              <ul className="space-y-0.5">
                {items.map((item) => {
                  const count = item.badge && counts.data ? counts.data[item.badge] : 0;
                  return (
                    <li key={item.path}>
                      <NavLink
                        to={item.path}
                        end={item.path === "/"}
                        onClick={onNavigate}
                        className={({ isActive }) =>
                          cn(
                            "group flex h-9 items-center gap-3 rounded-[10px] px-3 text-[13.5px] font-medium transition-colors",
                            isActive ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-text",
                          )
                        }
                      >
                        <item.icon className="size-[18px] shrink-0" strokeWidth={1.9} />
                        <span className="flex-1 truncate">{t(`nav.${item.key}`)}</span>
                        {count > 0 && (
                          <span
                            className={cn(
                              "min-w-5 rounded-full px-1.5 text-center text-[11px] leading-5 font-bold tabular-nums",
                              item.badge === "open" && counts.data && counts.data.hot > 0 ? "bg-danger text-white" : "bg-primary text-primary-fg",
                            )}
                          >
                            {count}
                          </span>
                        )}
                        {item.phase ? (
                          <span className="rounded-md border border-border px-1.5 text-[10px] leading-4 font-semibold text-muted">P{item.phase}</span>
                        ) : null}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </div>
    </nav>
  );
}
