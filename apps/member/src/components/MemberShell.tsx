"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  ArrowUpRight,
  Bell,
  Bot,
  CalendarCheck,
  CreditCard,
  Dumbbell,
  LifeBuoy,
  LogOut,
  Menu,
  QrCode,
  Receipt,
  ShoppingBag,
  User,
  X,
} from "lucide-react";
import { ApiError, apiFetch } from "@royal-gym/shared-types";
import { BrandMark, Button, ErrorState, Skeleton } from "@royal-gym/ui";
import { useMemberSession } from "@/lib/useMemberSession";

const NAV_GROUPS: Array<{
  label: string;
  items: Array<{ href: string; label: string; Icon: React.ComponentType<{ className?: string; strokeWidth?: number; "aria-hidden"?: boolean }> }>;
}> = [
  {
    label: "The Club",
    items: [
      { href: "/", label: "Overview", Icon: Activity },
      { href: "/membership", label: "Membership", Icon: CreditCard },
      { href: "/attendance", label: "Attendance", Icon: CalendarCheck },
    ],
  },
  {
    label: "Practice",
    items: [
      { href: "/workouts", label: "Workouts", Icon: Dumbbell },
      { href: "/progress", label: "Progress", Icon: Activity },
      { href: "/assistant", label: "Assistant", Icon: Bot },
    ],
  },
  {
    label: "Privileges",
    items: [
      { href: "/merchandise", label: "Merchandise", Icon: ShoppingBag },
      { href: "/payments", label: "Payments", Icon: Receipt },
    ],
  },
  {
    label: "Concierge",
    items: [{ href: "/support", label: "Support", Icon: LifeBuoy }],
  },
];

function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "RG";
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");
}

function sectionLabel(pathname: string): string {
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (item.href === "/" ? pathname === "/" : pathname === item.href || pathname.startsWith(`${item.href}/`)) {
        return item.label;
      }
    }
  }
  if (pathname.startsWith("/notifications")) return "Notifications";
  if (pathname.startsWith("/profile")) return "Profile";
  return "Member Portal";
}

