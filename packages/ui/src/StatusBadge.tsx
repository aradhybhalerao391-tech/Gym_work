import * as React from "react";
import {
  AlertTriangle,
  CalendarClock,
  Check,
  Clock,
  Info,
  MinusCircle,
  Pause,
  Pencil,
  RotateCcw,
  Slash,
  X,
} from "lucide-react";

export type StatusTone = "success" | "warning" | "danger" | "info" | "stone" | "gold";

interface BadgeSpec {
  tone: StatusTone;
  label: string;
  Icon: React.ComponentType<{ className?: string; "aria-hidden"?: boolean }>;
}

const STATUS_MAP: Record<string, BadgeSpec> = {
  VERIFIED: { tone: "success", label: "Verified", Icon: Check },
  SELF_REPORTED: { tone: "warning", label: "Self-reported", Icon: Pencil },
  PENDING: { tone: "info", label: "Pending", Icon: Clock },
  REJECTED: { tone: "danger", label: "Rejected", Icon: X },
  ACTIVE: { tone: "success", label: "Active", Icon: Check },
  SCHEDULED: { tone: "info", label: "Scheduled", Icon: CalendarClock },
  SUSPENDED: { tone: "danger", label: "Suspended", Icon: Pause },
  EXPIRED: { tone: "stone", label: "Expired", Icon: MinusCircle },
  CANCELLED: { tone: "stone", label: "Cancelled", Icon: Slash },
  CAPTURED: { tone: "success", label: "Captured", Icon: Check },
  FAILED: { tone: "danger", label: "Failed", Icon: X },
  CREATED: { tone: "info", label: "Created", Icon: Clock },
  REFUNDED: { tone: "stone", label: "Refunded", Icon: RotateCcw },
  PARTIALLY_REFUNDED: { tone: "warning", label: "Partially refunded", Icon: RotateCcw },
  OFFLINE: { tone: "gold", label: "Offline · recorded by owner", Icon: Info },
  OPEN: { tone: "info", label: "Open", Icon: AlertTriangle },
  IN_REVIEW: { tone: "warning", label: "In review", Icon: Clock },
  IN_PROGRESS: { tone: "warning", label: "In progress", Icon: Clock },
  RESOLVED: { tone: "success", label: "Resolved", Icon: Check },
  CLOSED: { tone: "stone", label: "Closed", Icon: Slash },
  RESERVED: { tone: "info", label: "Reserved", Icon: Clock },
  CONFIRMED: { tone: "info", label: "Confirmed", Icon: Check },
  READY_FOR_PICKUP: { tone: "gold", label: "Ready for pickup", Icon: Check },
  FULFILLED: { tone: "success", label: "Fulfilled", Icon: Check },
  PLANNED: { tone: "info", label: "Planned", Icon: CalendarClock },
  COMPLETED: { tone: "success", label: "Completed", Icon: Check },
  MISSED: { tone: "danger", label: "Missed", Icon: X },
  RESCHEDULED: { tone: "warning", label: "Rescheduled", Icon: CalendarClock },
  QUEUED: { tone: "info", label: "Queued", Icon: Clock },
  SENDING: { tone: "warning", label: "Sending", Icon: Clock },
  SENT: { tone: "success", label: "Sent", Icon: Check },
  DELIVERED: { tone: "success", label: "Delivered", Icon: Check },
  SKIPPED: { tone: "stone", label: "Skipped", Icon: Slash },
  PARTIAL: { tone: "warning", label: "Partial", Icon: AlertTriangle },
  CRITICAL: { tone: "danger", label: "Critical", Icon: AlertTriangle },
  WARNING: { tone: "warning", label: "Warning", Icon: AlertTriangle },
  INFO: { tone: "info", label: "Info", Icon: Info },
  APPROVED: { tone: "success", label: "Approved", Icon: Check },
  UPLOADED: { tone: "info", label: "Uploaded", Icon: Clock },
  MISSING: { tone: "stone", label: "Unavailable", Icon: MinusCircle },
};

const TONE_CLASSES: Record<StatusTone, string> = {
  success: "text-[var(--rg-success)] border-[rgba(140,184,154,0.28)] bg-[rgba(140,184,154,0.07)]",
  warning: "text-[var(--rg-warning)] border-[rgba(228,168,87,0.28)] bg-[rgba(228,168,87,0.07)]",
  danger: "text-[var(--rg-danger)] border-[rgba(226,124,124,0.3)] bg-[rgba(226,124,124,0.07)]",
  info: "text-[var(--rg-info)] border-[rgba(147,179,212,0.28)] bg-[rgba(147,179,212,0.07)]",
  stone: "text-[var(--rg-stone)] border-[rgba(161,155,142,0.28)] bg-[rgba(161,155,142,0.07)]",
  gold: "text-[var(--rg-gold)] border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)]",
};

export interface StatusBadgeProps {
  status: string;
  label?: string;
  tone?: StatusTone;
  className?: string;
}

export function StatusBadge({ status, label, tone, className = "" }: StatusBadgeProps) {
  const key = status.toUpperCase();
  const spec = STATUS_MAP[key] ?? { tone: "stone" as StatusTone, label: status, Icon: Info };
  const resolvedTone = tone ?? spec.tone;
  const resolvedLabel = label ?? spec.label;
  const Icon = spec.Icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[3px] border px-2 py-[3px] text-[10.5px] font-semibold uppercase tracking-[0.06em] whitespace-nowrap ${TONE_CLASSES[resolvedTone]} ${className}`}
    >
      <Icon className="h-3 w-3 shrink-0" aria-hidden={true} />
      <span>{resolvedLabel}</span>
    </span>
  );
}
