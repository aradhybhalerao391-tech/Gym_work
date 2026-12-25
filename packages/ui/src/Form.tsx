import * as React from "react";
import { Search, Upload, X } from "lucide-react";

export interface FieldProps {
  label: string;
  htmlFor: string;
  hint?: string;
  error?: string;
  required?: boolean;
  children: React.ReactNode;
  className?: string;
}

export function Field({ label, htmlFor, hint, error, required, children, className = "" }: FieldProps) {
  const hintId = hint ? `${htmlFor}-hint` : undefined;
  const errId = error ? `${htmlFor}-error` : undefined;
  return (
    <div className={`flex flex-col gap-1.5 ${className}`}>
      <label htmlFor={htmlFor} className="text-[12px] font-medium text-[var(--rg-ivory-dim)]">
        {label}
        {required ? <span className="ml-1 text-[var(--rg-gold)]" aria-hidden="true">*</span> : null}
      </label>
      {children}
      {hint && !error ? (
        <p id={hintId} className="text-[11.5px] leading-relaxed text-[var(--rg-stone-dim)]">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errId} role="alert" className="text-[11.5px] text-[var(--rg-danger)]">
          {error}
        </p>
      ) : null}
    </div>
  );
}

const INPUT_BASE =
  "w-full rounded-[var(--rg-radius-sm)] bg-[var(--rg-surface-inset)] border border-[var(--rg-border)] px-3 py-2 text-[13.5px] text-[var(--rg-ivory)] placeholder:text-[var(--rg-stone-dim)] transition-[border-color,box-shadow] focus:border-[var(--rg-border-gold)] focus:ring-2 focus:ring-[rgba(229,185,79,0.1)] disabled:opacity-55 disabled:cursor-not-allowed";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(function Input(
  { className = "", ...rest },
  ref,
) {
  return <input ref={ref} className={`h-10 ${INPUT_BASE} ${className}`} {...rest} />;
});

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(function Textarea({ className = "", rows = 4, ...rest }, ref) {
  return <textarea ref={ref} rows={rows} className={`${INPUT_BASE} py-2.5 leading-relaxed ${className}`} {...rest} />;
});

export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(function Select(
  { className = "", children, ...rest },
  ref,
) {
  return (
    <select ref={ref} className={`h-10 ${INPUT_BASE} ${className}`} {...rest}>
      {children}
    </select>
  );
});

