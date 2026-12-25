"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import {
  Button,
  ConfirmDialog,
  ErrorState,
  Field,
  FileDropzone,
  InlineAlert,
  Input,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface ProfilePayload {
  id: string;
  full_name: string;
  phone: string;
  email: string | null;
  date_of_birth: string | null;
  gender: string | null;
  address: string | null;
  city: string | null;
  emergency_contact: string | null;
  photo_url?: string | null;
  sessions: Array<{
    id: string;
    current: boolean;
    created_at: string | null;
    last_seen_at: string | null;
    user_agent: string | null;
    ip: string | null;
  }>;
}

export default function MemberProfilePage() {
  const router = useRouter();
  const { push } = useToast();
  const [profile, setProfile] = React.useState<ProfilePayload | null>(null);
  const [form, setForm] = React.useState({
    full_name: "",
    email: "",
    date_of_birth: "",
    gender: "",
    address: "",
    city: "",
    emergency_contact: "",
  });
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [revokeAllOpen, setRevokeAllOpen] = React.useState(false);
  const [dataReqType, setDataReqType] = React.useState<"ACCESS" | "CORRECTION" | "ERASURE">("ACCESS");
  const [dataReqDetails, setDataReqDetails] = React.useState("");

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const p = await apiFetch<ProfilePayload>("/me/profile", { audience: "MEMBER" });
      setProfile(p);
      setForm({
        full_name: p.full_name ?? "",
        email: p.email ?? "",
        date_of_birth: p.date_of_birth ?? "",
        gender: p.gender ?? "",
        address: p.address ?? "",
        city: p.city ?? "",
        emergency_contact: p.emergency_contact ?? "",
      });
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load profile.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await apiFetch("/me/profile", {
        method: "PATCH",
        audience: "MEMBER",
        body: {
          full_name: form.full_name,
          email: form.email || null,
          date_of_birth: form.date_of_birth || null,
          gender: form.gender || null,
          address: form.address || null,
          city: form.city || null,
          emergency_contact: form.emergency_contact || null,
        },
      });
      push("Profile updated.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not save profile.", "danger");
    } finally {
      setSaving(false);
    }
  };

  const uploadPhoto = async (file: File) => {
    try {
      const intent = await apiFetch<{ file_id: string }>("/files/upload-intents", {
        method: "POST",
        audience: "MEMBER",
        body: {
          purpose: "MEMBER_PHOTO",
          filename: file.name,
          content_type: file.type || "image/jpeg",
          size_bytes: file.size,
        },
      });
      await apiFetch(`/files/${intent.file_id}/content`, {
        method: "POST",
        audience: "MEMBER",
        headers: { "Content-Type": file.type || "image/jpeg" },
        body: file,
      });
      await apiFetch(`/files/${intent.file_id}/complete`, { method: "POST", audience: "MEMBER", body: {} });
      await apiFetch(`/me/profile/photo/${intent.file_id}`, { method: "POST", audience: "MEMBER" });
      push("Profile photo updated.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not upload photo.", "danger");
    }
  };

  const revokeSession = async (id: string) => {
    await apiFetch(`/me/sessions/${id}`, { method: "DELETE", audience: "MEMBER" });
    push("Session revoked.", "info");
    await load();
  };

  const revokeAll = async () => {
    await apiFetch("/me/sessions/revoke-all", { method: "POST", audience: "MEMBER" });
    router.replace("/login");
  };

  const submitDataRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/me/data-requests", {
        method: "POST",
        audience: "MEMBER",
        body: { type: dataReqType, details: dataReqDetails || null },
      });
      setDataReqDetails("");
      push("Data request submitted to the gym.", "success");
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not submit request.", "danger");
    }
  };

  return (
    <MemberShell>
      <div className="max-w-3xl space-y-8">
        <SectionHeader
          eyebrow="Profile & security"
          title="Your account"
          description="Manage your contact details, password, active sessions, and DPDP data requests."
          actions={
            <Link href="/set-password">
              <Button variant="secondary" size="sm">
                Change password
              </Button>
            </Link>
          }
        />

        {loading ? (
          <Skeleton className="h-72 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : profile ? (
          <>
            <Panel title="Identity & contact">
              <div className="mb-6 flex flex-wrap items-center gap-5">
                {profile.photo_url ? (
                  <img
                    src={profile.photo_url}
                    alt={`${profile.full_name} profile`}
                    className="h-16 w-16 rounded-full object-cover border border-[var(--rg-border-gold)]"
                  />
                ) : (
                  <div className="h-16 w-16 rounded-full bg-[var(--rg-surface-inset)] border border-[var(--rg-border)] flex items-center justify-center text-[20px] font-semibold text-[var(--rg-gold)]">
                    {profile.full_name.slice(0, 1).toUpperCase()}
                  </div>
                )}
                <div className="flex-1 min-w-[220px]">
                  <FileDropzone
                    id="member-avatar"
                    accept="image/jpeg,image/png,image/webp"
                    maxSizeLabel="5 MB"
                    onFileSelect={(f) => void uploadPhoto(f)}
                  />
                </div>
              </div>

              <form onSubmit={saveProfile} className="space-y-4">
                <div className="grid sm:grid-cols-2 gap-4">
                  <Field label="Full name" htmlFor="prof-name" required>
                    <Input id="prof-name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required />
                  </Field>
                  <Field label="Mobile number (read-only)" htmlFor="prof-phone" hint="Contact the gym desk to change your phone.">
                    <Input id="prof-phone" value={profile.phone} disabled className="rg-mono" />
                  </Field>
                  <Field label="Email (optional)" htmlFor="prof-email">
                    <Input id="prof-email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
                  </Field>
                  <Field label="Date of birth" htmlFor="prof-dob">
                    <Input id="prof-dob" type="date" value={form.date_of_birth} onChange={(e) => setForm({ ...form, date_of_birth: e.target.value })} />
                  </Field>
                  <Field label="City" htmlFor="prof-city">
                    <Input id="prof-city" value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} />
                  </Field>
                  <Field label="Emergency contact" htmlFor="prof-emerg">
                    <Input id="prof-emerg" value={form.emergency_contact} onChange={(e) => setForm({ ...form, emergency_contact: e.target.value })} />
                  </Field>
                </div>
                <Field label="Address" htmlFor="prof-addr">
                  <Input id="prof-addr" value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
                </Field>
                <Button type="submit" loading={saving}>Save changes</Button>
              </form>
            </Panel>

            <Panel
              title="Active sessions"
              actions={
                <Button size="sm" variant="danger" onClick={() => setRevokeAllOpen(true)}>
                  Sign out everywhere
                </Button>
              }
            >
              <ul className="divide-y divide-[var(--rg-border)]">
                {profile.sessions.map((s) => (
                  <li key={s.id} className="py-3 flex flex-wrap items-center justify-between gap-3 text-[13px]">
                    <div>
                      <div className="font-medium text-[var(--rg-ivory)]">
                        {s.current ? "Current browser session" : "Signed-in session"}
                      </div>
                      <div className="text-[12px] text-[var(--rg-stone)]">
                        IP: {s.ip ?? "—"} · Last seen {formatIstDateTime(s.last_seen_at ?? s.created_at)}
                      </div>
                    </div>
                    {!s.current ? (
                      <Button size="sm" variant="quiet" onClick={() => void revokeSession(s.id)}>
                        Revoke
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel title="Data & privacy requests" description="Request a copy, correction, or erasure of your account data.">
              <form onSubmit={submitDataRequest} className="space-y-4">
                <InlineAlert tone="info">
                  Financial and payment records are retained per statutory obligations while personal profile details are reviewed.
                </InlineAlert>
                <div className="grid sm:grid-cols-2 gap-4">
                  <Field label="Request type" htmlFor="dr-type">
                    <Select id="dr-type" value={dataReqType} onChange={(e) => setDataReqType(e.target.value as "ACCESS" | "CORRECTION" | "ERASURE")}>
                      <option value="ACCESS">Access my data</option>
                      <option value="CORRECTION">Correct my data</option>
                      <option value="ERASURE">Erase / anonymize account</option>
                    </Select>
                  </Field>
                  <Field label="Details (optional)" htmlFor="dr-details">
                    <Input id="dr-details" value={dataReqDetails} onChange={(e) => setDataReqDetails(e.target.value)} placeholder="Optional context" />
                  </Field>
                </div>
                <Button type="submit" variant="secondary">Submit data request</Button>
              </form>
            </Panel>
          </>
        ) : null}

        <ConfirmDialog
          open={revokeAllOpen}
          onClose={() => setRevokeAllOpen(false)}
          onConfirm={() => void revokeAll()}
          title="Sign out of all devices?"
          consequence="All active member sessions including this browser will be revoked immediately."
          confirmLabel="Sign out everywhere"
          danger
        />
      </div>
    </MemberShell>
  );
}
