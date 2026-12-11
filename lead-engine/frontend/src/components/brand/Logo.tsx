import { cn } from "@/lib/utils";

/** The Engine-hex mark (brand/logo-mark.svg). Colours follow the theme via currentColor + CSS vars. */
export function LogoMark({ size = 32, mono = false, className }: { size?: number; mono?: boolean; className?: string }) {
  const main = mono ? "currentColor" : "var(--primary)";
  const spark = mono ? "currentColor" : "var(--live)";
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className} role="img" aria-label="LEAD ENGINE">
      <path
        fill="none"
        stroke={main}
        strokeWidth="4.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        d="M48.2,15.4 L54.5,19 L54.5,45 L32,58 L9.5,45 L9.5,19 L32,6 L38.7,9.9"
      />
      <g fill={main}>
        <rect x="19" y="21" width="4.6" height="22" rx="1" />
        <rect x="19" y="38.4" width="26.5" height="4.6" rx="1" />
        <rect x="30" y="21" width="4.6" height="22" rx="1" />
        <rect x="30" y="21" width="15.5" height="4.6" rx="1" />
        <rect x="30" y="29.7" width="12" height="4.6" rx="1" />
      </g>
      <path fill={spark} d="M45,4.1 Q45,9.6 50.5,9.6 Q45,9.6 45,15.1 Q45,9.6 39.5,9.6 Q45,9.6 45,4.1Z" />
    </svg>
  );
}

export function Logo({ size = 30, className }: { size?: number; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark size={size} />
      <span className="font-display text-[15px] tracking-[0.06em] whitespace-nowrap" style={{ fontSize: size * 0.5 }}>
        <span className="font-bold">LEAD</span> <span className="font-normal text-primary">ENGINE</span>
      </span>
    </span>
  );
}
