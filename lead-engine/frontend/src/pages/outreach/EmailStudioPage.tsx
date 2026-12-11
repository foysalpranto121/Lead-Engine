import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, ClipboardPaste, Eye, FileText, Palette, Sparkles, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";

import { AgentAvatar } from "@/components/agents/AgentBits";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, Spinner } from "@/components/ui/misc";
import { Dialog, useConfirm } from "@/components/ui/overlays";
import { api } from "@/lib/api";
import { fmtRelative } from "@/lib/format";
import { useToastError } from "@/lib/hooks";
import { cn } from "@/lib/utils";

type Kind = "guide" | "example" | "product" | "brand" | "image" | "other";
const KINDS: Exclude<Kind, "image">[] = ["guide", "example", "product", "brand", "other"];
const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.html,.htm,.eml,.png,.jpg,.jpeg,.webp,.gif";

interface Doc {
  id: number;
  title: string;
  kind: Kind;
  source: string;
  filename: string | null;
  size: number;
  chars: number;
  active: boolean;
  has_html: boolean;
  image_url: string | null;
  excerpt: string;
  created_at: string;
  text?: string;
  html?: string | null;
}

interface Guide {
  id: number;
  text: string;
  source: "agent" | "person";
  model: string | null;
  brand_color: string;
  logo_id: number | null;
  written_at: string | null;
  updated_at: string;
}

export interface KbData {
  items: Doc[];
  guide: Guide | null;
}

export function useKb() {
  return useQuery({ queryKey: ["knowledge"], queryFn: () => api.get<KbData>("/knowledge") });
}

// Tania's parts of the Templates page: the email knowledge base, her style guide, and how designed emails look.

