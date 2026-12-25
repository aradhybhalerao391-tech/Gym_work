import * as React from "react";
import { X } from "lucide-react";
import { Button, IconButton } from "./Button";

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  maxWidthClass?: string;
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  maxWidthClass = "max-w-lg",
}: DialogProps) {
  const titleId = React.useId();
  const descId = React.useId();
  const panelRef = React.useRef<HTMLDivElement | null>(null);
  const openerRef = React.useRef<HTMLElement | null>(null);

  React.useEffect(() => {
    if (!open) return;
    openerRef.current = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      openerRef.current?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="rg-animate-overlay fixed inset-0 z-50 flex items-center justify-center bg-[var(--rg-overlay)] p-4 backdrop-blur-[2px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descId : undefined}
        tabIndex={-1}
        className={`rg-animate-panel relative w-full ${maxWidthClass} overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border-strong)] bg-[var(--rg-surface-elevated)] shadow-[var(--rg-shadow-overlay)]`}
      >
        <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-[var(--rg-gold)]/80 via-[var(--rg-gold)]/25 to-transparent" aria-hidden="true" />
        <div className="flex items-start justify-between gap-4 border-b border-[var(--rg-border)] px-5 py-4">
          <div>
            <h2 id={titleId} className="rg-display text-[25px] leading-tight text-[var(--rg-ivory)]">
              {title}
            </h2>
            {description ? (
              <p id={descId} className="mt-1.5 text-[12.5px] leading-relaxed text-[var(--rg-stone)]">
                {description}
              </p>
            ) : null}
          </div>
          <IconButton label="Close dialog" onClick={onClose}>
            <X className="h-4 w-4" aria-hidden="true" />
          </IconButton>
        </div>
        <div className="max-h-[75vh] overflow-y-auto p-5">{children}</div>
        {footer ? (
          <div className="flex items-center justify-end gap-2.5 border-t border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-5 py-3.5">
            {footer}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  consequence,
  confirmLabel = "Confirm",
  danger = false,
  loading = false,
  children,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  consequence: string;
  confirmLabel?: string;
  danger?: boolean;
  loading?: boolean;
  children?: React.ReactNode;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      description={consequence}
      footer={
        <>
          <Button variant="quiet" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      {children ?? <p className="text-[13px] text-[var(--rg-stone)]">Please review this action before confirming.</p>}
    </Dialog>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  description,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="rg-animate-overlay fixed inset-0 z-50 flex justify-end bg-[var(--rg-overlay)] backdrop-blur-[2px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="rg-animate-drawer relative flex h-full w-full max-w-xl flex-col border-l border-[var(--rg-border-strong)] bg-[var(--rg-surface-raised)] shadow-[var(--rg-shadow-overlay)]"
      >
        <div className="pointer-events-none absolute inset-y-0 left-0 w-px bg-gradient-to-b from-[var(--rg-gold)]/70 via-transparent to-transparent" aria-hidden="true" />
        <header className="flex items-start justify-between gap-4 border-b border-[var(--rg-border)] px-5 py-4">
          <div>
            <h2 className="rg-display text-[26px] leading-tight text-[var(--rg-ivory)]">{title}</h2>
            {description ? <p className="mt-1 text-[12.5px] text-[var(--rg-stone)]">{description}</p> : null}
          </div>
          <IconButton label="Close drawer" onClick={onClose}>
            <X className="h-4 w-4" aria-hidden="true" />
          </IconButton>
        </header>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </aside>
    </div>
  );
}

export interface ToastMessage {
  id: string;
  title: string;
  tone?: "info" | "success" | "danger";
}

const ToastContext = React.createContext<{ push: (title: string, tone?: ToastMessage["tone"]) => void }>({
  push: () => undefined,
});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = React.useState<ToastMessage[]>([]);

  const push = React.useCallback((title: string, tone: ToastMessage["tone"] = "info") => {
    const id = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    setItems((prev) => [...prev, { id, title, tone }]);
    window.setTimeout(() => {
      setItems((prev) => prev.filter((item) => item.id !== id));
    }, 4200);
  }, []);

  return (
    <ToastContext.Provider value={{ push }}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed bottom-5 right-5 z-50 flex max-w-sm flex-col gap-2">
        {items.map((item) => (
          <div
            key={item.id}
            role={item.tone === "danger" ? "alert" : "status"}
            className="rg-animate-toast pointer-events-auto relative overflow-hidden rounded-[var(--rg-radius-md)] border border-[var(--rg-border-strong)] bg-[var(--rg-surface-elevated)] px-4 py-3 pl-5 text-[13px] text-[var(--rg-ivory)] shadow-[var(--rg-shadow-overlay)]"
          >
            <span
              className={`absolute inset-y-0 left-0 w-[3px] ${
                item.tone === "danger"
                  ? "bg-[var(--rg-danger)]"
                  : item.tone === "success"
                    ? "bg-[var(--rg-success)]"
                    : "bg-[var(--rg-gold)]"
              }`}
              aria-hidden="true"
            />
            {item.title}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return React.useContext(ToastContext);
}
