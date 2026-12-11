import { X } from "lucide-react";
import { Dialog as D, DropdownMenu as M, Tabs as T } from "radix-ui";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

import { Button } from "./button";

// ---------- Dialog ----------
interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  className?: string;
}

export function Dialog({ open, onOpenChange, title, description, children, footer, className }: DialogProps) {
  const { t } = useTranslation();
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-50 bg-[#0b0f1e]/45 backdrop-blur-[3px]" />
        <D.Content
          className={cn(
            "fixed top-1/2 left-1/2 z-50 max-h-[90vh] w-[min(92vw,30rem)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-panel border border-border bg-surface p-6 shadow-lift",
            className,
          )}
        >
          <div className="mb-4 flex items-start justify-between gap-4">
            <div>
              <D.Title className="font-display text-[18px] leading-7 font-semibold tracking-tight">{title}</D.Title>
              {description ? (
                <D.Description className="mt-1 text-sm text-muted">{description}</D.Description>
              ) : (
                <D.Description className="sr-only">{title}</D.Description>
              )}
            </div>
            <D.Close className="rounded-md p-1 text-muted hover:bg-surface-2 hover:text-text" aria-label={t("common.close")}>
              <X className="size-4" />
            </D.Close>
          </div>
          {children}
          {footer && <div className="mt-6 flex justify-end gap-2">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/** A yes/no question. Returns [element, ask] where ask(text, onYes) opens it. */
export function useConfirm() {
  const { t } = useTranslation();
  const [state, setState] = useState<{ text: ReactNode; onYes: () => Promise<unknown> | void; danger?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const element = (
    <Dialog
      open={!!state}
      onOpenChange={(o) => !o && !busy && setState(null)}
      title={t("common.confirm")}
      description={state?.text}
      footer={
        <>
          <Button variant="ghost" onClick={() => setState(null)} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button
            variant={state?.danger ? "danger" : "primary"}
            loading={busy}
            onClick={async () => {
              if (!state) return;
              setBusy(true);
              try {
                await state.onYes();
              } finally {
                setBusy(false);
                setState(null);
              }
            }}
          >
            {t("common.confirm")}
          </Button>
        </>
      }
    />
  );
  const ask = (text: ReactNode, onYes: () => Promise<unknown> | void, danger = true) => setState({ text, onYes, danger });
  return [element, ask] as const;
}

// ---------- Dropdown menu ----------
export const Menu = M.Root;
export const MenuTrigger = M.Trigger;

export function MenuContent({ children, align = "end", className }: { children: ReactNode; align?: "start" | "end"; className?: string }) {
  return (
    <M.Portal>
      <M.Content
        align={align}
        sideOffset={6}
        className={cn("z-50 min-w-48 rounded-tile border border-border bg-surface p-1.5 shadow-lift", className)}
      >
        {children}
      </M.Content>
    </M.Portal>
  );
}

export function MenuItem({ children, onSelect, danger }: { children: ReactNode; onSelect?: () => void; danger?: boolean }) {
  return (
    <M.Item
      onSelect={onSelect}
      className={cn(
        "flex cursor-pointer items-center gap-2.5 rounded-[10px] px-2.5 py-2 text-[13.5px] font-medium outline-none select-none data-[highlighted]:bg-surface-2 [&_svg]:size-4 [&_svg]:text-muted",
        danger && "text-danger [&_svg]:text-danger",
      )}
    >
      {children}
    </M.Item>
  );
}

export function MenuLabel({ children }: { children: ReactNode }) {
  return <M.Label className="px-2.5 pt-2 pb-1 text-xs font-medium text-muted">{children}</M.Label>;
}

export function MenuSeparator() {
  return <M.Separator className="my-1 h-px bg-border" />;
}

// ---------- Tabs ----------
export function Tabs({
  value,
  onValueChange,
  tabs,
  children,
}: {
  value: string;
  onValueChange: (v: string) => void;
  tabs: { value: string; label: ReactNode }[];
  children: ReactNode;
}) {
  return (
    <T.Root value={value} onValueChange={onValueChange}>
      <T.List className="mb-6 inline-flex max-w-full gap-1 overflow-x-auto rounded-tile border border-border bg-surface p-1 shadow-[0_1px_2px_rgb(15_23_42/0.04)]">
        {tabs.map((tab) => (
          <T.Trigger
            key={tab.value}
            value={tab.value}
            className="rounded-[10px] px-3.5 py-1.5 text-[13.5px] font-semibold whitespace-nowrap text-muted transition-colors hover:text-text data-[state=active]:bg-primary-soft data-[state=active]:text-primary"
          >
            {tab.label}
          </T.Trigger>
        ))}
      </T.List>
      {children}
    </T.Root>
  );
}

export const TabPanel = T.Content;
