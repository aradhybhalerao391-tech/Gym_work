"use client";

import * as React from "react";
import { Download, QrCode, RefreshCw } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import {
  ApiError,
  AttendanceRecord,
  apiFetch,
  formatIstDate,
  formatIstDateTime,
  formatIstTime,
} from "@royal-gym/shared-types";
import {
  Button,
  CopyButton,
  CountdownRing,
  DataTable,
  Dialog,
  Field,
  Input,
  Panel,
  QRCanvas,
  SectionHeader,
  Select,
  Stat,
  StatusBadge,
  Tabs,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface QrTokenResponse {
  qr_payload: string;
  short_code: string;
  expires_at: string;
  ttl_seconds: number;
}

interface TodayResponse {
  date: string;
  counts: { verified: number; self_reported: number; pending: number; rejected: number };
  data: AttendanceRecord[];
}

interface DisputeItem {
  id: string;
  status: string;
  reason: string;
  resolution_note: string | null;
  member: { id: string; full_name: string; phone: string | null };
  attendance: AttendanceRecord;
}

export default function OwnerAttendancePage() {
  const { push } = useToast();
  const reduceMotion = useReducedMotion();
  const [tab, setTab] = React.useState("live");

  const [qr, setQr] = React.useState<QrTokenResponse | null>(null);
  const [secondsLeft, setSecondsLeft] = React.useState(0);
  const [generatingQr, setGeneratingQr] = React.useState(false);

  const [today, setToday] = React.useState<TodayResponse | null>(null);
  const [history, setHistory] = React.useState<AttendanceRecord[]>([]);
  const [disputes, setDisputes] = React.useState<DisputeItem[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [manualOpen, setManualOpen] = React.useState(false);
  const [memberSearch, setMemberSearch] = React.useState("");
  const [memberMatches, setMemberMatches] = React.useState<Array<{ id: string; full_name: string; phone: string }>>([]);
  const [manualMemberId, setManualMemberId] = React.useState("");
  const [manualAction, setManualAction] = React.useState<"VERIFY" | "REJECT">("VERIFY");
  const [manualNote, setManualNote] = React.useState("");

  const generateQr = React.useCallback(async () => {
    setGeneratingQr(true);
    try {
      const tok = await apiFetch<QrTokenResponse>("/owner/qr-tokens", { method: "POST", audience: "OWNER" });
      setQr(tok);
      setSecondsLeft(tok.ttl_seconds);
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not generate QR token.", "danger");
    } finally {
      setGeneratingQr(false);
    }
  }, [push]);

  const loadToday = React.useCallback(async () => {
    try {
      const res = await apiFetch<TodayResponse>("/owner/attendance/today", { audience: "OWNER" });
      setToday(res);
      setError(null);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load today's attendance.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void generateQr();
    void loadToday();
    const poll = window.setInterval(() => {
      if (document.visibilityState === "visible") void loadToday();
    }, 12000);
    return () => window.clearInterval(poll);
  }, [generateQr, loadToday]);

  React.useEffect(() => {
    if (!qr) return;
    const id = window.setInterval(() => {
      const rem = Math.max(0, Math.floor((new Date(qr.expires_at).getTime() - Date.now()) / 1000));
      setSecondsLeft(rem);
    }, 1000);
    return () => window.clearInterval(id);
  }, [qr]);

  React.useEffect(() => {
    if (tab === "history") {
      apiFetch<{ data: AttendanceRecord[] }>("/owner/attendance?limit=100", { audience: "OWNER" })
        .then((r) => setHistory(r.data))
        .catch(() => undefined);
    } else if (tab === "disputes") {
      apiFetch<{ data: DisputeItem[] }>("/owner/attendance/disputes?status=ALL", { audience: "OWNER" })
        .then((r) => setDisputes(r.data))
        .catch(() => undefined);
    }
  }, [tab]);

  React.useEffect(() => {
    if (memberSearch.trim().length < 2) {
      setMemberMatches([]);
      return;
    }
    const t = window.setTimeout(() => {
      apiFetch<{ data: Array<{ id: string; full_name: string; phone: string }> }>(
        `/owner/members?query=${encodeURIComponent(memberSearch.trim())}&limit=8`,
        { audience: "OWNER" },
      )
        .then((r) => setMemberMatches(r.data))
        .catch(() => undefined);
    }, 200);
    return () => window.clearTimeout(t);
  }, [memberSearch]);

  const verifyOrRejectRow = async (id: string, action: "verify" | "reject") => {
    const note = action === "verify" ? "Verified by desk staff" : "Rejected by desk staff";
    try {
      await apiFetch(`/owner/attendance/${id}/${action}`, {
        method: "POST",
        audience: "OWNER",
        body: { note, reason: note },
      });
      push(action === "verify" ? "Attendance verified." : "Attendance rejected.", "success");
      await loadToday();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Action failed.", "danger");
    }
  };

  const submitManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualMemberId) {
      push("Select a member first.", "danger");
      return;
    }
    try {
      await apiFetch("/owner/attendance", {
        method: "POST",
        audience: "OWNER",
        body: { member_user_id: manualMemberId, action: manualAction, note: manualNote },
      });
      setManualOpen(false);
      setManualNote("");
      push("Manual attendance recorded.", "success");
      await loadToday();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not record attendance.", "danger");
    }
  };

  const exportCsv = async () => {
    try {
      const res = await apiFetch<{ url: string }>("/owner/attendance/export.csv", { audience: "OWNER" });
      window.open(res.url, "_blank", "noopener,noreferrer");
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Export failed.", "danger");
    }
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Attendance · Desk operations"
        title="Attendance console"
        description={`Dynamic QR tokens expire automatically; generating a new token revokes the previous one. Today's list refreshes every 12 seconds (IST).${today ? ` Business date ${formatIstDate(today.date)}.` : ""}`}
        actions={
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => setManualOpen(true)}>
              Manual entry
            </Button>
            <Button size="sm" variant="quiet" onClick={() => void exportCsv()}>
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              Export CSV
            </Button>
          </div>
        }
      />

      <Tabs
        label="Attendance views"
        activeId={tab}
        onChange={setTab}
        items={[
          { id: "live", label: "Live desk QR" },
          { id: "history", label: "History" },
          { id: "disputes", label: "Disputes" },
        ]}
      />

      <motion.div
        key={tab}
        initial={{ opacity: 0, y: reduceMotion ? 0 : 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduceMotion ? 0 : 0.22, ease: [0.22, 1, 0.36, 1] }}
      >
      {tab === "live" ? (
        <div className="grid lg:grid-cols-12 gap-6">
          <div className="lg:col-span-5">
            <Panel
              title="Live check-in code"
              description="Tokens are single-display; refreshing generates a new code. Members can also enter the short code below."
              className="border-t-2 border-t-[var(--rg-border-gold)]"
              actions={
                <>
                  {generatingQr ? (
                    <StatusBadge status="PENDING" label="Generating" />
                  ) : qr && secondsLeft > 0 ? (
                    <StatusBadge status="ACTIVE" label="Live" />
                  ) : qr ? (
                    <StatusBadge status="EXPIRED" label="Expired" />
                  ) : null}
                  <Button size="sm" loading={generatingQr} onClick={() => void generateQr()}>
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    New code
                  </Button>
                </>
              }
            >
              <div className="flex flex-col items-center gap-4 py-2">
                <QRCanvas payload={qr?.qr_payload ?? null} expired={Boolean(qr && secondsLeft <= 0)} />
                {qr ? (
                  <>
                    <CountdownRing secondsRemaining={secondsLeft} totalSeconds={qr.ttl_seconds} />
                    <div className="flex items-center gap-3 rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[var(--rg-surface-inset)] px-4 py-2.5">
                      <QrCode className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden="true" />
                      <span className="rg-mono rg-tnum text-[22px] font-semibold tracking-[0.2em] text-[var(--rg-ivory)]">
                        {qr.short_code}
                      </span>
                      <CopyButton value={qr.short_code} label="Copy" />
                    </div>
                    {secondsLeft <= 0 ? (
                      <Button size="sm" variant="secondary" loading={generatingQr} onClick={() => void generateQr()}>
                        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                        Code expired — generate a new one
                      </Button>
                    ) : (
                      <p className="text-center text-[11.5px] text-[var(--rg-stone-dim)]">
                        Expires at {formatIstTime(qr.expires_at)} IST · the numeric countdown above is the
                        authoritative signal.
                      </p>
                    )}
                  </>
                ) : (
                  <p className="text-center text-[12.5px] text-[var(--rg-stone)]" role="status">
                    {generatingQr ? "Generating a check-in code…" : "No active code. Use “New code” to generate one."}
                  </p>
                )}
              </div>
            </Panel>
          </div>

          <div className="lg:col-span-7 space-y-4">
            {today ? (
              <section aria-label="Today's attendance counts" className="grid grid-cols-2 xl:grid-cols-4 gap-2.5">
                <Stat label="Verified" value={today.counts.verified} accent="success" />
                <Stat label="Self-reported" value={today.counts.self_reported} accent="warning" />
                <Stat label="Pending" value={today.counts.pending} accent="gold" />
                <Stat label="Rejected" value={today.counts.rejected} accent="danger" />
              </section>
            ) : null}

            <DataTable
              caption="Today's check-ins"
              rows={today?.data ?? []}
              rowKey={(r) => r.id}
              loading={loading}
              error={error ? { message: error.message, requestId: error.requestId } : null}
              onRetry={() => void loadToday()}
              emptyTitle="No check-ins today"
              emptyDescription="Verified QR scans and self-reported entries for today (IST) appear here."
              columns={[
                { key: "member", header: "Member", render: (r) => r.member?.full_name ?? r.member_user_id },
                { key: "time", header: "Time", render: (r) => formatIstTime(r.checked_in_at) },
                { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
                { key: "method", header: "Method", render: (r) => r.method },
                {
                  key: "act",
                  header: "Actions",
                  align: "right",
                  render: (r) =>
                    r.status === "SELF_REPORTED" || r.status === "PENDING" ? (
                      <div className="inline-flex gap-1.5">
                        <Button size="sm" variant="secondary" onClick={() => void verifyOrRejectRow(r.id, "verify")}>
                          Verify
                        </Button>
                        <Button size="sm" variant="danger" onClick={() => void verifyOrRejectRow(r.id, "reject")}>
                          Reject
                        </Button>
                      </div>
                    ) : (
                      "—"
                    ),
                },
              ]}
            />
          </div>
        </div>
      ) : null}

      {tab === "history" ? (
        <DataTable
          caption="Attendance history"
          rows={history}
          rowKey={(r) => r.id}
          emptyTitle="No attendance history"
          emptyDescription="Attendance records appear here."
          columns={[
            { key: "member", header: "Member", render: (r) => r.member?.full_name ?? r.member_user_id },
            { key: "date", header: "Date (IST)", render: (r) => formatIstDate(r.business_date) },
            { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
            { key: "method", header: "Method", render: (r) => r.method },
            { key: "time", header: "Checked in", render: (r) => formatIstDateTime(r.checked_in_at) },
          ]}
        />
      ) : null}

      {tab === "disputes" ? (
        <DataTable
          caption="Attendance disputes"
          rows={disputes}
          rowKey={(r) => r.id}
          emptyTitle="No disputes"
          emptyDescription="Member attendance disputes will appear here."
          columns={[
            { key: "member", header: "Member", render: (r) => r.member.full_name },
            { key: "date", header: "Date", render: (r) => formatIstDate(r.attendance.business_date) },
            { key: "reason", header: "Reason", render: (r) => r.reason },
            { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
          ]}
        />
      ) : null}
      </motion.div>

      <Dialog open={manualOpen} onClose={() => setManualOpen(false)} title="Manual attendance entry" description="Search for a member and provide a reason for manual verification or rejection.">
        <form onSubmit={submitManual} className="space-y-4">
          <Field label="Search member (min 2 chars)" htmlFor="man-search">
            <Input id="man-search" value={memberSearch} onChange={(e) => setMemberSearch(e.target.value)} placeholder="Type name or phone…" />
          </Field>
          {memberMatches.length > 0 ? (
            <Field label="Select member" htmlFor="man-member" required>
              <Select id="man-member" value={manualMemberId} onChange={(e) => setManualMemberId(e.target.value)} required>
                <option value="">Choose member…</option>
                {memberMatches.map((m) => (
                  <option key={m.id} value={m.id}>{m.full_name} ({m.phone})</option>
                ))}
              </Select>
            </Field>
          ) : null}
          <Field label="Action" htmlFor="man-action">
            <Select id="man-action" value={manualAction} onChange={(e) => setManualAction(e.target.value as "VERIFY" | "REJECT")}>
              <option value="VERIFY">Verify attendance</option>
              <option value="REJECT">Reject attendance</option>
            </Select>
          </Field>
          <Field label="Note / reason" htmlFor="man-note" required>
            <Textarea id="man-note" rows={3} value={manualNote} onChange={(e) => setManualNote(e.target.value)} required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setManualOpen(false)}>Cancel</Button>
            <Button type="submit">Save entry</Button>
          </div>
        </form>
      </Dialog>
    </OwnerShell>
  );
}
