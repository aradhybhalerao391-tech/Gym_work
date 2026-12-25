"use client";

import * as React from "react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  BrainCircuit,
  CalendarCheck,
  Clock,
  MessageSquareWarning,
  Receipt,
  RefreshCw,
  Repeat,
  ShoppingBag,
  UserPlus,
  Users,
  Wallet,
} from "lucide-react";
import {
  ApiError,
  apiFetch,
  formatInr,
  formatIstDate,
  formatIstDateTime,
} from "@royal-gym/shared-types";
import {
  Button,
  ChartFrame,
  EmptyState,
  ErrorState,
  InlineAlert,
  Panel,
  SectionHeader,
  Skeleton,
  Stat,
  StatusBadge,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { CountUp, Reveal } from "@/components/Motion";

interface DashboardSummary {
  business_date: string;
  members: {
    total: number;
    active: number;
    expired: number;
    suspended: number;
    scheduled: number;
    expiring_7d: number;
  };
  attendance: {
    today_verified: number;
    today_self_reported: number;
    current_occupancy_estimate: number;
    occupancy_note: string;
  };
  revenue: {
    month_captured_inr: string;
    month_refunds_inr: string;
    month_net_inr: string;
  };
  payments: {
    pending: number;
    failed: number;
    unreconciled: number;
  };
  reports: {
    open: number;
    new_today: number;
  };
  merch: {
    pending_orders: number;
  };
  recent_activity: Array<{
    id: string;
    action: string;
    actor_name: string;
    actor_role: string | null;
    entity_type: string | null;
    entity_id: string | null;
    reason: string | null;
    created_at: string | null;
  }>;
  generated_at: string;
}

interface AnalyticsOverview {
  range: { preset: string; from: string; to: string };
  attendance: {
    total: number;
    verified: number;
    self_reported: number;
    verified_share: number | null;
    by_day: Array<{ date: string; verified: number; self_reported: number; total: number }>;
    by_hour: Array<{ hour: number; verified: number }>;
    empty: boolean;
  };
  revenue: {
    captured_inr: string;
    refunds_inr: string;
    net_inr: string;
    payments_count: number;
    by_day: Array<{ date: string; amount: string }>;
    plan_mix: Array<{ plan_code: string; plan_name: string; count: number; amount: string }>;
    empty: boolean;
  };
  members: {
    total_members: number;
    new_joins: number;
    renewals: number;
    expired_in_range: number;
    active_now: number;
    suspended_now: number;
    by_join_day: Array<{ date: string; joins: number }>;
  };
  merchandise: {
    orders_total: number;
    units_total: number;
    recorded_revenue_inr: string;
    by_status: Record<string, number>;
    units_by_size: Record<string, number>;
    empty: boolean;
  };
}

interface ForecastLite {
  status: "OK" | "NO_MODEL" | "MODEL_ARTIFACT_MISSING" | "INSUFFICIENT_DATA";
  target_date: string;
  message?: string;
  predictions: Array<{ hour: number; predicted: string; lower: string | null; upper: string | null }>;
}

const CHART_COLORS = {
  gold: "#E5B94F",
  goldSoft: "rgba(229,185,79,0.16)",
  success: "#8CB89A",
  warning: "#E4A857",
  info: "#93B3D4",
  stone: "#A19B8E",
  grid: "rgba(245,240,230,0.07)",
  tick: "#8E8A80",
};

const TOOLTIP_STYLE: React.CSSProperties = {
  backgroundColor: "#121418",
  border: "1px solid rgba(229,185,79,0.28)",
  borderRadius: 6,
  color: "#F5F0E6",
  fontSize: 12,
  boxShadow: "0 18px 40px -20px rgba(0,0,0,0.8)",
};
const TOOLTIP_LABEL_STYLE: React.CSSProperties = { color: "#E5B94F", fontSize: 11, marginBottom: 2 };

function todayIst(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
}

function shortDay(iso: string): string {
  const d = new Date(`${iso}T00:00:00+05:30`);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short" }).format(d);
}

function inrTick(v: number): string {
  if (v >= 100000) return `₹${(v / 100000).toFixed(1)}L`;
  if (v >= 1000) return `₹${Math.round(v / 1000)}k`;
  return `₹${v}`;
}

export default function OwnerOverviewPage() {
  const [data, setData] = React.useState<DashboardSummary | null>(null);
  const [analytics, setAnalytics] = React.useState<AnalyticsOverview | null>(null);
  const [forecast, setForecast] = React.useState<ForecastLite | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [refreshing, setRefreshing] = React.useState(false);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async (silent = false) => {
    if (silent) setRefreshing(true);
    else setError(null);
    const targetDate = todayIst();
    const [dashRes, analyticsRes, forecastRes] = await Promise.allSettled([
      apiFetch<DashboardSummary>("/owner/dashboard/summary", { audience: "OWNER", timeoutMs: 5000 }),
      apiFetch<AnalyticsOverview>("/owner/analytics/overview?range=30d", { audience: "OWNER", timeoutMs: 5000 }),
      apiFetch<ForecastLite>(`/owner/forecast?date=${targetDate}`, { audience: "OWNER", timeoutMs: 5000 }),
    ]);

    if (dashRes.status === "fulfilled") {
      setData(dashRes.value);
      setError(null);
    } else {
      const err = dashRes.reason;
      if (!silent) {
        setError(
          err instanceof ApiError
            ? err
            : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load overview.", requestId: "-" }),
        );
      }
    }
    setAnalytics(analyticsRes.status === "fulfilled" ? analyticsRes.value : null);
    setForecast(forecastRes.status === "fulfilled" ? forecastRes.value : null);
    setLoading(false);
    setRefreshing(false);
  }, []);

  React.useEffect(() => {
    void load();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void load(true);
    }, 45000);
    return () => window.clearInterval(id);
  }, [load]);

  const revenueSeries = React.useMemo(
    () =>
      (analytics?.revenue.by_day ?? []).map((r) => ({
        day: shortDay(r.date),
        amount: Number.parseFloat(r.amount),
      })),
    [analytics],
  );

  const attendanceSeries = React.useMemo(
    () =>
      (analytics?.attendance.by_day ?? []).map((d) => ({
        day: shortDay(d.date),
        verified: d.verified,
        self_reported: d.self_reported,
      })),
    [analytics],
  );

  const joinsSeries = React.useMemo(
    () =>
      (analytics?.members.by_join_day ?? []).map((d) => ({
        day: shortDay(d.date),
        joins: d.joins,
      })),
    [analytics],
  );

  const merchSizeSeries = React.useMemo(
    () =>
      Object.entries(analytics?.merchandise.units_by_size ?? {}).map(([size, units]) => ({
        size,
        units,
      })),
    [analytics],
  );

  const forecastSeries = React.useMemo(
    () =>
      (forecast?.predictions ?? []).map((p) => ({
        hour: `${String(p.hour).padStart(2, "0")}:00`,
        predicted: Number.parseFloat(p.predicted),
      })),
    [forecast],
  );

  const forecastPeak = React.useMemo(() => {
    if (!forecast || forecast.status !== "OK") return null;
    const sorted = [...forecastSeries].sort((a, b) => b.predicted - a.predicted);
    const total = forecastSeries.reduce((sum, p) => sum + p.predicted, 0);
    return { total, peaks: sorted.slice(0, 2) };
  }, [forecast, forecastSeries]);

  const retention = React.useMemo(() => {
    if (!analytics || analytics.members.total_members <= 0) return null;
    return Math.round((analytics.members.active_now / analytics.members.total_members) * 100);
  }, [analytics]);

  const verifiedShare = React.useMemo(() => {
    if (!analytics || analytics.attendance.verified_share === null) return null;
    return Math.round(analytics.attendance.verified_share * 100);
  }, [analytics]);

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Command Center"
        title="The floor at a glance"
        description={
          data
            ? `Business date ${formatIstDate(data.business_date)} · Generated ${formatIstDateTime(data.generated_at)} · All figures live from the server.`
            : "Live operations summary"
        }
        actions={
          <div className="flex items-center gap-2">
            <Link href="/attendance">
              <Button size="sm">
                <CalendarCheck className="h-3.5 w-3.5" aria-hidden="true" />
                Open QR console
              </Button>
            </Link>
            <Button size="sm" variant="quiet" loading={refreshing} onClick={() => void load(true)}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </Button>
          </div>
        }
      />

      {loading ? (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-32 w-full" />
            ))}
          </div>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-24 w-full" />
            ))}
          </div>
          <div className="grid gap-4 xl:grid-cols-12">
            <Skeleton className="h-80 w-full xl:col-span-7" />
            <Skeleton className="h-80 w-full xl:col-span-5" />
          </div>
        </div>
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : data ? (
        <div className="space-y-5">
          {/* Primary pulse */}
          <Reveal>
            <section aria-label="Primary metrics" className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <Stat
                label="Total members"
                value={<CountUp value={data.members.total} />}
                context={
                  <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span>{data.members.active} active</span>
                    <span className="text-[var(--rg-stone-dim)]">·</span>
                    <span>{data.members.scheduled} scheduled</span>
                  </span>
                }
                icon={<Users className="h-4 w-4" aria-hidden="true" />}
              />
              <Link href="/members?status=ACTIVE" className="block">
                <Stat
                  label="Active memberships"
                  value={<CountUp value={data.members.active} />}
                  context={`${data.members.total - data.members.active} outside active cover`}
                  accent="success"
                  icon={<Activity className="h-4 w-4" aria-hidden="true" />}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
              <Link href="/payments" className="block">
                <Stat
                  label="Net revenue · this month"
                  value={
                    <CountUp
                      value={Number.parseFloat(data.revenue.month_net_inr)}
                      prefix="₹"
                    />
                  }
                  context={`Captured ${formatInr(data.revenue.month_captured_inr, 0)} · Refunds ${formatInr(data.revenue.month_refunds_inr, 0)}`}
                  accent="gold"
                  icon={<Wallet className="h-4 w-4" aria-hidden="true" />}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
              <Link href="/attendance" className="block">
                <Stat
                  label="Today's verified attendance"
                  value={<CountUp value={data.attendance.today_verified} />}
                  context={`${data.attendance.today_self_reported} self-reported (not verified) · ~${data.attendance.current_occupancy_estimate} on floor now`}
                  accent="success"
                  icon={<CalendarCheck className="h-4 w-4" aria-hidden="true" />}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
            </section>
          </Reveal>

          {/* Operational queue */}
          <Reveal delay={0.04}>
            <section aria-label="Operational queues" className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
              <Link href="/members?status=EXPIRED" className="block">
                <Stat
                  label="Expired memberships"
                  value={<CountUp value={data.members.expired} />}
                  context={`${data.members.suspended} suspended`}
                  accent={data.members.expired > 0 ? "warning" : "default"}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
              <Link href="/members?status=ACTIVE" className="block">
                <Stat
                  label="Expiring in 7 days"
                  value={<CountUp value={data.members.expiring_7d} />}
                  context="Renewal outreach window"
                  accent={data.members.expiring_7d > 0 ? "warning" : "default"}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
              <Link href="/payments" className="block">
                <Stat
                  label="Pending payments"
                  value={<CountUp value={data.payments.pending + data.payments.unreconciled} />}
                  context={`${data.payments.unreconciled} unreconciled · ${data.payments.failed} failed`}
                  accent={data.payments.unreconciled > 0 ? "warning" : "default"}
                  icon={<Receipt className="h-4 w-4" aria-hidden="true" />}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
              <Link href="/reports" className="block">
                <Stat
                  label="Open complaints"
                  value={<CountUp value={data.reports.open} />}
                  context={`${data.reports.new_today} submitted today`}
                  accent={data.reports.open > 0 ? "danger" : "default"}
                  icon={<MessageSquareWarning className="h-4 w-4" aria-hidden="true" />}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
              <Link href="/merchandise" className="block">
                <Stat
                  label="Merchandise orders"
                  value={<CountUp value={data.merch.pending_orders} />}
                  context="Pending pickup / fulfilment"
                  icon={<ShoppingBag className="h-4 w-4" aria-hidden="true" />}
                  className="h-full transition-colors hover:border-[var(--rg-border-strong)]"
                />
              </Link>
            </section>
          </Reveal>

          {!analytics ? (
            <InlineAlert tone="info" title="Analytics snapshot unavailable">
              The live summary above is current, but the 30-day trend snapshot could not be loaded. Retry to view
              revenue, attendance and membership charts.
            </InlineAlert>
          ) : null}

          {/* Trends */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-7" delay={0.06}>
              <ChartFrame
                title="Revenue trend"
                unit="30 days · captured INR"
                description={
                  analytics
                    ? `Net ${formatInr(analytics.revenue.net_inr, 0)} across ${analytics.revenue.payments_count} captured payments (${formatIstDate(analytics.range.from)} – ${formatIstDate(analytics.range.to)}).`
                    : "30-day captured payments."
                }
                empty={!analytics || revenueSeries.length === 0}
                emptyMessage="No captured payments in the last 30 days."
                tableHeaders={["Date", "Captured (INR)"]}
                tableRows={(analytics?.revenue.by_day ?? []).map((d) => [d.date, formatInr(d.amount, 0)])}
                controls={
                  <Link href="/analytics" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Analytics</span>
                    <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={revenueSeries} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                      <defs>
                        <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={CHART_COLORS.gold} stopOpacity={0.32} />
                          <stop offset="100%" stopColor={CHART_COLORS.gold} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid stroke={CHART_COLORS.grid} vertical={false} />
                      <XAxis
                        dataKey="day"
                        stroke={CHART_COLORS.tick}
                        fontSize={10.5}
                        tickLine={false}
                        axisLine={false}
                        minTickGap={28}
                      />
                      <YAxis
                        stroke={CHART_COLORS.tick}
                        fontSize={10.5}
                        tickLine={false}
                        axisLine={false}
                        tickFormatter={(v: number) => inrTick(v)}
                        width={54}
                      />
                      <Tooltip
                        contentStyle={TOOLTIP_STYLE}
                        labelStyle={TOOLTIP_LABEL_STYLE}
                        formatter={(value: number | string) => [formatInr(Number(value), 0), "Captured"]}
                      />
                      <Area
                        type="monotone"
                        dataKey="amount"
                        stroke={CHART_COLORS.gold}
                        strokeWidth={2}
                        fill="url(#revGrad)"
                        activeDot={{ r: 3.5, fill: CHART_COLORS.gold, stroke: "#08090B", strokeWidth: 2 }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>

            <Reveal className="xl:col-span-5" delay={0.1}>
              <ChartFrame
                title="Attendance · verified vs self-reported"
                unit="30 days"
                description={
                  analytics
                    ? `${analytics.attendance.verified} verified visits${verifiedShare !== null ? ` (${verifiedShare}% of logged visits)` : ""}. Self-reported entries are never counted as verified.`
                    : "Daily check-in split."
                }
                empty={!analytics || attendanceSeries.length === 0}
                emptyMessage="No attendance recorded in the last 30 days."
                tableHeaders={["Date", "Verified", "Self-reported"]}
                tableRows={(analytics?.attendance.by_day ?? []).map((d) => [d.date, d.verified, d.self_reported])}
              >
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={attendanceSeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }} barCategoryGap="24%">
                      <CartesianGrid stroke={CHART_COLORS.grid} vertical={false} />
                      <XAxis
                        dataKey="day"
                        stroke={CHART_COLORS.tick}
                        fontSize={10.5}
                        tickLine={false}
                        axisLine={false}
                        minTickGap={26}
                      />
                      <YAxis
                        stroke={CHART_COLORS.tick}
                        fontSize={10.5}
                        tickLine={false}
                        axisLine={false}
                        allowDecimals={false}
                        width={38}
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} cursor={{ fill: "rgba(245,240,230,0.04)" }} />
                      <Legend
                        iconType="circle"
                        iconSize={7}
                        wrapperStyle={{ fontSize: 11, color: CHART_COLORS.stone, paddingTop: 6 }}
                      />
                      <Bar dataKey="verified" name="Verified" stackId="att" fill={CHART_COLORS.success} radius={[0, 0, 0, 0]} />
                      <Bar dataKey="self_reported" name="Self-reported" stackId="att" fill={CHART_COLORS.warning} radius={[2, 2, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>
          </div>

          {/* Membership, merchandise, forecast */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-4" delay={0.05}>
              <Panel
                title="Membership movement"
                description="Joins, renewals and retention snapshot for the last 30 days."
                className="h-full"
                actions={
                  <Link href="/analytics" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Detail</span>
                    <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                {analytics ? (
                  <>
                    <div className="grid grid-cols-2 gap-x-4 gap-y-4">
                      <div>
                        <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                          <UserPlus className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                          New joins
                        </div>
                        <div className="rg-numeric mt-1.5 text-[34px] leading-none text-[var(--rg-ivory)] rg-tnum">
                          <CountUp value={analytics.members.new_joins} />
                        </div>
                      </div>
                      <div>
                        <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                          <Repeat className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                          Renewals
                        </div>
                        <div className="rg-numeric mt-1.5 text-[34px] leading-none text-[var(--rg-ivory)] rg-tnum">
                          <CountUp value={analytics.members.renewals} />
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                          Expired in range
                        </div>
                        <div className="rg-numeric mt-1.5 text-[34px] leading-none text-[var(--rg-warning)] rg-tnum">
                          <CountUp value={analytics.members.expired_in_range} />
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                          Active share now
                        </div>
                        <div className="rg-numeric mt-1.5 text-[34px] leading-none text-[var(--rg-gold)] rg-tnum">
                          {retention !== null ? <CountUp value={retention} suffix="%" /> : "—"}
                        </div>
                      </div>
                    </div>
                    <p className="mt-3 text-[11px] leading-relaxed text-[var(--rg-stone-dim)]">
                      Active share is a current snapshot ({analytics.members.active_now} active of{" "}
                      {analytics.members.total_members} registered members), not a cohort retention rate.
                    </p>
                    {joinsSeries.length > 0 ? (
                      <div className="mt-4 h-28 w-full border-t border-[var(--rg-border)] pt-3">
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart data={joinsSeries} margin={{ top: 4, right: 4, left: -28, bottom: 0 }}>
                            <defs>
                              <linearGradient id="joinGrad" x1="0" y1="0" x2="0" y2="1">
                                <stop offset="0%" stopColor={CHART_COLORS.gold} stopOpacity={0.28} />
                                <stop offset="100%" stopColor={CHART_COLORS.gold} stopOpacity={0} />
                              </linearGradient>
                            </defs>
                            <XAxis dataKey="day" hide />
                            <YAxis hide allowDecimals={false} />
                            <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} formatter={(v: number | string) => [v, "Joins"]} />
                            <Area type="stepAfter" dataKey="joins" stroke={CHART_COLORS.gold} strokeWidth={1.5} fill="url(#joinGrad)" />
                          </AreaChart>
                        </ResponsiveContainer>
                      </div>
                    ) : null}
                  </>
                ) : (
                  <p className="text-[12.5px] text-[var(--rg-stone)]">Membership analytics unavailable right now.</p>
                )}
              </Panel>
            </Reveal>

            <Reveal className="xl:col-span-4" delay={0.08}>
              <ChartFrame
                title="Merchandise"
                unit="30 days"
                description={
                  analytics
                    ? `${analytics.merchandise.orders_total} orders · ${analytics.merchandise.units_total} units · ${formatInr(analytics.merchandise.recorded_revenue_inr, 0)} recorded merchandise revenue.`
                    : "Orders and units by size."
                }
                empty={!analytics || analytics.merchandise.empty}
                emptyMessage="No merchandise orders in the last 30 days."
                tableHeaders={["Size", "Units"]}
                tableRows={merchSizeSeries.map((s) => [s.size, s.units])}
                controls={
                  <Link href="/merchandise" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Manage</span>
                    <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                <div className="flex h-[248px] flex-col justify-between">
                  {analytics ? (
                    <>
                      <div className="grid grid-cols-3 gap-2">
                        <div>
                          <div className="text-[9.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">Orders</div>
                          <div className="rg-numeric mt-1 text-[26px] leading-none text-[var(--rg-ivory)] rg-tnum">
                            {analytics.merchandise.orders_total}
                          </div>
                        </div>
                        <div>
                          <div className="text-[9.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">Units</div>
                          <div className="rg-numeric mt-1 text-[26px] leading-none text-[var(--rg-ivory)] rg-tnum">
                            {analytics.merchandise.units_total}
                          </div>
                        </div>
                        <div>
                          <div className="text-[9.5px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">Recorded</div>
                          <div className="mt-1.5 text-[16px] font-semibold leading-none text-[var(--rg-gold)] rg-tnum">
                            {formatInr(analytics.merchandise.recorded_revenue_inr, 0)}
                          </div>
                        </div>
                      </div>
                      <div className="min-h-0 flex-1 pt-4">
                        {merchSizeSeries.length > 0 ? (
                          <ResponsiveContainer width="100%" height="100%">
                            <BarChart data={merchSizeSeries} margin={{ top: 4, right: 6, left: -24, bottom: 0 }}>
                              <CartesianGrid stroke={CHART_COLORS.grid} vertical={false} />
                              <XAxis dataKey="size" stroke={CHART_COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} />
                              <YAxis stroke={CHART_COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} allowDecimals={false} width={34} />
                              <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} cursor={{ fill: "rgba(245,240,230,0.04)" }} />
                              <Bar dataKey="units" name="Units" radius={[2, 2, 0, 0]}>
                                {merchSizeSeries.map((entry, idx) => (
                                  <Cell key={entry.size} fill={idx % 2 === 0 ? CHART_COLORS.gold : "#B8862B"} />
                                ))}
                              </Bar>
                            </BarChart>
                          </ResponsiveContainer>
                        ) : (
                          <div className="flex h-full items-center justify-center text-[12px] text-[var(--rg-stone-dim)]">
                            Orders exist, size breakdown is not recorded yet.
                          </div>
                        )}
                      </div>
                      <div className="flex flex-wrap gap-1.5 border-t border-[var(--rg-border)] pt-3">
                        {Object.entries(analytics.merchandise.by_status).map(([status, count]) => (
                          <StatusBadge key={status} status={status} label={`${status.replace(/_/g, " ")} · ${count}`} />
                        ))}
                      </div>
                    </>
                  ) : (
                    <p className="text-[12.5px] text-[var(--rg-stone)]">Merchandise analytics unavailable right now.</p>
                  )}
                </div>
              </ChartFrame>
            </Reveal>

            <Reveal className="xl:col-span-4" delay={0.11}>
              <ChartFrame
                title="Today's crowd forecast"
                unit="predicted check-ins / hour"
                description={
                  forecast && forecast.status === "OK"
                    ? `Predicted ${forecastPeak ? Math.round(forecastPeak.total) : 0} verified-style visits on ${formatIstDate(forecast.target_date)}${forecastPeak?.peaks[0] ? ` · peak ${forecastPeak.peaks[0].hour} (${Math.round(forecastPeak.peaks[0].predicted)})` : ""}. Statistical estimate, not a live count.`
                    : "Statistical forecast from verified check-in history."
                }
                empty={!forecast || forecast.status !== "OK" || forecastSeries.length === 0}
                emptyMessage={
                  forecast?.message ||
                  "No forecast is available for today. Open Forecast to check data sufficiency or train the model."
                }
                tableHeaders={["Hour (IST)", "Predicted"]}
                tableRows={(forecast?.predictions ?? []).map((p) => [`${String(p.hour).padStart(2, "0")}:00`, p.predicted])}
                controls={
                  <Link href="/forecast" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Forecast</span>
                    <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                <div className="h-[248px] w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={forecastSeries} margin={{ top: 8, right: 6, left: -22, bottom: 0 }}>
                      <CartesianGrid stroke={CHART_COLORS.grid} vertical={false} />
                      <XAxis
                        dataKey="hour"
                        stroke={CHART_COLORS.tick}
                        fontSize={10}
                        tickLine={false}
                        axisLine={false}
                        interval={3}
                      />
                      <YAxis stroke={CHART_COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} allowDecimals={false} width={36} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} cursor={{ fill: "rgba(245,240,230,0.04)" }} />
                      <Bar dataKey="predicted" name="Predicted" fill={CHART_COLORS.gold} radius={[2, 2, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>
          </div>

          {/* Quick links + audit */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-8" delay={0.05}>
              <Panel
                title="Recent audit activity"
                description="Sensitive operations and authentication events."
                actions={
                  <Link href="/audit" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Full audit log</span>
                    <ArrowRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                {data.recent_activity.length === 0 ? (
                  <EmptyState title="No audit events yet" description="Sensitive operations and auth events appear here." />
                ) : (
                  <ul className="divide-y divide-[var(--rg-border)]">
                    {data.recent_activity.map((ev) => (
                      <li key={ev.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5 first:pt-0 last:pb-0">
                        <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px]">
                          <span className="rg-mono text-[11.5px] text-[var(--rg-gold)]">{ev.action}</span>
                          <span className="text-[var(--rg-stone)]">
                            {ev.actor_name}
                            {ev.entity_type ? ` · ${ev.entity_type}` : ""}
                            {ev.reason ? ` · ${ev.reason}` : ""}
                          </span>
                        </div>
                        <span className="whitespace-nowrap text-[11px] text-[var(--rg-stone-dim)] rg-tnum">
                          {formatIstDateTime(ev.created_at)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </Reveal>

            <Reveal className="xl:col-span-4" delay={0.08}>
              <Panel title="Command shortcuts" className="h-full">
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { href: "/members", label: "Members", hint: "G M", Icon: Users },
                    { href: "/attendance", label: "QR console", hint: "G A", Icon: CalendarCheck },
                    { href: "/payments", label: "Payments", hint: "G P", Icon: Receipt },
                    { href: "/reports", label: "Complaints", hint: "G R", Icon: MessageSquareWarning },
                  ].map((item) => (
                    <Link
                      key={item.href}
                      href={item.href}
                      className="group flex flex-col justify-between gap-5 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] p-3.5 transition-colors hover:border-[var(--rg-border-gold)] hover:bg-[var(--rg-gold-wash)]"
                    >
                      <span className="flex items-center justify-between">
                        <item.Icon className="h-4 w-4 text-[var(--rg-gold)]" strokeWidth={1.6} aria-hidden="true" />
                        <span className="text-[9.5px] text-[var(--rg-stone-dim)] rg-mono">{item.hint}</span>
                      </span>
                      <span className="flex items-center justify-between gap-2 text-[12.5px] font-semibold text-[var(--rg-ivory)]">
                        {item.label}
                        <ArrowUpRight className="h-3.5 w-3.5 text-[var(--rg-stone-dim)] transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-[var(--rg-gold)]" aria-hidden="true" />
                      </span>
                    </Link>
                  ))}
                </div>
                <div className="mt-4 flex items-start gap-2.5 border-t border-[var(--rg-border)] pt-3.5 text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                  <BrainCircuit className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                  <span>
                    Forecasts are statistical estimates trained on verified check-ins only.{" "}
                    <Link href="/analytics" className="text-[var(--rg-gold)] underline-offset-4 hover:underline">
                      Open full analytics
                    </Link>
                    .
                  </span>
                </div>
                <div className="mt-3 flex items-start gap-2.5 text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                  <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                  <span>{data.attendance.occupancy_note}</span>
                </div>
              </Panel>
            </Reveal>
          </div>
        </div>
      ) : null}
    </OwnerShell>
  );
}