export function Material({ data }: { data: KbData }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, confirm] = useConfirm();
  const file = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState<Exclude<Kind, "image">>("guide");
  const [pasting, setPasting] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["knowledge"] });
  const upload = useMutation({
    mutationFn: async (files: File[]) => {
      for (const f of files) await api.upload<Doc>("/knowledge/upload", f, { kind });
      return files.length;
    },
    onSuccess: (n) => {
      toast.success(t("email.uploaded", { count: n }));
      void refresh();
    },
    onError: (e) => {
      toastError(e);
      void refresh();
    },
  });
  const patch = useMutation({
    mutationFn: ({ id, ...body }: { id: number; active?: boolean; kind?: string }) => api.patch(`/knowledge/${id}`, body),
    onSuccess: refresh,
    onError: toastError,
  });
  const remove = useMutation({ mutationFn: (id: number) => api.del(`/knowledge/${id}`), onSuccess: refresh, onError: toastError });
  const [drag, setDrag] = useState(false);

  return (
    <div className="space-y-5">
      {confirmEl}
      <Card>
        <CardHeader title={t("email.addTitle")} subtitle={t("email.addHint")} />
        <div className="space-y-3 p-5">
          <div className="flex flex-wrap items-end gap-3">
            <Field label={t("email.kind")} className="w-56">
              {(id) => (
                <Select id={id} value={kind} onChange={(e) => setKind(e.target.value as Exclude<Kind, "image">)}>
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {t(`email.kinds.${k}`)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Button variant="outline" onClick={() => setPasting(true)}>
              <ClipboardPaste /> {t("email.paste")}
            </Button>
          </div>
          <input
            ref={file}
            type="file"
            multiple
            accept={ACCEPT}
            className="hidden"
            onChange={(e) => {
              const files = [...(e.target.files ?? [])];
              if (files.length) upload.mutate(files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => file.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              const files = [...e.dataTransfer.files];
              if (files.length) upload.mutate(files);
            }}
            className={cn(
              "flex w-full flex-col items-center gap-2 rounded-tile border-2 border-dashed px-6 py-8 text-center transition-colors",
              drag ? "border-primary bg-primary-soft/50" : "border-border hover:border-primary/40 hover:bg-surface-2",
            )}
          >
            {upload.isPending ? <Spinner className="size-6" /> : <Upload className="size-6 text-primary" />}
            <span className="text-sm font-semibold">{t("email.drop")}</span>
            <span className="text-xs text-muted">{t("email.dropHint")}</span>
          </button>
        </div>
      </Card>

      <Card>
        <CardHeader title={t("email.library")} subtitle={t("email.libraryHint", { name: t("agents.tania.name") })} />
        {data.items.length === 0 ? (
          <EmptyState icon={<BookOpen />} title={t("email.empty")}>
            {t("email.emptyHint")}
          </EmptyState>
        ) : (
          <ul className="divide-y divide-border">
            {data.items.map((d) => (
              <li key={d.id} className={cn("flex flex-wrap items-center gap-3 px-5 py-3", !d.active && "opacity-60")}>
                {d.image_url ? (
                  <img src={d.image_url} alt="" className="size-10 shrink-0 rounded-lg border border-border bg-white object-contain" />
                ) : (
                  <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary">
                    <FileText className="size-[18px]" />
                  </span>
                )}
                <button type="button" onClick={() => setViewing(d.id)} className="min-w-0 flex-1 text-left">
                  <span className="block truncate text-sm font-semibold hover:text-primary">{d.title}</span>
                  <span className="block truncate text-xs text-muted">
                    {d.kind === "image"
                      ? t("email.picture")
                      : t("email.chars", { count: d.chars })}
                    {d.filename ? ` · ${d.filename}` : ""} · {fmtRelative(d.created_at)}
                  </span>
                </button>
                {d.kind === "image" ? (
                  <Badge tone="live">{t("email.kinds.image")}</Badge>
                ) : (
                  <Select
                    aria-label={t("email.kind")}
                    value={d.kind}
                    onChange={(e) => patch.mutate({ id: d.id, kind: e.target.value })}
                    className="h-8 w-36 text-[13px]"
                  >
                    {KINDS.map((k) => (
                      <option key={k} value={k}>
                        {t(`email.kinds.${k}`)}
                      </option>
                    ))}
                  </Select>
                )}
                <label className="flex items-center gap-1.5 text-xs text-muted">
                  <input type="checkbox" className="accent-[var(--primary)]" checked={d.active} onChange={(e) => patch.mutate({ id: d.id, active: e.target.checked })} />
                  {t("email.used")}
                </label>
                <Button
                  variant="danger-ghost"
                  size="icon"
                  aria-label={t("common.remove")}
                  onClick={() => confirm(t("email.removeConfirm", { title: d.title }), () => remove.mutateAsync(d.id))}
                >
                  <Trash2 />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {pasting && <PasteDialog kind={kind} onClose={() => setPasting(false)} />}
      {viewing != null && <DocDialog id={viewing} onClose={() => setViewing(null)} />}
    </div>
  );
}

function PasteDialog({ kind, onClose }: { kind: Exclude<Kind, "image">; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [k, setK] = useState(kind);
  const save = useMutation({
    mutationFn: () => api.post("/knowledge/paste", { title, kind: k, text }),
    onSuccess: () => {
      toast.success(t("common.saved"));
      void qc.invalidateQueries({ queryKey: ["knowledge"] });
      onClose();
    },
    onError: toastError,
  });
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t("email.paste")}
      description={t("email.pasteHint")}
      className="w-[min(94vw,42rem)]"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={save.isPending} disabled={!title.trim() || !text.trim()} onClick={() => save.mutate()}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
        <Field label={t("email.title")}>{(id) => <Input id={id} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />}</Field>
        <Field label={t("email.kind")}>
          {(id) => (
            <Select id={id} value={k} onChange={(e) => setK(e.target.value as Exclude<Kind, "image">)}>
              {KINDS.map((x) => (
                <option key={x} value={x}>
                  {t(`email.kinds.${x}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("email.text")} className="sm:col-span-2">
          {(id) => <Textarea id={id} value={text} onChange={(e) => setText(e.target.value)} className="min-h-72" />}
        </Field>
      </div>
    </Dialog>
  );
}

function DocDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["knowledge", id], queryFn: () => api.get<Doc>(`/knowledge/${id}`) });
  const [asHtml, setAsHtml] = useState(true);
  const d = q.data;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={d?.title ?? "…"} className="w-[min(94vw,52rem)]">
      {!d ? (
        <div className="grid h-40 place-items-center">
          <Spinner />
        </div>
      ) : d.image_url ? (
        <img src={d.image_url} alt={d.title} className="mx-auto max-h-[60vh] rounded-lg border border-border bg-white object-contain" />
      ) : (
        <div className="space-y-3">
          {d.html && (
            <div className="inline-flex rounded-[10px] border border-border bg-surface p-0.5">
              {[true, false].map((v) => (
                <button
                  key={String(v)}
                  type="button"
                  onClick={() => setAsHtml(v)}
                  className={cn("rounded-lg px-3 py-1 text-[13px] font-semibold", asHtml === v ? "bg-primary-soft text-primary" : "text-muted")}
                >
                  {v ? t("email.asDesigned") : t("email.asText")}
                </button>
              ))}
            </div>
          )}
          {d.html && asHtml ? (
            // an uploaded email is shown in a sandbox: no script runs, no form submits
            <iframe title={d.title} sandbox="" srcDoc={d.html} className="h-[60vh] w-full rounded-lg border border-border bg-white" />
          ) : (
            <pre className="max-h-[60vh] overflow-auto rounded-lg bg-surface-2 p-4 font-[inherit] text-sm leading-relaxed whitespace-pre-wrap">{d.text}</pre>
          )}
        </div>
      )}
    </Dialog>
  );
}

export function GuideTab({ data }: { data: KbData }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const [confirmEl, confirm] = useConfirm();
  const g = data.guide;
  const [text, setText] = useState(g?.text ?? "");
  const tania = t("agents.tania.name");
  const refresh = () => qc.invalidateQueries({ queryKey: ["knowledge"] });
  const write = useMutation({
    mutationFn: () => api.post<Guide>("/knowledge/guide/write"),
    onSuccess: () => {
      toast.success(t("email.guideWritten", { name: tania }));
      void refresh();
    },
    onError: toastError,
  });
  const save = useMutation({
    mutationFn: () => api.put<Guide>("/knowledge/guide", { text }),
    onSuccess: () => {
      toast.success(t("common.saved"));
      void refresh();
    },
    onError: toastError,
  });
  const material = data.items.filter((d) => d.kind !== "image" && d.active).length;
  return (
    <Card>
      {confirmEl}
      <CardHeader
        title={
          <span className="flex items-center gap-2.5">
            <AgentAvatar code="tania" className="size-8 text-xs" /> {t("email.guideTitle")}
          </span>
        }
        subtitle={
          g
            ? g.source === "person"
              ? t("email.guideByPerson")
              : t("email.guideByAgent", { name: tania, when: g.written_at ? fmtRelative(g.written_at) : "" })
            : t("email.guideNone", { name: tania })
        }
        action={
          <Button
            variant="outline"
            size="sm"
            loading={write.isPending}
            disabled={!material}
            onClick={() =>
              g?.source === "person" ? confirm(t("email.rewriteConfirm", { name: tania }), () => write.mutateAsync()) : write.mutate()
            }
          >
            <Sparkles /> {g ? t("email.rewrite", { name: tania }) : t("email.write", { name: tania })}
          </Button>
        }
      />
      <div className="space-y-3 p-5">
        {!material && <p className="rounded-lg bg-warning-soft px-3 py-2 text-sm text-warning">{t("email.needMaterial")}</p>}
        <Textarea value={text} onChange={(e) => setText(e.target.value)} className="min-h-[24rem] leading-relaxed" maxLength={12000} placeholder={t("email.guidePlaceholder")} />
        <p className="text-xs text-muted">{t("email.guideUse", { name: tania, writer: t("agents.sadia.name") })}</p>
        <div className="flex justify-end">
          <Button loading={save.isPending} disabled={text.trim() === (g?.text ?? "").trim()} onClick={() => save.mutate()}>
            {t("common.save")}
          </Button>
        </div>
      </div>
    </Card>
  );
}

export function LookTab({ data }: { data: KbData }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const toastError = useToastError();
  const g = data.guide;
  const [brand, setBrand] = useState(g?.brand_color || "#5b4cf0");
  const [logo, setLogo] = useState<number | null>(g?.logo_id ?? null);
  const images = data.items.filter((d) => d.image_url);
  const preview = useQuery({
    queryKey: ["knowledge-preview", brand, logo],
    queryFn: () => api.post<{ html: string; logo_public: boolean }>("/knowledge/preview", { brand_color: /^#[0-9a-f]{6}$/i.test(brand) ? brand : null, logo_id: logo }),
  });
  const save = useMutation({
    mutationFn: () => api.put("/knowledge/guide", { brand_color: brand, logo_id: logo }),
    onSuccess: () => {
      toast.success(t("common.saved"));
      void qc.invalidateQueries({ queryKey: ["knowledge"] });
    },
    onError: toastError,
  });
  return (
    <div className="grid gap-5 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <Card className="self-start">
        <CardHeader title={<span className="flex items-center gap-2"><Palette className="size-4 text-muted" /> {t("email.lookTitle")}</span>} subtitle={t("email.lookHint")} />
        <div className="space-y-4 p-5">
          <Field label={t("email.brand")}>
            {(id) => (
              <div className="flex items-center gap-2">
                <input id={id} type="color" value={/^#[0-9a-f]{6}$/i.test(brand) ? brand : "#5b4cf0"} onChange={(e) => setBrand(e.target.value)} className="size-10 cursor-pointer rounded-lg border border-border bg-surface p-1" />
                <Input value={brand} onChange={(e) => setBrand(e.target.value)} maxLength={7} className="font-mono" aria-label={t("email.brand")} />
              </div>
            )}
          </Field>
          <Field label={t("email.logo")} hint={images.length ? undefined : t("email.logoNone")}>
            {(id) => (
              <Select id={id} value={logo ?? ""} onChange={(e) => setLogo(e.target.value ? Number(e.target.value) : null)}>
                <option value="">{t("email.logoName")}</option>
                {images.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {preview.data && !preview.data.logo_public && logo != null && (
            <p className="rounded-lg bg-surface-2 px-3 py-2 text-xs text-muted">{t("email.logoLocal")}</p>
          )}
          <Button className="w-full" loading={save.isPending} onClick={() => save.mutate()} disabled={!/^#[0-9a-f]{6}$/i.test(brand)}>
            {t("common.save")}
          </Button>
        </div>
      </Card>
      <Card className="overflow-hidden">
        <CardHeader title={<span className="flex items-center gap-2"><Eye className="size-4 text-muted" /> {t("email.preview")}</span>} subtitle={t("email.previewHint")} />
        {preview.data ? (
          <iframe title={t("email.preview")} sandbox="" srcDoc={preview.data.html} className="h-[640px] w-full bg-[#f4f5f6]" />
        ) : (
          <div className="grid h-60 place-items-center">
            <Spinner />
          </div>
        )}
      </Card>
    </div>
  );
}
