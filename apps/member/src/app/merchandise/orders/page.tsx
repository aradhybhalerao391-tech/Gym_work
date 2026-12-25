"use client";

import * as React from "react";
import Link from "next/link";
import { ApiError, apiFetch, formatInr, formatIstDateTime } from "@royal-gym/shared-types";
import { Button, EmptyState, ErrorState, Panel, SectionHeader, Skeleton, StatusBadge, useToast } from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface MerchOrder {
  id: string;
  order_number: string;
  status: string;
  total: string;
  paid: boolean;
  pickup_code: string;
  reserved_until: string | null;
  items: Array<{ id: string; product_name: string; size: string; quantity: number; unit_price: string }>;
  created_at: string | null;
}

export default function MemberMerchOrdersPage() {
  const { push } = useToast();
  const [orders, setOrders] = React.useState<MerchOrder[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: MerchOrder[] }>("/me/merchandise/orders", { audience: "MEMBER" });
      setOrders(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load orders.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const cancelOrder = async (id: string) => {
    try {
      await apiFetch(`/me/merchandise/orders/${id}/cancel`, { method: "POST", audience: "MEMBER" });
      push("Reservation cancelled and stock released.", "info");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not cancel order.", "danger");
    }
  };

  return (
    <MemberShell>
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Merchandise"
          title="Your orders & pickup codes"
          actions={
            <Link href="/merchandise">
              <Button variant="secondary">Browse store</Button>
            </Link>
          }
        />

        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : orders.length === 0 ? (
          <EmptyState
            title="No merchandise orders yet"
            description="Reserve apparel from the merchandise page to get a pickup code."
            action={<Link href="/merchandise"><Button>View merchandise</Button></Link>}
          />
        ) : (
          <div className="space-y-4">
            {orders.map((o) => (
              <Panel
                key={o.id}
                title={`Order ${o.order_number}`}
                description={`Placed ${formatIstDateTime(o.created_at)}`}
                actions={<StatusBadge status={o.status} />}
              >
                <div className="space-y-3 text-[13px]">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      Pickup code: <span className="rg-mono font-semibold text-[var(--rg-gold)]">{o.pickup_code}</span>
                    </div>
                    <div className="rg-tnum font-semibold text-[var(--rg-ivory)]">
                      Total: {formatInr(o.total)} · {o.paid ? "Paid" : "Pay at gym pickup"}
                    </div>
                  </div>
                  <ul className="space-y-1 text-[var(--rg-stone)]">
                    {o.items.map((item) => (
                      <li key={item.id}>
                        {item.product_name} · Size {item.size} × {item.quantity} ({formatInr(item.unit_price)})
                      </li>
                    ))}
                  </ul>
                  {o.status === "RESERVED" ? (
                    <div className="pt-2 flex items-center justify-between gap-3 border-t border-[var(--rg-border)]">
                      <span className="text-[12px] text-[var(--rg-stone)]">
                        Held until {formatIstDateTime(o.reserved_until)}
                      </span>
                      <Button size="sm" variant="danger" onClick={() => void cancelOrder(o.id)}>
                        Cancel reservation
                      </Button>
                    </div>
                  ) : null}
                </div>
              </Panel>
            ))}
          </div>
        )}
      </div>
    </MemberShell>
  );
}
