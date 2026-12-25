"use client";

import * as React from "react";
import Link from "next/link";
import { CheckCheck } from "lucide-react";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import {
  Button,
  EmptyState,
  ErrorState,
  Field,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  Switch,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface NotificationItem {
  id: string;
  type: string;
  title: string;
  body: string;
  link: string | null;
  read_at: string | null;
  created_at: string | null;
}

interface NotificationPrefs {
  push_enabled: boolean;
  whatsapp_enabled: boolean;
  sms_enabled: boolean;
  email_enabled: boolean;
  quiet_hours_start: number | null;
  quiet_hours_end: number | null;
  language: "EN" | "HI" | "MR" | "HINGLISH";
}

export default function MemberNotificationsPage() {
  const { push } = useToast();
  const [items, setItems] = React.useState<NotificationItem[]>([]);
  const [prefs, setPrefs] = React.useState<NotificationPrefs | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [n, p] = await Promise.all([
        apiFetch<{ data: NotificationItem[] }>("/me/notifications", { audience: "MEMBER" }),
        apiFetch<NotificationPrefs>("/me/notification-preferences", { audience: "MEMBER" }),
      ]);
      setItems(n.data);
      setPrefs(p);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load notifications.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const markRead = async (id: string) => {
    const prevItems = items;
    const target = items.find((x) => x.id === id);
    if (!target || target.read_at) return;
    setItems((prev) => prev.map((x) => (x.id === id ? { ...x, read_at: new Date().toISOString() } : x)));
    try {
      await apiFetch(`/me/notifications/${id}/read`, { method: "POST", audience: "MEMBER" });
    } catch (err) {
      setItems(prevItems);
      push(err instanceof ApiError ? err.message : "Could not mark notification as read.", "danger");
    }
  };

  const markAllRead = async () => {
    const prevItems = items;
    const nowIso = new Date().toISOString();
    setItems((prev) => prev.map((x) => (x.read_at ? x : { ...x, read_at: nowIso })));
    try {
      await apiFetch("/me/notifications/read-all", { method: "POST", audience: "MEMBER" });
      push("All notifications marked read.", "success");
    } catch (err) {
      setItems(prevItems);
      push(err instanceof ApiError ? err.message : "Could not mark notifications as read.", "danger");
    }
  };

  const updatePref = async (patch: Partial<NotificationPrefs>) => {
    if (!prefs) return;
    const prevPrefs = prefs;
    setPrefs({ ...prefs, ...patch });
    try {
      const updated = await apiFetch<NotificationPrefs>("/me/notification-preferences", {
        method: "PATCH",
        audience: "MEMBER",
        body: patch,
      });
      setPrefs(updated);
      push("Preferences saved.", "success");
    } catch (err) {
      setPrefs(prevPrefs);
      push(err instanceof ApiError ? err.message : "Could not save preferences.", "danger");
    }
  };

  return (
    <MemberShell>
      <div className="space-y-8">
        <SectionHeader
          eyebrow="Notifications"
          title="Inbox & communication preferences"
          actions={
            items.some((i) => !i.read_at) ? (
              <Button size="sm" variant="secondary" onClick={() => void markAllRead()}>
                <CheckCheck className="h-4 w-4" aria-hidden="true" />
                Mark all read
              </Button>
            ) : null
          }
        />

        {loading ? (
          <Skeleton className="h-72 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : (
          <div className="grid lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7">
              <Panel title="Notifications">
                {items.length === 0 ? (
                  <EmptyState title="You're all caught up" description="Membership reminders, report replies, and alerts appear here." />
                ) : (
                  <ul className="divide-y divide-[var(--rg-border)]">
                    {items.map((n) => (
                      <li key={n.id} className="py-3.5 flex items-start justify-between gap-4">
                        <div className="space-y-1">
                          <div className="flex items-center gap-2">
                            {!n.read_at ? <span className="h-2 w-2 rounded-full bg-[var(--rg-gold)]" aria-label="Unread" /> : null}
                            <span className="text-[14px] font-medium text-[var(--rg-ivory)]">{n.title}</span>
                          </div>
                          <p className="text-[13px] text-[var(--rg-stone)]">{n.body}</p>
                          <div className="flex items-center gap-3 text-[11px] text-[var(--rg-stone)]">
                            <span>{formatIstDateTime(n.created_at)}</span>
                            {n.link ? (
                              <Link href={n.link} onClick={() => void markRead(n.id)} className="text-[var(--rg-gold)] hover:underline">
                                Open
                              </Link>
                            ) : null}
                          </div>
                        </div>
                        {!n.read_at ? (
                          <Button size="sm" variant="quiet" onClick={() => void markRead(n.id)}>
                            Mark read
                          </Button>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </div>

            <div className="lg:col-span-5">
              {prefs ? (
                <Panel title="Preferences" description="Manage language and opt-in channels.">
                  <div className="space-y-5">
                    <Field label="Quote & message language" htmlFor="pref-lang">
                      <Select
                        id="pref-lang"
                        value={prefs.language}
                        onChange={(e) => void updatePref({ language: e.target.value as NotificationPrefs["language"] })}
                      >
                        <option value="EN">English</option>
                        <option value="HI">हिंदी (Hindi)</option>
                        <option value="MR">मराठी (Marathi)</option>
                        <option value="HINGLISH">Hinglish</option>
                      </Select>
                    </Field>

                    <Switch
                      label="Push notifications"
                      description="Browser/device alerts when configured."
                      checked={prefs.push_enabled}
                      onCheckedChange={(v) => void updatePref({ push_enabled: v })}
                    />
                    <Switch
                      label="WhatsApp consent"
                      description="Opt-in for emergency gym notices and reminders via WhatsApp Business."
                      checked={prefs.whatsapp_enabled}
                      onCheckedChange={(v) => void updatePref({ whatsapp_enabled: v })}
                    />
                    <Switch
                      label="Transactional SMS"
                      description="Important account and membership notices."
                      checked={prefs.sms_enabled}
                      onCheckedChange={(v) => void updatePref({ sms_enabled: v })}
                    />
                    <Switch
                      label="Email notifications"
                      description="Receipts and summaries if email is set."
                      checked={prefs.email_enabled}
                      onCheckedChange={(v) => void updatePref({ email_enabled: v })}
                    />
                  </div>
                </Panel>
              ) : null}
            </div>
          </div>
        )}
      </div>
    </MemberShell>
  );
}
