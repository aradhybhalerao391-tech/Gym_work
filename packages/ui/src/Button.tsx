import * as React from "react";
import { Loader2 } from "lucide-react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "quiet";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  loadingLabel?: string;
  disabledReason?: string;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--rg-gold)] text-[var(--rg-midnight)] border border-[var(--rg-gold)] hover:bg-[var(--rg-gold-hover)] hover:border-[var(--rg-gold-hover)] font-bold shadow-[0_1px_0_rgba(255,255,255,0.28)_inset]",
  secondary:
    "bg-transparent text-[var(--rg-gold)] border border-[var(--rg-border-gold)] hover:bg-[var(--rg-gold-wash)] hover:border-[var(--rg-gold)] font-semibold",
  ghost:
    "bg-transparent text-[var(--rg-ivory)] border border-transparent hover:bg-[rgba(245,240,230,0.055)] font-medium",
  danger:
    "bg-[rgba(226,124,124,0.07)] text-[var(--rg-danger)] border border-[rgba(226,124,124,0.36)] hover:bg-[rgba(226,124,124,0.14)] hover:border-[var(--rg-danger)] font-semibold",
  quiet:
    "bg-transparent text-[var(--rg-stone)] border border-[var(--rg-border)] hover:text-[var(--rg-ivory)] hover:border-[var(--rg-border-strong)] hover:bg-[rgba(245,240,230,0.03)] font-medium",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-9 px-3.5 text-[12.5px] rounded-[var(--rg-radius-sm)]",
  md: "h-10 px-4 text-[13.5px] rounded-[var(--rg-radius-sm)]",
  lg: "h-12 px-6 text-[14px] rounded-[var(--rg-radius-sm)]",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = "primary",
    size = "md",
    loading = false,
    loadingLabel,
    disabled,
    disabledReason,
    title,
    children,
    className = "",
    type = "button",
    ...rest
  },
  ref,
) {
  const isDisabled = Boolean(disabled || loading);
  return (
    <button
      ref={ref}
      type={type}
      disabled={isDisabled}
      aria-busy={loading || undefined}
      title={isDisabled && disabledReason ? disabledReason : title}
      className={`inline-flex items-center justify-center gap-2 whitespace-nowrap tracking-[0.005em] transition-all duration-150 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer select-none active:translate-y-px ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...rest}
    >
      {loading ? (
        <>
          <Loader2 className="h-4 w-4 animate-spin shrink-0" aria-hidden="true" />
          <span>{loadingLabel ?? children}</span>
        </>
      ) : (
        children
      )}
    </button>
  );
});

export interface IconButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  variant?: ButtonVariant;
}

export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, variant = "ghost", className = "", type = "button", children, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={rest.title ?? label}
      className={`inline-flex items-center justify-center h-9 w-9 rounded-[var(--rg-radius-sm)] transition-colors duration-150 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer ${VARIANT_CLASSES[variant]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
});
