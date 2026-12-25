"use client";

import * as React from "react";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import { DataTable, Drawer, Input, Pagination, Panel, SectionHeader } from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface AuditRow {
  id: string;
  action: string;
  actor_role: string | null;
  entity_type: string | null;
  entity_id: string | null;
  reason: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  request_id: string | null;
  created_at: string | null;
}

export default function OwnerAuditPage() {
  const [rows, setRows] = React.useState<AuditRow[]>([]);
  const [total, setTotal] = React.useState(0);
  const [offset, setOffset] = React.useState(0);
  const [hasMore, setHasMore] = React.useState(false);
  const [actionFilter, setActionFilter] = React.useState("");
  const [selected, setSelected] = React.useState<AuditRow | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const abortRef = React.useRef<AbortController | null>(null);

  const load = React.useCallback(async (nextOffset: number, append: boolean) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: "50", offset: String(nextOffset) });
      if (actionFilter.trim()) params.set("action", actionFilter.trim());
      const res = await apiFetch<{
        data: AuditRow[];
        total: number;
        page: { has_more: boolean; next_offset: number | null };
      }>(`/owner/audit-logs?${params.toString()}`, { audience: "OWNER", signal: controller.signal });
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
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load audit log.", requestId: "-" }),
      );
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [actionFilter]);

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      void load(0, false);
    }, 220);
    return () => {
      window.clearTimeout(timer);
      abortRef.current?.abort();
    };
  }, [load]);

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Audit Trail"
        title="Append-only audit log"
        description="Every sensitive mutation, auth event, and progress access is recorded with request ID and diff."
      />

      <Panel>
        <Input
          aria-label="Filter by action prefix"
          value={actionFilter}
          onChange={(e) => setActionFilter(e.target.value)}
          placeholder="Filter action (e.g. payment.captured, membership.extended)…"
          className="max-w-md"
        />
      </Panel>

      <DataTable
        caption="Audit log"
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading}
        error={error ? { message: error.message, requestId: error.requestId } : null}
        onRetry={() => void load(0, false)}
        onRowClick={setSelected}
        emptyTitle="No audit rows"
        emptyDescription="Actions will appear here."
        columns={[
          { key: "time", header: "Time (IST)", render: (r) => formatIstDateTime(r.created_at) },
          { key: "action", header: "Action", render: (r) => <span className="rg-mono text-[12px] text-[var(--rg-gold)]">{r.action}</span> },
          { key: "role", header: "Actor role", render: (r) => r.actor_role ?? "System" },
          { key: "entity", header: "Entity", render: (r) => (r.entity_type ? `${r.entity_type} (${r.entity_id?.slice(0, 8) ?? ""})` : "—") },
          { key: "reason", header: "Reason", render: (r) => r.reason ?? "—" },
        ]}
      />

      <Pagination total={total} shown={rows.length} hasMore={hasMore} loading={loading} onLoadMore={() => void load(offset, true)} />

      <Drawer open={Boolean(selected)} onClose={() => setSelected(null)} title={selected?.action ?? "Audit detail"}>
        {selected ? (
          <div className="space-y-4 text-[12px]">
            <div>
              <span className="text-[var(--rg-stone)]">Request ID: </span>
              <span className="rg-mono">{selected.request_id ?? "—"}</span>
            </div>
            <div>
              <div className="font-semibold text-[var(--rg-ivory)] mb-1">Before</div>
              <pre className="p-3 rounded bg-[var(--rg-surface-inset)] border border-[var(--rg-border)] overflow-x-auto rg-mono">
                {JSON.stringify(selected.before, null, 2)}
              </pre>
            </div>
            <div>
              <div className="font-semibold text-[var(--rg-ivory)] mb-1">After</div>
              <pre className="p-3 rounded bg-[var(--rg-surface-inset)] border border-[var(--rg-border)] overflow-x-auto rg-mono">
                {JSON.stringify(selected.after, null, 2)}
              </pre>
            </div>
          </div>
        ) : null}
      </Drawer>
    </OwnerShell>
  );
}
