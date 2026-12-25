"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ApiError,
  AttendanceRecord,
  MemberCredentials,
  MembershipRecord,
  OwnerMemberAccount,
  PaymentRecord,
  PlanSummary,
  apiFetch,
  formatInr,
  formatIstDate,
  formatIstDateTime,
  newIdempotencyKey,
} from "@royal-gym/shared-types";
import { ownerResetCredentialsSchema } from "@royal-gym/validation";
import {
  Button,
  ConfirmDialog,
  CopyButton,
  DataTable,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  Input,
  KeyValueList,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  Stat,
  StatusBadge,
  Tabs,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { ReauthDialog } from "@/components/ReauthDialog";

interface MemberDetailData {
  member: {
    id: string;
    full_name: string;
    phone: string;
    email: string | null;
    username?: string | null;
    must_change_password?: boolean;
    status: string;
    effective_status: string;
    joined_at: string | null;
  };
  account: OwnerMemberAccount;
  memberships: { current: MembershipRecord | null; scheduled: MembershipRecord | null; history: MembershipRecord[] };
  attendance: { current_streak: number; longest_streak: number; verified_total: number; month_verified: number; month_self_reported: number; recent: AttendanceRecord[] };
  payments: { count: number; captured_total: string; refunded_total: string };
  reports: { total: number; open: number };
  progress_sharing: "PRIVATE" | "SUMMARY" | "PHOTOS";
  notes: string | null;
}

export default function OwnerMemberDetailPage() {
  const params = useParams<{ id: string }>();
  const { push } = useToast();

  const [tab, setTab] = React.useState("overview");
  const [detail, setDetail] = React.useState<MemberDetailData | null>(null);
  const [payments, setPayments] = React.useState<PaymentRecord[]>([]);
  const [plans, setPlans] = React.useState<PlanSummary[]>([]);
  const [progress, setProgress] = React.useState<{ progress_sharing: string; data: Array<Record<string, unknown>>; photos: Array<{ id: string; pose: string; taken_on: string }> } | null>(null);
  const [progressBlocked, setProgressBlocked] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [extendOpen, setExtendOpen] = React.useState(false);
  const [extendDays, setExtendDays] = React.useState("7");
  const [extendReason, setExtendReason] = React.useState("");

  const [offlineOpen, setOfflineOpen] = React.useState(false);
  const [offlinePlan, setOfflinePlan] = React.useState("MONTHLY");
  const [offlineMethod, setOfflineMethod] = React.useState<"CASH" | "OTHER">("CASH");
  const [offlineRef, setOfflineRef] = React.useState("");
  const [offlineNote, setOfflineNote] = React.useState("");

  const [reasonDialog, setReasonDialog] = React.useState<"suspend" | "resume" | "cancel" | null>(null);
  const [actionReason, setActionReason] = React.useState("");
  const [reauthOpen, setReauthOpen] = React.useState(false);
  const [pendingAction, setPendingAction] = React.useState<(() => Promise<void>) | null>(null);

  const [notifyOpen, setNotifyOpen] = React.useState(false);
  const [notifyTitle, setNotifyTitle] = React.useState("");
  const [notifyBody, setNotifyBody] = React.useState("");

  const [resetOpen, setResetOpen] = React.useState(false);
  const [resetUsername, setResetUsername] = React.useState("");
  const [resetPassword, setResetPassword] = React.useState("");
  const [resetError, setResetError] = React.useState<string | null>(null);
  const [resetFieldError, setResetFieldError] = React.useState<string | null>(null);
  const [resetting, setResetting] = React.useState(false);
  const [resetResult, setResetResult] = React.useState<{ credentials: MemberCredentials; must_change_password: boolean } | null>(null);

  const [revokeOpen, setRevokeOpen] = React.useState(false);
  const [revoking, setRevoking] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [d, pay, pl] = await Promise.all([
        apiFetch<MemberDetailData>(`/owner/members/${params.id}`, { audience: "OWNER" }),
        apiFetch<{ data: PaymentRecord[] }>(`/owner/members/${params.id}/payments`, { audience: "OWNER" }),
        apiFetch<{ data: PlanSummary[] }>("/owner/plans", { audience: "OWNER" }),
      ]);
      setDetail(d);
      setPayments(pay.data);
      setPlans(pl.data.filter((p) => p.active));
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load member.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [params.id]);

  React.useEffect(() => {
    void load();
  }, [load]);

  React.useEffect(() => {
    if (tab !== "progress") return;
    setProgressBlocked(null);
    apiFetch<{ progress_sharing: string; data: Array<Record<string, unknown>>; photos: Array<{ id: string; pose: string; taken_on: string }> }>(
      `/owner/members/${params.id}/progress`,
      { audience: "OWNER" },
    )
      .then(setProgress)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 403) {
          setProgressBlocked(err.message);
          setProgress(null);
        }
      });
  }, [tab, params.id]);

  const submitExtend = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch(`/owner/members/${params.id}/membership/extend`, {
        method: "POST",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: { days: Number.parseInt(extendDays, 10), reason: extendReason },
      });
      setExtendOpen(false);
      setExtendReason("");
      push("Membership extended.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not extend membership.", "danger");
    }
  };

  const submitOffline = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch(`/owner/members/${params.id}/payments/offline`, {
        method: "POST",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: { plan_code: offlinePlan, method: offlineMethod, reference: offlineRef || null, notes: offlineNote || null },
      });
      setOfflineOpen(false);
      setOfflineRef("");
      setOfflineNote("");
      push("Offline payment recorded and membership updated.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not record offline payment.", "danger");
    }
  };

  const runReasonAction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reasonDialog) return;
    const exec = async () => {
      await apiFetch(`/owner/members/${params.id}/membership/${reasonDialog}`, {
        method: "POST",
        audience: "OWNER",
        body: { reason: actionReason },
      });
      setReasonDialog(null);
      setActionReason("");
      push(`Membership ${reasonDialog} completed.`, "success");
      await load();
    };
    try {
      await exec();
    } catch (err) {
      if (err instanceof ApiError && err.code === "REAUTH_REQUIRED") {
        setPendingAction(() => exec);
        setReauthOpen(true);
        return;
      }
      push(err instanceof ApiError ? err.message : "Action failed.", "danger");
    }
  };

  const sendNotification = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch(`/owner/members/${params.id}/notifications`, {
        method: "POST",
        audience: "OWNER",
        body: { title: notifyTitle, body: notifyBody },
      });
      setNotifyOpen(false);
      setNotifyTitle("");
      setNotifyBody("");
      push("In-app notification queued.", "success");
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Failed to send notification.", "danger");
    }
  };

  const openResetDialog = () => {
    setResetUsername(detail?.account.username ?? "");
    setResetPassword("");
    setResetError(null);
    setResetFieldError(null);
    setResetResult(null);
    setResetOpen(true);
  };

  const closeResetDialog = () => {
    setResetOpen(false);
    setResetResult(null);
    setResetUsername("");
    setResetPassword("");
    setResetError(null);
    setResetFieldError(null);
  };

  const submitResetCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    setResetError(null);
    setResetFieldError(null);
    // Email-derived usernames are valid as stored; only validate when the owner changes it.
    const currentUsername = detail?.account.username ?? "";
    const nextUsername = resetUsername.trim();
    const nextPassword = resetPassword.trim();
    const payload: { username?: string; new_password?: string } = {};
    if (nextUsername && nextUsername !== currentUsername) {
      const parsed = ownerResetCredentialsSchema.safeParse({ username: nextUsername });
      if (!parsed.success) {
        setResetFieldError(parsed.error.issues[0]?.message ?? "Enter a valid username.");
        return;
      }
      if (parsed.data.username) payload.username = parsed.data.username;
    }
    if (nextPassword) {
      if (nextPassword.length < 6 || nextPassword.length > 128) {
        setResetError("New password must be 6–128 characters long.");
        return;
      }
      payload.new_password = nextPassword;
    }
    setResetting(true);
    try {
      const res = await apiFetch<{ credentials: MemberCredentials; must_change_password: boolean }>(
        `/owner/members/${params.id}/reset-credentials`,
        {
          method: "POST",
          audience: "OWNER",
          body: payload,
        },
      );
      setResetResult(res);
      setResetPassword("");
      push("Member password updated. All member sessions revoked.", "success");
      await load();
    } catch (err) {
      if (err instanceof ApiError) {
        if (
          err.code === "USERNAME_TAKEN" ||
          err.code === "INVALID_USERNAME" ||
          err.code === "USERNAME_EXISTS"
        ) {
          setResetFieldError(err.message);
        } else {
          setResetError(err.message);
        }
      } else {
        setResetError("Could not reset credentials. Try again.");
      }
    } finally {
      setResetting(false);
    }
  };

  const submitRevokeSessions = async () => {
    setRevoking(true);
    try {
      const res = await apiFetch<{ revoked: number }>(`/owner/members/${params.id}/revoke-sessions`, {
        method: "POST",
        audience: "OWNER",
      });
      setRevokeOpen(false);
      push(
        res.revoked > 0
          ? `Revoked ${res.revoked} active member session${res.revoked === 1 ? "" : "s"}.`
          : "No active member sessions to revoke.",
        "info",
      );
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not revoke member sessions.", "danger");
    } finally {
      setRevoking(false);
    }
  };

  const currentM = detail?.memberships.current ?? null;
  const eff = detail?.member.effective_status ?? "NONE";

  return (
    <OwnerShell>
      {loading ? (
        <Skeleton className="h-72 w-full" />
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : detail ? (
        <>
          <SectionHeader
            eyebrow="Member record"
            title={detail.member.full_name}
            description={`${detail.member.phone} · ${detail.member.email ?? "No email"} · Joined ${formatIstDate(detail.member.joined_at)}${
              detail.account.username ? ` · @${detail.account.username}` : ""
            }`}
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={eff === "NONE" ? "EXPIRED" : eff} label={eff === "NONE" ? "No membership" : undefined} />
                {detail.account.must_change_password ? (
                  <StatusBadge status="WARNING" tone="warning" label="Password setup pending" />
                ) : null}
                <Button size="sm" onClick={() => setOfflineOpen(true)}>Record offline payment</Button>
                {currentM ? (
                  <>
                    <Button size="sm" variant="secondary" onClick={() => setExtendOpen(true)}>Extend</Button>
                    {eff === "SUSPENDED" ? (
                      <Button size="sm" variant="secondary" onClick={() => setReasonDialog("resume")}>Resume</Button>
                    ) : eff === "ACTIVE" || eff === "SCHEDULED" ? (
                      <Button size="sm" variant="quiet" onClick={() => setReasonDialog("suspend")}>Suspend</Button>
                    ) : null}
                    {eff !== "CANCELLED" ? (
                      <Button size="sm" variant="danger" onClick={() => setReasonDialog("cancel")}>Cancel</Button>
                    ) : null}
                  </>
                ) : null}
                <Button size="sm" variant="quiet" onClick={() => setNotifyOpen(true)}>Message</Button>
              </div>
            }
          />

          <Tabs
            label="Member detail sections"
            activeId={tab}
            onChange={setTab}
            items={[
              { id: "overview", label: "Overview" },
              { id: "memberships", label: "Memberships", count: detail.memberships.history.length },
              { id: "payments", label: "Payments", count: payments.length },
              { id: "attendance", label: "Attendance" },
              { id: "progress", label: "Progress" },
              { id: "security", label: "Security" },
            ]}
          />

          {tab === "overview" ? (
            <div className="grid lg:grid-cols-12 gap-6">
              <div className="lg:col-span-6 space-y-6">
                <Panel title="Current membership">
                  {currentM ? (
                    <KeyValueList
                      items={[
                        { label: "Plan", value: currentM.plan_name },
                        { label: "Status", value: <StatusBadge status={eff} /> },
                        { label: "Period (IST)", value: `${formatIstDate(currentM.starts_on)} – ${formatIstDate(currentM.ends_on)}` },
                        { label: "Days remaining", value: currentM.days_remaining },
                        ...(detail.memberships.scheduled
                          ? [{ label: "Scheduled next", value: `${detail.memberships.scheduled.plan_name} (${formatIstDate(detail.memberships.scheduled.starts_on)})` }]
                          : []),
                      ]}
                    />
                  ) : (
                    <EmptyState title="No membership yet" description="Use Record offline payment to activate a plan." />
                  )}
                </Panel>
              </div>
              <div className="lg:col-span-6 space-y-6">
                <div className="grid grid-cols-2 gap-3">
                  <Stat label="Verified streak" value={`${detail.attendance.current_streak} d`} />
                  <Stat label="Verified this month" value={detail.attendance.month_verified} accent="success" />
                  <Stat label="Lifetime captured" value={formatInr(detail.payments.captured_total)} accent="gold" />
                  <Stat label="Open reports" value={detail.reports.open} />
                </div>
                <Panel
                  title="Member access"
                  actions={
                    <Button size="sm" variant="quiet" onClick={() => setTab("security")}>
                      Manage security
                    </Button>
                  }
                >
                  <KeyValueList
                    items={[
                      {
                        label: "Username",
                        value: detail.account.username ? (
                          <span className="rg-mono text-[12.5px]">{detail.account.username}</span>
                        ) : (
                          "Not issued"
                        ),
                      },
                      {
                        label: "Password status",
                        value: detail.account.must_change_password
                          ? "Temporary password active — member must set a new password"
                          : detail.account.has_password
                            ? "Personal password active"
                            : "No password set",
                      },
                      { label: "Active sessions", value: detail.account.active_sessions },
                    ]}
                  />
                </Panel>
              </div>
            </div>
          ) : null}

          {tab === "memberships" ? (
            <DataTable
              caption="Membership history"
              rows={detail.memberships.history}
              rowKey={(r) => r.id}
              columns={[
                { key: "plan", header: "Plan", render: (r) => r.plan_name },
                { key: "period", header: "Period", render: (r) => `${formatIstDate(r.starts_on)} – ${formatIstDate(r.ends_on)}` },
                { key: "status", header: "Status", render: (r) => <StatusBadge status={r.effective_status ?? r.status} /> },
                { key: "source", header: "Source", render: (r) => r.source },
                { key: "price", header: "Price", align: "right", render: (r) => formatInr(r.price) },
              ]}
            />
          ) : null}

          {tab === "payments" ? (
            <DataTable
              caption="Member payments"
              rows={payments}
              rowKey={(r) => r.id}
              columns={[
                { key: "date", header: "Date", render: (r) => formatIstDateTime(r.captured_at ?? r.created_at) },
                { key: "plan", header: "Plan", render: (r) => r.plan_name ?? r.purpose },
                { key: "provider", header: "Provider", render: (r) => r.provider },
                { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
                { key: "amount", header: "Amount", align: "right", render: (r) => formatInr(r.amount) },
              ]}
            />
          ) : null}

          {tab === "attendance" ? (
            <DataTable
              caption="Recent attendance"
              rows={detail.attendance.recent}
              rowKey={(r) => r.id}
              columns={[
                { key: "date", header: "Date (IST)", render: (r) => formatIstDate(r.business_date) },
                { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
                { key: "method", header: "Method", render: (r) => r.method },
                { key: "time", header: "Timestamp", render: (r) => formatIstDateTime(r.checked_in_at) },
              ]}
            />
          ) : null}

          {tab === "progress" ? (
            progressBlocked ? (
              <InlineAlert tone="info">{progressBlocked}</InlineAlert>
            ) : progress ? (
              <Panel title={`Shared progress (${progress.progress_sharing})`} description="Every owner view of member progress is recorded in the audit log.">
                <p className="text-[13px] text-[var(--rg-stone)]">
                  Entries: {progress.data.length} · Photos accessible: {progress.photos.length}
                </p>
              </Panel>
            ) : (
              <Skeleton className="h-32 w-full" />
            )
          ) : null}

          {tab === "security" ? (
            <div className="grid lg:grid-cols-12 gap-6">
              <div className="lg:col-span-7">
                <Panel
                  title="Sign-in credentials"
                  description="Usernames are lowercased and unique. Reset issues a new one-time temporary password and revokes every active member session."
                >
                  <KeyValueList
                    items={[
                      {
                        label: "Username",
                        value: detail.account.username ? (
                          <span className="rg-mono text-[12.5px] text-[var(--rg-ivory)]">{detail.account.username}</span>
                        ) : (
                          "Not issued"
                        ),
                      },
                      {
                        label: "Credential state",
                        value: detail.account.must_change_password ? (
                          <StatusBadge status="WARNING" tone="warning" label="Temporary password active" />
                        ) : detail.account.has_password ? (
                          <StatusBadge status="ACTIVE" tone="success" label="Personal password active" />
                        ) : (
                          <StatusBadge status="INACTIVE" tone="stone" label="No password set" />
                        ),
                      },
                      {
                        label: "Password hash",
                        value: detail.account.has_password ? "Argon2id (stored)" : "Not set",
                      },
                      {
                        label: "Password last changed",
                        value: detail.account.password_changed_at
                          ? formatIstDateTime(detail.account.password_changed_at)
                          : "Never — member has not completed password setup",
                      },
                      {
                        label: "Active member sessions",
                        value: `${detail.account.active_sessions} active`,
                      },
                    ]}
                  />
                  <div className="mt-5 flex flex-wrap gap-2 border-t border-[var(--rg-border)] pt-4">
                    <Button size="sm" onClick={openResetDialog}>
                      Reset credentials
                    </Button>
                    <Button
                      size="sm"
                      variant="quiet"
                      disabled={detail.account.active_sessions === 0}
                      disabledReason="No active sessions to revoke"
                      onClick={() => setRevokeOpen(true)}
                    >
                      Revoke all sessions
                    </Button>
                  </div>
                </Panel>
              </div>
              <div className="lg:col-span-5">
                <Panel title="Security notes">
                  <ul className="space-y-3 text-[12.5px] leading-relaxed text-[var(--rg-stone)]">
                    <li className="flex gap-2.5">
                      <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-[var(--rg-gold)]" aria-hidden="true" />
                      <span>
                        Temporary passwords are generated server-side, displayed once, and never stored in plaintext
                        or written to audit logs.
                      </span>
                    </li>
                    <li className="flex gap-2.5">
                      <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-[var(--rg-gold)]" aria-hidden="true" />
                      <span>
                        While <span className="rg-mono text-[11.5px]">must_change_password</span> is set, only the
                        session, change-password, and logout routes are available to the member.
                      </span>
                    </li>
                    <li className="flex gap-2.5">
                      <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-[var(--rg-gold)]" aria-hidden="true" />
                      <span>
                        Completing password setup rotates the session and invalidates every other device. Resetting
                        credentials or revoking sessions is recorded in the audit log.
                      </span>
                    </li>
                  </ul>
                </Panel>
              </div>
            </div>
          ) : null}

          <div className="pt-2">
            <Link href="/members" className="text-[13px] text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]">
              ← Back to member directory
            </Link>
          </div>
        </>
      ) : null}

      <Dialog open={extendOpen} onClose={() => setExtendOpen(false)} title="Extend membership" description="Days are added to the current end date. Audit logged.">
        <form onSubmit={submitExtend} className="space-y-4">
          <Field label="Days to extend (1–365)" htmlFor="ext-days" required>
            <Input id="ext-days" type="number" min={1} max={365} value={extendDays} onChange={(e) => setExtendDays(e.target.value)} required />
          </Field>
          <Field label="Reason" htmlFor="ext-reason" required>
            <Textarea id="ext-reason" rows={3} value={extendReason} onChange={(e) => setExtendReason(e.target.value)} required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setExtendOpen(false)}>Cancel</Button>
            <Button type="submit">Extend</Button>
          </div>
        </form>
      </Dialog>

      <Dialog open={offlineOpen} onClose={() => setOfflineOpen(false)} title="Record offline payment" description="Records an authorized desk payment and activates or schedules membership.">
        <form onSubmit={submitOffline} className="space-y-4">
          <Field label="Plan" htmlFor="off-plan" required>
            <Select id="off-plan" value={offlinePlan} onChange={(e) => setOfflinePlan(e.target.value)}>
              {plans.map((p) => (
                <option key={p.id} value={p.code}>{p.name} ({formatInr(p.price, 0)} / {p.duration_days}d)</option>
              ))}
            </Select>
          </Field>
          <Field label="Method" htmlFor="off-method">
            <Select id="off-method" value={offlineMethod} onChange={(e) => setOfflineMethod(e.target.value as "CASH" | "OTHER")}>
              <option value="CASH">Cash</option>
              <option value="OTHER">Other (UPI / Bank desk)</option>
            </Select>
          </Field>
          <Field label="Reference (optional)" htmlFor="off-ref">
            <Input id="off-ref" value={offlineRef} onChange={(e) => setOfflineRef(e.target.value)} />
          </Field>
          <Field label="Notes (optional)" htmlFor="off-note">
            <Input id="off-note" value={offlineNote} onChange={(e) => setOfflineNote(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setOfflineOpen(false)}>Cancel</Button>
            <Button type="submit">Record payment</Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={Boolean(reasonDialog)}
        onClose={() => setReasonDialog(null)}
        title={reasonDialog === "suspend" ? "Suspend membership" : reasonDialog === "resume" ? "Resume membership" : "Cancel membership"}
        description={
          reasonDialog === "cancel"
            ? "Member loses access immediately and the period is cancelled. Requires recent re-authentication."
            : "This status change is recorded in the audit log."
        }
      >
        <form onSubmit={runReasonAction} className="space-y-4">
          <Field label="Reason" htmlFor="act-reason" required>
            <Textarea id="act-reason" rows={3} value={actionReason} onChange={(e) => setActionReason(e.target.value)} required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setReasonDialog(null)}>Cancel</Button>
            <Button type="submit" variant={reasonDialog === "cancel" ? "danger" : "primary"}>Confirm</Button>
          </div>
        </form>
      </Dialog>

      <Dialog open={notifyOpen} onClose={() => setNotifyOpen(false)} title="Send in-app notification">
        <form onSubmit={sendNotification} className="space-y-4">
          <Field label="Title" htmlFor="notif-title" required>
            <Input id="notif-title" value={notifyTitle} onChange={(e) => setNotifyTitle(e.target.value)} required />
          </Field>
          <Field label="Message" htmlFor="notif-body" required>
            <Textarea id="notif-body" rows={3} value={notifyBody} onChange={(e) => setNotifyBody(e.target.value)} required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setNotifyOpen(false)}>Cancel</Button>
            <Button type="submit">Send</Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={resetOpen}
        onClose={closeResetDialog}
        title={resetResult ? "Member password updated" : "Reset member password"}
        description={
          resetResult
            ? "Share the updated password with the member. All previous sessions were revoked."
            : "Set a new password for this member, or leave blank to reset back to their 10-digit phone number."
        }
        maxWidthClass="max-w-xl"
      >
        {resetResult ? (
          <div className="space-y-5">
            <InlineAlert tone="success" title="Sessions revoked & credentials reset">
              {detail?.member.full_name ?? "The member"} must sign in with these credentials and choose a new password
              before accessing the member portal.
            </InlineAlert>
            <div className="space-y-3 rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[var(--rg-surface-inset)] p-4">
              <div>
                <div className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Username</div>
                <div className="mt-1.5 flex items-center justify-between gap-3">
                  <code className="break-all text-[15px] font-semibold text-[var(--rg-gold)] rg-mono">
                    {resetResult.credentials.username}
                  </code>
                  <CopyButton value={resetResult.credentials.username} label="Copy username" />
                </div>
              </div>
              <div className="h-px bg-[var(--rg-border)]" />
              <div>
                <div className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Temporary password</div>
                <div className="mt-1.5 flex items-center justify-between gap-3">
                  <code className="break-all text-[15px] font-semibold tracking-[0.04em] text-[var(--rg-ivory)] rg-mono">
                    {resetResult.credentials.temporary_password}
                  </code>
                  <CopyButton value={resetResult.credentials.temporary_password} label="Copy password" />
                </div>
              </div>
            </div>
            <div className="flex justify-end">
              <Button onClick={closeResetDialog}>Done</Button>
            </div>
          </div>
        ) : (
          <form onSubmit={submitResetCredentials} className="space-y-4" noValidate>
            {resetError ? <InlineAlert tone="danger">{resetError}</InlineAlert> : null}
            <InlineAlert tone="warning" title="Existing sessions will end">
              Resetting credentials signs the member out everywhere. Their current password stops working immediately.
            </InlineAlert>
            <Field
              label="Username"
              htmlFor="reset-username"
              hint="Keep the current username or enter a new unique one. Lowercase letters, numbers, dots, underscores or hyphens."
              error={resetFieldError ?? undefined}
            >
              <Input
                id="reset-username"
                value={resetUsername}
                onChange={(e) => setResetUsername(e.target.value.toLowerCase())}
                autoComplete="off"
                maxLength={64}
                className="rg-mono"
                placeholder="member.username"
              />
            </Field>
            <Field
              label="New password (optional)"
              htmlFor="reset-password"
              hint="Enter a custom password (6–128 chars), or leave blank to reset to the member's 10-digit phone number."
            >
              <Input
                id="reset-password"
                type="password"
                value={resetPassword}
                onChange={(e) => setResetPassword(e.target.value)}
                autoComplete="new-password"
                maxLength={128}
                placeholder="Leave blank to reset to phone number"
              />
            </Field>
            <div className="flex justify-end gap-2 pt-1">
              <Button variant="quiet" onClick={closeResetDialog} disabled={resetting}>
                Cancel
              </Button>
              <Button type="submit" loading={resetting} loadingLabel="Resetting credentials…">
                Reset credentials
              </Button>
            </div>
          </form>
        )}
      </Dialog>

      <ConfirmDialog
        open={revokeOpen}
        onClose={() => {
          if (!revoking) setRevokeOpen(false);
        }}
        onConfirm={() => void submitRevokeSessions()}
        title="Revoke all member sessions?"
        consequence="Every active signed-in session for this member is ended immediately. Their password is unchanged."
        confirmLabel="Revoke sessions"
        danger
        loading={revoking}
      >
        <p className="text-[13px] leading-relaxed text-[var(--rg-stone)]">
          {detail?.account.active_sessions ?? 0} active session
          {(detail?.account.active_sessions ?? 0) === 1 ? "" : "s"} will be revoked. The member can sign in again with
          their existing credentials.
        </p>
      </ConfirmDialog>

      <ReauthDialog
        open={reauthOpen}
        onClose={() => setReauthOpen(false)}
        onSuccess={() => {
          setReauthOpen(false);
          if (pendingAction) void pendingAction();
        }}
      />
    </OwnerShell>
  );
}
