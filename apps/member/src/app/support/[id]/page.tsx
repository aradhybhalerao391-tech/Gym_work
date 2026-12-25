"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import { Button, ErrorState, Panel, SectionHeader, Skeleton, StatusBadge, useToast } from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface ReportDetail {
  id: string;
  category: string;
  subject: string;
  description: string;
  status: string;
  attachment_url?: string;
  created_at: string | null;
  resolved_at: string | null;
  events: Array<{ id: string; type: string; message: string; created_at: string | null }>;
}

export default function MemberSupportDetailPage() {
  const params = useParams<{ id: string }>();
  const { push } = useToast();
  const [report, setReport] = React.useState<ReportDetail | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [closing, setClosing] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<ReportDetail>(`/me/reports/${params.id}`, { audience: "MEMBER" });
      setReport(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load report.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [params.id]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const closeReport = async () => {
    if (!report) return;
    setClosing(true);
    try {
      await apiFetch(`/me/reports/${report.id}/close`, {
        method: "POST",
        audience: "MEMBER",
        body: { reason: "Confirmed fixed by member" },
      });
      push("Report closed.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not close report.", "danger");
    } finally {
      setClosing(false);
    }
  };

  return (
    <MemberShell>
      <div className="max-w-3xl space-y-6">
        <SectionHeader
          eyebrow="Support report"
          title={report?.subject ?? "Report detail"}
          actions={
            <Link href="/support" className="text-[13px] text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]">
              Back to reports
            </Link>
          }
        />

        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : report ? (
          <>
            <Panel
              title={`${report.category} · ${formatIstDateTime(report.created_at)}`}
              actions={<StatusBadge status={report.status} />}
            >
              <p className="text-[14px] text-[var(--rg-ivory)] whitespace-pre-wrap leading-relaxed">
                {report.description}
              </p>
              {report.attachment_url ? (
                <div className="mt-4">
                  <a
                    href={report.attachment_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[13px] text-[var(--rg-gold)] hover:underline"
                  >
                    Open private attachment
                  </a>
                </div>
              ) : null}
              {report.status === "RESOLVED" ? (
                <div className="mt-5 pt-4 border-t border-[var(--rg-border)]">
                  <Button size="sm" loading={closing} onClick={() => void closeReport()}>
                    Confirm resolution &amp; close
                  </Button>
                </div>
              ) : null}
            </Panel>

            <Panel title="Activity timeline">
              <ul className="space-y-3">
                {report.events.map((ev) => (
                  <li key={ev.id} className="border-l-2 border-[var(--rg-border-gold)] pl-3.5 py-1 text-[13px]">
                    <div className="text-[var(--rg-ivory)]">{ev.message}</div>
                    <div className="text-[11px] text-[var(--rg-stone)] mt-0.5">{formatIstDateTime(ev.created_at)}</div>
                  </li>
                ))}
              </ul>
            </Panel>
          </>
        ) : null}
      </div>
    </MemberShell>
  );
}