export interface SwitchProps {
  id?: string;
  checked: boolean;
  onCheckedChange: (next: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
}

export function Switch({ id, checked, onCheckedChange, label, description, disabled }: SwitchProps) {
  const autoId = React.useId();
  const controlId = id ?? autoId;
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="flex flex-col">
        <label htmlFor={controlId} className="cursor-pointer text-[13.5px] font-medium text-[var(--rg-ivory)]">
          {label}
        </label>
        {description ? <span className="mt-0.5 text-[12px] text-[var(--rg-stone)]">{description}</span> : null}
      </div>
      <button
        id={controlId}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onCheckedChange(!checked)}
        className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors disabled:opacity-50 ${
          checked
            ? "border-[var(--rg-gold)] bg-[var(--rg-gold)]"
            : "border-[var(--rg-border-strong)] bg-[var(--rg-surface-inset)]"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 rounded-full transition-transform ${
            checked ? "translate-x-6 bg-[var(--rg-midnight)]" : "translate-x-1 bg-[var(--rg-stone-dim)]"
          }`}
        />
      </button>
    </div>
  );
}

export interface PhoneInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type" | "value" | "onChange"> {
  value: string;
  onChange: (value: string) => void;
}

export function PhoneInput({ value, onChange, className = "", ...rest }: PhoneInputProps) {
  return (
    <div
      className={`flex h-10 items-center rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] transition-[border-color,box-shadow] focus-within:border-[var(--rg-border-gold)] focus-within:ring-2 focus-within:ring-[rgba(229,185,79,0.1)] ${className}`}
    >
      <span className="select-none border-r border-[var(--rg-border)] px-3 text-[12.5px] font-medium text-[var(--rg-stone)]">
        +91
      </span>
      <input
        type="tel"
        inputMode="numeric"
        autoComplete="tel-national"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="98765 43210"
        className="h-full flex-1 bg-transparent px-3 text-[13.5px] text-[var(--rg-ivory)] placeholder:text-[var(--rg-stone-dim)] focus:outline-none rg-tnum"
        {...rest}
      />
    </div>
  );
}

export interface OTPInputProps {
  value: string;
  onChange: (val: string) => void;
  length?: number;
  disabled?: boolean;
  onComplete?: (code: string) => void;
  label?: string;
}

export function OTPInput({
  value,
  onChange,
  length = 6,
  disabled = false,
  onComplete,
  label = "6-digit verification code",
}: OTPInputProps) {
  const refs = React.useRef<Array<HTMLInputElement | null>>([]);
  const digits = Array.from({ length }, (_, idx) => value[idx] ?? "");

  const update = (nextChars: string[]) => {
    const joined = nextChars.join("").slice(0, length);
    onChange(joined);
    if (joined.length === length && /^\d+$/.test(joined)) {
      onComplete?.(joined);
    }
  };

  return (
    <div role="group" aria-label={label} className="flex items-center gap-2">
      {digits.map((ch, idx) => (
        <input
          key={idx}
          ref={(el) => {
            refs.current[idx] = el;
          }}
          type="text"
          inputMode="numeric"
          autoComplete={idx === 0 ? "one-time-code" : "off"}
          aria-label={`Digit ${idx + 1} of ${length}`}
          maxLength={1}
          disabled={disabled}
          value={ch}
          onChange={(e) => {
            const clean = e.target.value.replace(/\D/g, "");
            if (!clean) {
              const next = [...digits];
              next[idx] = "";
              update(next);
              return;
            }
            if (clean.length > 1) {
              const pasted = clean.slice(0, length).split("");
              const next = Array.from({ length }, (_, i) => pasted[i] ?? "");
              update(next);
              refs.current[Math.min(pasted.length - 1, length - 1)]?.focus();
              return;
            }
            const next = [...digits];
            next[idx] = clean;
            update(next);
            if (idx < length - 1) refs.current[idx + 1]?.focus();
          }}
          onKeyDown={(e) => {
            if (e.key === "Backspace" && !digits[idx] && idx > 0) {
              refs.current[idx - 1]?.focus();
            } else if (e.key === "ArrowLeft" && idx > 0) {
              refs.current[idx - 1]?.focus();
            } else if (e.key === "ArrowRight" && idx < length - 1) {
              refs.current[idx + 1]?.focus();
            }
          }}
          onPaste={(e) => {
            const pasted = e.clipboardData.getData("text").replace(/\D/g, "").slice(0, length);
            if (pasted) {
              e.preventDefault();
              const next = Array.from({ length }, (_, i) => pasted[i] ?? "");
              update(next);
              refs.current[Math.min(pasted.length - 1, length - 1)]?.focus();
            }
          }}
          className="h-13 w-11 rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] text-center text-[20px] font-semibold text-[var(--rg-ivory)] rg-mono rg-tnum transition-colors focus:border-[var(--rg-gold)] focus:ring-2 focus:ring-[rgba(229,185,79,0.12)] disabled:opacity-50"
        />
      ))}
    </div>
  );
}

export interface SearchInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "onChange"> {
  value: string;
  onChange: (value: string) => void;
  onClear?: () => void;
}

export const SearchInput = React.forwardRef<HTMLInputElement, SearchInputProps>(function SearchInput(
  { value, onChange, onClear, className = "", placeholder = "Search…", ...rest },
  ref,
) {
  return (
    <div className={`relative flex items-center ${className}`}>
      <Search className="pointer-events-none absolute left-3 h-3.5 w-3.5 text-[var(--rg-stone-dim)]" aria-hidden="true" />
      <input
        ref={ref}
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="h-10 w-full rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] pl-9 pr-8 text-[13px] text-[var(--rg-ivory)] placeholder:text-[var(--rg-stone-dim)] transition-[border-color,box-shadow] focus:border-[var(--rg-border-gold)] focus:ring-2 focus:ring-[rgba(229,185,79,0.1)]"
        {...rest}
      />
      {value ? (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => {
            onChange("");
            onClear?.();
          }}
          className="absolute right-2 cursor-pointer p-1 text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
});

export interface FileDropzoneProps {
  id: string;
  accept: string;
  maxSizeLabel: string;
  onFileSelect: (file: File) => void;
  disabled?: boolean;
  selectedName?: string | null;
  error?: string | null;
}

export function FileDropzone({
  id,
  accept,
  maxSizeLabel,
  onFileSelect,
  disabled,
  selectedName,
  error,
}: FileDropzoneProps) {
  return (
    <div>
      <label
        htmlFor={id}
        className={`flex flex-col items-center justify-center gap-1.5 rounded-[var(--rg-radius-md)] border border-dashed px-4 py-6 text-center transition-colors ${
          disabled
            ? "cursor-not-allowed border-[var(--rg-border)] opacity-50"
            : "cursor-pointer border-[var(--rg-border-strong)] bg-[var(--rg-surface-inset)] hover:border-[var(--rg-border-gold)] hover:bg-[var(--rg-gold-wash)]"
        }`}
      >
        <Upload className="h-5 w-5 text-[var(--rg-gold)]" aria-hidden="true" />
        <span className="text-[13px] font-medium text-[var(--rg-ivory)]">
          {selectedName ? selectedName : "Choose a file to upload"}
        </span>
        <span className="text-[11.5px] text-[var(--rg-stone-dim)]">
          Accepted: {accept} · Max {maxSizeLabel}
        </span>
        <input
          id={id}
          type="file"
          accept={accept}
          disabled={disabled}
          className="sr-only"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) onFileSelect(file);
          }}
        />
      </label>
      {error ? (
        <p role="alert" className="mt-1.5 text-[11.5px] text-[var(--rg-danger)]">
          {error}
        </p>
      ) : null}
    </div>
  );
}
