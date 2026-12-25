"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import { DataTable, Panel, SectionHeader, Select, Stat, StatusBadge } from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface ReportRow {
  id: string;
  category: string;
  subject: string;
  status: string;
  priority: string;
  created_at: string | null;
  member?: { id: string; full_name: string; phone: string | null };
}

interface ReportStats {
  total: number;
  by_status: Record<string, number>;
  avg_resolution_hours: number | null;
}

export default function OwnerReportsPage() {
  const router = useRouter();
  const [rows, setRows] = React.useState<ReportRow[]>([]);
  const [stats, setStats] = React.useState<ReportStats | null>(null);
  const [status, setStatus] = React.useState("");
  const [category, setCategory] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: "50" });
      if (status) params.set("status", status);
      if (category) params.set("category", category);
      const [list, st] = await Promise.all([
        apiFetch<{ data: ReportRow[] }>(`/owner/reports?${params.toString()}`, { audience: "OWNER" }),
        apiFetch<ReportStats>("/owner/reports/stats", { audience: "OWNER" }),
      ]);
      setRows(list.data);
      setStats(st);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load reports.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [status, category]);

  React.useEffect(() => {
    void load();
  }, [load]);

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Problem Reports"
        title="Member complaint & facility queue"
        description="Triage equipment, hygiene, trainer, and facility issues. Resolving notifies the member via outbox."
      />

      {stats ? (
        <section className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Stat label="Open" value={stats.by_status?.OPEN ?? 0} accent="danger" />
          <Stat label="In review" value={stats.by_status?.IN_REVIEW ?? 0} accent="warning" />
          <Stat label="Resolved" value={stats.by_status?.RESOLVED ?? 0} accent="success" />
          <Stat
            label="Avg resolution"
            value={stats.avg_resolution_hours !== null && stats.avg_resolution_hours !== undefined ? `${stats.avg_resolution_hours.toFixed(1)}h` : "—"}
          />
        </section>
      ) : null}

      <Panel>
        <div className="flex flex-wrap gap-3">
          <Select aria-label="Filter status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-44">
            <option value="">All statuses</option>
            <option value="OPEN">Open</option>
            <option value="IN_REVIEW">In review</option>
            <option value="RESOLVED">Resolved</option>
            <option value="CLOSED">Closed</option>
          </Select>
          <Select aria-label="Filter category" value={category} onChange={(e) => setCategory(e.target.value)} className="w-48">
            <option value="">All categories</option>
            <option value="EQUIPMENT">Equipment</option>
            <option value="TRAINER">Trainer</option>
            <option value="HYGIENE">Hygiene</option>
            <option value="FACILITY">Facility</option>
            <option value="OTHER">Other</option>
          </Select>
        </div>
      </Panel>

      <DataTable
        caption="Problem reports queue"
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading}
        error={error ? { message: error.message, requestId: error.requestId } : null}
        onRetry={() => void load()}
        emptyTitle="No reports in queue"
        emptyDescription="Submitted member problem reports appear here."
        onRowClick={(r) => router.push(`/reports/${r.id}`)}
        columns={[
          { key: "member", header: "Member", render: (r) => r.member?.full_name ?? "—" },
          { key: "category", header: "Category", render: (r) => r.category },
          { key: "subject", header: "Subject", render: (r) => <span className="font-medium">{r.subject}</span> },
          { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
          { key: "created", header: "Submitted", render: (r) => formatIstDateTime(r.created_at) },
        ]}
      />
    </OwnerShell>
  );
}
