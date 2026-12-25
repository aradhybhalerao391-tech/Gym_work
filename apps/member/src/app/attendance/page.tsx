"use client";

import * as React from "react";
import { CalendarCheck, Flame, Trophy } from "lucide-react";
import {
  ApiError,
  AttendanceRecord,
  apiFetch,
  formatIstDate,
  formatIstDateTime,
} from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  ErrorState,
  Field,
  InlineAlert,
  Input,
  Numeral,
  Panel,
  SectionHeader,
  Skeleton,
  StatusBadge,
  Switch,
  Tabs,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";
import { OfflineBanner } from "@/components/OfflineBanner";

interface TodayPayload {
  today: string;
  attendance: AttendanceRecord | null;
  eligible: boolean;
  membership_status: string | null;
  prompt: { id: string; business_date: string; response: string | null; question: string } | null;
  stats: {
    current_streak: number;
    longest_streak: number;
    month_verified: number;
    month_self_reported: number;
  };
}

interface CalendarPayload {
  year: number;
  month: number;
  days: Array<{ date: string; status: string | null; method: string | null }>;
}

interface LeaderboardPayload {
  period: "week" | "month";
  entries: Array<{ rank: number; display_name: string; verified_days: number; is_me?: boolean }>;
  me: { opt_in: boolean; display_name: string | null };
}

