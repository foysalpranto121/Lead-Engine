import { zodResolver } from "@hookform/resolvers/zod";
import { MailCheck } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { z } from "zod";

import { Button, buttonStyles } from "@/components/ui/button";
import { Field, Input, PasswordInput, Textarea } from "@/components/ui/form";
import { api } from "@/lib/api";
import { useErrorText } from "@/lib/hooks";

import { AuthLayout } from "./AuthLayout";

const schema = z
  .object({
    full_name: z.string().trim().min(2),
    email: z.email(),
    phone: z.string().trim().max(40).optional(),
    title: z.string().trim().max(120).optional(),
    password: z.string().min(8).regex(/[A-Za-z]/).regex(/\d/),
    confirm: z.string(),
    note: z.string().trim().max(1000).optional(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "mismatch" });

type Values = z.infer<typeof schema>;

export function RequestAccessPage() {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, watch, formState } = useForm<Values>({ resolver: zodResolver(schema) });
  const { errors, isSubmitting } = formState;

  const submit = handleSubmit(async ({ confirm: _confirm, ...v }) => {
    setError(null);
    try {
      await api.post(
        "/auth/register",
        { ...v, phone: v.phone || null, title: v.title || null, note: v.note || null },
        false,
      );
      setSent(true);
    } catch (e) {
      setError(errorText(e));
    }
  });

  if (sent) {
    return (
      <AuthLayout title={t("auth.pending.title")}>
        <div className="flex flex-col items-start gap-4">
          <span className="rounded-2xl bg-success-soft p-3 text-success">
            <MailCheck className="size-7" />
          </span>
          <p className="text-sm leading-relaxed text-muted">{t("auth.pending.body")}</p>
          <Link to="/login" className={buttonStyles({ variant: "outline", className: "mt-2" })}>
            {t("auth.pending.back")}
          </Link>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title={t("auth.request.title")}
      subtitle={t("auth.request.subtitle")}
      footer={
        <>
          {t("auth.request.haveAccount")}{" "}
          <Link to="/login" className="font-medium text-primary hover:underline">
            {t("auth.request.signIn")}
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field label={t("auth.request.fullName")} error={errors.full_name && t("errors.name_required")}>
          {(id) => <Input id={id} autoComplete="name" autoFocus aria-invalid={!!errors.full_name} {...register("full_name")} />}
        </Field>
        <Field label={t("auth.email")} error={errors.email && t("errors.validation")}>
          {(id) => <Input id={id} type="email" autoComplete="email" aria-invalid={!!errors.email} {...register("email")} />}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("auth.request.phone")} optional>
            {(id) => <Input id={id} type="tel" autoComplete="tel" placeholder="01XXXXXXXXX" {...register("phone")} />}
          </Field>
          <Field label={t("auth.request.jobTitle")} optional>
            {(id) => <Input id={id} autoComplete="organization-title" {...register("title")} />}
          </Field>
        </div>
        <Field label={t("auth.password")} hint={t("auth.passwordHint")} error={errors.password && t("auth.passwordHint")}>
          {(id) => (
            <PasswordInput id={id} meter autoComplete="new-password" aria-invalid={!!errors.password} value={watch("password") ?? ""} {...register("password")} />
          )}
        </Field>
        <Field label={t("auth.confirmPassword")} error={errors.confirm && t("auth.mismatch")}>
          {(id) => <PasswordInput id={id} autoComplete="new-password" aria-invalid={!!errors.confirm} value={watch("confirm") ?? ""} {...register("confirm")} />}
        </Field>
        <Field label={t("auth.request.note")} optional>
          {(id) => <Textarea id={id} rows={3} placeholder={t("auth.request.notePlaceholder")} {...register("note")} />}
        </Field>
        {error && (
          <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>
          {t("auth.request.submit")}
        </Button>
      </form>
    </AuthLayout>
  );
}