export function MemberShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { loading, user, mustChangePassword, error, refresh } = useMemberSession({ redirectIfUnauthenticated: true });
  const [unreadCount, setUnreadCount] = React.useState<number>(0);
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [signingOut, setSigningOut] = React.useState(false);
  const [today, setToday] = React.useState("");
  const passwordSetupHref = `/set-password${pathname !== "/" ? `?next=${encodeURIComponent(pathname)}` : ""}`;

  React.useEffect(() => {
    const update = () => {
      setToday(
        new Intl.DateTimeFormat("en-IN", {
          timeZone: "Asia/Kolkata",
          weekday: "short",
          day: "2-digit",
          month: "short",
        })
          .format(new Date())
          .toUpperCase(),
      );
    };
    update();
    const id = window.setInterval(update, 60000);
    return () => window.clearInterval(id);
  }, []);

  React.useEffect(() => {
    if (!user) return;
    let mounted = true;
    apiFetch<{ unread: number }>("/me/notifications?limit=1", { audience: "MEMBER" })
      .then((res) => {
        if (mounted) setUnreadCount(res.unread ?? 0);
      })
      .catch(() => {
        // Non-blocking badge fetch
      });
    return () => {
      mounted = false;
    };
  }, [user, pathname]);

  React.useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  React.useEffect(() => {
    if (user && mustChangePassword && !pathname.startsWith("/set-password")) {
      router.replace(passwordSetupHref);
    }
  }, [mustChangePassword, passwordSetupHref, pathname, router, user]);

  const handleLogout = async () => {
    setSigningOut(true);
    try {
      await apiFetch("/auth/member/logout", { method: "POST", audience: "MEMBER" });
    } catch {
      // Clear locally regardless
    } finally {
      setSigningOut(false);
      router.replace("/login");
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center p-8">
        <div className="w-full max-w-md space-y-5">
          <BrandMark size="md" subtitle="Member Portal" />
          <Skeleton className="h-10 w-3/4" />
          <Skeleton className="h-36 w-full" />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center p-8">
        <div className="w-full max-w-md space-y-4">
          <ErrorState
            title="Could not verify your session"
            message={error instanceof ApiError ? error.message : "Server error"}
            requestId={error instanceof ApiError ? error.requestId : undefined}
            onRetry={() => void refresh()}
          />
          <div className="text-center">
            <Link href="/login" className="text-[12.5px] font-medium text-[var(--rg-gold)] underline">
              Go to sign in
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!user) return null;

  if (mustChangePassword && !pathname.startsWith("/set-password")) {
    return (
      <div className="flex min-h-screen items-center justify-center p-8">
        <div className="w-full max-w-md space-y-5 text-center">
          <BrandMark size="md" subtitle="Account security" />
          <p role="status" className="text-[13px] text-[var(--rg-stone)]">
            A password change is required before you can continue.
          </p>
          <Link href={passwordSetupHref} className="text-[12.5px] font-medium text-[var(--rg-gold)] underline">
            Continue to password setup
          </Link>
        </div>
      </div>
    );
  }

  const isNavActive = (href: string) => (href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`));

  const navContent = (
    <div className="flex h-full flex-col">
      <div className="border-b border-[var(--rg-border)] px-5 pb-5 pt-6">
        <Link href="/" aria-label="ROYAL GYM member overview">
          <BrandMark size="sm" subtitle="Member Portal" />
        </Link>
      </div>

      <nav aria-label="Member navigation" className="flex-1 overflow-y-auto px-3 py-5">
        {NAV_GROUPS.map((group, groupIndex) => (
          <div key={group.label} className={groupIndex === 0 ? "" : "mt-6"}>
            <p className="rg-eyebrow mb-2 px-3 text-[8.5px] tracking-[0.26em] text-[var(--rg-stone-dim)]">{group.label}</p>
            <div className="space-y-0.5">
              {group.items.map(({ href, label, Icon }) => {
                const active = isNavActive(href);
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={`group relative flex items-center gap-3 rounded-[var(--rg-radius-sm)] px-3 py-2.5 text-[13px] transition-colors duration-150 ${
                      active
                        ? "bg-[var(--rg-gold-wash)] font-semibold text-[var(--rg-gold)]"
                        : "font-medium text-[var(--rg-stone)] hover:bg-[rgba(245,240,230,0.035)] hover:text-[var(--rg-ivory)]"
                    }`}
                  >
                    {active ? (
                      <span className="absolute inset-y-[7px] left-0 w-[2px] rounded-full bg-[var(--rg-gold)]" aria-hidden="true" />
                    ) : null}
                    <Icon
                      className={`h-[16px] w-[16px] shrink-0 transition-colors ${active ? "text-[var(--rg-gold)]" : "text-[var(--rg-stone-dim)] group-hover:text-[var(--rg-ivory)]"}`}
                      strokeWidth={1.5}
                      aria-hidden={true}
                    />
                    <span className="tracking-[0.01em]">{label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="space-y-1 border-t border-[var(--rg-border)] p-3">
        <Link
          href="/notifications"
          aria-current={isNavActive("/notifications") ? "page" : undefined}
          className={`flex items-center justify-between gap-2 rounded-[var(--rg-radius-sm)] px-3 py-2 text-[12.5px] font-medium transition-colors ${
            isNavActive("/notifications")
              ? "bg-[var(--rg-gold-wash)] text-[var(--rg-gold)]"
              : "text-[var(--rg-stone)] hover:bg-[rgba(245,240,230,0.035)] hover:text-[var(--rg-ivory)]"
          }`}
        >
          <span className="flex items-center gap-2.5">
            <Bell className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
            <span>Notifications</span>
          </span>
          {unreadCount > 0 ? (
            <span className="rounded-[3px] bg-[var(--rg-gold)] px-1.5 py-0.5 text-[10px] font-bold text-[var(--rg-midnight)] rg-tnum">
              {unreadCount}
            </span>
          ) : null}
        </Link>

        <Link
          href="/profile"
          aria-current={isNavActive("/profile") ? "page" : undefined}
          className={`flex items-center gap-3 rounded-[var(--rg-radius-sm)] px-3 py-2.5 transition-colors ${
            isNavActive("/profile") ? "bg-[var(--rg-gold-wash)]" : "hover:bg-[rgba(245,240,230,0.035)]"
          }`}
        >
          <span
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[var(--rg-border-gold)] bg-[var(--rg-surface-inset)] font-semibold text-[11px] tracking-[0.04em] text-[var(--rg-gold)]"
            aria-hidden="true"
          >
            {initialsOf(user.full_name)}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[12.5px] font-medium text-[var(--rg-ivory)]">{user.full_name}</span>
            <span className="mt-0.5 block truncate text-[10px] uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">
              {user.username ? `@${user.username}` : "Member · Profile"}
            </span>
          </span>
          <User className="h-3.5 w-3.5 text-[var(--rg-stone-dim)]" strokeWidth={1.5} aria-hidden="true" />
        </Link>

        <Button variant="quiet" size="sm" loading={signingOut} onClick={handleLogout} className="w-full justify-start border-transparent">
          <LogOut className="h-3.5 w-3.5" strokeWidth={1.5} aria-hidden="true" />
          <span>Sign out</span>
        </Button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[var(--rg-midnight)]">
      {/* Desktop left rail */}
      <aside className="sticky top-0 hidden h-screen w-[252px] shrink-0 border-r border-[var(--rg-border)] bg-[#0B0C0F] lg:block">
        {navContent}
      </aside>

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-[var(--rg-border)] bg-[rgba(8,9,11,0.82)] backdrop-blur-md">
          <div className="mx-auto flex h-14 w-full max-w-[1280px] items-center justify-between gap-4 px-5 sm:px-8 lg:px-12">
            <div className="flex items-center gap-3">
              <Link href="/" className="lg:hidden" aria-label="ROYAL GYM member overview">
                <BrandMark size="sm" showWordmark={false} />
              </Link>
              <span className="hidden text-[10px] font-semibold uppercase tracking-[0.22em] text-[var(--rg-stone-dim)] sm:inline">
                Member Portal
              </span>
              <span className="hidden h-3 w-px bg-[var(--rg-border-strong)] sm:inline-block" aria-hidden="true" />
              <span className="text-[10px] font-semibold uppercase tracking-[0.22em] text-[var(--rg-gold)]">
                {sectionLabel(pathname)}
              </span>
            </div>

            <div className="flex items-center gap-2 sm:gap-3">
              <span className="hidden text-[10px] tracking-[0.18em] text-[var(--rg-stone-dim)] rg-tnum md:inline">{today}</span>
              <Link
                href="/attendance"
                className="hidden items-center gap-2 rounded-[var(--rg-radius-sm)] border border-[var(--rg-border-gold)] px-3 py-2 text-[11.5px] font-semibold text-[var(--rg-gold)] transition-colors hover:bg-[var(--rg-gold-wash)] sm:inline-flex"
              >
                <QrCode className="h-3.5 w-3.5" strokeWidth={1.6} aria-hidden="true" />
                <span>Verify visit</span>
              </Link>
              <Link
                href="/notifications"
                aria-label={`Notifications (${unreadCount} unread)`}
                className="relative inline-flex h-9 w-9 items-center justify-center rounded-[var(--rg-radius-sm)] text-[var(--rg-stone)] transition-colors hover:bg-[rgba(245,240,230,0.05)] hover:text-[var(--rg-ivory)]"
              >
                <Bell className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                {unreadCount > 0 ? (
                  <span className="absolute right-2 top-2 h-1.5 w-1.5 rounded-full bg-[var(--rg-gold)] ring-2 ring-[var(--rg-midnight)]" />
                ) : null}
              </Link>
              <button
                type="button"
                aria-label={mobileOpen ? "Close menu" : "Open menu"}
                aria-expanded={mobileOpen}
                onClick={() => setMobileOpen((v) => !v)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] text-[var(--rg-ivory)] lg:hidden"
              >
                {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
              </button>
            </div>
          </div>
        </header>

        {mobileOpen ? (
          <div className="max-h-[calc(100vh-3.5rem)] overflow-y-auto border-b border-[var(--rg-border)] bg-[#0B0C0F] lg:hidden">
            {navContent}
          </div>
        ) : null}

        <main id="main-content" className="mx-auto w-full max-w-[1280px] flex-1 px-5 py-8 sm:px-8 lg:px-12 lg:py-10">
          {children}
        </main>

        <footer className="mx-auto flex w-full max-w-[1280px] flex-wrap items-center justify-between gap-3 px-5 pb-8 text-[10px] uppercase tracking-[0.18em] text-[var(--rg-stone-dim)] sm:px-8 lg:px-12">
          <span>Royal Gym · Member Portal</span>
          <Link href="/support" className="inline-flex items-center gap-1 transition-colors hover:text-[var(--rg-gold)]">
            <span>Concierge</span>
            <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
          </Link>
        </footer>
      </div>
    </div>
  );
}
