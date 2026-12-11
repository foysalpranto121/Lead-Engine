import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Package, Pencil, Plus } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, EmptyState, PageHeader, Spinner } from "@/components/ui/misc";
import { Dialog } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { usePerm, useToastError } from "@/lib/hooks";
import { safeUrl } from "@/lib/leads";
import type { Product } from "@/lib/types";

const TEXT_FIELDS = ["for_whom", "problems_solved", "buying_signals", "one_liner_en", "one_liner_bn", "pitch_en", "pitch_bn", "proof"] as const;
const LINE_FIELDS = ["name", "website", "demo_link"] as const;

export function ProductsPage() {
  const { t } = useTranslation();
  const can = usePerm();
  const products = useQuery({ queryKey: ["products"], queryFn: () => api.get<Product[]>("/products") });
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const manage = can("agents.configure");

  return (
    <>
      <PageHeader
        title={t("products.title")}
        subtitle={t("products.subtitle")}
        action={
          manage && (
            <Button onClick={() => setEditing("new")}>
              <Plus /> {t("products.add")}
            </Button>
          )
        }
      />
      {products.isLoading ? (
        <Spinner />
      ) : !products.data?.length ? (
        <Card>
          <EmptyState icon={<Package />} title={t("products.empty")}>
            {t("products.emptyHint")}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {products.data.map((p) => (
            <ProductCard key={p.id} product={p} onEdit={manage ? () => setEditing(p) : undefined} />
          ))}
        </div>
      )}
      {editing && <EditProduct product={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </>
  );
}

function Block({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div>
      <p className="text-[13px] font-medium text-muted">{label}</p>
      <p className="mt-1 text-sm leading-relaxed whitespace-pre-wrap">{children}</p>
    </div>
  );
}

function ProductCard({ product: p, onEdit }: { product: Product; onEdit?: () => void }) {
  const { t, i18n } = useTranslation();
  const bn = i18n.resolvedLanguage !== "en";
  const oneLiner = (bn ? p.one_liner_bn : p.one_liner_en) || p.one_liner_en || p.one_liner_bn;
  const pitch = (bn ? p.pitch_bn : p.pitch_en) || p.pitch_en || p.pitch_bn;
  const site = safeUrl(p.website);
  const demo = safeUrl(p.demo_link);
  return (
    <Card className="flex flex-col p-5">
      <div className="flex items-start gap-3">
        <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-primary-soft text-primary">
          <Package className="size-5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold">{p.name}</h2>
            <Badge tone={p.active ? "success" : "neutral"}>{p.active ? t("products.active") : t("products.inactive")}</Badge>
            <span className="font-mono text-xs text-muted">{p.ref}</span>
          </div>
          {oneLiner && <p className="mt-1 text-sm text-muted">{oneLiner}</p>}
        </div>
        {onEdit && (
          <Button variant="ghost" size="icon" onClick={onEdit} aria-label={t("common.edit")}>
            <Pencil />
          </Button>
        )}
      </div>
      <div className="mt-4 space-y-3">
        {p.for_whom && <Block label={t("products.field.for_whom")}>{p.for_whom}</Block>}
        {p.problems_solved && <Block label={t("products.field.problems_solved")}>{p.problems_solved}</Block>}
        {p.buying_signals && <Block label={t("products.field.buying_signals")}>{p.buying_signals}</Block>}
        {pitch && (
          <details>
            <summary className="cursor-pointer text-sm font-medium text-primary">{t("products.field.pitch")}</summary>
            <p className="mt-2 rounded-lg bg-surface-2 px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap">{pitch}</p>
          </details>
        )}
        {p.proof && <Block label={t("products.field.proof")}>{p.proof}</Block>}
      </div>
      {(site || demo) && (
        <div className="mt-4 flex gap-4 border-t border-border pt-3 text-sm">
          {site && (
            <a href={site} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1.5 text-primary hover:underline">
              <ExternalLink className="size-3.5" /> {t("products.field.website")}
            </a>
          )}
          {demo && (
            <a href={demo} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1.5 text-primary hover:underline">
              <ExternalLink className="size-3.5" /> {t("products.field.demo_link")}
            </a>
          )}
        </div>
      )}
    </Card>
  );
}

function EditProduct({ product, onClose }: { product: Product | null; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [form, setForm] = useState<Record<string, string>>(() =>
    Object.fromEntries([...LINE_FIELDS, ...TEXT_FIELDS].map((f) => [f, product?.[f] ?? ""])),
  );
  const [active, setActive] = useState(product?.active ?? true);
  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = { active };
      for (const [k, v] of Object.entries(form)) {
        if (!product || v !== (product[k as keyof Product] ?? "")) body[k] = v.trim() || null;
      }
      return product ? api.patch<Product>(`/products/${product.id}`, body) : api.post<Product>("/products", body);
    },
    onSuccess: () => {
      toast.success(t("common.saved"));
      void qc.invalidateQueries({ queryKey: ["products"] });
      onClose();
    },
    onError: toastError,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={product ? t("products.editTitle", { name: product.name }) : t("products.add")}
      className="w-[min(94vw,44rem)]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={save.isPending} disabled={!form.name.trim()} onClick={() => save.mutate()}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="grid max-h-[62vh] gap-3 overflow-y-auto pr-1 sm:grid-cols-2">
        {LINE_FIELDS.map((f) => (
          <Field key={f} label={t(`products.field.${f}`)} optional={f !== "name"}>
            {(id) => <Input id={id} value={form[f]} onChange={(e) => setForm({ ...form, [f]: e.target.value })} />}
          </Field>
        ))}
        <Field label={t("products.status")}>
          {(id) => (
            <Select id={id} value={active ? "1" : "0"} onChange={(e) => setActive(e.target.value === "1")}>
              <option value="1">{t("products.active")}</option>
              <option value="0">{t("products.inactive")}</option>
            </Select>
          )}
        </Field>
        {TEXT_FIELDS.map((f) => (
          <Field key={f} label={t(`products.field.${f}`)} optional className="sm:col-span-2">
            {(id) => (
              <Textarea
                id={id}
                value={form[f]}
                onChange={(e) => setForm({ ...form, [f]: e.target.value })}
                className={f.startsWith("pitch") ? "min-h-32" : "min-h-20"}
              />
            )}
          </Field>
        ))}
      </div>
    </Dialog>
  );
}
