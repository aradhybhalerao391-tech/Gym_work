"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  CheckCircle2,
  KeyRound,
  ShieldCheck,
  UserPlus,
} from "lucide-react";
import {
  ApiError,
  MemberCredentials,
  MembershipRecord,
  OwnerMemberSummary,
  apiFetch,
  formatIstDate,
} from "@royal-gym/shared-types";
import { ownerMemberCreateSchema } from "@royal-gym/validation";
import {
  Button,
  CopyButton,
  DataTable,
  Dialog,
  Field,
  InlineAlert,
  Input,
  Pagination,
  Panel,
  SearchInput,
  SectionHeader,
  Select,
  Stat,
  StatusBadge,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { Reveal } from "@/components/Motion";

interface MemberRow extends OwnerMemberSummary {
  email: string | null;
  membership: MembershipRecord | null;
  scheduled: MembershipRecord | null;
}

interface CreatedMember {
  member: OwnerMemberSummary;
  credentials: MemberCredentials;
}

const EMPTY_FORM = {
  full_name: "",
  phone: "",
  email: "",
  username: "",
};

function fieldErrorsFromApi(err: ApiError): Record<string, string> | null {
  switch (err.code) {
    case "INVALID_NAME":
      return { full_name: err.message };
    case "INVALID_PHONE":
    case "PHONE_TAKEN":
    case "PHONE_EXISTS":
      return { phone: err.message };
    case "INVALID_EMAIL":
    case "EMAIL_TAKEN":
    case "EMAIL_EXISTS":
      return { email: err.message };
    case "INVALID_USERNAME":
    case "USERNAME_TAKEN":
      return { username: err.message };
    default:
      return null;
  }
}

function MembersInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { push } = useToast();

  const [query, setQuery] = React.useState(searchParams.get("query") ?? "");
  const [statusFilter, setStatusFilter] = React.useState(searchParams.get("status") ?? "");
  const [rows, setRows] = React.useState<MemberRow[]>([]);
  const [total, setTotal] = React.useState(0);
  const [offset, setOffset] = React.useState(0);
  const [hasMore, setHasMore] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [addOpen, setAddOpen] = React.useState(false);
  const [form, setForm] = React.useState(EMPTY_FORM);
  const [formErrors, setFormErrors] = React.useState<Record<string, string>>({});
  const [formError, setFormError] = React.useState<string | null>(null);
  const [creating, setCreating] = React.useState(false);
  const [created, setCreated] = React.useState<CreatedMember | null>(null);

  const abortRef = React.useRef<AbortController | null>(null);

  const load = React.useCallback(async (nextOffset: number, append: boolean, q: string, st: string) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({ limit: "25", offset: String(nextOffset) });
      if (q.trim()) params.set("query", q.trim());
      if (st) params.set("membership_status", st);
      const res = await apiFetch<{
        data: MemberRow[];
        total: number;
        page: { has_more: boolean; next_offset: number | null };
      }>(`/owner/members?${params.toString()}`, { audience: "OWNER", signal: controller.signal });
      if (controller.signal.aborted) return;
      setRows((prev) => (append ? [...prev, ...res.data] : res.data));
      setTotal(res.total);
      setHasMore(Boolean(res.page?.has_more));
      setOffset(res.page?.next_offset ?? nextOffset + res.data.length);
    } catch (err) {
      if (controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load members.", requestId: "-" }),
      );
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, []);

  React.useEffect(() => {
    const timer = window.setTimeout(() => {
      void load(0, false, query, statusFilter);
    }, 220);
    return () => {
      window.clearTimeout(timer);
      abortRef.current?.abort();
    };
  }, [query, statusFilter, load]);

  const openAddDialog = () => {
    setForm(EMPTY_FORM);
    setFormErrors({});
    setFormError(null);
    setCreated(null);
    setAddOpen(true);
  };

  const closeAddDialog = () => {
    setAddOpen(false);
    setCreated(null);
    setForm(EMPTY_FORM);
    setFormErrors({});
    setFormError(null);
  };

  const submitCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setFormErrors({});
    const parsed = ownerMemberCreateSchema.safeParse({
      full_name: form.full_name,
      phone: form.phone,
      email: form.email.trim() || undefined,
      username: form.username.trim() || undefined,
    });
    if (!parsed.success) {
      const next: Record<string, string> = {};
      for (const issue of parsed.error.issues) {
        const key = String(issue.path[0] ?? "form");
        if (!next[key]) next[key] = issue.message;
      }
      setFormErrors(next);
      return;
    }
    setCreating(true);
    try {
      const res = await apiFetch<CreatedMember>("/owner/members", {
        method: "POST",
        audience: "OWNER",
        body: parsed.data,
      });
      setCreated(res);
      setForm(EMPTY_FORM);
      push(`Member ${res.member.full_name} created. Share credentials once.`, "success");
      await load(0, false, query, statusFilter);
    } catch (err) {
      if (err instanceof ApiError) {
        const mapped = fieldErrorsFromApi(err);
        if (mapped) setFormErrors(mapped);
        else setFormError(err.message);
      } else {
        setFormError("Could not create member. Check the connection and try again.");
      }
    } finally {
      setCreating(false);
    }
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Member directory"
        title="The house roster"
        description="Add members with their email and phone number. Their default password is their 10-digit phone number — they can change it anytime from Profile."
        actions={
          <Button onClick={openAddDialog}>
            <UserPlus className="h-4 w-4" aria-hidden="true" />
            Add member
          </Button>
        }
      />

      <Reveal>
        <div className="grid gap-3 sm:grid-cols-3">
          <Stat
            label="Members in view"
            value={<span className="rg-numeric text-[34px] text-[var(--rg-ivory)]">{total.toLocaleString("en-IN")}</span>}
            context={query || statusFilter ? "Matching current filters" : "Total member records"}
          />
          <Stat
            label="Sign-in method"
            value={<span className="text-[15px] font-semibold text-[var(--rg-gold)]">Email / Phone + Password</span>}
            context="Default password = 10-digit phone number"
            accent="gold"
          />
          <Stat
            label="Password security"
            value={<span className="text-[15px] font-semibold text-[var(--rg-ivory)]">Argon2id · Owner reset</span>}
            context="Members can change their password anytime"
          />
        </div>
      </Reveal>

      <Panel>
        <div className="flex flex-wrap items-center gap-3">
          <SearchInput
            value={query}
            onChange={setQuery}
            placeholder="Search name, username, phone, or email…"
            className="flex-1 min-w-[260px]"
          />
          <Select
            aria-label="Filter by membership status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-48"
          >
            <option value="">All statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="EXPIRED">Expired</option>
            <option value="SUSPENDED">Suspended</option>
            <option value="SCHEDULED">Scheduled</option>
            <option value="NONE">No membership</option>
          </Select>
          {query || statusFilter ? (
            <Button
              size="sm"
              variant="quiet"
              onClick={() => {
                setQuery("");
                setStatusFilter("");
              }}
            >
              Clear filters
            </Button>
          ) : null}
        </div>
      </Panel>

      <DataTable
        caption="Members"
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading}
        error={error ? { message: error.message, requestId: error.requestId } : null}
        onRetry={() => void load(0, false, query, statusFilter)}
        emptyTitle="No matching members"
        emptyDescription="Try clearing your search, or add a member to issue their first credentials."
        onRowClick={(r) => router.push(`/members/${r.id}`)}
        columns={[
          {
            key: "name",
            header: "Member",
            sortable: true,
            sortValue: (r) => r.full_name,
            render: (r) => (
              <div>
                <div className="font-medium text-[var(--rg-ivory)]">{r.full_name}</div>
                <div className="mt-0.5 text-[11.5px] text-[var(--rg-stone)] rg-mono">
                  {r.phone}
                  {r.email ? ` · ${r.email}` : ""}
                </div>
              </div>
            ),
          },
          {
            key: "credentials",
            header: "Credentials",
            sortable: true,
            sortValue: (r) => r.username ?? "",
            render: (r) =>
              r.username ? (
                <div>
                  <div className="inline-flex items-center gap-1.5 text-[12.5px] text-[var(--rg-ivory)] rg-mono">
                    <KeyRound className="h-3.5 w-3.5 text-[var(--rg-gold)]" aria-hidden="true" />
                    {r.username}
                  </div>
                  <div className="mt-1">
                    {r.must_change_password ? (
                      <StatusBadge status="WARNING" tone="warning" label="Password setup pending" />
                    ) : (
                      <StatusBadge status="ACTIVE" tone="success" label="Password active" />
                    )}
                  </div>
                </div>
              ) : (
                <span className="text-[12px] text-[var(--rg-stone-dim)]">Phone sign-in</span>
              ),
          },
          {
            key: "status",
            header: "Membership",
            render: (r) => (
              <StatusBadge
                status={r.effective_status === "NONE" ? "EXPIRED" : r.effective_status}
                label={r.effective_status === "NONE" ? "No plan" : undefined}
              />
            ),
          },
          {
            key: "plan",
            header: "Plan",
            render: (r) => r.membership?.plan_name ?? "—",
          },
          {
            key: "expiry",
            header: "Expiry (IST)",
            render: (r) => (r.membership ? formatIstDate(r.membership.ends_on) : "—"),
          },
          {
            key: "joined",
            header: "Joined",
            sortable: true,
            sortValue: (r) => r.joined_at ?? "",
            render: (r) => formatIstDate(r.joined_at),
          },
        ]}
      />

      <Pagination
        total={total}
        shown={rows.length}
        hasMore={hasMore}
        loading={loading}
        onLoadMore={() => void load(offset, true, query, statusFilter)}
      />

      <Dialog
        open={addOpen}
        onClose={closeAddDialog}
        title={created ? "Member credentials issued" : "Add a member"}
        description={
          created
            ? "Share these credentials privately. The temporary password is displayed once and cannot be retrieved again."
            : "Creates the member record and a restricted account. The member must replace the temporary password before entering the club portal."
        }
        maxWidthClass="max-w-xl"
      >
        {created ? (
          <div className="space-y-5">
            <InlineAlert tone="success" title="Account provisioned">
              {created.member.full_name} can now sign in with the username and temporary password below. Any previous
              sessions for this member were invalidated.
            </InlineAlert>

            <div className="space-y-3 rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[var(--rg-surface-inset)] p-4">
              <div>
                <div className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Username</div>
                <div className="mt-1.5 flex items-center justify-between gap-3">
                  <code className="break-all text-[15px] font-semibold text-[var(--rg-gold)] rg-mono">
                    {created.credentials.username}
                  </code>
                  <CopyButton value={created.credentials.username} label="Copy username" />
                </div>
              </div>
              <div className="h-px bg-[var(--rg-border)]" />
              <div>
                <div className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Temporary password</div>
                <div className="mt-1.5 flex items-center justify-between gap-3">
                  <code className="break-all text-[15px] font-semibold tracking-[0.04em] text-[var(--rg-ivory)] rg-mono">
                    {created.credentials.temporary_password}
                  </code>
                  <CopyButton value={created.credentials.temporary_password} label="Copy password" />
                </div>
              </div>
            </div>

            <p className="flex items-start gap-2 text-[12px] leading-relaxed text-[var(--rg-stone)]">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
              <span>
                The member can sign in right away using their email or phone number and the default password above.
                They can change it anytime in Profile, or you can reset it from their Security tab.
              </span>
            </p>

            <div className="flex flex-wrap justify-end gap-2">
              <Button
                variant="secondary"
                onClick={() => {
                  setCreated(null);
                  setForm(EMPTY_FORM);
                  setFormErrors({});
                }}
              >
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                Add another
              </Button>
              <Button onClick={closeAddDialog}>Done</Button>
            </div>
          </div>
        ) : (
          <form onSubmit={submitCreate} className="space-y-4" noValidate>
            {formError ? <InlineAlert tone="danger">{formError}</InlineAlert> : null}
            <Field label="Full name" htmlFor="add-full-name" required error={formErrors.full_name}>
              <Input
                id="add-full-name"
                value={form.full_name}
                onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
                autoComplete="off"
                maxLength={120}
                placeholder="e.g. Ananya Sharma"
              />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field
                label="Mobile number"
                htmlFor="add-phone"
                required
                hint="Indian 10-digit mobile; +91 optional."
                error={formErrors.phone}
              >
                <Input
                  id="add-phone"
                  inputMode="tel"
                  value={form.phone}
                  onChange={(e) => setForm((f) => ({ ...f, phone: e.target.value }))}
                  autoComplete="off"
                  maxLength={20}
                  placeholder="98765 43210"
                />
              </Field>
              <Field
                label="Email (optional)"
                htmlFor="add-email"
                hint="If given, becomes the default username."
                error={formErrors.email}
              >
                <Input
                  id="add-email"
                  type="email"
                  value={form.email}
                  onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
                  autoComplete="off"
                  maxLength={254}
                  placeholder="member@example.com"
                />
              </Field>
            </div>
            <Field
              label="Username (optional)"
              htmlFor="add-username"
              hint="Lowercase letters, numbers, dots, underscores or hyphens (3–64). Leave blank to use the email handle (the part before @), or a name-derived handle when no email is given."
              error={formErrors.username}
            >
              <Input
                id="add-username"
                value={form.username}
                onChange={(e) => setForm((f) => ({ ...f, username: e.target.value.toLowerCase() }))}
                autoComplete="off"
                maxLength={64}
                placeholder="ananya.sharma"
                className="rg-mono"
              />
            </Field>

            <div className="rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-3.5 py-3 text-[12px] leading-relaxed text-[var(--rg-stone)]">
              <span className="flex items-start gap-2">
                <KeyRound className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                <span>
                  The default password is the member&apos;s 10-digit phone number (stored as an Argon2id hash). They can
                  sign in immediately and change it anytime from their Profile.
                </span>
              </span>
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <Button variant="quiet" onClick={closeAddDialog} disabled={creating}>
                Cancel
              </Button>
              <Button type="submit" loading={creating} loadingLabel="Creating member…">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                Create member
              </Button>
            </div>
          </form>
        )}
      </Dialog>
    </OwnerShell>
  );
}

export default function OwnerMembersPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-[var(--rg-midnight)]" />}>
      <MembersInner />
    </React.Suspense>
  );
}
