import * as React from "react";
import { Bot, BookOpen, Quote as QuoteIcon } from "lucide-react";

export function QuoteCard({
  text,
  author,
  source,
  language,
}: {
  text: string;
  author?: string | null;
  source?: string | null;
  language?: string;
}) {
  const htmlLang = language === "HI" ? "hi" : language === "MR" ? "mr" : "en";
  return (
    <figure className="rg-grain relative overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-6">
      <div className="pointer-events-none absolute -right-3 -top-6 select-none font-serif text-[120px] leading-none text-[var(--rg-gold)]/12" aria-hidden="true">
        &ldquo;
      </div>
      <div className="relative flex items-center gap-2 text-[var(--rg-gold)]">
        <QuoteIcon className="h-3.5 w-3.5" aria-hidden="true" />
        <span className="rg-eyebrow text-[9.5px]">Today&apos;s standard</span>
      </div>
      <blockquote
        lang={htmlLang}
        className="rg-display relative mt-4 text-[24px] leading-[1.24] text-[var(--rg-ivory)]"
      >
        &ldquo;{text}&rdquo;
      </blockquote>
      {author || source ? (
        <figcaption className="relative mt-4 flex items-center gap-2 text-[11px] uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
          <span className="h-px w-5 bg-[var(--rg-gold)]/60" aria-hidden="true" />
          {[author, source].filter(Boolean).join(" · ")}
        </figcaption>
      ) : null}
    </figure>
  );
}

export function AssistantMessage({
  role,
  content,
  citations,
  timestamp,
}: {
  role: "USER" | "ASSISTANT";
  content: string;
  citations?: Array<{ title?: string; slug?: string }>;
  timestamp?: string | null;
}) {
  const isAssistant = role === "ASSISTANT";
  return (
    <div className={`flex flex-col ${isAssistant ? "items-start" : "items-end"}`}>
      <div
        className={`max-w-[82%] rounded-[var(--rg-radius-lg)] px-4 py-3 text-[13.5px] leading-relaxed ${
          isAssistant
            ? "rounded-tl-[3px] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] text-[var(--rg-ivory-dim)]"
            : "rounded-tr-[3px] border border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)] text-[var(--rg-ivory)]"
        }`}
      >
        {isAssistant ? (
          <div className="mb-2 flex items-center gap-1.5 text-[var(--rg-gold)]">
            <Bot className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="rg-eyebrow text-[9px]">Automated assistant</span>
          </div>
        ) : null}
        <div className="whitespace-pre-wrap">{content}</div>
        {isAssistant && citations && citations.length > 0 ? (
          <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-[var(--rg-border)] pt-2.5">
            <BookOpen className="h-3.5 w-3.5 text-[var(--rg-stone-dim)]" aria-hidden="true" />
            {citations.map((c, idx) => (
              <span
                key={`${c.slug ?? c.title ?? idx}`}
                className="rounded-[3px] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-2 py-0.5 text-[10.5px] text-[var(--rg-stone)]"
              >
                {c.title ?? c.slug}
              </span>
            ))}
          </div>
        ) : null}
      </div>
      {timestamp ? <span className="mt-1 text-[10.5px] text-[var(--rg-stone-dim)]">{timestamp}</span> : null}
    </div>
  );
}
