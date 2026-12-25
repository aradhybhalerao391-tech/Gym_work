"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Download } from "lucide-react";
import {
  ApiError,
  MembershipRecord,
  PaymentRecord,
  apiFetch,
  formatInr,
  formatIstDate,
  formatIstDateTime,
} from "@royal-gym/shared-types";
import { Button, ErrorState, InlineAlert, KeyValueList, Panel, Skeleton, StatusBadge } from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";
import { Reveal } from "@/components/Motion";

interface PaymentDetail extends PaymentRecord {
  membership?: MembershipRecord | null;
  refunds?: Array<{ id: string; amount: string; status: string; reason: string; created_at: string | null }>;
}

export default function MemberPaymentDetailPage() {
  const params = useParams<{ id: string }>();
  const [payment, setPayment] = React.useState<PaymentDetail | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [receiptLoading, setReceiptLoading] = React.useState(false);
  const [receiptError, setReceiptError] = React.useState<string | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<PaymentDetail>(`/me/payments/${params.id}`, { audience: "MEMBER" });
      setPayment(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load payment details.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [params.id]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const openReceipt = async () => {
    if (!payment) return;
    setReceiptLoading(true);
    setReceiptError(null);
    try {
      const res = await apiFetch<{ url: string }>(`/me/payments/${payment.id}/receipt`, { audience: "MEMBER" });
      window.open(res.url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setReceiptError(err instanceof ApiError ? err.message : "Could not generate receipt.");
    } finally {
      setReceiptLoading(false);
    }
  };

  return (
    <MemberShell>
      <div className="max-w-3xl space-y-8">
        <Reveal>
          <header>
            <Link href="/membership" className="rg-link inline-flex items-center gap-1.5 text-[12px] font-medium">
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back to membership</span>
            </Link>
            <div className="mt-5 flex items-center gap-2.5">
              <span className="h-px w-7 bg-[var(--rg-gold)]" aria-hidden="true" />
              <p className="rg-eyebrow text-[var(--rg-gold)]">Payment record</p>
            </div>
            <h1 className="rg-display mt-3 text-[40px] leading-[1.02] text-[var(--rg-ivory)] sm:text-[48px]">
              Transaction <span className="rg-serif-italic text-[var(--rg-gold)]">detail.</span>
            </h1>
            <p className="mt-3.5 max-w-[58ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">
              The server record for this payment. Amounts, identifiers and dates are shown exactly as recorded.
            </p>
          </header>
        </Reveal>

        {loading ? (
          <Skeleton className="h-64 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : payment ? (
          <>
            <Panel
              title={payment.plan_name ?? payment.purpose}
              actions={<StatusBadge status={payment.status} />}
            >
              {receiptError ? <InlineAlert tone="danger" className="mb-4">{receiptError}</InlineAlert> : null}
              <div className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-2 border-b border-[var(--rg-border)] pb-5">
                <div>
                  <p className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Amount</p>
                  <p className="rg-numeric mt-1.5 text-[56px] leading-none text-[var(--rg-ivory)] rg-tnum">
                    {formatInr(payment.amount, 0)}
                  </p>
                </div>
                <p className="pb-1 text-[11px] uppercase tracking-[0.14em] text-[var(--rg-stone)]">
                  {payment.plan_name ?? payment.purpose}
                </p>
              </div>
              <KeyValueList
                items={[
                  { label: "Amount", value: formatInr(payment.amount) },
                  { label: "Refunded", value: formatInr(payment.refunded_amount) },
                  {
                    label: "Provider / Method",
                    value: payment.simulated ? "Development simulator" : payment.provider === "OFFLINE" ? "Offline payment recorded by gym" : `${payment.provider} (${payment.method ?? "—"})`,
                  },
                  { label: "Order ID", value: <span className="rg-mono text-[12px]">{payment.provider_order_id ?? "—"}</span> },
                  { label: "Payment ID", value: <span className="rg-mono text-[12px]">{payment.provider_payment_id ?? "—"}</span> },
                  { label: "Created", value: formatIstDateTime(payment.created_at) },
                  { label: "Captured", value: formatIstDateTime(payment.captured_at) },
                  ...(payment.membership
                    ? [
                        {
                          label: "Linked membership",
                          value: `${formatIstDate(payment.membership.starts_on)} – ${formatIstDate(payment.membership.ends_on)} (${payment.membership.status})`,
                        },
                      ]
                    : []),
                ]}
              />

              {payment.status === "CAPTURED" ? (
                <div className="mt-5">
                  <Button loading={receiptLoading} onClick={() => void openReceipt()}>
                    <Download className="h-4 w-4" aria-hidden="true" />
                    Download PDF receipt
                  </Button>
                </div>
              ) : null}
            </Panel>

            {payment.refunds && payment.refunds.length > 0 ? (
              <Panel title="Refunds">
                <ul className="divide-y divide-[var(--rg-border)]">
                  {payment.refunds.map((r) => (
                    <li key={r.id} className="py-3 flex items-center justify-between text-[13px]">
                      <div>
                        <div className="font-medium text-[var(--rg-ivory)]">{formatInr(r.amount)}</div>
                        <div className="text-[12px] text-[var(--rg-stone)]">{r.reason}</div>
                      </div>
                      <StatusBadge status={r.status} />
                    </li>
                  ))}
                </ul>
              </Panel>
            ) : null}
          </>
        ) : null}
      </div>
    </MemberShell>
  );
}
