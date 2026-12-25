"use client";

import * as React from "react";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid } from "recharts";
import { Lock, Plus, Trash2 } from "lucide-react";
import { ApiError, apiFetch, formatIstDate } from "@royal-gym/shared-types";
import {
  Button,
  ChartFrame,
  ConfirmDialog,
  DataTable,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  FileDropzone,
  Input,
  Panel,
  SectionHeader,
  Select,
  Skeleton,
  StatusBadge,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface ProgressEntry {
  id: string;
  entry_date: string;
  weight_kg: string | null;
  waist_cm: string | null;
  chest_cm: string | null;
  hips_cm: string | null;
  arms_cm: string | null;
  body_fat_pct: string | null;
  notes: string | null;
}

interface ProgressPhoto {
  id: string;
  file_id: string;
  pose: string;
  taken_on: string;
  url: string | null;
}

export default function MemberProgressPage() {
  const { push } = useToast();
  const [entries, setEntries] = React.useState<ProgressEntry[]>([]);
  const [photos, setPhotos] = React.useState<ProgressPhoto[]>([]);
  const [sharing, setSharing] = React.useState<"PRIVATE" | "SUMMARY" | "PHOTOS">("PRIVATE");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [addOpen, setAddOpen] = React.useState(false);
  const [savingEntry, setSavingEntry] = React.useState(false);
  const [entryForm, setEntryForm] = React.useState({
    entry_date: new Date().toISOString().slice(0, 10),
    weight_kg: "",
    waist_cm: "",
    chest_cm: "",
    body_fat_pct: "",
    notes: "",
  });

  const [pose, setPose] = React.useState("FRONT");
  const [uploading, setUploading] = React.useState(false);
  const [uploadError, setUploadError] = React.useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<{ kind: "entry" | "photo"; id: string } | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [prog, ph, prof] = await Promise.all([
        apiFetch<{ data: ProgressEntry[] }>("/me/progress", { audience: "MEMBER" }),
        apiFetch<{ data: ProgressPhoto[] }>("/me/progress/photos", { audience: "MEMBER" }),
        apiFetch<{ progress_sharing?: "PRIVATE" | "SUMMARY" | "PHOTOS" }>("/me/profile", { audience: "MEMBER" }),
      ]);
      setEntries(prog.data);
      setPhotos(ph.data);
      if (prof.progress_sharing) setSharing(prof.progress_sharing);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load fitness progress.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const updateSharing = async (next: "PRIVATE" | "SUMMARY" | "PHOTOS") => {
    try {
      await apiFetch("/me/profile/preferences", {
        method: "PATCH",
        audience: "MEMBER",
        body: { progress_sharing: next },
      });
      setSharing(next);
      push("Progress privacy updated.", "success");
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update privacy setting.", "danger");
    }
  };

  const saveEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingEntry(true);
    try {
      await apiFetch("/me/progress", {
        method: "POST",
        audience: "MEMBER",
        body: {
          entry_date: entryForm.entry_date,
          weight_kg: entryForm.weight_kg ? Number.parseFloat(entryForm.weight_kg) : null,
          waist_cm: entryForm.waist_cm ? Number.parseFloat(entryForm.waist_cm) : null,
          chest_cm: entryForm.chest_cm ? Number.parseFloat(entryForm.chest_cm) : null,
          body_fat_pct: entryForm.body_fat_pct ? Number.parseFloat(entryForm.body_fat_pct) : null,
          notes: entryForm.notes.trim() || null,
        },
      });
      setAddOpen(false);
      setEntryForm({ ...entryForm, weight_kg: "", waist_cm: "", chest_cm: "", body_fat_pct: "", notes: "" });
      push("Measurement saved.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not save entry.", "danger");
    } finally {
      setSavingEntry(false);
    }
  };

  const uploadPhoto = async (file: File) => {
    setUploadError(null);
    setUploading(true);
    try {
      const intent = await apiFetch<{ file_id: string }>("/files/upload-intents", {
        method: "POST",
        audience: "MEMBER",
        body: {
          purpose: "PROGRESS_PHOTO",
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
      await apiFetch(`/files/${intent.file_id}/complete`, {
        method: "POST",
        audience: "MEMBER",
        body: {},
      });
      await apiFetch("/me/progress/photos", {
        method: "POST",
        audience: "MEMBER",
        body: { file_id: intent.file_id, pose },
      });
      push("Progress photo uploaded privately.", "success");
      await load();
    } catch (err) {
      setUploadError(err instanceof ApiError ? err.message : "Could not upload photo.");
    } finally {
      setUploading(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      if (deleteTarget.kind === "entry") {
        await apiFetch(`/me/progress/${deleteTarget.id}`, { method: "DELETE", audience: "MEMBER" });
      } else {
        await apiFetch(`/me/progress/photos/${deleteTarget.id}`, { method: "DELETE", audience: "MEMBER" });
      }
      setDeleteTarget(null);
      push("Deleted.", "info");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Delete failed.", "danger");
    }
  };

  const chartData = [...entries]
    .sort((a, b) => a.entry_date.localeCompare(b.entry_date))
    .map((e) => ({
      date: e.entry_date,
      weight: e.weight_kg ? Number.parseFloat(e.weight_kg) : null,
      waist: e.waist_cm ? Number.parseFloat(e.waist_cm) : null,
    }));

  return (
    <MemberShell>
      <div className="space-y-8">
        <SectionHeader
          eyebrow="Fitness Progress"
          title="Measurements & private photos"
          description="Entries and photos are private to you by default. You control what the gym owner may view, and every owner view is audited."
          actions={
            <Button onClick={() => setAddOpen(true)}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add entry
            </Button>
          }
        />

        {loading ? (
          <div className="space-y-6">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-72 w-full" />
          </div>
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : (
          <>
            {/* Privacy Control */}
            <Panel
              title={
                <span className="inline-flex items-center gap-2">
                  <Lock className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden="true" />
                  <span>Privacy &amp; sharing</span>
                </span>
              }
              actions={<StatusBadge status={sharing === "PRIVATE" ? "CANCELLED" : sharing === "SUMMARY" ? "INFO" : "ACTIVE"} label={sharing === "PRIVATE" ? "Private" : sharing === "SUMMARY" ? "Summary shared" : "Photos shared"} />}
            >
              <div className="flex flex-wrap items-center justify-between gap-4">
                <p className="text-[13px] text-[var(--rg-stone)] max-w-[60ch]">
                  Private keeps everything hidden from staff. Summary shares numbers only. Photos allows staff to request short-lived signed links (audited).
                </p>
                <Select
                  aria-label="Progress sharing level"
                  value={sharing}
                  onChange={(e) => void updateSharing(e.target.value as "PRIVATE" | "SUMMARY" | "PHOTOS")}
                  className="w-56"
                >
                  <option value="PRIVATE">Private (only you)</option>
                  <option value="SUMMARY">Summary shared with gym</option>
                  <option value="PHOTOS">Summary + photos shared</option>
                </Select>
              </div>
            </Panel>

            {/* Chart */}
            <ChartFrame
              title="Weight & waist timeline"
              unit="kg / cm"
              empty={chartData.length === 0}
              emptyMessage="No entries yet. Add your first measurement to see your timeline."
              tableHeaders={["Date", "Weight (kg)", "Waist (cm)"]}
              tableRows={chartData.map((r) => [formatIstDate(r.date), r.weight ?? "—", r.waist ?? "—"])}
            >
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="rgba(242,239,231,0.08)" strokeDasharray="3 3" />
                    <XAxis dataKey="date" stroke="#99958B" fontSize={12} />
                    <YAxis stroke="#99958B" fontSize={12} />
                    <Tooltip
                      contentStyle={{ backgroundColor: "#191A1D", border: "1px solid rgba(242,239,231,0.16)", color: "#F2EFE7" }}
                    />
                    <Line type="monotone" dataKey="weight" name="Weight (kg)" stroke="#D6B56D" strokeWidth={2} dot={{ r: 3 }} connectNulls />
                    <Line type="monotone" dataKey="waist" name="Waist (cm)" stroke="#8FB3D9" strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3 }} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </ChartFrame>

            {/* Entries table */}
            <Panel title="Measurement log" padded={false}>
              <DataTable
                caption="Measurement history"
                rows={entries}
                rowKey={(r) => r.id}
                emptyTitle="No measurement entries"
                emptyDescription="Record weight, waist, chest, or body fat to track changes over time."
                columns={[
                  { key: "date", header: "Date", render: (r) => formatIstDate(r.entry_date) },
                  { key: "weight", header: "Weight (kg)", align: "right", render: (r) => r.weight_kg ?? "—" },
                  { key: "waist", header: "Waist (cm)", align: "right", render: (r) => r.waist_cm ?? "—" },
                  { key: "chest", header: "Chest (cm)", align: "right", render: (r) => r.chest_cm ?? "—" },
                  { key: "bf", header: "Body fat %", align: "right", render: (r) => r.body_fat_pct ?? "—" },
                  { key: "notes", header: "Notes", render: (r) => r.notes ?? "—" },
                  {
                    key: "actions",
                    header: "",
                    align: "right",
                    render: (r) => (
                      <Button
                        size="sm"
                        variant="quiet"
                        aria-label={`Delete entry from ${r.entry_date}`}
                        onClick={() => setDeleteTarget({ kind: "entry", id: r.id })}
                      >
                        <Trash2 className="h-3.5 w-3.5 text-[var(--rg-danger)]" aria-hidden="true" />
                      </Button>
                    ),
                  },
                ]}
              />
            </Panel>

            {/* Private Photos */}
            <Panel
              title="Private progress photos"
              description="EXIF metadata is stripped on upload. Served via short-lived signed URLs."
              actions={
                <Select aria-label="Photo pose" value={pose} onChange={(e) => setPose(e.target.value)} className="w-36">
                  <option value="FRONT">Front</option>
                  <option value="SIDE">Side</option>
                  <option value="BACK">Back</option>
                </Select>
              }
            >
              <div className="space-y-5">
                <FileDropzone
                  id="progress-photo-upload"
                  accept="image/jpeg,image/png,image/webp"
                  maxSizeLabel="5 MB"
                  disabled={uploading}
                  selectedName={uploading ? "Uploading…" : null}
                  error={uploadError}
                  onFileSelect={(f) => void uploadPhoto(f)}
                />

                {photos.length === 0 ? (
                  <EmptyState title="No progress photos" description="Upload a private photo above when ready." />
                ) : (
                  <div className="grid sm:grid-cols-2 md:grid-cols-3 gap-4">
                    {photos.map((p) => (
                      <div key={p.id} className="rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] overflow-hidden">
                        {p.url ? (
                          <img src={p.url} alt={`${p.pose} progress photo on ${p.taken_on}`} loading="lazy" decoding="async" className="w-full h-52 object-cover" />
                        ) : (
                          <div className="h-52 flex items-center justify-center text-[12px] text-[var(--rg-stone)]">
                            Signed URL unavailable
                          </div>
                        )}
                        <div className="p-3 flex items-center justify-between text-[12px]">
                          <div>
                            <div className="font-medium text-[var(--rg-ivory)]">{p.pose}</div>
                            <div className="text-[var(--rg-stone)]">{formatIstDate(p.taken_on)}</div>
                          </div>
                          <Button
                            size="sm"
                            variant="quiet"
                            aria-label="Delete photo"
                            onClick={() => setDeleteTarget({ kind: "photo", id: p.id })}
                          >
                            <Trash2 className="h-3.5 w-3.5 text-[var(--rg-danger)]" aria-hidden="true" />
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </Panel>
          </>
        )}

        <Dialog
          open={addOpen}
          onClose={() => setAddOpen(false)}
          title="Add measurement entry"
          description="Only one entry per calendar date (IST)."
        >
          <form onSubmit={saveEntry} className="space-y-4">
            <Field label="Date" htmlFor="prog-date" required>
              <Input
                id="prog-date"
                type="date"
                value={entryForm.entry_date}
                onChange={(e) => setEntryForm({ ...entryForm, entry_date: e.target.value })}
                required
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Weight (kg)" htmlFor="prog-weight">
                <Input
                  id="prog-weight"
                  type="number"
                  step="0.1"
                  value={entryForm.weight_kg}
                  onChange={(e) => setEntryForm({ ...entryForm, weight_kg: e.target.value })}
                />
              </Field>
              <Field label="Waist (cm)" htmlFor="prog-waist">
                <Input
                  id="prog-waist"
                  type="number"
                  step="0.1"
                  value={entryForm.waist_cm}
                  onChange={(e) => setEntryForm({ ...entryForm, waist_cm: e.target.value })}
                />
              </Field>
              <Field label="Chest (cm)" htmlFor="prog-chest">
                <Input
                  id="prog-chest"
                  type="number"
                  step="0.1"
                  value={entryForm.chest_cm}
                  onChange={(e) => setEntryForm({ ...entryForm, chest_cm: e.target.value })}
                />
              </Field>
              <Field label="Body fat %" htmlFor="prog-bf">
                <Input
                  id="prog-bf"
                  type="number"
                  step="0.1"
                  value={entryForm.body_fat_pct}
                  onChange={(e) => setEntryForm({ ...entryForm, body_fat_pct: e.target.value })}
                />
              </Field>
            </div>
            <Field label="Notes" htmlFor="prog-notes">
              <Textarea
                id="prog-notes"
                rows={3}
                value={entryForm.notes}
                onChange={(e) => setEntryForm({ ...entryForm, notes: e.target.value })}
              />
            </Field>
            <div className="flex justify-end gap-2">
              <Button variant="quiet" onClick={() => setAddOpen(false)}>Cancel</Button>
              <Button type="submit" loading={savingEntry}>Save entry</Button>
            </div>
          </form>
        </Dialog>

        <ConfirmDialog
          open={Boolean(deleteTarget)}
          onClose={() => setDeleteTarget(null)}
          onConfirm={() => void confirmDelete()}
          title="Delete progress record"
          consequence="This removes the entry or private photo from your timeline immediately."
          confirmLabel="Delete"
          danger
        />
      </div>
    </MemberShell>
  );
}
