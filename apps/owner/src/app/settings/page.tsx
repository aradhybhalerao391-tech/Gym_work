"use client";

import * as React from "react";
import { ApiError, apiFetch } from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  Dialog,
  ErrorState,
  Field,
  Input,
  KeyValueList,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  StatusBadge,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell, OwnerUserContext } from "@/components/OwnerShell";

interface SettingsPayload {
  settings: Record<string, unknown>;
  config?: Record<string, unknown>;
}

const SETTING_LABELS: Record<string, string> = {
  grace_days: "Membership grace days",
  qr_ttl_seconds: "QR code validity (seconds)",
  self_report_cutoff_hour: "Self-report cutoff hour (IST)",
  self_report_enabled: "Self-reported attendance",
  crowd_min_weeks: "Forecast — minimum history weeks",
  crowd_min_records: "Forecast — minimum check-in records",
  merch_reservation_hours: "Merchandise hold (hours)",
  member_idle_days: "Member session idle timeout (days)",
  member_absolute_days: "Member session maximum (days)",
  owner_idle_minutes: "Owner console idle timeout (minutes)",
  owner_absolute_hours: "Owner session maximum (hours)",
  reauth_window_minutes: "Sensitive re-auth window (minutes)",
};

const CONFIG_LABELS: Record<string, string> = {
  app_env: "Environment",
  timezone: "Business timezone",
  currency: "Currency",
  member_app_url: "Member app URL",
  owner_app_url: "Owner app URL",
  sms_provider: "SMS adapter",
  sms_simulated: "SMS simulated",
  payment_provider: "Payment provider",
  push_adapter: "Push adapter",
  whatsapp_adapter: "WhatsApp adapter",
  storage_adapter: "Storage adapter",
};

interface OwnerAccount {
  id: string;
  full_name: string;
  email: string;
  role: "OWNER" | "SUPER_ADMIN";
  status: string;
}

export default function OwnerSettingsPage() {
  return (
    <OwnerShell>
      <OwnerSettingsContent />
    </OwnerShell>
  );
}

