"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, CalendarClock, Check, Crown, Receipt } from "lucide-react";
import {
  ApiError,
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
  DataTable,
  EmptyState,
  ErrorState,
  InlineAlert,
  Panel,
  ProgressBar,
  Skeleton,
  StatusBadge,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";
import { Reveal } from "@/components/Motion";

interface MembershipPayload {
  current: MembershipRecord | null;
  effective_status: string | null;
  scheduled: MembershipRecord | null;
  history: MembershipRecord[];
  renewal: {
    blocked: boolean;
    reason?: string;
    options?: Array<{
      plan_code: string;
      plan_name: string;
      price: string;
      duration_days: number;
      starts_on: string;
      ends_on: string;
      mode: string;
    }>;
  };
  today: string;
}

/** Capabilities every plan unlocks — stated identically for each plan, no invented differences. */
const PLAN_INCLUDES = [
  "Verified QR check-in at the gym desk",
  "Workout splits and scheduled sessions",
  "Private progress measurements and photos",
  "Member merchandise reservation with pickup code",
  "Receipts, renewal reminders and payment history",
] as const;

function perDayPrice(plan: PlanSummary): number | null {
  const price = Number.parseFloat(plan.price);
  if (!Number.isFinite(price) || !plan.duration_days) return null;
  return price / plan.duration_days;
}

export default function MemberMembershipPage() {
  const [membership, setMembership] = React.useState<MembershipPayload | null>(null);
  const [plans, setPlans] = React.useState<PlanSummary[]>([]);
  const [payments, setPayments] = React.useState<PaymentRecord[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [m, p, pay] = await Promise.all([
        apiFetch<MembershipPayload>("/me/membership", { audience: "MEMBER" }),
        apiFetch<PlanSummary[]>("/public/plans", { audience: "MEMBER" }),
        apiFetch<{ data: PaymentRecord[] }>("/me/payments?limit=25", { audience: "MEMBER" }),
      ]);
      setMembership(m);
      setPlans(p);
      setPayments(pay.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load membership details.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const current = membership?.current ?? null;
  const effStatus = membership?.effective_status ?? null;
  const blocked = Boolean(membership?.renewal?.blocked);

  /** Lowest per-day price among the server-quoted plans — highlighted only when truthfully lowest. */
  const bestValueCode = React.useMemo<string | null>(() => {
    if (plans.length < 2) return null;
    let best: { code: string; perDay: number } | null = null;
    for (const plan of plans) {
      const perDay = perDayPrice(plan);
      if (perDay === null) continue;
      if (!best || perDay < best.perDay) best = { code: plan.code, perDay };
    }
    return best?.code ?? null;
  }, [plans]);

  return (
    <MemberShell>
      <div className="space-y-10 lg:space-y-14">
        <Reveal>
          <header className="flex flex-wrap items-end justify-between gap-x-8 gap-y-5">
            <div className="min-w-0">
              <div className="mb-4 flex items-center gap-2.5">
                <span className="h-px w-7 bg-[var(--rg-gold)]" aria-hidden="true" />
                <p className="rg-eyebrow text-[var(--rg-gold)]">Membership &amp; billing</p>
              </div>
              <h1 className="rg-display text-[40px] leading-[1.02] text-[var(--rg-ivory)] sm:text-[52px]">
                Your membership, <span className="rg-serif-italic text-[var(--rg-gold)]">held in confidence.</span>
              </h1>
              <p className="mt-4 max-w-[62ch] text-[13.5px] leading-relaxed text-[var(--rg-stone)]">
                Plan prices and dates are quoted by the server. Early renewals begin the day after your current
                period ends, so there is no gap in your standing.
              </p>
            </div>
            <Link
              href="/payments"
              className="rg-link inline-flex items-center gap-1.5 pb-1 text-[12.5px] font-medium"
            >
              <Receipt className="h-3.5 w-3.5" aria-hidden="true" />
              <span>All payments &amp; receipts</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </header>
        </Reveal>

        {loading ? (
          <div className="space-y-6">
            <Skeleton className="h-48 w-full" />
            <Skeleton className="h-72 w-full" />
            <Skeleton className="h-48 w-full" />
          </div>
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : membership ? (
          <>
            {/* Current period */}
            <Reveal>
              {current ? (
                <section
                  aria-label="Current membership"
                  className="rg-grain relative overflow-hidden rounded-[var(--rg-radius-lg)] border border-[var(--rg-border)] bg-[var(--rg-surface-raised)] shadow-[var(--rg-shadow-panel)]"
                >
                  <div
                    className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-[var(--rg-gold)] via-[rgba(229,185,79,0.35)] to-transparent"
                    aria-hidden="true"
                  />
                  <div className="relative p-6 sm:p-8">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <p className="rg-eyebrow text-[9.5px] text-[var(--rg-stone-dim)]">Current period</p>
                      <StatusBadge status={effStatus ?? current.status} />
                    </div>

                    <div className="mt-6 flex flex-wrap items-end justify-between gap-x-10 gap-y-5">
                      <div>
                        <h2 className="rg-display text-[38px] leading-none text-[var(--rg-ivory)] sm:text-[46px]">
                          {current.plan_name}
                        </h2>
                        <p className="mt-2.5 text-[12px] uppercase tracking-[0.16em] text-[var(--rg-stone)]">
                          {current.duration_days} day period · {formatInr(current.price, 0)}
                        </p>
                      </div>
                      {effStatus === "ACTIVE" ? (
                        <div className="flex items-baseline gap-3">
                          <span className="rg-numeric text-[68px] leading-none text-[var(--rg-gold)] rg-tnum sm:text-[80px]">
                            {Math.max(0, current.days_remaining)}
                          </span>
                          <span className="rg-eyebrow max-w-[70px] text-[9.5px] leading-relaxed text-[var(--rg-stone)]">
                            {current.days_remaining === 1 ? "day left" : "days left"}
                          </span>
                        </div>
                      ) : null}
                    </div>

                    <div className="mt-7 space-y-2">
                      <ProgressBar
                        label="Current membership progress"
                        value={Math.max(0, current.duration_days - current.days_remaining)}
                        max={current.duration_days}
                      />
                      <div className="flex flex-wrap justify-between gap-2 text-[11px] uppercase tracking-[0.1em] text-[var(--rg-stone-dim)] rg-tnum">
                        <span>Started {formatIstDate(current.starts_on)}</span>
                        <span>Ends {formatIstDate(current.ends_on)}</span>
                      </div>
                    </div>

                    {membership.scheduled ? (
                      <div className="mt-5 flex items-start gap-2.5 rounded-[var(--rg-radius-sm)] border border-[rgba(147,179,212,0.24)] bg-[rgba(147,179,212,0.05)] px-3.5 py-2.5 text-[12.5px] text-[var(--rg-ivory-dim)]">
                        <CalendarClock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-info)]" aria-hidden="true" />
                        <span>
                          Next period scheduled:{" "}
                          <strong className="font-semibold text-[var(--rg-ivory)]">{membership.scheduled.plan_name}</strong> (
                          {formatIstDate(membership.scheduled.starts_on)} – {formatIstDate(membership.scheduled.ends_on)}).
                        </span>
                      </div>
                    ) : null}
                  </div>
                </section>
              ) : (
                <EmptyState
                  title="No membership yet"
                  description="You don't have an active or past membership period. Choose a plan below to begin — verified check-ins and programming unlock as soon as the gym confirms your payment."
                />
              )}
            </Reveal>

            {/* Renewal / Plan options */}
            <Reveal delay={0.05}>
              <section aria-label="Available plans">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <p className="rg-eyebrow text-[9.5px] text-[var(--rg-stone-dim)]">The offering</p>
                    <h2 className="rg-display mt-2 text-[32px] leading-tight text-[var(--rg-ivory)]">
                      {current && effStatus === "ACTIVE" ? "Renew your standing" : "Choose your plan"}
                    </h2>
                  </div>
                  <p className="max-w-[44ch] text-[12px] leading-relaxed text-[var(--rg-stone)]">
                    Official ROYAL GYM plans, quoted by the server. Per-day figures are price ÷ period, shown for
                    comparison only.
                  </p>
                </div>

                {blocked ? (
                  <InlineAlert tone="danger" className="mt-5">
                    {membership.renewal.reason || "Renewal is blocked while your membership is suspended. Contact the gym."}
                  </InlineAlert>
                ) : null}

                {plans.length === 0 ? (
                  <p className="mt-6 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-4 py-5 text-[13px] text-[var(--rg-stone)]">
                    Plans are unavailable right now. Please check again shortly, or contact the gym desk.
                  </p>
                ) : (
                  <div className="mt-6 grid gap-5 lg:grid-cols-2">
                    {plans.map((plan) => {
                      const quote = membership.renewal.options?.find((o) => o.plan_code === plan.code);
                      const perDay = perDayPrice(plan);
                      const isBestValue = bestValueCode === plan.code;
                      return (
                        <article
                          key={plan.id}
                          className={`rg-grain relative flex flex-col overflow-hidden rounded-[var(--rg-radius-lg)] border bg-[var(--rg-surface-raised)] shadow-[var(--rg-shadow-panel)] ${
                            isBestValue ? "border-[var(--rg-border-gold)]" : "border-[var(--rg-border)]"
                          }`}
                        >
                          {isBestValue ? (
                            <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-[var(--rg-gold)] via-[rgba(229,185,79,0.35)] to-transparent" aria-hidden="true" />
                          ) : null}
                          <div className="relative flex flex-1 flex-col p-6 sm:p-7">
                            <div className="flex flex-wrap items-start justify-between gap-3">
                              <div>
                                <p className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">
                                  {plan.duration_days} day membership
                                </p>
                                <h3 className="rg-display mt-2 text-[34px] leading-none text-[var(--rg-ivory)]">{plan.name}</h3>
                              </div>
                              {isBestValue ? (
                                <span className="inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)] px-2 py-1 text-[9.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-gold)]">
                                  <Crown className="h-3 w-3" aria-hidden="true" />
                                  Best value
                                </span>
                              ) : null}
                            </div>

                            <div className="mt-6 flex flex-wrap items-baseline gap-x-3 gap-y-1">
                              <span className="rg-numeric text-[52px] leading-none text-[var(--rg-ivory)] rg-tnum">
                                {formatInr(plan.price, 0)}
                              </span>
                              <span className="text-[11px] uppercase tracking-[0.16em] text-[var(--rg-stone)]">
                                for {plan.duration_days} days
                              </span>
                              {perDay !== null ? (
                                <span className={`text-[12.5px] font-medium rg-tnum ${isBestValue ? "text-[var(--rg-gold)]" : "text-[var(--rg-stone)]"}`}>
                                  ≈ {formatInr(perDay, 2)} per day
                                </span>
                              ) : null}
                            </div>

                            <ul className="mt-6 flex-1 space-y-2.5 border-t border-[var(--rg-border)] pt-5">
                              {PLAN_INCLUDES.map((feature) => (
                                <li key={feature} className="flex items-start gap-2.5 text-[13px] leading-snug text-[var(--rg-ivory-dim)]">
                                  <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                                  <span>{feature}</span>
                                </li>
                              ))}
                            </ul>

                            {quote ? (
                              <p className="mt-5 text-[12px] text-[var(--rg-info)] rg-tnum">
                                If purchased today: {formatIstDate(quote.starts_on)} – {formatIstDate(quote.ends_on)}
                              </p>
                            ) : null}

                            <div className="mt-6">
                              {blocked ? (
                                <Button variant="quiet" disabled disabledReason="Suspended memberships cannot be renewed online" className="w-full">
                                  Contact gym to resolve suspension
                                </Button>
                              ) : (
                                <Link href={`/membership/pay?plan=${encodeURIComponent(plan.code)}`} className="block">
                                  <Button className="w-full" variant={isBestValue ? "primary" : "secondary"}>
                                    {current && effStatus === "ACTIVE" ? `Renew with ${plan.name}` : `Choose ${plan.name}`}
                                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                                  </Button>
                                </Link>
                              )}
                            </div>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </section>
            </Reveal>

            {/* Membership history */}
            <Reveal delay={0.05}>
              <Panel title="Membership history" padded={false}>
                <DataTable
                  caption="Membership history"
                  rows={membership.history}
                  rowKey={(r) => r.id}
                  emptyTitle="No membership periods yet"
                  emptyDescription="Your past and scheduled periods will appear here."
                  columns={[
                    { key: "plan", header: "Plan", render: (r) => <span className="font-medium">{r.plan_name}</span> },
                    {
                      key: "period",
                      header: "Period (IST)",
                      render: (r) => (
                        <span className="rg-tnum">
                          {formatIstDate(r.starts_on)} – {formatIstDate(r.ends_on)}
                        </span>
                      ),
                    },
                    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.effective_status ?? r.status} /> },
                    {
                      key: "source",
                      header: "Source",
                      render: (r) => (
                        <span className="text-[var(--rg-stone)]">
                          {r.source === "OFFLINE" ? "Offline payment recorded by gym" : r.source}
                        </span>
                      ),
                    },
                    { key: "price", header: "Price", align: "right", render: (r) => formatInr(r.price) },
                  ]}
                />
              </Panel>
            </Reveal>

            {/* Payment history */}
            <Reveal delay={0.05}>
              <Panel title="Payment history" padded={false}>
                <DataTable
                  caption="Payment history"
                  rows={payments}
                  rowKey={(r) => r.id}
                  emptyTitle="No payments recorded"
                  emptyDescription="Payments and receipts appear here after checkout or offline recording."
                  columns={[
                    { key: "date", header: "Date", render: (r) => formatIstDateTime(r.captured_at ?? r.created_at) },
                    { key: "plan", header: "Plan / Purpose", render: (r) => r.plan_name ?? r.purpose },
                    {
                      key: "provider",
                      header: "Method",
                      render: (r) =>
                        r.simulated
                          ? "Dev simulator"
                          : r.provider === "OFFLINE"
                            ? "Offline · recorded by gym"
                            : r.method ?? r.provider,
                    },
                    { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
                    { key: "amount", header: "Amount", align: "right", render: (r) => formatInr(r.amount) },
                    {
                      key: "receipt",
                      header: "Details",
                      align: "right",
                      render: (r) => (
                        <Link href={`/membership/payments/${r.id}`} className="rg-link inline-flex items-center gap-1 text-[12px] font-medium">
                          <Receipt className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>View</span>
                        </Link>
                      ),
                    },
                  ]}
                />
              </Panel>
            </Reveal>
          </>
        ) : null}
      </div>
    </MemberShell>
  );
}
