"use client";

import * as React from "react";
import Link from "next/link";
import { Plus } from "lucide-react";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import { Button, DataTable, ErrorState, SectionHeader, Skeleton, StatusBadge } from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface ReportItem {
  id: string;
  category: string;
  subject: string;
  status: string;
  created_at: string | null;
  updated_at: string | null;
}

export default function MemberSupportPage() {
  const [reports, setReports] = React.useState<ReportItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: ReportItem[] }>("/me/reports", { audience: "MEMBER" });
      setReports(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load reports.", requestId: "-" }),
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
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Support"
          title="Problem reports"
          description="Report equipment, hygiene, trainer behaviour, or facility issues directly to the gym owner."
          actions={
            <Link href="/support/new">
              <Button>
                <Plus className="h-4 w-4" aria-hidden="true" />
                Report a problem
              </Button>
            </Link>
          }
        />

        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : (
          <DataTable
            caption="Your problem reports"
            rows={reports}
            rowKey={(r) => r.id}
            emptyTitle="No reports yet"
            emptyDescription="If you notice an equipment or facility issue, submit a report and track responses here."
            columns={[
              { key: "category", header: "Category", render: (r) => <span className="text-[var(--rg-stone)]">{r.category}</span> },
              {
                key: "subject",
                header: "Subject",
                render: (r) => (
                  <Link href={`/support/${r.id}`} className="font-medium text-[var(--rg-ivory)] hover:text-[var(--rg-gold)]">
                    {r.subject}
                  </Link>
                ),
              },
              { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
              { key: "created", header: "Submitted", render: (r) => formatIstDateTime(r.created_at) },
            ]}
          />
        )}
      </div>
    </MemberShell>
  );
}
