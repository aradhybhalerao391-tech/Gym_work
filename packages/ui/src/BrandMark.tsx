import * as React from "react";

export interface BrandMarkProps {
  size?: "sm" | "md" | "lg";
  subtitle?: string;
  showWordmark?: boolean;
  logoSrc?: string;
  className?: string;
}

export function BrandMark({
  size = "md",
  subtitle,
  showWordmark = true,
  logoSrc = "/brand/logo.jpeg",
  className = "",
}: BrandMarkProps) {
  const px = size === "sm" ? 34 : size === "lg" ? 60 : 42;
  const titleSize = size === "sm" ? "text-[19px]" : size === "lg" ? "text-[32px]" : "text-[24px]";

  return (
    <span className={`inline-flex items-center gap-3 ${className}`}>
      <img
        src={logoSrc}
        alt="ROYAL GYM lion crest"
        width={px}
        height={px}
        className="rounded-full object-cover shrink-0 ring-1 ring-[rgba(245,240,230,0.16)]"
        style={{ width: px, height: px }}
      />
      {showWordmark && (
        <span className="flex flex-col leading-none">
          <span className={`rg-numeric tracking-[0.12em] text-[var(--rg-ivory)] ${titleSize}`}>
            ROYAL <span className="text-[var(--rg-gold)]">GYM</span>
          </span>
          {subtitle ? (
            <span className="mt-[5px] text-[9px] font-semibold uppercase tracking-[0.26em] text-[var(--rg-stone)]">
              {subtitle}
            </span>
          ) : null}
        </span>
      )}
    </span>
  );
}
