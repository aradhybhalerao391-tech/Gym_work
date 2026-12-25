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
  ArrowUpRight,
  BarChart3,
  CalendarCheck,
  MessageSquareWarning,
  RefreshCw,
  Repeat,
  ShoppingBag,
  UserPlus,
  Wallet,
} from "lucide-react";
import { ApiError, apiFetch, formatInr, formatIstDate } from "@royal-gym/shared-types";
import {
  Button,
  ChartFrame,
  EmptyState,
  ErrorState,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  Stat,
  StatusBadge,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { CountUp, Reveal } from "@/components/Motion";

interface AnalyticsOverview {
  range: { preset: string; from: string; to: string };
  attendance: {
    total: number;
    verified: number;
    self_reported: number;
    pending: number;
    rejected: number;
    verified_share: number | null;
    by_day: Array<{ date: string; verified: number; self_reported: number; total: number }>;
    by_hour: Array<{ hour: number; verified: number }>;
    peak_hours: Array<{ hour: number; verified: number }>;
    empty: boolean;
    note: string;
  };
  revenue: {
    captured_inr: string;
    refunds_inr: string;
    net_inr: string;
    payments_count: number;
    simulated_payments_count: number;
    by_day: Array<{ date: string; amount: string }>;
    plan_mix: Array<{ plan_code: string; plan_name: string; count: number; amount: string }>;
    provider_split: { offline: string; online: string; simulated: string };
    empty: boolean;
    note: string;
  };
  members: {
    total_members: number;
    new_joins: number;
    renewals: number;
    expired_in_range: number;
    active_now: number;
    suspended_now: number;
    by_join_day: Array<{ date: string; joins: number }>;
    empty: boolean;
  };
  reports: {
    total: number;
    by_status: Record<string, number>;
    by_category: Record<string, number>;
    avg_resolution_hours: number | null;
    open_backlog: number;
    empty: boolean;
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

const COLORS = {
  gold: "#E5B94F",
  goldDeep: "#B8862B",
  success: "#8CB89A",
  warning: "#E4A857",
  info: "#93B3D4",
  danger: "#E27C7C",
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
};
const TOOLTIP_LABEL_STYLE: React.CSSProperties = { color: "#E5B94F", fontSize: 11, marginBottom: 2 };

const RANGE_LABELS: Record<string, string> = {
  "7d": "Last 7 days",
  "30d": "Last 30 days",
  "90d": "Last 90 days",
  month: "This month",
};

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

const PROVIDER_LABELS: Record<string, string> = {
  offline: "Offline (desk)",
  online: "Online gateway",
  simulated: "Simulated",
};

export default function OwnerAnalyticsPage() {
  const [range, setRange] = React.useState("30d");
  const [data, setData] = React.useState<AnalyticsOverview | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const requestSeq = React.useRef(0);

  const load = React.useCallback(async () => {
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<AnalyticsOverview>(`/owner/analytics/overview?range=${range}`, {
        audience: "OWNER",
      });
      if (seq === requestSeq.current) setData(res);
    } catch (err) {
      if (seq !== requestSeq.current) return;
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load analytics.", requestId: "-" }),
      );
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, [range]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const revenueSeries = React.useMemo(
    () => (data?.revenue.by_day ?? []).map((r) => ({ day: shortDay(r.date), amount: Number.parseFloat(r.amount) })),
    [data],
  );
  const attendanceSeries = React.useMemo(
    () =>
      (data?.attendance.by_day ?? []).map((r) => ({
        day: shortDay(r.date),
        verified: r.verified,
        self_reported: r.self_reported,
      })),
    [data],
  );
  const joinsSeries = React.useMemo(
    () => (data?.members.by_join_day ?? []).map((r) => ({ day: shortDay(r.date), joins: r.joins })),
    [data],
  );
  const planMixSeries = React.useMemo(
    () =>
      (data?.revenue.plan_mix ?? []).map((p) => ({
        name: p.plan_name,
        amount: Number.parseFloat(p.amount),
        count: p.count,
      })),
    [data],
  );
  const merchSizeSeries = React.useMemo(
    () => Object.entries(data?.merchandise.units_by_size ?? {}).map(([size, units]) => ({ size, units })),
    [data],
  );
  const hourSeries = React.useMemo(
    () =>
      (data?.attendance.by_hour ?? []).map((h) => ({
        label: `${String(h.hour).padStart(2, "0")}:00`,
        verified: h.verified,
      })),
    [data],
  );

  const activeShare =
    data && data.members.total_members > 0
      ? Math.round((data.members.active_now / data.members.total_members) * 100)
      : null;
  const verifiedShare = data?.attendance.verified_share ?? null;

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Analytics"
        title="Performance, without the noise"
        description={
          data
            ? `${formatIstDate(data.range.from)} – ${formatIstDate(data.range.to)} (Asia/Kolkata). Every figure below is computed from live records; verified attendance is always separated from self-reported.`
            : "Select a date window"
        }
        actions={
          <div className="flex items-center gap-2">
            <Select
              aria-label="Date range"
              value={range}
              onChange={(e) => setRange(e.target.value)}
              className="w-40"
            >
              <option value="7d">Last 7 days</option>
              <option value="30d">Last 30 days</option>
              <option value="90d">Last 90 days</option>
              <option value="month">This month</option>
            </Select>
            <Button size="sm" variant="quiet" loading={loading} onClick={() => void load()}>
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </Button>
          </div>
        }
      />

      {loading && !data ? (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-28 w-full" />
            ))}
          </div>
          <Skeleton className="h-80 w-full" />
          <div className="grid gap-4 xl:grid-cols-2">
            <Skeleton className="h-72 w-full" />
            <Skeleton className="h-72 w-full" />
          </div>
        </div>
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : data ? (
        <div className={`space-y-5 transition-opacity ${loading ? "opacity-60" : "opacity-100"}`}>
          {/* Headline KPIs */}
          <Reveal>
            <section className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              <Stat
                label="Verified check-ins"
                value={<CountUp value={data.attendance.verified} />}
                context={
                  verifiedShare !== null
                    ? `${Math.round(verifiedShare * 100)}% of logged visits · ${data.attendance.self_reported} self-reported`
                    : "No logged visits in range"
                }
                accent="success"
                icon={<CalendarCheck className="h-4 w-4" aria-hidden="true" />}
              />
              <Stat
                label="Net revenue"
                value={<CountUp value={Number.parseFloat(data.revenue.net_inr)} prefix="₹" />}
                context={`Captured ${formatInr(data.revenue.captured_inr, 0)} · Refunds ${formatInr(data.revenue.refunds_inr, 0)}`}
                accent="gold"
                icon={<Wallet className="h-4 w-4" aria-hidden="true" />}
              />
              <Stat
                label="New joins"
                value={<CountUp value={data.members.new_joins} />}
                context={`${data.members.renewals} renewals · ${data.members.expired_in_range} expired in range`}
                icon={<UserPlus className="h-4 w-4" aria-hidden="true" />}
              />
              <Stat
                label="Active share · snapshot now"
                value={activeShare !== null ? <CountUp value={activeShare} suffix="%" /> : "—"}
                context={`${data.members.active_now} active of ${data.members.total_members} registered · ${data.members.suspended_now} suspended`}
              />
            </section>
          </Reveal>

          {/* Revenue & attendance */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-7" delay={0.04}>
              <ChartFrame
                title="Captured revenue by day"
                unit="INR"
                description={`${data.revenue.payments_count} captured payments, including ${data.revenue.simulated_payments_count} simulated. ${data.revenue.note}`}
                empty={data.revenue.by_day.length === 0}
                emptyMessage="No captured payments in this window."
                tableHeaders={["Date", "Captured (INR)"]}
                tableRows={data.revenue.by_day.map((d) => [d.date, formatInr(d.amount, 0)])}
              >
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={revenueSeries} margin={{ top: 8, right: 8, left: -8, bottom: 0 }}>
                      <defs>
                        <linearGradient id="analyticsRev" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={COLORS.gold} stopOpacity={0.34} />
                          <stop offset="100%" stopColor={COLORS.gold} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid stroke={COLORS.grid} vertical={false} />
                      <XAxis dataKey="day" stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} minTickGap={26} />
                      <YAxis
                        stroke={COLORS.tick}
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
                        stroke={COLORS.gold}
                        strokeWidth={2}
                        fill="url(#analyticsRev)"
                        activeDot={{ r: 3.5, fill: COLORS.gold, stroke: "#08090B", strokeWidth: 2 }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>

            <Reveal className="xl:col-span-5" delay={0.07}>
              <ChartFrame
                title="Daily attendance · verified vs self-reported"
                unit="visits"
                description={data.attendance.note}
                empty={data.attendance.by_day.length === 0}
                emptyMessage="No attendance in this window."
                tableHeaders={["Date", "Verified", "Self-reported", "Total"]}
                tableRows={data.attendance.by_day.map((d) => [d.date, d.verified, d.self_reported, d.total])}
              >
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={attendanceSeries} margin={{ top: 8, right: 8, left: -16, bottom: 0 }} barCategoryGap="22%">
                      <CartesianGrid stroke={COLORS.grid} vertical={false} />
                      <XAxis dataKey="day" stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} minTickGap={22} />
                      <YAxis stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} allowDecimals={false} width={36} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} cursor={{ fill: "rgba(245,240,230,0.04)" }} />
                      <Legend iconType="circle" iconSize={7} wrapperStyle={{ fontSize: 11, color: COLORS.stone, paddingTop: 6 }} />
                      <Bar dataKey="verified" name="Verified" stackId="a" fill={COLORS.success} />
                      <Bar dataKey="self_reported" name="Self-reported" stackId="a" fill={COLORS.warning} radius={[2, 2, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>
          </div>

          {/* Membership movement + plan mix */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-4" delay={0.04}>
              <Panel title="Membership movement" description="Joins, renewals and expiries in the selected window." className="h-full">
                <div className="grid grid-cols-2 gap-x-4 gap-y-5">
                  <div>
                    <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                      <UserPlus className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                      New joins
                    </div>
                    <div className="rg-numeric mt-1.5 text-[38px] leading-none text-[var(--rg-ivory)] rg-tnum">
                      <CountUp value={data.members.new_joins} />
                    </div>
                  </div>
                  <div>
                    <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                      <Repeat className="h-3 w-3 text-[var(--rg-gold)]" aria-hidden="true" />
                      Renewals
                    </div>
                    <div className="rg-numeric mt-1.5 text-[38px] leading-none text-[var(--rg-gold)] rg-tnum">
                      <CountUp value={data.members.renewals} />
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                      Expired in range
                    </div>
                    <div className="rg-numeric mt-1.5 text-[38px] leading-none text-[var(--rg-warning)] rg-tnum">
                      <CountUp value={data.members.expired_in_range} />
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">
                      Suspended now
                    </div>
                    <div className="rg-numeric mt-1.5 text-[38px] leading-none text-[var(--rg-danger)] rg-tnum">
                      <CountUp value={data.members.suspended_now} />
                    </div>
                  </div>
                </div>
                <p className="mt-4 border-t border-[var(--rg-border)] pt-3 text-[11.5px] leading-relaxed text-[var(--rg-stone-dim)]">
                  Active share ({activeShare !== null ? `${activeShare}%` : "—"}) is a present-moment ratio of active
                  memberships to registered members, not a historical cohort-retention claim.
                </p>
              </Panel>
            </Reveal>

            <Reveal className="xl:col-span-8" delay={0.07}>
              <ChartFrame
                title="Revenue mix by plan / purpose"
                unit="captured INR"
                empty={planMixSeries.length === 0}
                emptyMessage="No captured payments in this window."
                tableHeaders={["Plan / purpose", "Payments", "Amount"]}
                tableRows={data.revenue.plan_mix.map((p) => [p.plan_name, p.count, formatInr(p.amount, 0)])}
              >
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={planMixSeries}
                      layout="vertical"
                      margin={{ top: 4, right: 16, left: 8, bottom: 0 }}
                      barCategoryGap="28%"
                    >
                      <CartesianGrid stroke={COLORS.grid} horizontal={false} />
                      <XAxis
                        type="number"
                        stroke={COLORS.tick}
                        fontSize={10.5}
                        tickLine={false}
                        axisLine={false}
                        tickFormatter={(v: number) => inrTick(v)}
                      />
                      <YAxis
                        type="category"
                        dataKey="name"
                        stroke={COLORS.stone}
                        fontSize={11}
                        tickLine={false}
                        axisLine={false}
                        width={130}
                      />
                      <Tooltip
                        contentStyle={TOOLTIP_STYLE}
                        labelStyle={TOOLTIP_LABEL_STYLE}
                        cursor={{ fill: "rgba(245,240,230,0.04)" }}
                        formatter={(value: number | string, name: string) =>
                          name === "amount" ? [formatInr(Number(value), 0), "Captured"] : [value, "Payments"]
                        }
                      />
                      <Bar dataKey="amount" name="Captured" radius={[0, 3, 3, 0]}>
                        {planMixSeries.map((entry, idx) => (
                          <Cell key={entry.name} fill={idx === 0 ? COLORS.gold : idx === 1 ? COLORS.goldDeep : "#6E5A2C"} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 border-t border-[var(--rg-border)] pt-3">
                  {Object.entries(data.revenue.provider_split).map(([key, amount]) => (
                    <span key={key} className="text-[11.5px] text-[var(--rg-stone)]">
                      {PROVIDER_LABELS[key] ?? key}:{" "}
                      <strong className="font-semibold text-[var(--rg-ivory)] rg-tnum">{formatInr(amount, 0)}</strong>
                    </span>
                  ))}
                </div>
              </ChartFrame>
            </Reveal>
          </div>

          {/* Joins trend + hour heat */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-5" delay={0.04}>
              <ChartFrame
                title="New joins by day"
                unit="members"
                empty={joinsSeries.length === 0}
                emptyMessage="No new member registrations in this window."
                tableHeaders={["Date", "Joins"]}
                tableRows={data.members.by_join_day.map((d) => [d.date, d.joins])}
              >
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={joinsSeries} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                      <defs>
                        <linearGradient id="joinsGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={COLORS.gold} stopOpacity={0.3} />
                          <stop offset="100%" stopColor={COLORS.gold} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid stroke={COLORS.grid} vertical={false} />
                      <XAxis dataKey="day" stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} minTickGap={24} />
                      <YAxis stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} allowDecimals={false} width={34} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} formatter={(v: number | string) => [v, "Joins"]} />
                      <Area type="stepAfter" dataKey="joins" stroke={COLORS.gold} strokeWidth={2} fill="url(#joinsGrad)" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>

            <Reveal className="xl:col-span-7" delay={0.07}>
              <ChartFrame
                title="Verified check-ins by hour (IST)"
                unit="visits"
                description={
                  data.attendance.peak_hours.length > 0
                    ? `Busiest verified hours: ${data.attendance.peak_hours
                        .map((h) => `${String(h.hour).padStart(2, "0")}:00 (${h.verified})`)
                        .join(", ")}.`
                    : "Verified check-ins only; self-reported entries have no desk timestamp."
                }
                empty={data.attendance.by_hour.every((h) => h.verified === 0)}
                emptyMessage="No verified check-ins in this window."
                tableHeaders={["Hour (IST)", "Verified visits"]}
                tableRows={data.attendance.by_hour.map((h) => [`${String(h.hour).padStart(2, "0")}:00`, h.verified])}
              >
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={hourSeries} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                      <CartesianGrid stroke={COLORS.grid} vertical={false} />
                      <XAxis dataKey="label" stroke={COLORS.tick} fontSize={10} tickLine={false} axisLine={false} interval={1} />
                      <YAxis stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} allowDecimals={false} width={34} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} cursor={{ fill: "rgba(245,240,230,0.04)" }} />
                      <Bar dataKey="verified" name="Verified check-ins" fill={COLORS.gold} radius={[2, 2, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </ChartFrame>
            </Reveal>
          </div>

          {/* Merchandise + reports */}
          <div className="grid gap-4 xl:grid-cols-12">
            <Reveal className="xl:col-span-6" delay={0.04}>
              <ChartFrame
                title="Merchandise units by size"
                unit="units"
                description={
                  data.merchandise.empty
                    ? "No merchandise orders in this window."
                    : `${data.merchandise.orders_total} orders · ${data.merchandise.units_total} units · ${formatInr(data.merchandise.recorded_revenue_inr, 0)} recorded merchandise revenue.`
                }
                empty={merchSizeSeries.length === 0}
                emptyMessage="No merchandise units recorded in this window."
                tableHeaders={["Size", "Units"]}
                tableRows={merchSizeSeries.map((s) => [s.size, s.units])}
                controls={
                  <Link href="/merchandise" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Merchandise</span>
                    <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={merchSizeSeries} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                      <CartesianGrid stroke={COLORS.grid} vertical={false} />
                      <XAxis dataKey="size" stroke={COLORS.tick} fontSize={11} tickLine={false} axisLine={false} />
                      <YAxis stroke={COLORS.tick} fontSize={10.5} tickLine={false} axisLine={false} allowDecimals={false} width={34} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} cursor={{ fill: "rgba(245,240,230,0.04)" }} />
                      <Bar dataKey="units" name="Units" radius={[2, 2, 0, 0]}>
                        {merchSizeSeries.map((entry, idx) => (
                          <Cell key={entry.size} fill={idx % 2 === 0 ? COLORS.gold : COLORS.goldDeep} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
                {Object.keys(data.merchandise.by_status).length > 0 ? (
                  <div className="mt-3 flex flex-wrap gap-1.5 border-t border-[var(--rg-border)] pt-3">
                    {Object.entries(data.merchandise.by_status).map(([status, count]) => (
                      <StatusBadge key={status} status={status} label={`${status.replace(/_/g, " ")} · ${count}`} />
                    ))}
                  </div>
                ) : null}
              </ChartFrame>
            </Reveal>

            <Reveal className="xl:col-span-6" delay={0.07}>
              <Panel
                title="Member complaints & reports"
                description="Problem reports submitted in the selected window."
                className="h-full"
                actions={
                  <Link href="/reports" className="rg-link inline-flex items-center gap-1 text-[11.5px]">
                    <span>Open queue</span>
                    <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                  </Link>
                }
              >
                {data.reports.total === 0 ? (
                  <EmptyState
                    className="border-0 bg-transparent px-0 py-8"
                    title="No complaints in range"
                    description="Problem reports submitted by members will be summarised here."
                  />
                ) : (
                  <div className="space-y-5">
                    <div className="grid grid-cols-3 gap-3">
                      <div>
                        <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">Submitted</div>
                        <div className="rg-numeric mt-1.5 text-[34px] leading-none text-[var(--rg-ivory)] rg-tnum">{data.reports.total}</div>
                      </div>
                      <div>
                        <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">Open backlog now</div>
                        <div className="rg-numeric mt-1.5 text-[34px] leading-none text-[var(--rg-warning)] rg-tnum">{data.reports.open_backlog}</div>
                      </div>
                      <div>
                        <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--rg-stone-dim)]">Avg resolution</div>
                        <div className="mt-2 text-[19px] font-semibold leading-none text-[var(--rg-ivory)] rg-tnum">
                          {data.reports.avg_resolution_hours !== null ? `${data.reports.avg_resolution_hours} h` : "—"}
                        </div>
                      </div>
                    </div>
                    <div className="space-y-3 border-t border-[var(--rg-border)] pt-4">
                      {Object.entries(data.reports.by_category)
                        .filter(([, count]) => count > 0)
                        .map(([category, count]) => {
                          const pct = Math.round((count / Math.max(data.reports.total, 1)) * 100);
                          return (
                            <div key={category}>
                              <div className="mb-1 flex items-center justify-between text-[11.5px]">
                                <span className="text-[var(--rg-ivory-dim)]">{category.replace(/_/g, " ")}</span>
                                <span className="text-[var(--rg-stone)] rg-tnum">
                                  {count} · {pct}%
                                </span>
                              </div>
                              <div className="h-1.5 overflow-hidden rounded-full bg-[var(--rg-surface-inset)]">
                                <div
                                  className="h-full rounded-full bg-[var(--rg-gold)]"
                                  style={{ width: `${pct}%` }}
                                />
                              </div>
                            </div>
                          );
                        })}
                    </div>
                    <div className="flex flex-wrap gap-1.5 border-t border-[var(--rg-border)] pt-3">
                      {Object.entries(data.reports.by_status).map(([status, count]) => (
                        <StatusBadge key={status} status={status} label={`${status.replace(/_/g, " ")} · ${count}`} />
                      ))}
                    </div>
                  </div>
                )}
              </Panel>
            </Reveal>
          </div>

          <p className="flex flex-wrap items-center gap-2 text-[10.5px] uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">
            <BarChart3 className="h-3.5 w-3.5 text-[var(--rg-gold)]" aria-hidden="true" />
            <span>
              Window: {RANGE_LABELS[data.range.preset] ?? data.range.preset} · {formatIstDate(data.range.from)} –{" "}
              {formatIstDate(data.range.to)}
            </span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5" aria-hidden="true" /> Real API records only
            </span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1.5">
              <MessageSquareWarning className="h-3.5 w-3.5" aria-hidden="true" /> Self-reports never counted as verified
            </span>
            <span aria-hidden="true">·</span>
            <span className="inline-flex items-center gap-1.5">
              <ShoppingBag className="h-3.5 w-3.5" aria-hidden="true" /> No projected figures
            </span>
          </p>
        </div>
      ) : null}
    </OwnerShell>
  );
}
