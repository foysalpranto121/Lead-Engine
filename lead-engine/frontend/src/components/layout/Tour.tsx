import { Building2, ClipboardCheck, Crown, Inbox, Phone, UsersRound } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlays";
import { cn } from "@/lib/utils";

const SLIDES = [
  { key: "s1", icon: Building2, to: "/tower" },
  { key: "s2", icon: UsersRound, to: "/leads" },
  { key: "s3", icon: ClipboardCheck, to: "/approvals" },
  { key: "s4", icon: Inbox, to: "/inbox" },
  { key: "s5", icon: Phone, to: "/calls" },
  { key: "s6", icon: Crown, to: "/penthouse" },
];

const KEY = (userId: number) => `le_tour_done_${userId}`;

export function tourSeen(userId: number): boolean {
  try {
    return localStorage.getItem(KEY(userId)) === "1";
  } catch {
    return true;
  }
}

/** A short first-visit tour of the office, one floor at a time. Shown once per person; reopened from the home page. */
export function Tour({ userId, open, onClose }: { userId: number; open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const [i, setI] = useState(0);
  const finish = () => {
    try {
      localStorage.setItem(KEY(userId), "1");
    } catch {
      /* private mode: show it again next time */
    }
    setI(0);
    onClose();
  };
  const s = SLIDES[i];
  const Icon = s.icon;
  return (
    <Dialog open={open} onOpenChange={(o) => !o && finish()} title={t("home.tour.title")} className="w-[min(94vw,28rem)]">
      <div className="flex flex-col items-center px-2 py-2 text-center">
        <span className="grid size-14 place-items-center rounded-2xl bg-primary-soft text-primary">
          <Icon className="size-7" />
        </span>
        <p className="mt-4 min-h-20 text-sm leading-relaxed">{t(`home.tour.${s.key}`)}</p>
        <Link to={s.to} onClick={finish} className="text-xs font-medium text-primary hover:underline">
          {t(`nav.${s.to.slice(1)}`, { defaultValue: s.to.slice(1) })} →
        </Link>
        <div className="mt-4 flex gap-1.5" aria-hidden>
          {SLIDES.map((x, n) => (
            <span key={x.key} className={cn("size-1.5 rounded-full", n === i ? "bg-primary" : "bg-border")} />
          ))}
        </div>
      </div>
      <div className="mt-5 flex items-center justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={finish}>
          {t("home.tour.skip")}
        </Button>
        <div className="flex gap-2">
          {i > 0 && (
            <Button variant="outline" size="sm" onClick={() => setI(i - 1)}>
              {t("home.tour.back")}
            </Button>
          )}
          {i < SLIDES.length - 1 ? (
            <Button size="sm" onClick={() => setI(i + 1)}>
              {t("home.tour.next")}
            </Button>
          ) : (
            <Button size="sm" onClick={finish}>
              {t("home.tour.done")}
            </Button>
          )}
        </div>
      </div>
    </Dialog>
  );
}
