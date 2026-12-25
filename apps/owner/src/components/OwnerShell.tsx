"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  BellRing,
  BookOpen,
  CalendarCheck,
  Command,
  CreditCard,
  FileText,
  History,
  LayoutDashboard,
  LogOut,
  MessageSquareWarning,
  Quote,
  Search,
  Settings,
  ShoppingBag,
  TrendingUp,
  Users,
} from "lucide-react";
import { ApiError, AuthUser, apiFetch } from "@royal-gym/shared-types";
import { BrandMark, Button, Dialog, ErrorState, SearchInput, Skeleton, StatusBadge } from "@royal-gym/ui";
import { useOwnerSession } from "@/lib/useOwnerSession";

interface NavItem {
  href: string;
  label: string;
  shortcut: string;
  Icon: React.ComponentType<{ className?: string; strokeWidth?: number; "aria-hidden"?: boolean }>;
}

const NAV_GROUPS: Array<{ label: string; items: NavItem[] }> = [
  {
    label: "Overview",
    items: [
      { href: "/", label: "Overview", shortcut: "G O", Icon: LayoutDashboard },
      { href: "/analytics", label: "Analytics", shortcut: "", Icon: BarChart3 },
      { href: "/forecast", label: "Forecast", shortcut: "", Icon: TrendingUp },
    ],
  },
  {
    label: "Members",
    items: [
      { href: "/members", label: "Members", shortcut: "G M", Icon: Users },
      { href: "/reports", label: "Complaints", shortcut: "G R", Icon: MessageSquareWarning },
    ],
  },
  {
    label: "Front Desk",
    items: [
      { href: "/attendance", label: "Attendance", shortcut: "G A", Icon: CalendarCheck },
      { href: "/membership", label: "Memberships", shortcut: "", Icon: FileText },
      { href: "/payments", label: "Payments", shortcut: "G P", Icon: CreditCard },
      { href: "/merchandise", label: "Merchandise", shortcut: "", Icon: ShoppingBag },
    ],
  },
  {
    label: "Club",
    items: [
      { href: "/quotes", label: "Quotes", shortcut: "", Icon: Quote },
      { href: "/knowledge", label: "Knowledge", shortcut: "", Icon: BookOpen },
    ],
  },
  {
    label: "Broadcast & Audit",
    items: [
      { href: "/alerts", label: "Notifications", shortcut: "", Icon: BellRing },
      { href: "/audit", label: "Audit log", shortcut: "", Icon: History },
    ],
  },
  {
    label: "System",
    items: [{ href: "/settings", label: "Settings", shortcut: "", Icon: Settings }],
  },
];

const ALL_NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

export const OwnerUserContext = React.createContext<{
  user: AuthUser | null;
  reauthValid: boolean;
  refreshSession: () => Promise<void>;
}>({
  user: null,
  reauthValid: false,
  refreshSession: async () => undefined,
});

