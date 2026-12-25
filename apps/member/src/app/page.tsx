"use client";

import * as React from "react";
import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  CalendarCheck,
  CheckCircle2,
  CreditCard,
  Dumbbell,
  Flame,
  Megaphone,
  QrCode,
  Receipt,
  ScanLine,
  ShoppingBag,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import {
  ApiError,
  AttendanceRecord,
  MembershipRecord,
  PaymentRecord,
  PlanSummary,
  apiFetch,
  formatInr,
  formatIstDate,
  formatIstDateTime,
} from "@royal-gym/shared-types";
import {
  Button,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  Input,
  Panel,
  ProgressBar,
  QuoteCard,
  Skeleton,
  StatusBadge,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";
import { CountUp, ImageDrift, Reveal, WordReveal } from "@/components/Motion";

interface DashboardData {
  greeting_name: string;
  today: string;
  membership: {
    current: MembershipRecord | null;
    effective_status: string | null;
    scheduled: MembershipRecord | null;
    renewal_blocked: boolean;
  };
  attendance: {
    today: AttendanceRecord | null;
    eligible: boolean;
    membership_status: string | null;
    prompt: { id: string; response: string | null } | null;
    stats: {
      current_streak: number;
      longest_streak: number;
      month_verified: number;
      month_self_reported: number;
    };
  };
  quote: {
    text: string;
    author?: string | null;
    source?: string | null;
    language_used?: string;
  } | null;
  announcements: Array<{ id: string; title: string; body: string; created_at: string | null }>;
  recent_activity: Array<{ type: string; title: string; detail: string; at: string | null; link: string }>;
  unread_notifications: number;
}

interface WorkoutSessionItem {
  id: string;
  planned_date: string;
  focus: string;
  status: string;
  completed_at: string | null;
}

interface ProgressPayload {
  data: Array<{ id: string; entry_date: string; weight_kg: string | null; waist_cm: string | null }>;
  summary: { entries: number; weight_kg_change?: string | null; weight_kg_change_direction?: string | null };
  empty: boolean;
}

interface DashboardExtras {
  loading: boolean;
  payments: PaymentRecord[] | null;
  sessions: WorkoutSessionItem[] | null;
  progress: ProgressPayload | null;
}

const PURPOSE_LABELS: Record<string, string> = {
  MEMBERSHIP: "Membership",
  MERCHANDISE: "Merchandise",
  RENEWAL: "Membership renewal",
};

function purposeLabel(p: PaymentRecord): string {
  if (p.plan_name) return `${p.plan_name} membership`;
  return PURPOSE_LABELS[p.purpose] ?? p.purpose;
}

export default function MemberDashboardPage() {
  const { push } = useToast();
  const [data, setData] = React.useState<DashboardData | null>(null);
  const [plans, setPlans] = React.useState<PlanSummary[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [extras, setExtras] = React.useState<DashboardExtras>({
    loading: true,
    payments: null,
    sessions: null,
    progress: null,
  });

  const [checkinCode, setCheckinCode] = React.useState("");
  const [checkinLoading, setCheckinLoading] = React.useState(false);
  const [checkinError, setCheckinError] = React.useState<string | null>(null);
  const [selfReportLoading, setSelfReportLoading] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dash, planList] = await Promise.all([
        apiFetch<DashboardData>("/me/dashboard", { audience: "MEMBER", timeoutMs: 5000 }),
        apiFetch<PlanSummary[]>("/public/plans", { audience: "MEMBER", timeoutMs: 5000 }),
      ]);
      setData(dash);
      setPlans(planList);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load your dashboard.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  React.useEffect(() => {
    let active = true;
    (async () => {
      const [payRes, sessionRes, progressRes] = await Promise.allSettled([
        apiFetch<{ data: PaymentRecord[] }>("/me/payments?limit=4", { audience: "MEMBER" }),
        apiFetch<{ data: WorkoutSessionItem[] }>("/me/workouts/sessions", { audience: "MEMBER" }),
        apiFetch<ProgressPayload>("/me/progress", { audience: "MEMBER" }),
      ]);
      if (!active) return;
      setExtras({
        loading: false,
        payments: payRes.status === "fulfilled" ? payRes.value.data.slice(0, 4) : null,
        sessions: sessionRes.status === "fulfilled" ? sessionRes.value.data : null,
        progress: progressRes.status === "fulfilled" ? progressRes.value : null,
      });
    })();
    return () => {
      active = false;
    };
  }, []);

  const handleCheckin = async (e: React.FormEvent) => {
    e.preventDefault();
    setCheckinError(null);
    const trimmed = checkinCode.trim();
    if (trimmed.length < 4) {
      setCheckinError("Enter the 8-character gym code from the desk screen.");
      return;
    }
    setCheckinLoading(true);
    try {
      await apiFetch("/me/attendance/qr-checkin", {
        method: "POST",
        audience: "MEMBER",
        body: { code: trimmed },
      });
      setCheckinCode("");
      push("Visit verified for today.", "success");
      await load();
    } catch (err) {
      setCheckinError(err instanceof ApiError ? err.message : "Check-in failed.");
    } finally {
      setCheckinLoading(false);
    }
  };

  const handleSelfReport = async (answer: "YES" | "NO") => {
    if (!data?.attendance.prompt) return;
    setSelfReportLoading(true);
    try {
      const res = await apiFetch<{ notice: string }>("/me/attendance/self-report", {
        method: "POST",
        audience: "MEMBER",
        body: { prompt_id: data.attendance.prompt.id, response: answer },
      });
      push(res.notice, "info");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not record self-report.", "danger");
    } finally {
      setSelfReportLoading(false);
    }
  };

  const m = data?.membership.current ?? null;
  const effStatus = data?.membership.effective_status ?? null;
  const isActive = effStatus === "ACTIVE";

  const upcomingSession = React.useMemo(() => {
    if (!extras.sessions) return null;
    const today = data?.today ?? "";
    const planned = extras.sessions
      .filter((s) => s.status === "PLANNED" && (!today || s.planned_date >= today))
      .sort((a, b) => a.planned_date.localeCompare(b.planned_date));
    return planned[0] ?? null;
  }, [extras.sessions, data?.today]);

  const latestProgress = React.useMemo(() => {
    const rows = extras.progress?.data ?? [];
    if (rows.length === 0) return null;
    const latest = rows[rows.length - 1];
    const summary = extras.progress?.summary;
    return {
      date: latest.entry_date,
      weight: latest.weight_kg,
      waist: latest.waist_cm,
      entries: summary?.entries ?? rows.length,
      change: summary?.weight_kg_change ?? null,
      direction: summary?.weight_kg_change_direction ?? null,
    };
  }, [extras.progress]);

  return (
    <MemberShell>
      {loading ? (
        <div className="space-y-6">
          <div className="space-y-4">
            <Skeleton className="h-4 w-40" />
            <Skeleton className="h-16 w-[min(560px,90%)]" />
            <Skeleton className="h-4 w-72" />
          </div>
          <Skeleton className="h-[340px] w-full" />
          <div className="grid gap-6 lg:grid-cols-12">
            <Skeleton className="h-72 w-full lg:col-span-7" />
            <Skeleton className="h-72 w-full lg:col-span-5" />
          </div>
        </div>
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : data ? (
        <div className="space-y-10 lg:space-y-14">
          {/* Editorial greeting */}
          <header className="grid gap-8 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-8">
              <div className="mb-5 flex items-center gap-2.5">
                <span className="h-px w-7 bg-[var(--rg-gold)]" aria-hidden="true" />
                <p className="rg-eyebrow text-[var(--rg-gold)]">{formatIstDate(data.today)} · Asia/Kolkata</p>
              </div>
              <h1 className="rg-display text-[44px] leading-[0.98] text-[var(--rg-ivory)] sm:text-[58px] lg:text-[70px]">
                <WordReveal text={`Welcome back, ${data.greeting_name}.`} accent={[data.greeting_name]} />
              </h1>
              <p className="mt-5 max-w-[56ch] text-[14px] leading-relaxed text-[var(--rg-stone)]">
                {m && isActive
                  ? `Your ${m.plan_name.toLowerCase()} membership is in good standing — ${m.days_remaining} ${m.days_remaining === 1 ? "day" : "days"} remain in this period.`
                  : m
                    ? "Your membership needs attention. Review your status and renew to keep your seat at the club."
                    : "Your seat is ready. Choose a membership to unlock verified check-ins, programming and member privileges."}
              </p>
            </div>

            <div className="lg:col-span-4">
              <Reveal delay={0.15}>
                <p className="rg-eyebrow mb-3 text-[9px] text-[var(--rg-stone-dim)]">Quick actions</p>
                <div className="grid grid-cols-2 gap-2">
                  <Link
                    href="/attendance"
                    className="group flex flex-col justify-between gap-4 rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)] p-3.5 transition-colors hover:bg-[rgba(229,185,79,0.13)]"
                  >
                    <ScanLine className="h-4 w-4 text-[var(--rg-gold)]" strokeWidth={1.6} aria-hidden="true" />
                    <span className="flex items-center justify-between gap-2 text-[12.5px] font-semibold text-[var(--rg-ivory)]">
                      Verify visit
                      <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-gold)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
                    </span>
                  </Link>
                  <Link
                    href="/membership"
                    className="group flex flex-col justify-between gap-4 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-3.5 transition-colors hover:border-[var(--rg-border-strong)]"
                  >
                    <CreditCard className="h-4 w-4 text-[var(--rg-stone)]" strokeWidth={1.6} aria-hidden="true" />
                    <span className="flex items-center justify-between gap-2 text-[12.5px] font-medium text-[var(--rg-ivory-dim)]">
                      Membership
                      <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-stone-dim)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
                    </span>
                  </Link>
                  <Link
                    href="/workouts"
                    className="group flex flex-col justify-between gap-4 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-3.5 transition-colors hover:border-[var(--rg-border-strong)]"
                  >
                    <Dumbbell className="h-4 w-4 text-[var(--rg-stone)]" strokeWidth={1.6} aria-hidden="true" />
                    <span className="flex items-center justify-between gap-2 text-[12.5px] font-medium text-[var(--rg-ivory-dim)]">
                      Workouts
                      <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-stone-dim)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
                    </span>
                  </Link>
                  <Link
                    href="/merchandise"
                    className="group flex flex-col justify-between gap-4 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-3.5 transition-colors hover:border-[var(--rg-border-strong)]"
                  >
                    <ShoppingBag className="h-4 w-4 text-[var(--rg-stone)]" strokeWidth={1.6} aria-hidden="true" />
                    <span className="flex items-center justify-between gap-2 text-[12.5px] font-medium text-[var(--rg-ivory-dim)]">
                      The collection
                      <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-stone-dim)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
                    </span>
                  </Link>
                </div>
              </Reveal>
            </div>
          </header>

          {/* Membership focal block */}
          <section aria-label="Membership summary">
            <Reveal>
              {m ? (
                <div className="rg-grain relative overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] shadow-[var(--rg-shadow-panel)]">
                  <div
                    className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-[var(--rg-gold)] via-[rgba(229,185,79,0.35)] to-transparent"
                    aria-hidden="true"
                  />
                  <div className="grid lg:grid-cols-12">
                    <div className="relative p-6 sm:p-8 lg:col-span-7 lg:p-10">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <p className="rg-eyebrow text-[9.5px] text-[var(--rg-stone-dim)]">Your membership</p>
                        <StatusBadge status={effStatus ?? m.status} />
                      </div>

                      <div className="mt-6 flex flex-wrap items-end justify-between gap-x-8 gap-y-5">
                        <div>
                          <h2 className="rg-display text-[38px] leading-none text-[var(--rg-ivory)] sm:text-[46px]">
                            {m.plan_name}
                          </h2>
                          <p className="mt-2.5 text-[12px] uppercase tracking-[0.16em] text-[var(--rg-stone)]">
                            {m.duration_days} day period · {formatInr(m.price, 0)}
                          </p>
                        </div>

                        {isActive ? (
                          <div className="flex items-baseline gap-3">
                            <span className="rg-numeric text-[76px] leading-none text-[var(--rg-gold)] rg-tnum sm:text-[92px]">
                              <CountUp value={Math.max(0, m.days_remaining)} />
                            </span>
                            <span className="rg-eyebrow max-w-[70px] text-[9.5px] leading-relaxed text-[var(--rg-stone)]">
                              {m.days_remaining === 1 ? "day left" : "days left"}
                            </span>
                          </div>
                        ) : effStatus === "EXPIRED" ? (
                          <div className="text-right">
                            <p className="rg-display text-[28px] leading-tight text-[var(--rg-ivory)]">
                              Ended {formatIstDate(m.ends_on)}
                            </p>
                          </div>
                        ) : effStatus === "SUSPENDED" ? (
                          <p className="max-w-[280px] text-[13px] leading-relaxed text-[var(--rg-danger)]">
                            Membership suspended — contact the club to resolve before renewing.
                          </p>
                        ) : null}
                      </div>

                      {isActive && m.days_remaining <= 7 ? (
                        <div className="mt-5">
                          <InlineAlert tone="warning">
                            Expiring soon on {formatIstDate(m.ends_on)}. Renew early to start your next period seamlessly.
                          </InlineAlert>
                        </div>
                      ) : null}

                      <div className="mt-7 space-y-2">
                        <ProgressBar
                          label="Membership period elapsed"
                          value={Math.max(0, m.duration_days - m.days_remaining)}
                          max={m.duration_days}
                        />
                        <div className="flex justify-between text-[11px] uppercase tracking-[0.1em] text-[var(--rg-stone-dim)] rg-tnum">
                          <span>Started {formatIstDate(m.starts_on)}</span>
                          <span>Ends {formatIstDate(m.ends_on)}</span>
                        </div>
                      </div>

                      {data.membership.scheduled ? (
                        <div className="mt-5 flex items-start gap-2.5 rounded-[var(--rg-radius-sm)] border border-[rgba(147,179,212,0.24)] bg-[rgba(147,179,212,0.05)] px-3.5 py-2.5 text-[12.5px] text-[var(--rg-ivory-dim)]">
                          <CalendarCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-info)]" aria-hidden="true" />
                          <span>
                            Next period scheduled: <strong className="font-semibold text-[var(--rg-ivory)]">{data.membership.scheduled.plan_name}</strong>{" "}
                            ({formatIstDate(data.membership.scheduled.starts_on)} – {formatIstDate(data.membership.scheduled.ends_on)}).
                          </span>
                        </div>
                      ) : null}

                      <div className="mt-7 flex flex-wrap items-center gap-3">
                        {!data.membership.renewal_blocked ? (
                          <Link href="/membership">
                            <Button size="md" variant={effStatus === "EXPIRED" ? "primary" : "secondary"}>
                              {effStatus === "EXPIRED" ? "Renew membership" : isActive ? "Manage membership" : "View membership"}
                              <ArrowRight className="h-4 w-4" aria-hidden="true" />
                            </Button>
                          </Link>
                        ) : null}
                        <Link
                          href="/payments"
                          className="inline-flex items-center gap-1.5 px-1 text-[12.5px] text-[var(--rg-stone)] transition-colors hover:text-[var(--rg-gold)]"
                        >
                          <Receipt className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Payment history &amp; receipts</span>
                        </Link>
                      </div>
                    </div>

                    {/* Member pass */}
                    <div className="relative flex items-stretch border-t border-[var(--rg-border)] p-5 sm:p-7 lg:col-span-5 lg:border-l lg:border-t-0">
                      <div className="relative flex w-full flex-col justify-between overflow-hidden rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[#0A0B0D] p-6">
                        <div
                          className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-[radial-gradient(circle,rgba(229,185,79,0.16),transparent_66%)]"
                          aria-hidden="true"
                        />
                        <div
                          className="pointer-events-none absolute inset-x-0 bottom-0 h-px bg-gradient-to-r from-transparent via-[rgba(229,185,79,0.45)] to-transparent"
                          aria-hidden="true"
                        />
                        <div className="relative flex items-start justify-between gap-4">
                          <div className="flex items-center gap-3">
                            <img
                              src="/brand/logo.jpeg"
                              alt="ROYAL GYM lion crest"
                              width={42}
                              height={42}
                              className="h-[42px] w-[42px] rounded-full object-cover ring-1 ring-[rgba(229,185,79,0.4)]"
                            />
                            <div>
                              <div className="rg-numeric text-[19px] tracking-[0.12em] text-[var(--rg-ivory)]">
                                ROYAL <span className="text-[var(--rg-gold)]">GYM</span>
                              </div>
                              <div className="mt-1 text-[8.5px] font-semibold uppercase tracking-[0.26em] text-[var(--rg-stone-dim)]">
                                Member Pass
                              </div>
                            </div>
                          </div>
                          <Sparkles className="h-4 w-4 text-[var(--rg-gold)]/70" aria-hidden="true" />
                        </div>

                        <div className="relative mt-10">
                          <p className="text-[9px] font-semibold uppercase tracking-[0.24em] text-[var(--rg-stone-dim)]">Member</p>
                          <p className="mt-1.5 font-semibold text-[17px] uppercase tracking-[0.18em] text-[var(--rg-ivory)]">
                            {data.greeting_name}
                          </p>
                        </div>

                        <div className="relative mt-8 flex items-end justify-between gap-4 border-t border-[var(--rg-border)] pt-4">
                          <div>
                            <p className="text-[9px] font-semibold uppercase tracking-[0.22em] text-[var(--rg-stone-dim)]">Plan</p>
                            <p className="mt-1 text-[12.5px] font-medium text-[var(--rg-ivory-dim)]">{m.plan_name}</p>
                          </div>
                          <div className="text-right">
                            <p className="text-[9px] font-semibold uppercase tracking-[0.22em] text-[var(--rg-stone-dim)]">Valid through</p>
                            <p className="mt-1 text-[12.5px] font-medium text-[var(--rg-ivory-dim)] rg-tnum">{formatIstDate(m.ends_on)}</p>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="rg-grain relative overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-6 shadow-[var(--rg-shadow-panel)] sm:p-8">
                  <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-[var(--rg-gold)] via-[rgba(229,185,79,0.3)] to-transparent" aria-hidden="true" />
                  <div className="flex flex-wrap items-start justify-between gap-5">
                    <div>
                      <p className="rg-eyebrow text-[var(--rg-gold)]">No active membership</p>
                      <h2 className="rg-display mt-3 text-[34px] leading-tight text-[var(--rg-ivory)] sm:text-[40px]">
                        Begin your chapter at the club.
                      </h2>
                      <p className="mt-2.5 max-w-[54ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">
                        Choose a ROYAL GYM plan to activate gym check-in, programming, progress tracking and member privileges.
                      </p>
                    </div>
                  </div>
                  <div className="mt-7 grid gap-4 sm:grid-cols-2">
                    {plans.length === 0 ? (
                      <p className="text-[13px] text-[var(--rg-stone)]">Plans are unavailable right now. Please check again shortly.</p>
                    ) : (
                      plans.slice(0, 4).map((plan) => (
                        <div
                          key={plan.id}
                          className="flex items-center justify-between gap-4 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] p-4"
                        >
                          <div>
                            <div className="rg-display text-[24px] leading-none text-[var(--rg-ivory)]">{plan.name}</div>
                            <div className="mt-2 text-[12.5px] text-[var(--rg-stone)]">
                              <span className="font-semibold text-[var(--rg-gold)]">{formatInr(plan.price, 0)}</span> · {plan.duration_days} days
                            </div>
                          </div>
                          <Link href={`/membership/pay?plan=${encodeURIComponent(plan.code)}`}>
                            <Button size="sm">Choose plan</Button>
                          </Link>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </Reveal>
          </section>

          {/* Attendance + Practice */}
          <section className="grid gap-6 lg:grid-cols-12">
            <Reveal className="lg:col-span-7" delay={0.05}>
              <div className="flex h-full flex-col rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-6 shadow-[var(--rg-shadow-panel)] sm:p-7">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="rg-eyebrow text-[9.5px] text-[var(--rg-stone-dim)]">Today&apos;s attendance</p>
                    <h2 className="rg-display mt-2 text-[30px] leading-tight text-[var(--rg-ivory)]">
                      {data.attendance.today
                        ? data.attendance.today.status === "VERIFIED"
                          ? "You showed up."
                          : "Visit logged as self-reported."
                        : "Mark your presence."}
                    </h2>
                  </div>
                  <Link href="/attendance" className="rg-link inline-flex items-center gap-1.5 text-[12px] font-medium">
                    <span>Full calendar</span>
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                </div>

                <div className="mt-5 flex-1">
                  {data.attendance.today ? (
                    <div className="space-y-4">
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <StatusBadge status={data.attendance.today.status} />
                        <span className="text-[11.5px] text-[var(--rg-stone-dim)] rg-tnum">
                          {formatIstDateTime(data.attendance.today.checked_in_at)}
                        </span>
                      </div>
                      {data.attendance.today.status === "VERIFIED" ? (
                        <div className="flex items-start gap-2.5 rounded-[var(--rg-radius-md)] border border-[rgba(140,184,154,0.24)] bg-[rgba(140,184,154,0.055)] px-4 py-3.5">
                          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rg-success)]" aria-hidden="true" />
                          <div className="text-[13px] leading-relaxed text-[var(--rg-ivory-dim)]">
                            <span className="font-semibold text-[var(--rg-ivory)]">Verified at the gym</span> via {data.attendance.today.method} check-in.
                            This visit counts toward your verified streak.
                          </div>
                        </div>
                      ) : data.attendance.today.status === "SELF_REPORTED" ? (
                        <div className="space-y-4">
                          <InlineAlert tone="warning">
                            Self-reported today — not verified at the gym. If you are at the gym desk, enter the live code to upgrade this visit to Verified.
                          </InlineAlert>
                          {data.attendance.eligible ? (
                            <form onSubmit={handleCheckin} className="flex flex-wrap items-end gap-3">
                              <Field label="Desk code" htmlFor="dash-upgrade-code" className="min-w-[180px] flex-1">
                                <Input
                                  id="dash-upgrade-code"
                                  value={checkinCode}
                                  onChange={(e) => setCheckinCode(e.target.value.toUpperCase())}
                                  placeholder="8-CHAR CODE"
                                  className="rg-mono uppercase tracking-[0.14em]"
                                />
                              </Field>
                              <Button type="submit" loading={checkinLoading}>
                                Verify visit
                              </Button>
                            </form>
                          ) : null}
                        </div>
                      ) : null}
                    </div>
                  ) : !data.attendance.eligible ? (
                    <InlineAlert tone="info">
                      An active membership is required before you can check in.{" "}
                      <Link href="/membership" className="text-[var(--rg-gold)] underline">
                        View plans
                      </Link>
                    </InlineAlert>
                  ) : (
                    <div className="space-y-4">
                      {checkinError ? <InlineAlert tone="danger">{checkinError}</InlineAlert> : null}
                      <form onSubmit={handleCheckin} className="flex flex-wrap items-end gap-3">
                        <Field
                          label="Gym desk code"
                          htmlFor="dash-checkin-code"
                          hint="Get the 8-character code from the screen at the desk."
                          className="min-w-[200px] flex-1"
                        >
                          <Input
                            id="dash-checkin-code"
                            value={checkinCode}
                            onChange={(e) => setCheckinCode(e.target.value.toUpperCase())}
                            placeholder="ABCD2345"
                            className="rg-mono uppercase tracking-[0.14em]"
                          />
                        </Field>
                        <Button type="submit" loading={checkinLoading}>
                          <QrCode className="h-4 w-4" aria-hidden="true" />
                          Check in
                        </Button>
                      </form>

                      {data.attendance.prompt && !data.attendance.prompt.response ? (
                        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--rg-border)] pt-4">
                          <span className="text-[12.5px] text-[var(--rg-ivory-dim)]">Did you visit the gym today?</span>
                          <div className="flex items-center gap-2">
                            <Button size="sm" variant="secondary" loading={selfReportLoading} onClick={() => void handleSelfReport("YES")}>
                              Yes, I visited
                            </Button>
                            <Button size="sm" variant="quiet" loading={selfReportLoading} onClick={() => void handleSelfReport("NO")}>
                              No
                            </Button>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  )}
                </div>

                <dl className="mt-7 grid grid-cols-2 gap-x-4 gap-y-5 border-t border-[var(--rg-border)] pt-5 sm:grid-cols-4">
                  <div>
                    <dt className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">
                      <Flame className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                      Verified streak
                    </dt>
                    <dd className="rg-numeric mt-1.5 text-[30px] leading-none text-[var(--rg-ivory)] rg-tnum">
                      {data.attendance.stats.current_streak}
                      <span className="ml-1 font-sans text-[11px] font-medium tracking-normal text-[var(--rg-stone)]">days</span>
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">Longest streak</dt>
                    <dd className="rg-numeric mt-1.5 text-[30px] leading-none text-[var(--rg-ivory)] rg-tnum">
                      {data.attendance.stats.longest_streak}
                      <span className="ml-1 font-sans text-[11px] font-medium tracking-normal text-[var(--rg-stone)]">days</span>
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">Verified / month</dt>
                    <dd className="rg-numeric mt-1.5 text-[30px] leading-none text-[var(--rg-success)] rg-tnum">
                      {data.attendance.stats.month_verified}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">Self-reported / month</dt>
                    <dd className="rg-numeric mt-1.5 text-[30px] leading-none text-[var(--rg-warning)] rg-tnum">
                      {data.attendance.stats.month_self_reported}
                    </dd>
                  </div>
                </dl>
              </div>
            </Reveal>

            <Reveal className="lg:col-span-5" delay={0.1}>
              <div className="flex h-full flex-col rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] shadow-[var(--rg-shadow-panel)]">
                <div className="border-b border-[var(--rg-border)] px-6 py-5">
                  <p className="rg-eyebrow text-[9.5px] text-[var(--rg-stone-dim)]">Your practice</p>
                  <h2 className="rg-display mt-2 text-[30px] leading-tight text-[var(--rg-ivory)]">Form &amp; discipline</h2>
                </div>

                <div className="flex flex-1 flex-col divide-y divide-[var(--rg-border)]">
                  <Link href="/workouts" className="group flex flex-1 items-start gap-4 px-6 py-5 transition-colors hover:bg-[rgba(245,240,230,0.025)]">
                    <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] text-[var(--rg-gold)]">
                      <Dumbbell className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center justify-between gap-3">
                        <span className="rg-eyebrow text-[8.5px] text-[var(--rg-stone-dim)]">Next session</span>
                        <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-stone-dim)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-[var(--rg-gold)]" aria-hidden="true" />
                      </span>
                      {extras.loading ? (
                        <Skeleton className="mt-2.5 h-6 w-40" />
                      ) : upcomingSession ? (
                        <>
                          <span className="rg-display mt-1.5 block truncate text-[24px] leading-tight text-[var(--rg-ivory)]">
                            {upcomingSession.focus}
                          </span>
                          <span className="mt-1 block text-[12px] text-[var(--rg-stone)] rg-tnum">
                            Planned for {formatIstDate(upcomingSession.planned_date)}
                          </span>
                        </>
                      ) : extras.sessions === null ? (
                        <span className="mt-2 block text-[12.5px] text-[var(--rg-stone)]">
                          Workout schedule is unavailable right now.
                        </span>
                      ) : (
                        <>
                          <span className="rg-display mt-1.5 block text-[24px] leading-tight text-[var(--rg-ivory)]">
                            No session planned
                          </span>
                          <span className="mt-1 block text-[12px] text-[var(--rg-stone)]">
                            Build a split and schedule your week in the workouts studio.
                          </span>
                        </>
                      )}
                    </span>
                  </Link>

                  <Link href="/progress" className="group flex flex-1 items-start gap-4 px-6 py-5 transition-colors hover:bg-[rgba(245,240,230,0.025)]">
                    <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] text-[var(--rg-gold)]">
                      <TrendingUp className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center justify-between gap-3">
                        <span className="rg-eyebrow text-[8.5px] text-[var(--rg-stone-dim)]">Body progress</span>
                        <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-stone-dim)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-[var(--rg-gold)]" aria-hidden="true" />
                      </span>
                      {extras.loading ? (
                        <Skeleton className="mt-2.5 h-6 w-40" />
                      ) : latestProgress ? (
                        <>
                          <span className="rg-display mt-1.5 block text-[24px] leading-tight text-[var(--rg-ivory)] rg-tnum">
                            {latestProgress.weight ? `${latestProgress.weight} kg` : "Measurements logged"}
                          </span>
                          <span className="mt-1 block text-[12px] text-[var(--rg-stone)] rg-tnum">
                            {latestProgress.entries} {latestProgress.entries === 1 ? "entry" : "entries"} · latest {formatIstDate(latestProgress.date)}
                            {latestProgress.change ? ` · ${latestProgress.change} kg since first entry` : ""}
                          </span>
                        </>
                      ) : extras.progress === null ? (
                        <span className="mt-2 block text-[12.5px] text-[var(--rg-stone)]">
                          Progress records are unavailable right now.
                        </span>
                      ) : (
                        <>
                          <span className="rg-display mt-1.5 block text-[24px] leading-tight text-[var(--rg-ivory)]">
                            Begin your record
                          </span>
                          <span className="mt-1 block text-[12px] text-[var(--rg-stone)]">
                            Log your first measurements privately in the progress journal.
                          </span>
                        </>
                      )}
                    </span>
                  </Link>
                </div>
              </div>
            </Reveal>
          </section>

          {/* Quote + editorial garment feature */}
          <section className="grid gap-6 lg:grid-cols-12">
            {data.quote ? (
              <Reveal className={data.announcements.length > 0 ? "lg:col-span-7" : "lg:col-span-12"} delay={0.05}>
                <QuoteCard
                  text={data.quote.text}
                  author={data.quote.author}
                  source={data.quote.source}
                  language={data.quote.language_used}
                />
                {data.announcements.length > 0 ? (
                  <div className="mt-6 rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] p-5 shadow-[var(--rg-shadow-panel)]">
                    <p className="rg-eyebrow mb-4 flex items-center gap-2 text-[9.5px] text-[var(--rg-stone-dim)]">
                      <Megaphone className="h-3.5 w-3.5 text-[var(--rg-gold)]" aria-hidden="true" />
                      From the club
                    </p>
                    <ul className="space-y-4">
                      {data.announcements.map((a) => (
                        <li key={a.id} className="border-l border-[var(--rg-border-gold)] pl-4">
                          <div className="text-[13.5px] font-semibold text-[var(--rg-ivory)]">{a.title}</div>
                          <p className="mt-1 text-[12.5px] leading-relaxed text-[var(--rg-stone)]">{a.body}</p>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </Reveal>
            ) : null}

            <Reveal className="lg:col-span-5" delay={0.1}>
              <Link
                href="/merchandise"
                className="rg-grain group relative flex h-full min-h-[300px] flex-col justify-between overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[#0B0C0F] shadow-[var(--rg-shadow-panel)]"
              >
                <ImageDrift className="absolute inset-0" strength={3}>
                  <img
                    src="/brand/derived/back-print-detail.webp"
                    alt="Gold ROYAL GYM back print on the black club T-shirt"
                    loading="lazy"
                    decoding="async"
                    className="h-full w-full object-cover opacity-80 transition-opacity duration-500 group-hover:opacity-95"
                  />
                </ImageDrift>
                <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#08090B] via-[#08090B]/55 to-[#08090B]/10" aria-hidden="true" />
                <div className="relative flex items-start justify-between p-6">
                  <span className="rg-eyebrow rounded-[3px] border border-[var(--rg-border-gold)] bg-[rgba(8,9,11,0.6)] px-2.5 py-1 text-[8.5px] text-[var(--rg-gold)]">
                    Member privileges
                  </span>
                  <span className="flex h-9 w-9 items-center justify-center rounded-full border border-[var(--rg-border-strong)] bg-[rgba(8,9,11,0.6)] text-[var(--rg-ivory)] transition-colors group-hover:border-[var(--rg-gold)] group-hover:text-[var(--rg-gold)]">
                    <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                  </span>
                </div>
                <div className="relative p-6">
                  <p className="rg-eyebrow text-[8.5px] text-[var(--rg-gold)]">The house collection</p>
                  <h3 className="rg-display mt-2 text-[34px] leading-[1.05] text-[var(--rg-ivory)]">
                    Wear the <span className="rg-serif-italic text-[var(--rg-gold)]">crest.</span>
                  </h3>
                  <p className="mt-2.5 max-w-[38ch] text-[12.5px] leading-relaxed text-[var(--rg-ivory-dim)]">
                    The club tee — crest at heart, statement across the back. View sizes, stock and reserve yours from the showroom.
                  </p>
                </div>
              </Link>
            </Reveal>
          </section>

          {/* Payments + notifications + activity */}
          <section className="grid gap-6 lg:grid-cols-12">
            <Reveal className="lg:col-span-5" delay={0.05}>
              <Panel
                title="Recent payments"
                actions={
                  <Link href="/payments" className="rg-link text-[12px] font-medium">
                    All receipts
                  </Link>
                }
                className="h-full"
              >
                {extras.loading ? (
                  <div className="space-y-3">
                    <Skeleton className="h-11 w-full" />
                    <Skeleton className="h-11 w-full" />
                    <Skeleton className="h-11 w-full" />
                  </div>
                ) : extras.payments === null ? (
                  <p className="text-[12.5px] text-[var(--rg-stone)]">Payment history is unavailable right now.</p>
                ) : extras.payments.length === 0 ? (
                  <p className="text-[12.5px] leading-relaxed text-[var(--rg-stone)]">
                    No payments yet. Membership and merchandise receipts will appear here.
                  </p>
                ) : (
                  <ul className="divide-y divide-[var(--rg-border)]">
                    {extras.payments.map((p) => (
                      <li key={p.id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                        <div className="min-w-0">
                          <div className="truncate text-[13px] font-medium text-[var(--rg-ivory)]">{purposeLabel(p)}</div>
                          <div className="mt-0.5 flex items-center gap-2 text-[11.5px] text-[var(--rg-stone-dim)] rg-tnum">
                            <span>{formatIstDate(p.created_at)}</span>
                            {p.simulated ? <span className="text-[var(--rg-warning)]">Simulated</span> : null}
                          </div>
                        </div>
                        <div className="flex shrink-0 flex-col items-end gap-1">
                          <span className="text-[13px] font-semibold text-[var(--rg-ivory)] rg-tnum">{formatInr(p.amount, 0)}</span>
                          <StatusBadge status={p.status} />
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </Reveal>

            <Reveal className="lg:col-span-4" delay={0.1}>
              <Panel
                title="Notifications"
                actions={
                  <Link href="/notifications" className="rg-link text-[12px] font-medium">
                    Open inbox
                  </Link>
                }
                className="h-full"
              >
                <div className="flex items-baseline gap-3">
                  <span className="rg-numeric text-[52px] leading-none text-[var(--rg-gold)] rg-tnum">
                    {data.unread_notifications}
                  </span>
                  <span className="text-[12.5px] leading-snug text-[var(--rg-stone)]">
                    unread {data.unread_notifications === 1 ? "notice" : "notices"} from the club
                  </span>
                </div>
                <p className="mt-4 text-[12.5px] leading-relaxed text-[var(--rg-stone)]">
                  Membership reminders, payment receipts and club announcements are delivered to your private inbox.
                </p>
                <Link href="/notifications" className="mt-5 inline-flex">
                  <Button size="sm" variant="secondary">
                    View notifications
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                </Link>
              </Panel>
            </Reveal>

            <Reveal className="lg:col-span-3" delay={0.15}>
              <Panel title="Recent activity" className="h-full">
                {data.recent_activity.length === 0 ? (
                  <EmptyState
                    className="border-0 bg-transparent px-0 py-4"
                    title="Nothing yet"
                    description="Your check-ins and payments will be noted here."
                  />
                ) : (
                  <ul className="space-y-4">
                    {data.recent_activity.slice(0, 5).map((item, idx) => (
                      <li key={`${item.link}-${idx}`} className="relative border-l border-[var(--rg-border)] pl-4">
                        <span className="absolute -left-[3px] top-1.5 h-[5px] w-[5px] rounded-full bg-[var(--rg-gold)]" aria-hidden="true" />
                        <Link href={item.link} className="text-[12.5px] font-medium leading-snug text-[var(--rg-ivory)] transition-colors hover:text-[var(--rg-gold)]">
                          {item.title}
                        </Link>
                        <div className="mt-0.5 text-[11.5px] leading-snug text-[var(--rg-stone)]">{item.detail}</div>
                        <div className="mt-1 text-[10.5px] text-[var(--rg-stone-dim)] rg-tnum">{formatIstDateTime(item.at)}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </Reveal>
          </section>
        </div>
      ) : null}
    </MemberShell>
  );
}
