"use client";

import * as React from "react";
import Link from "next/link";
import { Receipt } from "lucide-react";
import { ApiError, PaymentRecord, apiFetch, formatInr, formatIstDateTime } from "@royal-gym/shared-types";
import { DataTable, ErrorState, Panel, SectionHeader, Skeleton, StatusBadge } from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface PaymentsPayload {
  data: PaymentRecord[];
  page: { next_cursor: string | null; has_more: boolean };
}

export default function MemberPaymentsPage() {
  const [payments, setPayments] = React.useState<PaymentRecord[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<PaymentsPayload>("/me/payments?limit=50", { audience: "MEMBER" });
      setPayments(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load payments.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  return (
    <MemberShell>
      <div className="space-y-8">
        <SectionHeader
          eyebrow="Payments"
          title="Payment history & receipts"
          description="Only server-verified payments and offline records made by the gym appear here. Development simulator payments are labelled as simulated."
          actions={
            <Link href="/membership" className="text-[13px] text-[var(--rg-gold)] hover:underline">
              Membership & plans
            </Link>
          }
        />

        {loading ? (
          <Skeleton className="h-64 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : (
          <Panel title="All payments" padded={false}>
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
                    <Link
                      href={`/membership/payments/${r.id}`}
                      className="inline-flex items-center gap-1 text-[var(--rg-gold)] hover:underline"
                    >
                      <Receipt className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>View</span>
                    </Link>
                  ),
                },
              ]}
            />
          </Panel>
        )}
      </div>
    </MemberShell>
  );
}
