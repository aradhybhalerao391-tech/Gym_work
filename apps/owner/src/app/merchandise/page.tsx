"use client";

import * as React from "react";
import { ApiError, apiFetch, formatInr, newIdempotencyKey } from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  Dialog,
  Field,
  Input,
  Panel,
  SectionHeader,
  StatusBadge,
  Tabs,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface ProductVariant {
  id: string;
  size: string;
  sku: string;
  price: string;
  stock_on_hand: number;
  stock_reserved: number;
  available: number;
}

interface ProductRow {
  id: string;
  slug: string;
  name: string;
  model_status: string;
  variants: ProductVariant[];
}

interface OrderRow {
  id: string;
  order_number: string;
  status: string;
  total: string;
  paid: boolean;
  pickup_code: string;
  created_at: string | null;
  member?: { id: string; full_name: string; phone: string | null };
  items: Array<{ id: string; product_name: string; size: string; quantity: number }>;
}

export default function OwnerMerchandisePage() {
  const { push } = useToast();
  const [tab, setTab] = React.useState("catalog");
  const [products, setProducts] = React.useState<ProductRow[]>([]);
  const [orders, setOrders] = React.useState<OrderRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [stockVar, setStockVar] = React.useState<ProductVariant | null>(null);
  const [delta, setDelta] = React.useState("5");
  const [stockNote, setStockNote] = React.useState("");

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, o] = await Promise.all([
        apiFetch<{ data: ProductRow[] }>("/owner/merchandise/products", { audience: "OWNER" }),
        apiFetch<{ data: OrderRow[] }>("/owner/merchandise/orders", { audience: "OWNER" }),
      ]);
      setProducts(p.data);
      setOrders(o.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load merchandise.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const adjustStock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!stockVar) return;
    const d = Number.parseInt(delta, 10);
    try {
      await apiFetch(`/owner/merchandise/variants/${stockVar.id}/stock`, {
        method: "POST",
        audience: "OWNER",
        body: { delta: d, reason: d >= 0 ? "RESTOCK" : "ADJUSTMENT", note: stockNote },
      });
      setStockVar(null);
      setStockNote("");
      push("Stock updated.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not adjust stock.", "danger");
    }
  };

  const recordOrderPayment = async (orderId: string) => {
    try {
      await apiFetch(`/owner/merchandise/orders/${orderId}/record-payment`, {
        method: "POST",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: { method: "CASH", notes: "Paid at desk" },
      });
      push("Pickup payment recorded.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not record payment.", "danger");
    }
  };

  const updateOrderStatus = async (orderId: string, nextStatus: string) => {
    try {
      await apiFetch(`/owner/merchandise/orders/${orderId}`, {
        method: "PATCH",
        audience: "OWNER",
        body: { status: nextStatus },
      });
      push(`Order updated to ${nextStatus}.`, "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update order.", "danger");
    }
  };

  const flatVariants = products.flatMap((p) =>
    p.variants.map((v) => ({ ...v, productName: p.name, modelStatus: p.model_status })),
  );

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Merchandise"
        title="Inventory & pickup orders"
        description="Manage stock levels, 3D model approval status, pickup payments, and order fulfillment."
      />

      <Tabs
        label="Merchandise tabs"
        activeId={tab}
        onChange={setTab}
        items={[
          { id: "catalog", label: "Catalog & stock", count: flatVariants.length },
          { id: "orders", label: "Orders", count: orders.length },
        ]}
      />

      {tab === "catalog" ? (
        <div className="space-y-4">
          {products.map((p) => (
            <Panel
              key={p.id}
              title={p.name}
              description={`Slug: ${p.slug}`}
              actions={<StatusBadge status={p.model_status} label={`3D model: ${p.model_status}`} />}
            >
              <DataTable
                caption={`${p.name} variants`}
                rows={p.variants}
                rowKey={(v) => v.id}
                columns={[
                  { key: "sku", header: "SKU", render: (v) => <span className="rg-mono">{v.sku}</span> },
                  { key: "size", header: "Size", render: (v) => v.size },
                  { key: "price", header: "Price", align: "right", render: (v) => formatInr(v.price) },
                  { key: "hand", header: "On hand", align: "right", render: (v) => v.stock_on_hand },
                  { key: "res", header: "Reserved", align: "right", render: (v) => v.stock_reserved },
                  { key: "avail", header: "Available", align: "right", render: (v) => <strong>{v.available}</strong> },
                  {
                    key: "act",
                    header: "",
                    align: "right",
                    render: (v) => (
                      <Button size="sm" variant="secondary" onClick={() => setStockVar(v)}>
                        Adjust stock
                      </Button>
                    ),
                  },
                ]}
              />
            </Panel>
          ))}
        </div>
      ) : (
        <DataTable
          caption="Merchandise orders"
          rows={orders}
          rowKey={(o) => o.id}
          loading={loading}
          error={error ? { message: error.message, requestId: error.requestId } : null}
          onRetry={() => void load()}
          emptyTitle="No merchandise orders"
          emptyDescription="Reserved member orders appear here."
          columns={[
            { key: "num", header: "Order", render: (o) => <span className="rg-mono font-medium">{o.order_number}</span> },
            { key: "member", header: "Member", render: (o) => o.member?.full_name ?? "—" },
            { key: "code", header: "Pickup code", render: (o) => <span className="rg-mono text-[var(--rg-gold)]">{o.pickup_code}</span> },
            { key: "items", header: "Items", render: (o) => o.items.map((i) => `${i.size}×${i.quantity}`).join(", ") },
            { key: "total", header: "Total", align: "right", render: (o) => formatInr(o.total) },
            { key: "status", header: "Status", render: (o) => <StatusBadge status={o.status} /> },
            {
              key: "actions",
              header: "Actions",
              align: "right",
              render: (o) => (
                <div className="inline-flex gap-1.5">
                  {!o.paid && o.status !== "CANCELLED" && o.status !== "EXPIRED" ? (
                    <Button size="sm" variant="secondary" onClick={() => void recordOrderPayment(o.id)}>
                      Record cash
                    </Button>
                  ) : null}
                  {o.status === "RESERVED" ? (
                    <Button size="sm" variant="quiet" onClick={() => void updateOrderStatus(o.id, "CONFIRMED")}>
                      Confirm
                    </Button>
                  ) : null}
                  {o.status === "CONFIRMED" ? (
                    <Button size="sm" variant="quiet" onClick={() => void updateOrderStatus(o.id, "READY_FOR_PICKUP")}>
                      Ready
                    </Button>
                  ) : null}
                  {o.status === "READY_FOR_PICKUP" && o.paid ? (
                    <Button size="sm" onClick={() => void updateOrderStatus(o.id, "FULFILLED")}>
                      Fulfill
                    </Button>
                  ) : null}
                </div>
              ),
            },
          ]}
        />
      )}

      <Dialog open={Boolean(stockVar)} onClose={() => setStockVar(null)} title={`Adjust stock (${stockVar?.sku ?? ""})`}>
        <form onSubmit={adjustStock} className="space-y-4">
          <Field label="Delta (+ to add, - to remove)" htmlFor="stk-delta" required>
            <Input id="stk-delta" type="number" value={delta} onChange={(e) => setDelta(e.target.value)} required />
          </Field>
          <Field label="Note" htmlFor="stk-note" required>
            <Input id="stk-note" value={stockNote} onChange={(e) => setStockNote(e.target.value)} placeholder="Restock batch or inventory count" required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setStockVar(null)}>Cancel</Button>
            <Button type="submit">Apply adjustment</Button>
          </div>
        </form>
      </Dialog>
    </OwnerShell>
  );
}
