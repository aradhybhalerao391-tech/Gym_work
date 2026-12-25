"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";
import {
  ApiError,
  PaymentRecord,
  apiFetch,
  formatInr,
  formatIstDateTime,
  newIdempotencyKey,
} from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  Dialog,
  Drawer,
  Field,
  InlineAlert,
  Input,
  KeyValueList,
  Pagination,
  Panel,
  SearchInput,
  SectionHeader,
  Select,
  StatusBadge,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { ReauthDialog } from "@/components/ReauthDialog";

interface PaymentDetail extends PaymentRecord {
  refunds?: Array<{ id: string; amount: string; status: string; reason: string; created_at: string | null }>;
  webhook_events?: Array<{ id: string; event_id: string; event_type: string; status: string; received_at: string | null }>;
}

export default function OwnerPaymentsPage() {
  const { push } = useToast();

  const [rows, setRows] = React.useState<PaymentRecord[]>([]);
  const [total, setTotal] = React.useState(0);
  const [offset, setOffset] = React.useState(0);
  const [hasMore, setHasMore] = React.useState(false);
  const [status, setStatus] = React.useState("");
  const [provider, setProvider] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [selected, setSelected] = React.useState<PaymentDetail | null>(null);
  const [refundOpen, setRefundOpen] = React.useState(false);
  const [refundAmount, setRefundAmount] = React.useState("");
  const [refundReason, setRefundReason] = React.useState("");
  const [reauthOpen, setReauthOpen] = React.useState(false);

  const abortRef = React.useRef<AbortController | null>(null);

  const load = React.useCallback(async (nextOffset: number, append: boolean) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: "25", offset: String(nextOffset) });
      if (status) params.set("status", status);
      if (provider) params.set("provider", provider);
      if (query.trim()) params.set("query", query.trim());
      const res = await apiFetch<{
        data: PaymentRecord[];
        total: number;
        page: { has_more: boolean; next_offset: number | null };
      }>(`/owner/payments?${params.toString()}`, { audience: "OWNER", signal: controller.signal });
      if (controller.signal.aborted) return;
      setRows((prev) => (append ? [...prev, ...res.data] : res.data));
      setTotal(res.total);
      setHasMore(Boolean(res.page?.has_more));
      setOffset(res.page?.next_offset ?? nextOffset + res.data.length);
    } catch (err) {
      if (controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load payments.", requestId: "-" }),
      );
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [status, provider, query]);

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      void load(0, false);
    }, 220);
    return () => {
      window.clearTimeout(timer);
      abortRef.current?.abort();
    };
  }, [load]);

  const openDetail = async (id: string) => {
    try {
      const detail = await apiFetch<PaymentDetail>(`/owner/payments/${id}`, { audience: "OWNER" });
      setSelected(detail);
      setRefundAmount(detail.refundable_amount);
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not load payment detail.", "danger");
    }
  };

  const reconcile = async (id: string) => {
    try {
      await apiFetch(`/owner/payments/${id}/reconcile`, { method: "POST", audience: "OWNER" });
      push("Reconciliation check complete.", "success");
      await openDetail(id);
      await load(0, false);
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Reconciliation failed.", "danger");
    }
  };

  const submitRefund = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!selected) return;
    try {
      await apiFetch(`/owner/payments/${selected.id}/refund`, {
        method: "POST",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: { amount_inr: Number.parseFloat(refundAmount), reason: refundReason },
      });
      setRefundOpen(false);
      setRefundReason("");
      push("Refund recorded.", "success");
      await openDetail(selected.id);
      await load(0, false);
    } catch (err) {
      if (err instanceof ApiError && err.code === "REAUTH_REQUIRED") {
        setReauthOpen(true);
        return;
      }
      push(err instanceof ApiError ? err.message : "Refund failed.", "danger");
    }
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Payments & Reconciliation"
        title="Transactions ledger"
        description="Inspect gateway orders, webhook events, offline desk payments, and audited refunds."
      />

      <Panel>
        <div className="flex flex-wrap items-center gap-3">
          <SearchInput value={query} onChange={setQuery} placeholder="Search member or order/payment ID…" className="flex-1 min-w-[220px]" />
          <Select aria-label="Filter status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-44">
            <option value="">All statuses</option>
            <option value="CAPTURED">Captured</option>
            <option value="PENDING">Pending</option>
            <option value="CREATED">Created</option>
            <option value="FAILED">Failed</option>
            <option value="REFUNDED">Refunded</option>
          </Select>
          <Select aria-label="Filter provider" value={provider} onChange={(e) => setProvider(e.target.value)} className="w-44">
            <option value="">All providers</option>
            <option value="RAZORPAY">Razorpay</option>
            <option value="OFFLINE">Offline</option>
            <option value="SIMULATOR">Simulator</option>
          </Select>
        </div>
      </Panel>

      <DataTable
        caption="Payments ledger"
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading}
        error={error ? { message: error.message, requestId: error.requestId } : null}
        onRetry={() => void load(0, false)}
        emptyTitle="No payments match"
        emptyDescription="Payments appear here as members pay online or offline desk payments are recorded."
        onRowClick={(r) => void openDetail(r.id)}
        columns={[
          { key: "date", header: "Date", render: (r) => formatIstDateTime(r.captured_at ?? r.created_at) },
          { key: "member", header: "Member", render: (r) => r.member?.full_name ?? r.member_user_id },
          { key: "purpose", header: "Plan / Purpose", render: (r) => r.plan_name ?? r.purpose },
          { key: "provider", header: "Provider", render: (r) => (r.simulated ? "Simulator" : r.provider) },
          { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
          { key: "amount", header: "Amount", align: "right", render: (r) => formatInr(r.amount) },
        ]}
      />

      <Pagination total={total} shown={rows.length} hasMore={hasMore} loading={loading} onLoadMore={() => void load(offset, true)} />

      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        title="Payment detail"
        description={selected?.provider_order_id ?? selected?.id}
      >
        {selected ? (
          <div className="space-y-6">
            <KeyValueList
              items={[
                { label: "Status", value: <StatusBadge status={selected.status} /> },
                { label: "Amount", value: formatInr(selected.amount) },
                { label: "Refundable", value: formatInr(selected.refundable_amount) },
                { label: "Provider", value: selected.simulated ? "Simulator" : selected.provider },
                { label: "Order ID", value: <span className="rg-mono text-[12px]">{selected.provider_order_id ?? "—"}</span> },
                { label: "Payment ID", value: <span className="rg-mono text-[12px]">{selected.provider_payment_id ?? "—"}</span> },
                { label: "Created", value: formatIstDateTime(selected.created_at) },
                { label: "Captured", value: formatIstDateTime(selected.captured_at) },
              ]}
            />

            <div className="flex flex-wrap gap-2">
              {selected.provider === "RAZORPAY" ? (
                <Button size="sm" variant="secondary" onClick={() => void reconcile(selected.id)}>
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reconcile with Razorpay
                </Button>
              ) : null}
              {Number.parseFloat(selected.refundable_amount) > 0 && selected.status === "CAPTURED" ? (
                <Button size="sm" variant="danger" onClick={() => setRefundOpen(true)}>
                  {selected.provider === "OFFLINE" ? "Record offline refund" : "Issue refund"}
                </Button>
              ) : null}
            </div>

            {selected.refunds && selected.refunds.length > 0 ? (
              <Panel title="Refunds">
                <ul className="space-y-2 text-[13px]">
                  {selected.refunds.map((rf) => (
                    <li key={rf.id} className="flex justify-between">
                      <span>{rf.reason}</span>
                      <span className="rg-tnum font-medium">{formatInr(rf.amount)} ({rf.status})</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            ) : null}
          </div>
        ) : null}
      </Drawer>

      <Dialog open={refundOpen} onClose={() => setRefundOpen(false)} title="Issue refund" description="Requires recent re-authentication and creates an audit log.">
        <form onSubmit={submitRefund} className="space-y-4">
          {selected?.provider === "OFFLINE" ? (
            <InlineAlert tone="info">This records an offline refund locally; no gateway call is sent.</InlineAlert>
          ) : null}
          <Field label="Amount (INR)" htmlFor="rf-amount" required>
            <Input id="rf-amount" type="number" step="0.01" value={refundAmount} onChange={(e) => setRefundAmount(e.target.value)} required />
          </Field>
          <Field label="Reason" htmlFor="rf-reason" required>
            <Textarea id="rf-reason" rows={3} value={refundReason} onChange={(e) => setRefundReason(e.target.value)} required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setRefundOpen(false)}>Cancel</Button>
            <Button type="submit" variant="danger">Confirm refund</Button>
          </div>
        </form>
      </Dialog>

      <ReauthDialog
        open={reauthOpen}
        onClose={() => setReauthOpen(false)}
        onSuccess={() => {
          setReauthOpen(false);
          void submitRefund();
        }}
      />
    </OwnerShell>
  );
}