export default function MemberAttendancePage() {
  const { push } = useToast();
  const [todayData, setTodayData] = React.useState<TodayPayload | null>(null);
  const [calendar, setCalendar] = React.useState<CalendarPayload | null>(null);
  const [lbPeriod, setLbPeriod] = React.useState<"week" | "month">("week");
  const [leaderboard, setLeaderboard] = React.useState<LeaderboardPayload | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [code, setCode] = React.useState("");
  const [checkingIn, setCheckingIn] = React.useState(false);
  const [checkinError, setCheckinError] = React.useState<string | null>(null);

  const [lbName, setLbName] = React.useState("");
  const [savingLb, setSavingLb] = React.useState(false);

  const load = React.useCallback(async (period: "week" | "month" = lbPeriod) => {
    setLoading(true);
    setError(null);
    try {
      const [t, c, lb] = await Promise.all([
        apiFetch<TodayPayload>("/me/attendance/today", { audience: "MEMBER" }),
        apiFetch<CalendarPayload>("/me/attendance/calendar", { audience: "MEMBER" }),
        apiFetch<LeaderboardPayload>(`/me/leaderboard?period=${period}`, { audience: "MEMBER" }),
      ]);
      setTodayData(t);
      setCalendar(c);
      setLeaderboard(lb);
      setLbName(lb.me.display_name ?? "");
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load attendance.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [lbPeriod]);

  React.useEffect(() => {
    void load(lbPeriod);
  }, [load, lbPeriod]);

  const submitCheckin = async (e: React.FormEvent) => {
    e.preventDefault();
    setCheckinError(null);
    const trimmed = code.trim();
    if (trimmed.length < 4) {
      setCheckinError("Enter the 8-character code or paste the QR payload.");
      return;
    }
    setCheckingIn(true);
    try {
      const res = await apiFetch<{ upgraded: boolean }>("/me/attendance/qr-checkin", {
        method: "POST",
        audience: "MEMBER",
        body: { code: trimmed },
      });
      setCode("");
      push(res.upgraded ? "Self-reported visit upgraded to Verified." : "Gym visit verified.", "success");
      await load();
    } catch (err) {
      setCheckinError(err instanceof ApiError ? err.message : "Could not verify code.");
    } finally {
      setCheckingIn(false);
    }
  };

  const toggleLeaderboard = async (nextOptIn: boolean) => {
    setSavingLb(true);
    try {
      await apiFetch("/me/profile/preferences", {
        method: "PATCH",
        audience: "MEMBER",
        body: {
          leaderboard_opt_in: nextOptIn,
          leaderboard_name: lbName.trim() || undefined,
        },
      });
      push(nextOptIn ? "Joined consistency leaderboard." : "Left leaderboard.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update leaderboard preference.", "danger");
    } finally {
      setSavingLb(false);
    }
  };

  const respondSelfReport = async (response: "YES" | "NO") => {
    if (!todayData?.prompt) return;
    try {
      const res = await apiFetch<{ notice: string }>("/me/attendance/self-report", {
        method: "POST",
        audience: "MEMBER",
        body: { prompt_id: todayData.prompt.id, response },
      });
      push(res.notice, "info");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Failed to save response.", "danger");
    }
  };

  // The API returns only days with attendance; expand to the full calendar month for display.
  const calendarDays = React.useMemo(() => {
    if (!calendar) return [];
    const statusByDate = new Map(calendar.days.map((d) => [d.date, d.status]));
    const total = new Date(Date.UTC(calendar.year, calendar.month, 0)).getUTCDate();
    const month = String(calendar.month).padStart(2, "0");
    return Array.from({ length: total }, (_, index) => {
      const date = `${calendar.year}-${month}-${String(index + 1).padStart(2, "0")}`;
      return { date, status: statusByDate.get(date) ?? null };
    });
  }, [calendar]);

  return (
    <MemberShell>
      <OfflineBanner
        isOnline={navigator.onLine}
        onRefresh={() => void window.dispatchEvent(new Event("online"))}
      />
      <div className="space-y-8">
        <SectionHeader
          eyebrow="Attendance"
          title="Check-ins, streaks & leaderboard"
          description="Verified streaks and leaderboard ranks count QR or staff-verified gym visits only. Self-reported visits are shown separately."
        />

        {loading ? (
          <div className="space-y-6">
            <Skeleton className="h-44 w-full" />
            <Skeleton className="h-64 w-full" />
          </div>
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : todayData ? (
          <>
            <div className="grid md:grid-cols-12 gap-6">
              <div className="md:col-span-7">
                <Panel title="Today's check-in" description={`Business date: ${formatIstDate(todayData.today)} (IST)`}>
                  {todayData.attendance ? (
                    <div className="space-y-3 mb-4">
                      <div className="flex items-center justify-between">
                        <StatusBadge status={todayData.attendance.status} />
                        <span className="text-[12px] text-[var(--rg-stone)]">
                          {formatIstDateTime(todayData.attendance.checked_in_at)}
                        </span>
                      </div>
                      {todayData.attendance.status === "SELF_REPORTED" ? (
                        <InlineAlert tone="warning">
                          Recorded as self-reported (not verified at the gym). Enter a live gym code below to upgrade to Verified.
                        </InlineAlert>
                      ) : null}
                    </div>
                  ) : null}

                  {!todayData.eligible ? (
                    <InlineAlert tone="info">
                      An active membership is required for check-in (current status: {todayData.membership_status ?? "NONE"}).
                    </InlineAlert>
                  ) : todayData.attendance?.status !== "VERIFIED" ? (
                    <form onSubmit={submitCheckin} className="space-y-3">
                      {checkinError ? <InlineAlert tone="danger">{checkinError}</InlineAlert> : null}
                      <div className="flex flex-wrap items-end gap-3">
                        <Field
                          label="8-character code or QR payload"
                          htmlFor="att-code"
                          hint="Ask the gym desk or scan the screen code."
                          className="flex-1 min-w-[220px]"
                        >
                          <Input
                            id="att-code"
                            value={code}
                            onChange={(e) => setCode(e.target.value.toUpperCase())}
                            placeholder="ABCD2345"
                            className="rg-mono uppercase tracking-[0.14em]"
                          />
                        </Field>
                        <Button type="submit" loading={checkingIn}>
                          <CalendarCheck className="h-4 w-4" aria-hidden="true" />
                          Verify visit
                        </Button>
                      </div>
                    </form>
                  ) : null}

                  {todayData.prompt && !todayData.prompt.response && !todayData.attendance ? (
                    <div className="mt-4 pt-4 border-t border-[var(--rg-border)] flex flex-wrap items-center justify-between gap-3">
                      <span className="text-[14px] text-[var(--rg-ivory)]">{todayData.prompt.question}</span>
                      <div className="flex gap-2">
                        <Button size="sm" variant="secondary" onClick={() => void respondSelfReport("YES")}>
                          Yes
                        </Button>
                        <Button size="sm" variant="quiet" onClick={() => void respondSelfReport("NO")}>
                          No
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </Panel>
              </div>

              <div className="md:col-span-5">
                <Panel title="Verified streaks" description="Verified gym visits only">
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <div className="flex items-center gap-2 text-[12px] text-[var(--rg-stone)]">
                        <Flame className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden="true" />
                        <span>Current verified</span>
                      </div>
                      <Numeral value={todayData.stats.current_streak} unit="days" size="md" className="mt-1" />
                    </div>
                    <div>
                      <div className="text-[12px] text-[var(--rg-stone)]">Longest verified</div>
                      <Numeral value={todayData.stats.longest_streak} unit="days" size="md" className="mt-1" />
                    </div>
                  </div>
                  <p className="mt-4 text-[13px] text-[var(--rg-stone)] rg-tnum">
                    This month: <strong className="text-[var(--rg-success)]">{todayData.stats.month_verified} verified</strong> ·{" "}
                    <strong className="text-[var(--rg-warning)]">{todayData.stats.month_self_reported} self-reported</strong>
                  </p>
                </Panel>
              </div>
            </div>

            {/* Monthly calendar */}
            {calendar ? (
              <Panel
                title={`Monthly attendance (${calendar.month}/${calendar.year})`}
                description="Solid green = Verified · Hatched amber = Self-reported"
              >
                <div className="grid grid-cols-7 gap-2">
                  {calendarDays.map((d) => {
                    const dayNum = d.date.slice(-2);
                    const isVerified = d.status === "VERIFIED";
                    const isSelf = d.status === "SELF_REPORTED";
                    return (
                      <div
                        key={d.date}
                        title={`${d.date}: ${d.status ?? "No visit"}`}
                        className={`rounded-[var(--rg-radius-sm)] border px-2.5 py-2 text-[12px] rg-tnum ${
                          isVerified
                            ? "border-[rgba(127,181,143,0.5)] bg-[rgba(127,181,143,0.16)] text-[var(--rg-ivory)]"
                            : isSelf
                              ? "border-[rgba(227,168,87,0.5)] rg-hatched text-[var(--rg-ivory)]"
                              : "border-[var(--rg-border)] bg-[var(--rg-surface-inset)] text-[var(--rg-stone)]"
                        }`}
                      >
                        <div className="font-semibold">{dayNum}</div>
                        <div className="mt-0.5 text-[10px] truncate">
                          {isVerified ? "Verified" : isSelf ? "Self" : "—"}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Panel>
            ) : null}

            {/* Consistency Leaderboard */}
            {leaderboard ? (
              <Panel
                title={
                  <span className="inline-flex items-center gap-2">
                    <Trophy className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden="true" />
                    <span>Consistency leaderboard (verified visits only)</span>
                  </span>
                }
                actions={
                  <Tabs
                    label="Leaderboard period"
                    activeId={lbPeriod}
                    onChange={(id) => setLbPeriod(id as "week" | "month")}
                    items={[
                      { id: "week", label: "This week" },
                      { id: "month", label: "This month" },
                    ]}
                  />
                }
              >
                <div className="space-y-5">
                  <div className="rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] p-4 flex flex-wrap items-end justify-between gap-4">
                    <Field label="Public leaderboard display name" htmlFor="lb-name" hint="2–24 characters. Never a phone number or email." className="min-w-[220px] flex-1">
                      <Input
                        id="lb-name"
                        value={lbName}
                        onChange={(e) => setLbName(e.target.value)}
                        placeholder="e.g. Aarav_RG"
                        maxLength={24}
                      />
                    </Field>
                    <Switch
                      label="Show me on leaderboard"
                      checked={leaderboard.me.opt_in}
                      disabled={savingLb}
                      onCheckedChange={(v) => void toggleLeaderboard(v)}
                    />
                  </div>

                  <DataTable
                    caption="Consistency leaderboard"
                    rows={leaderboard.entries}
                    rowKey={(r) => `${r.rank}-${r.display_name}`}
                    emptyTitle="No opted-in members yet"
                    emptyDescription="Opt in above with a display name to appear on the verified consistency leaderboard."
                    columns={[
                      { key: "rank", header: "Rank", width: "72px", render: (r) => <span className="rg-tnum font-semibold">#{r.rank}</span> },
                      {
                        key: "name",
                        header: "Member",
                        render: (r) => (
                          <span className={r.is_me ? "text-[var(--rg-gold)] font-semibold" : ""}>
                            {r.display_name} {r.is_me ? "(You)" : ""}
                          </span>
                        ),
                      },
                      { key: "days", header: "Verified days", align: "right", render: (r) => <span className="rg-tnum font-semibold">{r.verified_days}</span> },
                    ]}
                  />
                </div>
              </Panel>
            ) : null}
          </>
        ) : null}
      </div>
    </MemberShell>
  );
}
