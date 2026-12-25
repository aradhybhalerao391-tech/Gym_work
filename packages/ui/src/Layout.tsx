import * as React from "react";
import { AlertCircle, Check, Copy, Info, ShieldAlert } from "lucide-react";
import { Button } from "./Button";

export interface PanelProps {
  title?: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  footer?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  padded?: boolean;
}

export function Panel({
  title,
  description,
  actions,
  footer,
  children,
  className = "",
  padded = true,
}: PanelProps) {
  return (
    <section
      className={`relative rounded-[var(--rg-radius-lg)] bg-[var(--rg-surface-raised)] border border-[var(--rg-border)] shadow-[var(--rg-shadow-panel)] ${className}`}
    >
      {title || description || actions ? (
        <header className="flex flex-wrap items-start justify-between gap-4 px-5 py-4 border-b border-[var(--rg-border)]">
          <div className="min-w-0">
            {title ? (
              <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-[var(--rg-ivory)]">{title}</h2>
            ) : null}
            {description ? (
              <p className="mt-1 text-[12.5px] leading-relaxed text-[var(--rg-stone)]">{description}</p>
            ) : null}
          </div>
          {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
        </header>
      ) : null}
      <div className={padded ? "p-5" : ""}>{children}</div>
      {footer ? (
        <footer className="px-5 py-3.5 border-t border-[var(--rg-border)] text-[12.5px] text-[var(--rg-stone)]">
          {footer}
        </footer>
      ) : null}
    </section>
  );
}

export interface SectionHeaderProps {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
  className?: string;
}

export function SectionHeader({ eyebrow, title, description, actions, className = "" }: SectionHeaderProps) {
  return (
    <div className={`flex flex-wrap items-end justify-between gap-x-6 gap-y-4 ${className}`}>
      <div className="min-w-0">
        {eyebrow ? (
          <div className="mb-3 flex items-center gap-2.5">
            <span className="h-px w-6 bg-[var(--rg-gold)]" aria-hidden="true" />
            <p className="rg-eyebrow text-[var(--rg-gold)]">{eyebrow}</p>
          </div>
        ) : null}
        <h1 className="rg-display text-[32px] sm:text-[36px] lg:text-[40px] leading-[1.03] text-[var(--rg-ivory)]">
          {title}
        </h1>
        {description ? (
          <p className="mt-2.5 max-w-[74ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2.5">{actions}</div> : null}
    </div>
  );
}

export function Rule({ className = "" }: { className?: string }) {
  return <hr className={`rg-hairline ${className}`} />;
}

export interface StatProps {
  label: string;
  value: React.ReactNode;
  context?: React.ReactNode;
  accent?: "default" | "gold" | "success" | "warning" | "danger";
  icon?: React.ReactNode;
  className?: string;
}

export function Stat({ label, value, context, accent = "default", icon, className = "" }: StatProps) {
  const valColor =
    accent === "gold"
      ? "text-[var(--rg-gold)]"
      : accent === "success"
        ? "text-[var(--rg-success)]"
        : accent === "warning"
          ? "text-[var(--rg-warning)]"
          : accent === "danger"
            ? "text-[var(--rg-danger)]"
            : "text-[var(--rg-ivory)]";

  return (
    <div
      className={`relative rounded-[var(--rg-radius-md)] bg-[var(--rg-surface-raised)] border border-[var(--rg-border)] px-4 py-3.5 transition-colors duration-200 hover:border-[var(--rg-border-strong)] ${className}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="rg-eyebrow text-[9.5px] tracking-[0.18em] text-[var(--rg-stone-dim)]">{label}</div>
        {icon ? (
          <span
            className={`-mt-0.5 shrink-0 ${
              accent === "gold"
                ? "text-[var(--rg-gold)]"
                : accent === "success"
                  ? "text-[var(--rg-success)]"
                  : accent === "warning"
                    ? "text-[var(--rg-warning)]"
                    : accent === "danger"
                      ? "text-[var(--rg-danger)]"
                      : "text-[var(--rg-stone-dim)]"
            }`}
            aria-hidden="true"
          >
            {icon}
          </span>
        ) : null}
      </div>
      <div className={`mt-2 rg-numeric text-[36px] leading-none ${valColor}`}>{value}</div>
      {context ? <div className="mt-2 text-[11.5px] leading-snug text-[var(--rg-stone)]">{context}</div> : null}
    </div>
  );
}

export function Numeral({
  value,
  unit,
  size = "lg",
  className = "",
}: {
  value: React.ReactNode;
  unit?: string;
  size?: "md" | "lg" | "xl";
  className?: string;
}) {
  const textClass = size === "xl" ? "text-[84px]" : size === "md" ? "text-[44px]" : "text-[64px]";
  return (
    <span className={`inline-flex items-baseline gap-2.5 ${className}`}>
      <span className={`rg-numeric rg-tnum text-[var(--rg-ivory)] ${textClass}`}>{value}</span>
      {unit ? <span className="rg-eyebrow text-[10px] text-[var(--rg-stone)]">{unit}</span> : null}
    </span>
  );
}

export function KeyValueList({
  items,
  className = "",
}: {
  items: Array<{ label: string; value: React.ReactNode }>;
  className?: string;
}) {
  return (
    <dl className={`divide-y divide-[var(--rg-border)] ${className}`}>
      {items.map((item) => (
        <div key={item.label} className="flex items-center justify-between gap-4 py-2.5 text-[13px]">
          <dt className="text-[var(--rg-stone)]">{item.label}</dt>
          <dd className="text-right font-medium text-[var(--rg-ivory)] rg-tnum">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div aria-hidden="true" className={`rg-skeleton rounded-[var(--rg-radius-sm)] ${className}`} />;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className = "",
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-[var(--rg-radius-lg)] border border-dashed border-[var(--rg-border-strong)] bg-[var(--rg-surface-raised)]/60 px-6 py-12 text-center ${className}`}
    >
      {icon ? (
        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full border border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)] text-[var(--rg-gold)]">
          {icon}
        </div>
      ) : null}
      <h3 className="rg-display text-[24px] leading-tight text-[var(--rg-ivory)]">{title}</h3>
      <p className="mx-auto mt-2 max-w-[52ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">{description}</p>
      {action ? <div className="mt-5 flex justify-center">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  requestId,
  onRetry,
  className = "",
}: {
  title?: string;
  message: string;
  requestId?: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={`rounded-[var(--rg-radius-lg)] border border-[rgba(226,124,124,0.32)] bg-[rgba(226,124,124,0.06)] px-5 py-4 ${className}`}
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="h-5 w-5 text-[var(--rg-danger)] shrink-0 mt-0.5" aria-hidden="true" />
        <div className="flex-1 min-w-0">
          <h3 className="text-[14px] font-semibold text-[var(--rg-ivory)]">{title}</h3>
          <p className="mt-1 text-[13px] leading-relaxed text-[var(--rg-ivory-dim)]">{message}</p>
          {requestId && requestId !== "-" ? (
            <p className="mt-1.5 text-[11px] rg-mono text-[var(--rg-stone-dim)]">Request ID: {requestId}</p>
          ) : null}
          {onRetry ? (
            <div className="mt-3">
              <Button size="sm" variant="secondary" onClick={onRetry}>
                Retry
              </Button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function UnavailableState({
  title,
  description,
  className = "",
}: {
  title: string;
  description: string;
  className?: string;
}) {
  return (
    <div
      className={`rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-5 py-5 ${className}`}
    >
      <div className="flex items-start gap-3">
        <Info className="h-5 w-5 text-[var(--rg-stone)] shrink-0 mt-0.5" aria-hidden="true" />
        <div>
          <h3 className="text-[14px] font-semibold text-[var(--rg-ivory)]">{title}</h3>
          <p className="mt-1 max-w-[64ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">{description}</p>
        </div>
      </div>
    </div>
  );
}

export function InlineAlert({
  tone = "info",
  title,
  children,
  className = "",
}: {
  tone?: "info" | "success" | "warning" | "danger";
  title?: string;
  children: React.ReactNode;
  className?: string;
}) {
  const styles = {
    info: "border-[rgba(147,179,212,0.3)] bg-[rgba(147,179,212,0.06)]",
    success: "border-[rgba(140,184,154,0.3)] bg-[rgba(140,184,154,0.06)]",
    warning: "border-[rgba(228,168,87,0.32)] bg-[rgba(228,168,87,0.06)]",
    danger: "border-[rgba(226,124,124,0.32)] bg-[rgba(226,124,124,0.06)]",
  }[tone];
  const marker = {
    info: "bg-[var(--rg-info)]",
    success: "bg-[var(--rg-success)]",
    warning: "bg-[var(--rg-warning)]",
    danger: "bg-[var(--rg-danger)]",
  }[tone];

  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={`relative overflow-hidden rounded-[var(--rg-radius-md)] border px-4 py-3 text-[13px] ${styles} ${className}`}
    >
      <span className={`absolute inset-y-0 left-0 w-[2px] ${marker}`} aria-hidden="true" />
      {title ? <div className="mb-0.5 font-semibold text-[var(--rg-ivory)]">{title}</div> : null}
      <div className="leading-relaxed text-[var(--rg-ivory-dim)]">{children}</div>
    </div>
  );
}

export function Banner({
  title,
  message,
  severity = "CRITICAL",
}: {
  title: string;
  message: string;
  severity?: "INFO" | "WARNING" | "CRITICAL";
}) {
  const bg =
    severity === "CRITICAL"
      ? "bg-[var(--rg-crimson)] border-[rgba(245,240,230,0.2)]"
      : severity === "WARNING"
        ? "bg-[rgba(228,168,87,0.12)] border-[rgba(228,168,87,0.4)]"
        : "bg-[rgba(147,179,212,0.1)] border-[rgba(147,179,212,0.35)]";
  return (
    <div role="region" aria-label={title} className={`rounded-[var(--rg-radius-md)] border px-4 py-3 text-[var(--rg-ivory)] ${bg}`}>
      <div className="flex items-start gap-2.5">
        <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" aria-hidden="true" />
        <div className="text-[13px]">
          <span className="font-semibold">{title}: </span>
          <span>{message}</span>
        </div>
      </div>
    </div>
  );
}

export function CopyButton({ value, label = "Copy" }: { value: string; label?: string }) {
  const [copied, setCopied] = React.useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be blocked; ignore silently
    }
  };

  return (
    <Button size="sm" variant="quiet" onClick={handleCopy} aria-live="polite">
      {copied ? <Check className="h-3.5 w-3.5 text-[var(--rg-success)]" aria-hidden="true" /> : <Copy className="h-3.5 w-3.5" aria-hidden="true" />}
      <span>{copied ? "Copied" : label}</span>
    </Button>
  );
}

export function ProgressBar({ value, max = 100, label }: { value: number; max?: number; label?: string }) {
  const pct = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuenow={Math.round(value)}
        aria-valuemin={0}
        aria-valuemax={max}
        className="h-[5px] w-full overflow-hidden rounded-full bg-[var(--rg-surface-inset)] border border-[var(--rg-border)]"
      >
        <div
          className="h-full rounded-full bg-gradient-to-r from-[var(--rg-royal-gold)] to-[var(--rg-gold)] transition-all duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
