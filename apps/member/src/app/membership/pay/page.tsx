"use client";

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, CreditCard, ShieldCheck } from "lucide-react";
import {
  ApiError,
  MembershipRecord,
  PaymentRecord,
  PlanSummary,
  apiFetch,
  formatInr,
  formatIstDate,
  newIdempotencyKey,
} from "@royal-gym/shared-types";
import {
  Button,
  ErrorState,
  InlineAlert,
  KeyValueList,
  Panel,
  Skeleton,
  StatusBadge,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";
import { Reveal } from "@/components/Motion";

declare global {
  interface Window {
    Razorpay?: new (opts: Record<string, unknown>) => { open: () => void };
  }
}

interface CreatedOrderResponse {
  payment_id: string;
  provider: "RAZORPAY" | "SIMULATOR";
  simulated: boolean;
  amount: string;
  currency: string;
  plan: { id: string; code: string; name: string; price: string; duration_days: number };
  razorpay: {
    key_id: string;
    order_id: string;
    amount_paise: number;
    currency: string;
    name: string;
    description: string;
  } | null;
  simulation_note: string | null;
}

interface VerifyResponse {
  verified: boolean;
  status: string;
  message: string;
  membership_blocked: boolean;
  payment: PaymentRecord;
  membership: MembershipRecord | null;
}

function loadRazorpayScript(): Promise<boolean> {
  return new Promise((resolve) => {
    if (typeof window === "undefined") return resolve(false);
    if (window.Razorpay) return resolve(true);
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.async = true;
    script.onload = () => resolve(true);
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

function PayInner() {
  const searchParams = useSearchParams();
  const planCode = (searchParams.get("plan") || "MONTHLY").toUpperCase();

  const [plan, setPlan] = React.useState<PlanSummary | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [idempotencyKey, setIdempotencyKey] = React.useState<string>(() => newIdempotencyKey());
  const [order, setOrder] = React.useState<CreatedOrderResponse | null>(null);
  const [verifying, setVerifying] = React.useState(false);
  const [creating, setCreating] = React.useState(false);
  const [result, setResult] = React.useState<VerifyResponse | null>(null);
  const [actionError, setActionError] = React.useState<string | null>(null);

  React.useEffect(() => {
    let mounted = true;
    setLoading(true);
    apiFetch<PlanSummary[]>("/public/plans", { audience: "MEMBER" })
      .then((list) => {
        if (!mounted) return;
        const matched = list.find((p) => p.code.toUpperCase() === planCode) ?? null;
        if (!matched) {
          setError(
            new ApiError({
              status: 404,
              code: "PLAN_NOT_FOUND",
              message: `Plan ${planCode} was not found or is inactive.`,
              requestId: "-",
            }),
          );
        } else {
          setPlan(matched);
        }
      })
      .catch((err) => {
        if (!mounted) return;
        setError(
          err instanceof ApiError
            ? err
            : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load plan details.", requestId: "-" }),
        );
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [planCode]);

  const startOrder = async () => {
    if (!plan) return;
    setActionError(null);
    setCreating(true);
    try {
      const created = await apiFetch<CreatedOrderResponse>("/me/payments/orders", {
        method: "POST",
        audience: "MEMBER",
        idempotencyKey,
        body: { plan_code: plan.code },
      });
      setOrder(created);
      if (created.provider === "RAZORPAY" && created.razorpay) {
        const ok = await loadRazorpayScript();
        if (!ok || !window.Razorpay) {
          setActionError("Could not load Razorpay Checkout script. Check your network and try again.");
          return;
        }
        const rz = new window.Razorpay({
          key: created.razorpay.key_id,
          amount: created.razorpay.amount_paise,
          currency: created.razorpay.currency,
          name: created.razorpay.name,
          description: created.razorpay.description,
          order_id: created.razorpay.order_id,
          handler: async (resp: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) => {
            setVerifying(true);
            setActionError(null);
            try {
              const verified = await apiFetch<VerifyResponse>("/me/payments/verify", {
                method: "POST",
                audience: "MEMBER",
                body: resp,
              });
              setResult(verified);
            } catch (verErr) {
              setActionError(verErr instanceof ApiError ? verErr.message : "Could not verify payment with the server.");
            } finally {
              setVerifying(false);
            }
          },
        });
        rz.open();
      }
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not create payment order.");
    } finally {
      setCreating(false);
    }
  };

  const runSimulator = async (outcome: "success" | "failure" | "pending") => {
    if (!order) return;
    setVerifying(true);
    setActionError(null);
    try {
      const res = await apiFetch<VerifyResponse>(`/me/payments/${order.payment_id}/simulate`, {
        method: "POST",
        audience: "MEMBER",
        body: { outcome },
      });
      setResult(res);
      if (!res.verified && outcome === "failure") {
        setIdempotencyKey(newIdempotencyKey());
      }
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Simulation request failed.");
    } finally {
      setVerifying(false);
    }
  };

  return (
    <MemberShell>
      <div className="max-w-2xl space-y-8">
        <Reveal>
          <header>
            <Link
              href="/membership"
              className="rg-link inline-flex items-center gap-1.5 text-[12px] font-medium"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back to membership</span>
            </Link>
            <div className="mt-5 flex items-center gap-2.5">
              <span className="h-px w-7 bg-[var(--rg-gold)]" aria-hidden="true" />
              <p className="rg-eyebrow text-[var(--rg-gold)]">Membership checkout</p>
            </div>
            <h1 className="rg-display mt-3 text-[40px] leading-[1.02] text-[var(--rg-ivory)] sm:text-[48px]">
              {plan ? (
                <>
                  Confirm <span className="rg-serif-italic text-[var(--rg-gold)]">{plan.name}.</span>
                </>
              ) : (
                "Confirm plan"
              )}
            </h1>
            <p className="mt-3.5 max-w-[58ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">
              Amount and dates are authoritative on the server. Your membership updates only after the backend
              verifies the payment — never before.
            </p>
          </header>
        </Reveal>

        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} />
        ) : plan ? (
          <>
            {result ? (
              <Reveal>
              <Panel
                title={result.verified ? "Payment confirmed" : "Payment update"}
                description={result.message}
              >
                <div className="space-y-4">
                  <div className="flex items-center gap-3">
                    <StatusBadge status={result.payment.status} />
                    {result.verified ? (
                      <span className="inline-flex items-center gap-1.5 text-[14px] text-[var(--rg-success)]">
                        <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                        Verified by server
                      </span>
                    ) : null}
                  </div>

                  {result.membership_blocked ? (
                    <InlineAlert tone="warning">
                      Payment received, but your membership is currently suspended. The gym team has been notified to activate it once resolved.
                    </InlineAlert>
                  ) : null}

                  <KeyValueList
                    items={[
                      { label: "Amount", value: formatInr(result.payment.amount) },
                      { label: "Plan", value: result.payment.plan_name ?? plan.name },
                      ...(result.membership
                        ? [
                            {
                              label: "Membership period",
                              value: `${formatIstDate(result.membership.starts_on)} – ${formatIstDate(result.membership.ends_on)}`,
                            },
                            { label: "Membership status", value: <StatusBadge status={result.membership.status} /> },
                          ]
                        : []),
                    ]}
                  />

                  <div className="flex flex-wrap gap-3 pt-2">
                    <Link href={`/membership/payments/${result.payment.id}`}>
                      <Button>View payment &amp; receipt</Button>
                    </Link>
                    {!result.verified ? (
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setResult(null);
                          setOrder(null);
                          setIdempotencyKey(newIdempotencyKey());
                        }}
                      >
                        Try another attempt
                      </Button>
                    ) : null}
                  </div>
                </div>
              </Panel>
              </Reveal>
            ) : (
              <Panel title="Order summary">
                <div className="space-y-5">
                  {actionError ? <InlineAlert tone="danger">{actionError}</InlineAlert> : null}

                  <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-b border-[var(--rg-border)] pb-5">
                    <div>
                      <p className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Total due</p>
                      <p className="rg-numeric mt-1.5 text-[56px] leading-none text-[var(--rg-gold)] rg-tnum">
                        {formatInr(plan.price, 0)}
                      </p>
                    </div>
                    <p className="pb-1 text-[11px] uppercase tracking-[0.14em] text-[var(--rg-stone)] rg-tnum">
                      {plan.name} · {plan.duration_days} days
                      {plan.duration_days > 0
                        ? ` · ≈ ${formatInr(Number.parseFloat(plan.price) / plan.duration_days, 2)} per day`
                        : null}
                    </p>
                  </div>

                  <KeyValueList
                    items={[
                      { label: "Plan", value: plan.name },
                      { label: "Duration", value: `${plan.duration_days} days` },
                      { label: "Server-quoted total", value: formatInr(plan.price) },
                    ]}
                  />

                  {!order ? (
                    <Button size="lg" loading={creating} onClick={() => void startOrder()} className="w-full">
                      <CreditCard className="h-4 w-4" aria-hidden="true" />
                      Proceed to pay {formatInr(plan.price, 0)}
                    </Button>
                  ) : order.provider === "SIMULATOR" ? (
                    <div className="rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[var(--rg-surface-inset)] p-4 space-y-4">
                      <InlineAlert tone="warning" title="Development payment simulator">
                        {order.simulation_note || "Razorpay keys are not configured in this environment. No money is collected."}
                      </InlineAlert>
                      <div className="flex flex-wrap gap-2.5">
                        <Button loading={verifying} onClick={() => void runSimulator("success")}>
                          Simulate captured payment
                        </Button>
                        <Button variant="danger" loading={verifying} onClick={() => void runSimulator("failure")}>
                          Simulate failure
                        </Button>
                        <Button variant="quiet" loading={verifying} onClick={() => void runSimulator("pending")}>
                          Simulate pending
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <InlineAlert tone="info">
                        Order created (<span className="rg-mono">{order.razorpay?.order_id}</span>). Complete checkout in the Razorpay window.
                      </InlineAlert>
                      <Button loading={verifying || creating} onClick={() => void startOrder()}>
                        Re-open Razorpay Checkout
                      </Button>
                    </div>
                  )}

                  <p className="flex items-center gap-2 text-[12px] text-[var(--rg-stone)]">
                    <ShieldCheck className="h-4 w-4 text-[var(--rg-gold)] shrink-0" aria-hidden="true" />
                    <span>Idempotent order key attached. Duplicate submissions cannot charge or extend twice.</span>
                  </p>
                </div>
              </Panel>
            )}
          </>
        ) : null}
      </div>
    </MemberShell>
  );
}

export default function MemberPayPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-[var(--rg-midnight)]" />}>
      <PayInner />
    </React.Suspense>
  );
}