function OwnerSettingsContent() {
  const { push } = useToast();
  const { user } = React.useContext(OwnerUserContext);
  const [settings, setSettings] = React.useState<Record<string, string>>({});
  const [config, setConfig] = React.useState<Record<string, unknown>>({});
  const [owners, setOwners] = React.useState<OwnerAccount[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [saving, setSaving] = React.useState(false);

  const [newOwnerOpen, setNewOwnerOpen] = React.useState(false);
  const [ownerForm, setOwnerForm] = React.useState({
    full_name: "",
    email: "",
    role: "OWNER" as "OWNER" | "SUPER_ADMIN",
    password: "",
  });

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<SettingsPayload>("/owner/settings", { audience: "OWNER" });
      const raw = res.settings ?? {};
      const strMap: Record<string, string> = {};
      for (const [k, v] of Object.entries(raw)) {
        strMap[k] = String(v);
      }
      setSettings(strMap);
      setConfig(res.config ?? {});
      if (user?.role === "SUPER_ADMIN") {
        const uRes = await apiFetch<{ data: OwnerAccount[] }>("/owner/users", { audience: "OWNER" });
        setOwners(uRes.data);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load settings.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [user?.role]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const saveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const items = Object.entries(settings).map(([key, val]) => ({
        key,
        value: val === "true" ? true : val === "false" ? false : /^\d+$/.test(val) ? Number.parseInt(val, 10) : val,
      }));
      await apiFetch("/owner/settings", {
        method: "PATCH",
        audience: "OWNER",
        body: { settings: items },
      });
      push("Business settings updated.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not save settings.", "danger");
    } finally {
      setSaving(false);
    }
  };

  const createOwner = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/owner/users", {
        method: "POST",
        audience: "OWNER",
        body: ownerForm,
      });
      setNewOwnerOpen(false);
      setOwnerForm({ full_name: "", email: "", role: "OWNER", password: "" });
      push("Owner account created. TOTP enrollment will run on first login.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not create owner.", "danger");
    }
  };

  return (
    <>
      <SectionHeader
        eyebrow="Settings"
        title="Business rules & owner accounts"
        description="System thresholds and provider adapter status."
      />

      {loading ? (
        <Skeleton className="h-72 w-full" />
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : (
        <div className="space-y-6">
          <div className="grid lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7">
              <Panel title="Operational settings">
                <form onSubmit={saveSettings} className="space-y-4">
                  <div className="grid sm:grid-cols-2 gap-4">
                    {Object.entries(settings).map(([key, value]) => {
                      const label = SETTING_LABELS[key] ?? key;
                      return (
                        <Field key={key} label={label} htmlFor={`set-${key}`}>
                          {value === "true" || value === "false" ? (
                            <Select
                              id={`set-${key}`}
                              value={value}
                              onChange={(e) => setSettings((prev) => ({ ...prev, [key]: e.target.value }))}
                            >
                              <option value="true">Enabled</option>
                              <option value="false">Disabled</option>
                            </Select>
                          ) : (
                            <Input
                              id={`set-${key}`}
                              value={value}
                              inputMode={/^\d+$/.test(value) ? "numeric" : undefined}
                              onChange={(e) => setSettings((prev) => ({ ...prev, [key]: e.target.value }))}
                              className="rg-mono"
                            />
                          )}
                        </Field>
                      );
                    })}
                  </div>
                  <Button type="submit" loading={saving}>Save settings</Button>
                </form>
              </Panel>
            </div>

            <div className="lg:col-span-5">
              <Panel title="Runtime & provider configuration" description="Read-only runtime view. Secrets are never returned by the API.">
                {Object.keys(config).length === 0 ? (
                  <p className="text-[13px] text-[var(--rg-stone)]">No runtime configuration reported.</p>
                ) : (
                  <KeyValueList
                    items={Object.entries(config).map(([k, v]) => ({
                      label: CONFIG_LABELS[k] ?? k,
                      value: (
                        <span className="rg-mono text-[12px]">
                          {typeof v === "boolean" ? (v ? "Yes" : "No") : String(v ?? "—")}
                        </span>
                      ),
                    }))}
                  />
                )}
              </Panel>
            </div>
          </div>

          {user?.role === "SUPER_ADMIN" ? (
            <Panel
              title="Owner & admin accounts"
              actions={
                <Button size="sm" onClick={() => setNewOwnerOpen(true)}>
                  Add owner account
                </Button>
              }
            >
              <DataTable
                caption="Owner accounts"
                rows={owners}
                rowKey={(o) => o.id}
                columns={[
                  { key: "name", header: "Name", render: (o) => o.full_name },
                  { key: "email", header: "Email", render: (o) => o.email },
                  { key: "role", header: "Role", render: (o) => <StatusBadge status="GOLD" tone="gold" label={o.role} /> },
                  { key: "status", header: "Status", render: (o) => <StatusBadge status={o.status} /> },
                ]}
              />
            </Panel>
          ) : null}
        </div>
      )}

      <Dialog open={newOwnerOpen} onClose={() => setNewOwnerOpen(false)} title="Create owner account">
        <form onSubmit={createOwner} className="space-y-4">
          <Field label="Full name" htmlFor="ow-name" required>
            <Input id="ow-name" value={ownerForm.full_name} onChange={(e) => setOwnerForm({ ...ownerForm, full_name: e.target.value })} required />
          </Field>
          <Field label="Email" htmlFor="ow-email" required>
            <Input id="ow-email" type="email" value={ownerForm.email} onChange={(e) => setOwnerForm({ ...ownerForm, email: e.target.value })} required />
          </Field>
          <Field label="Role" htmlFor="ow-role">
            <Select id="ow-role" value={ownerForm.role} onChange={(e) => setOwnerForm({ ...ownerForm, role: e.target.value as "OWNER" | "SUPER_ADMIN" })}>
              <option value="OWNER">Owner</option>
              <option value="SUPER_ADMIN">Super Admin</option>
            </Select>
          </Field>
          <Field label="Initial password (min 10 chars)" htmlFor="ow-pw" required>
            <Input id="ow-pw" type="password" minLength={10} value={ownerForm.password} onChange={(e) => setOwnerForm({ ...ownerForm, password: e.target.value })} required />
          </Field>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setNewOwnerOpen(false)}>Cancel</Button>
            <Button type="submit">Create account</Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}
