import { Construction, Compass } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { buttonStyles } from "@/components/ui/button";
import { Badge, Card } from "@/components/ui/misc";
import type { NavItem } from "@/lib/nav";

/** Placeholder for a module that arrives in a later phase: says what it will do and who runs it. */
export function ComingSoonPage({ item }: { item: NavItem }) {
  const { t } = useTranslation();
  const name = t(`nav.${item.key}`);
  const descKey = item.key === "dataPage" ? "data" : item.key;
  return (
    <Card className="mx-auto mt-6 max-w-xl px-8 py-12 text-center">
      <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-primary-soft text-primary">
        <item.icon className="size-7" />
      </span>
      <h1 className="mt-5 text-xl font-semibold">{name}</h1>
      <div className="mt-2 flex justify-center">
        <Badge tone="warning">
          <Construction className="size-3" /> {t("soon.badge", { n: item.phase })}
        </Badge>
      </div>
      <p className="mt-4 text-sm leading-relaxed text-muted">{t(`soon.desc.${descKey}`)}</p>
      {item.agent && (
        <p className="mt-3 text-sm">
          {t("soon.agent", { agent: `${t(`agents.${item.agent}.name`)} · ${t(`agents.${item.agent}.role`)}` })}
        </p>
      )}
      <p className="mt-6 text-xs text-muted">{t("soon.body", { n: item.phase })}</p>
    </Card>
  );
}

export function NotFoundPage() {
  const { t } = useTranslation();
  return (
    <div className="grid min-h-[60vh] place-items-center text-center">
      <div>
        <Compass className="mx-auto size-10 text-muted" />
        <p className="mt-4 font-mono text-sm text-muted">404</p>
        <h1 className="mt-1 text-xl font-semibold">{t("notFound.title")}</h1>
        <Link to="/" className={buttonStyles({ variant: "outline", className: "mt-6" })}>
          {t("notFound.home")}
        </Link>
      </div>
    </div>
  );
}
