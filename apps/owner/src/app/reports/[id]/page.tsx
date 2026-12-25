"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import {
  Button,
  ErrorState,
  Field,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface ReportDetail {
  id: string;
  category: string;
  subject: string;
  description: string;
  status: string;
  priority: string;
  attachment_url?: string;
  created_at: string | null;
  member?: { id: string; full_name: string; phone: string | null };
  events: Array<{ id: string; type: string; message: string; created_at: string | null }>;
}

export default function OwnerReportDetailPage() {
  const params = useParams<{ id: string }>();
  const { push } = useToast();
  const [report, setReport] = React.useState<ReportDetail | null>(null);
  const [status, setStatus] = React.useState("IN_REVIEW");
  const [responseText, setResponseText] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<ReportDetail>(`/owner/reports/${params.id}`, { audience: "OWNER" });
      setReport(res);
      setStatus(res.status);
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

  const updateReport = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch(`/owner/reports/${params.id}`, {
        method: "PATCH",
        audience: "OWNER",
        body: { status, response: responseText.trim() || null },
      });
      setResponseText("");
      push("Report updated and audited.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update report.", "danger");
    } finally {
      setSaving(false);
    }
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Problem Report"
        title={report?.subject ?? "Report detail"}
        actions={
          <Link href="/reports" className="text-[13px] text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]">
            Back to queue
          </Link>
        }
      />

      {loading ? (
        <Skeleton className="h-64 w-full" />
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : report ? (
        <div className="grid lg:grid-cols-12 gap-6">
          <div className="lg:col-span-7 space-y-6">
            <Panel
              title={`${report.category} · Submitted by ${report.member?.full_name ?? "Member"}`}
              description={formatIstDateTime(report.created_at)}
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
                    View private attachment (audited, 5-min URL)
                  </a>
                </div>
              ) : null}
            </Panel>

            <Panel title="Timeline">
              <ul className="space-y-3">
                {report.events.map((ev) => (
                  <li key={ev.id} className="border-l-2 border-[var(--rg-border-gold)] pl-3 text-[13px]">
                    <div className="text-[var(--rg-ivory)]">{ev.message}</div>
                    <div className="text-[11px] text-[var(--rg-stone)]">{formatIstDateTime(ev.created_at)}</div>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <div className="lg:col-span-5">
            <Panel title="Respond & update status">
              <form onSubmit={updateReport} className="space-y-4">
                <Field label="Status" htmlFor="rep-status">
                  <Select id="rep-status" value={status} onChange={(e) => setStatus(e.target.value)}>
                    <option value="OPEN">Open</option>
                    <option value="IN_REVIEW">In review</option>
                    <option value="RESOLVED">Resolved (notifies member)</option>
                    <option value="CLOSED">Closed</option>
                  </Select>
                </Field>
                <Field label="Owner response" htmlFor="rep-resp" hint="Required when resolving.">
                  <Textarea
                    id="rep-resp"
                    rows={4}
                    value={responseText}
                    onChange={(e) => setResponseText(e.target.value)}
                    placeholder="Write action taken or response to the member…"
                  />
                </Field>
                <Button type="submit" loading={saving} className="w-full">
                  Update report
                </Button>
              </form>
            </Panel>
          </div>
        </div>
      ) : null}
    </OwnerShell>
  );
}
