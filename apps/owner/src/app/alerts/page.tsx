"use client";

import * as React from "react";
import { BellRing } from "lucide-react";
import { ApiError, apiFetch, formatIstDateTime, newIdempotencyKey } from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  Drawer,
  Field,
  InlineAlert,
  Input,
  Panel,
  SectionHeader,
  Select,
  StatusBadge,
  Tabs,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { ReauthDialog } from "@/components/ReauthDialog";

interface AlertRow {
  id: string;
  severity: "INFO" | "WARNING" | "CRITICAL";
  title: string;
  message: string;
  audience: string;
  channels: string[];
  status: string;
  counts: { queued?: number; sent?: number; delivered?: number; failed?: number; skipped?: number };
  created_at: string | null;
}

interface AlertDetail extends AlertRow {
  deliveries: Array<{ id: string; channel: string; status: string; failure_reason?: string | null; member?: { full_name: string } }>;
}

export default function OwnerAlertsPage() {
  const { push } = useToast();

  const [tab, setTab] = React.useState("history");
  const [alerts, setAlerts] = React.useState<AlertRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [selected, setSelected] = React.useState<AlertDetail | null>(null);

  const [severity, setSeverity] = React.useState<"INFO" | "WARNING" | "CRITICAL">("WARNING");
  const [title, setTitle] = React.useState("");
  const [message, setMessage] = React.useState("");
  const [audience, setAudience] = React.useState<"ACTIVE_MEMBERS" | "ALL_MEMBERS">("ACTIVE_MEMBERS");
  const [channels, setChannels] = React.useState<Array<"IN_APP" | "PUSH" | "WHATSAPP">>(["IN_APP", "PUSH", "WHATSAPP"]);
  const [estimate, setEstimate] = React.useState<Record<string, unknown> | null>(null);
  const [sending, setSending] = React.useState(false);
  const [reauthOpen, setReauthOpen] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: AlertRow[] }>("/owner/alerts", { audience: "OWNER" });
      setAlerts(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load alerts.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  React.useEffect(() => {
    if (tab !== "compose") return;
    apiFetch<Record<string, unknown>>(`/owner/alerts/estimate?audience=${audience}`, { audience: "OWNER" })
      .then(setEstimate)
      .catch(() => setEstimate(null));
  }, [tab, audience]);

  const sendAlert = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setSending(true);
    try {
      await apiFetch("/owner/alerts", {
        method: "POST",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: { severity, title, message, audience, channels },
      });
      setTitle("");
      setMessage("");
      setTab("history");
      push("Emergency alert queued for outbox delivery.", "success");
      await load();
    } catch (err) {
      if (err instanceof ApiError && err.code === "REAUTH_REQUIRED") {
        setReauthOpen(true);
        return;
      }
      push(err instanceof ApiError ? err.message : "Could not send alert.", "danger");
    } finally {
      setSending(false);
    }
  };

  const openDetail = async (id: string) => {
    const detail = await apiFetch<AlertDetail>(`/owner/alerts/${id}`, { audience: "OWNER" });
    setSelected(detail);
  };

  const retryFailed = async (id: string) => {
    await apiFetch(`/owner/alerts/${id}/retry-failed`, {
      method: "POST",
      audience: "OWNER",
      idempotencyKey: newIdempotencyKey(),
    });
    push("Failed deliveries requeued.", "success");
    await openDetail(id);
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Emergency Alerts"
        title="Member broadcast & delivery tracking"
        description="Processed asynchronously via the transactional outbox. Respects member WhatsApp opt-in consent."
      />

      <Tabs
        label="Alerts tabs"
        activeId={tab}
        onChange={setTab}
        items={[
          { id: "history", label: "History", count: alerts.length },
          { id: "compose", label: "Compose alert" },
        ]}
      />

      {tab === "history" ? (
        <DataTable
          caption="Emergency alerts"
          rows={alerts}
          rowKey={(r) => r.id}
          loading={loading}
          error={error ? { message: error.message, requestId: error.requestId } : null}
          onRetry={() => void load()}
          emptyTitle="No emergency alerts sent"
          emptyDescription="Broadcast campaigns and delivery logs appear here."
          onRowClick={(r) => void openDetail(r.id)}
          columns={[
            { key: "sev", header: "Severity", render: (r) => <StatusBadge status={r.severity} /> },
            { key: "title", header: "Title", render: (r) => <span className="font-medium">{r.title}</span> },
            { key: "status", header: "Status", render: (r) => <StatusBadge status={r.status} /> },
            {
              key: "counts",
              header: "Delivery",
              render: (r) =>
                `Sent ${r.counts?.sent ?? 0} · Failed ${r.counts?.failed ?? 0} · Skipped ${r.counts?.skipped ?? 0}`,
            },
            { key: "created", header: "Created", render: (r) => formatIstDateTime(r.created_at) },
          ]}
        />
      ) : (
        <Panel title="Compose emergency alert" className="max-w-2xl">
          <form onSubmit={sendAlert} className="space-y-4">
            {severity === "CRITICAL" ? (
              <InlineAlert tone="warning">
                CRITICAL alerts require recent re-authentication before queuing.
              </InlineAlert>
            ) : null}

            <div className="grid sm:grid-cols-2 gap-4">
              <Field label="Severity" htmlFor="al-sev">
                <Select id="al-sev" value={severity} onChange={(e) => setSeverity(e.target.value as "INFO" | "WARNING" | "CRITICAL")}>
                  <option value="INFO">Info</option>
                  <option value="WARNING">Warning</option>
                  <option value="CRITICAL">Critical (requires re-auth)</option>
                </Select>
              </Field>
              <Field label="Audience" htmlFor="al-aud">
                <Select id="al-aud" value={audience} onChange={(e) => setAudience(e.target.value as "ACTIVE_MEMBERS" | "ALL_MEMBERS")}>
                  <option value="ACTIVE_MEMBERS">Active members only</option>
                  <option value="ALL_MEMBERS">All registered members</option>
                </Select>
              </Field>
            </div>

            {estimate ? (
              <InlineAlert tone="info">
                Server audience estimate: <span className="rg-mono text-[12px]">{JSON.stringify(estimate)}</span>
              </InlineAlert>
            ) : null}

            <div>
              <div className="text-[13px] font-medium text-[var(--rg-ivory)] mb-2">Channels</div>
              <div className="flex flex-wrap gap-2">
                {(["IN_APP", "PUSH", "WHATSAPP"] as const).map((ch) => {
                  const active = channels.includes(ch);
                  return (
                    <button
                      key={ch}
                      type="button"
                      onClick={() =>
                        setChannels((prev) => (prev.includes(ch) ? prev.filter((x) => x !== ch) : [...prev, ch]))
                      }
                      className={`px-3 py-1.5 rounded border text-[13px] cursor-pointer ${
                        active
                          ? "bg-[var(--rg-gold)] text-[var(--rg-obsidian)] border-[var(--rg-gold)] font-semibold"
                          : "bg-[var(--rg-surface-inset)] text-[var(--rg-stone)] border-[var(--rg-border)]"
                      }`}
                    >
                      {ch}
                    </button>
                  );
                })}
              </div>
            </div>

            <Field label="Title" htmlFor="al-title" required>
              <Input id="al-title" value={title} onChange={(e) => setTitle(e.target.value)} required />
            </Field>
            <Field label="Message" htmlFor="al-msg" required>
              <Textarea id="al-msg" rows={4} value={message} onChange={(e) => setMessage(e.target.value)} required />
            </Field>
            <Button type="submit" loading={sending} disabled={channels.length === 0}>
              <BellRing className="h-4 w-4" aria-hidden="true" />
              Queue emergency alert
            </Button>
          </form>
        </Panel>
      )}

      <Drawer open={Boolean(selected)} onClose={() => setSelected(null)} title={selected?.title ?? "Alert detail"}>
        {selected ? (
          <div className="space-y-4 text-[13px]">
            <StatusBadge status={selected.status} />
            <p className="text-[var(--rg-ivory)]">{selected.message}</p>
            {(selected.counts?.failed ?? 0) > 0 ? (
              <Button size="sm" variant="secondary" onClick={() => void retryFailed(selected.id)}>
                Retry failed deliveries
              </Button>
            ) : null}
            <ul className="divide-y divide-[var(--rg-border)]">
              {selected.deliveries.map((d) => (
                <li key={d.id} className="py-2 flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[var(--rg-ivory)]">{d.member?.full_name ?? "Member"} · {d.channel}</div>
                    {d.failure_reason ? <div className="text-[11px] text-[var(--rg-stone)]">{d.failure_reason}</div> : null}
                  </div>
                  <StatusBadge status={d.status} />
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Drawer>

      <ReauthDialog
        open={reauthOpen}
        onClose={() => setReauthOpen(false)}
        onSuccess={() => {
          setReauthOpen(false);
          void sendAlert();
        }}
      />
    </OwnerShell>
  );
}