export function OwnerShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { loading, user, reauthValid, error, refresh } = useOwnerSession({ redirectIfUnauthenticated: true });

  const [istClock, setIstClock] = React.useState("");
  const [searchQuery, setSearchQuery] = React.useState("");
  const [cmdOpen, setCmdOpen] = React.useState(false);
  const [cmdFilter, setCmdFilter] = React.useState("");
  const searchInputRef = React.useRef<HTMLInputElement | null>(null);

  React.useEffect(() => {
    const updateClock = () => {
      const formatted = new Intl.DateTimeFormat("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
      }).format(new Date());
      setIstClock(`${formatted} IST`);
    };
    updateClock();
    const id = window.setInterval(updateClock, 30000);
    return () => window.clearInterval(id);
  }, []);

  React.useEffect(() => {
    let gPressed = false;
    let gTimer: number | null = null;

    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isInput =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
        return;
      }
      if (isInput) return;

      if (e.key === "/") {
        e.preventDefault();
        searchInputRef.current?.focus();
        return;
      }

      if (e.key.toLowerCase() === "g") {
        gPressed = true;
        if (gTimer) window.clearTimeout(gTimer);
        gTimer = window.setTimeout(() => {
          gPressed = false;
        }, 800);
        return;
      }

      if (gPressed) {
        gPressed = false;
        const map: Record<string, string> = {
          o: "/",
          m: "/members",
          a: "/attendance",
          p: "/payments",
          r: "/reports",
        };
        const dest = map[e.key.toLowerCase()];
        if (dest) {
          e.preventDefault();
          router.push(dest);
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (gTimer) window.clearTimeout(gTimer);
    };
  }, [router]);

  const handleLogout = async () => {
    try {
      await apiFetch("/auth/owner/logout", { method: "POST", audience: "OWNER" });
    } catch {
      // Session cleared locally either way.
    } finally {
      router.replace("/login");
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--rg-midnight)] p-8">
        <div className="w-full max-w-md space-y-5">
          <BrandMark size="md" subtitle="Command Center" />
          <Skeleton className="h-8 w-3/4" />
          <Skeleton className="h-32 w-full" />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--rg-midnight)] p-8">
        <div className="w-full max-w-md space-y-4">
          <ErrorState
            title="Could not verify owner session"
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

  const isActive = (href: string) => (href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`));

  const filteredCommands = ALL_NAV_ITEMS.filter((item) =>
    item.label.toLowerCase().includes(cmdFilter.trim().toLowerCase()),
  );

  return (
    <OwnerUserContext.Provider value={{ user, reauthValid, refreshSession: refresh }}>
      <div className="flex min-h-screen bg-[var(--rg-midnight)]">
        {/* Persistent sidebar */}
        <aside className="sticky top-0 hidden h-screen w-[256px] shrink-0 flex-col border-r border-[var(--rg-border)] bg-[#0A0B0E] lg:flex">
          <div className="border-b border-[var(--rg-border)] px-5 pb-5 pt-6">
            <Link href="/" aria-label="ROYAL GYM Command Center overview">
              <BrandMark size="sm" subtitle="Command Center" />
            </Link>
          </div>

          <nav aria-label="Command Center navigation" className="flex-1 space-y-5 overflow-y-auto px-3 py-5">
            {NAV_GROUPS.map((group) => (
              <div key={group.label}>
                <p className="rg-eyebrow mb-2 px-3 text-[8.5px] text-[var(--rg-stone-dim)]">{group.label}</p>
                <div className="space-y-0.5">
                  {group.items.map(({ href, label, shortcut, Icon }) => {
                    const active = isActive(href);
                    return (
                      <Link
                        key={href}
                        href={href}
                        aria-current={active ? "page" : undefined}
                        className={`group relative flex items-center justify-between gap-2 rounded-[var(--rg-radius-sm)] px-3 py-2 text-[13px] transition-colors duration-150 ${
                          active
                            ? "bg-[var(--rg-gold-wash)] font-semibold text-[var(--rg-gold)]"
                            : "font-medium text-[var(--rg-stone)] hover:bg-[rgba(245,240,230,0.035)] hover:text-[var(--rg-ivory)]"
                        }`}
                      >
                        {active ? (
                          <span
                            className="absolute inset-y-[7px] left-0 w-[2px] rounded-full bg-[var(--rg-gold)]"
                            aria-hidden="true"
                          />
                        ) : null}
                        <span className="flex items-center gap-2.5">
                          <Icon
                            className={`h-4 w-4 shrink-0 ${active ? "text-[var(--rg-gold)]" : "text-[var(--rg-stone-dim)] group-hover:text-[var(--rg-ivory)]"}`}
                            strokeWidth={1.6}
                            aria-hidden={true}
                          />
                          <span>{label}</span>
                        </span>
                        {shortcut ? (
                          <span className="text-[9.5px] tracking-[0.08em] text-[var(--rg-stone-dim)] opacity-60 rg-mono">
                            {shortcut}
                          </span>
                        ) : null}
                      </Link>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>

          <div className="space-y-2 border-t border-[var(--rg-border)] p-3">
            <div className="flex items-center justify-between gap-2 px-2 py-1">
              <div className="min-w-0">
                <div className="truncate text-[12.5px] font-medium text-[var(--rg-ivory)]">{user.full_name}</div>
                <div className="truncate text-[11px] text-[var(--rg-stone-dim)]">{user.email}</div>
              </div>
              <StatusBadge status="GOLD" tone="gold" label={user.role === "SUPER_ADMIN" ? "Owner" : user.role} />
            </div>
            <Button size="sm" variant="quiet" onClick={() => void handleLogout()} className="w-full justify-start">
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Sign out</span>
            </Button>
          </div>
        </aside>

        {/* Main workspace */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 border-b border-[var(--rg-border)] bg-[rgba(8,9,11,0.9)] backdrop-blur-md">
            <div className="flex items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
              <Link href="/" className="lg:hidden" aria-label="ROYAL GYM Command Center overview">
                <BrandMark size="sm" showWordmark={false} />
              </Link>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (searchQuery.trim()) {
                    router.push(`/members?query=${encodeURIComponent(searchQuery.trim())}`);
                  }
                }}
                className="hidden max-w-md flex-1 sm:block"
              >
                <SearchInput
                  ref={searchInputRef}
                  value={searchQuery}
                  onChange={setSearchQuery}
                  placeholder="Search members by name, phone, or email  ( / )"
                />
              </form>
              <div className="flex flex-1 items-center justify-end gap-2 sm:flex-none sm:gap-3">
                <span className="hidden whitespace-nowrap text-[11.5px] text-[var(--rg-stone)] rg-tnum md:inline">
                  {istClock}
                </span>
                <Button size="sm" variant="quiet" onClick={() => setCmdOpen(true)}>
                  <Command className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="hidden sm:inline">Jump</span>
                  <kbd className="ml-1 rounded-[3px] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-1.5 py-0.5 text-[10px] rg-mono">
                    Ctrl K
                  </kbd>
                </Button>
              </div>
            </div>
          </header>

          <main id="main-content" className="flex-1 space-y-6 p-4 sm:p-6">
            {children}
          </main>
        </div>
      </div>

      {/* Command menu */}
      <Dialog
        open={cmdOpen}
        onClose={() => setCmdOpen(false)}
        title="Command menu"
        description="Jump to a section. Shortcuts: / to search, G then O/M/A/P/R to navigate."
      >
        <div className="space-y-3">
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--rg-stone-dim)]"
              aria-hidden="true"
            />
            <input
              value={cmdFilter}
              onChange={(e) => setCmdFilter(e.target.value)}
              placeholder="Filter destinations…"
              autoFocus
              className="h-10 w-full rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] pl-9 pr-3 text-[13px] text-[var(--rg-ivory)] placeholder:text-[var(--rg-stone-dim)] focus:border-[var(--rg-border-gold)]"
            />
          </div>
          <ul className="max-h-80 divide-y divide-[var(--rg-border)] overflow-y-auto">
            {filteredCommands.length === 0 ? (
              <li className="px-3 py-6 text-center text-[12.5px] text-[var(--rg-stone)]">No destinations match.</li>
            ) : (
              filteredCommands.map((item) => (
                <li key={item.href}>
                  <button
                    type="button"
                    onClick={() => {
                      setCmdOpen(false);
                      setCmdFilter("");
                      router.push(item.href);
                    }}
                    className="flex w-full cursor-pointer items-center justify-between rounded-[var(--rg-radius-sm)] px-3 py-2.5 text-[13px] text-[var(--rg-ivory)] transition-colors hover:bg-[var(--rg-gold-wash)]"
                  >
                    <span className="flex items-center gap-2.5">
                      <item.Icon className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden={true} />
                      <span>{item.label}</span>
                    </span>
                    {item.shortcut ? (
                      <span className="text-[10.5px] text-[var(--rg-stone-dim)] rg-mono">{item.shortcut}</span>
                    ) : null}
                  </button>
                </li>
              ))
            )}
          </ul>
          <div className="flex items-center justify-between border-t border-[var(--rg-border)] pt-3 text-[12px] text-[var(--rg-stone)]">
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-[var(--rg-gold)]" aria-hidden="true" />
              <span>
                Re-auth status: {reauthValid ? "Valid (10 min window)" : "Required for sensitive actions"}
              </span>
            </span>
          </div>
        </div>
      </Dialog>
    </OwnerUserContext.Provider>
  );
}
