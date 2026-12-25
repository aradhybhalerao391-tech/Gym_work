"use client";

import * as React from "react";
import { ApiError, PlanSummary, apiFetch, formatInr, newIdempotencyKey } from "@royal-gym/shared-types";
import {
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  Input,
  Panel,
  SectionHeader,
  Skeleton,
  Stat,
  StatusBadge,
  Switch,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

export default function OwnerMembershipPlansPage() {
  const { push } = useToast();
  const [plans, setPlans] = React.useState<PlanSummary[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [editing, setEditing] = React.useState<PlanSummary | null>(null);
  const [form, setForm] = React.useState({ name: "", price: "", duration_days: "", active: true });

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: PlanSummary[] }>("/owner/plans", { audience: "OWNER" });
      setPlans(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load plans.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const openEdit = (p: PlanSummary) => {
    setEditing(p);
    setForm({ name: p.name, price: p.price, duration_days: String(p.duration_days), active: p.active });
  };

  const saveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    try {
      await apiFetch(`/owner/plans/${editing.id}`, {
        method: "PATCH",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: {
          name: form.name,
          price_inr: Number.parseFloat(form.price),
          duration_days: Number.parseInt(form.duration_days, 10),
          active: form.active,
        },
      });
      setEditing(null);
      push("Plan updated. Existing memberships keep their original snapshots.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update plan.", "danger");
    }
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Membership Plans"
        title="Plans & pricing"
        description="Existing memberships and historical payments preserve their original price and duration snapshots."
      />

      {loading ? (
        <Skeleton className="h-56 w-full" />
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : plans.length === 0 ? (
        <EmptyState
          title="No plans configured"
          description="No membership plans were returned. Plans added through the API will appear here with their price and duration."
        />
      ) : (
        <>
          <section aria-label="Plan counts" className="grid grid-cols-2 gap-3 md:grid-cols-3">
            <Stat label="Plans" value={plans.length} />
            <Stat label="Active for purchase" value={plans.filter((p) => p.active).length} accent="success" />
            <Stat label="Inactive" value={plans.filter((p) => !p.active).length} />
          </section>

          <div className="grid md:grid-cols-2 gap-4">
            {plans.map((p) => (
              <Panel
                key={p.id}
                title={p.name}
                description={
                  <span className="rg-mono text-[11.5px]">
                    {p.code} · <span className="rg-tnum">{p.duration_days} days</span>
                  </span>
                }
                actions={<StatusBadge status={p.active ? "ACTIVE" : "CANCELLED"} label={p.active ? "Active" : "Inactive"} />}
                className={p.active ? "border-t-2 border-t-[var(--rg-border-gold)]" : undefined}
              >
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <div className="rg-eyebrow text-[9.5px] tracking-[0.18em] text-[var(--rg-stone-dim)]">Price</div>
                    <div className="mt-1.5 rg-numeric rg-tnum text-[42px] leading-none text-[var(--rg-gold)]">
                      {formatInr(p.price)}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="rg-eyebrow text-[9.5px] tracking-[0.18em] text-[var(--rg-stone-dim)]">Duration</div>
                    <div className="mt-1.5 rg-numeric rg-tnum text-[28px] leading-none text-[var(--rg-ivory)]">
                      {p.duration_days}
                      <span className="ml-1.5 text-[14px] text-[var(--rg-stone)]">days</span>
                    </div>
                  </div>
                </div>
                <hr className="rg-hairline-neutral my-4" />
                <div className="flex items-center justify-between gap-3">
                  <p className="text-[11.5px] leading-relaxed text-[var(--rg-stone-dim)]">
                    Edits apply to new purchases only; existing snapshots are preserved.
                  </p>
                  <Button size="sm" variant="secondary" onClick={() => openEdit(p)}>
                    Edit plan
                  </Button>
                </div>
              </Panel>
            ))}
          </div>
        </>
      )}

      <Dialog open={Boolean(editing)} onClose={() => setEditing(null)} title={`Edit ${editing?.code ?? "plan"}`}>
        <form onSubmit={saveEdit} className="space-y-4">
          <InlineAlert tone="info">
            Existing memberships and past payments keep their original price and dates. Current values:{" "}
            <span className="rg-tnum font-medium text-[var(--rg-ivory)]">
              {editing ? `${formatInr(editing.price)} · ${editing.duration_days} days` : "—"}
            </span>
          </InlineAlert>
          <Field label="Plan name" htmlFor="pl-name" required>
            <Input id="pl-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Price (INR)" htmlFor="pl-price" required>
              <Input id="pl-price" type="number" inputMode="decimal" step="0.01" min="0" value={form.price} onChange={(e) => setForm({ ...form, price: e.target.value })} required />
            </Field>
            <Field label="Duration (days)" htmlFor="pl-days" required>
              <Input id="pl-days" type="number" min={1} max={3660} value={form.duration_days} onChange={(e) => setForm({ ...form, duration_days: e.target.value })} required />
            </Field>
          </div>
          <Switch label="Plan active for new purchases" checked={form.active} onCheckedChange={(v) => setForm({ ...form, active: v })} />
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setEditing(null)}>Cancel</Button>
            <Button type="submit">Save changes</Button>
          </div>
        </form>
      </Dialog>
    </OwnerShell>
  );
}
