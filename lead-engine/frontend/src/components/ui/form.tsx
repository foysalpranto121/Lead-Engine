import { Eye, EyeOff } from "lucide-react";
import { useId, useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

const control =
  "w-full rounded-control border border-border-strong bg-surface px-3.5 text-[14px] text-text shadow-[0_1px_2px_rgb(15_23_42/0.04)] placeholder:text-muted/70 transition-[border-color,box-shadow] hover:border-primary/35 focus:border-primary focus:outline-none focus:ring-4 focus:ring-[var(--ring)] disabled:opacity-60 aria-[invalid=true]:border-danger";

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(control, "h-10", className)} {...props} />;
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(control, "min-h-24 py-2 leading-relaxed", className)} {...props} />;
}

export function Select({ className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(control, "h-10 cursor-pointer pr-8", className)} {...props}>
      {children}
    </select>
  );
}

interface FieldProps {
  label: ReactNode;
  error?: string;
  hint?: ReactNode;
  optional?: boolean;
  className?: string;
  children: (id: string) => ReactNode;
}

/** Label + control + hint/error, wired with ids for screen readers. */
export function Field({ label, error, hint, optional, className, children }: FieldProps) {
  const id = useId();
  const { t } = useTranslation();
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={id} className="flex items-baseline gap-2 text-[13px] font-semibold text-text">
        {label}
        {optional && <span className="text-xs font-normal text-muted">({t("common.optional")})</span>}
      </label>
      {children(id)}
      {error ? (
        <p role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : hint ? (
        <p className="text-xs text-muted">{hint}</p>
      ) : null}
    </div>
  );
}

export function passwordScore(pw: string): 0 | 1 | 2 | 3 {
  let score = 0;
  if (pw.length >= 8) score++;
  if (pw.length >= 12) score++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw) && /\d/.test(pw)) score++;
  if (/[^A-Za-z0-9]/.test(pw)) score++;
  return Math.min(3, Math.max(0, score - 1)) as 0 | 1 | 2 | 3;
}

interface PasswordInputProps extends InputHTMLAttributes<HTMLInputElement> {
  meter?: boolean;
  value?: string;
}

export function PasswordInput({ meter, className, value, ...props }: PasswordInputProps) {
  const [show, setShow] = useState(false);
  const { t } = useTranslation();
  const score = passwordScore(value ?? "");
  const labels = ["weak", "fair", "good", "strong"] as const;
  const colors = ["bg-danger", "bg-warning", "bg-live", "bg-success"];
  return (
    <div className="space-y-1.5">
      <div className="relative">
        <Input type={show ? "text" : "password"} className={cn("pr-10", className)} value={value} {...props} />
        <button
          type="button"
          onClick={() => setShow((s) => !s)}
          className="absolute inset-y-0 right-0 grid w-10 place-items-center text-muted hover:text-text"
          aria-label={show ? t("common.hide") : t("common.show")}
        >
          {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </button>
      </div>
      {meter && value ? (
        <div className="flex items-center gap-2">
          <div className="flex flex-1 gap-1">
            {[0, 1, 2, 3].map((i) => (
              <span key={i} className={cn("h-1 flex-1 rounded-full", i <= score ? colors[score] : "bg-border")} />
            ))}
          </div>
          <span className="text-xs text-muted">{t(`auth.strength.${labels[score]}`)}</span>
        </div>
      ) : null}
    </div>
  );
}
