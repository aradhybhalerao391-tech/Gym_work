"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ApiError, apiFetch } from "@royal-gym/shared-types";
import { problemReportSchema } from "@royal-gym/validation";
import {
  Button,
  Field,
  FileDropzone,
  InlineAlert,
  Input,
  Panel,
  SectionHeader,
  Select,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

export default function MemberNewSupportReportPage() {
  const router = useRouter();
  const { push } = useToast();
  const [category, setCategory] = React.useState("EQUIPMENT");
  const [subject, setSubject] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [attachmentFileId, setAttachmentFileId] = React.useState<string | null>(null);
  const [fileName, setFileName] = React.useState<string | null>(null);
  const [uploading, setUploading] = React.useState(false);
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const uploadAttachment = async (file: File) => {
    setError(null);
    setUploading(true);
    try {
      const intent = await apiFetch<{ file_id: string }>("/files/upload-intents", {
        method: "POST",
        audience: "MEMBER",
        body: {
          purpose: "REPORT_ATTACHMENT",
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
      setAttachmentFileId(intent.file_id);
      setFileName(file.name);
      push("Attachment uploaded privately.", "success");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not upload attachment.");
    } finally {
      setUploading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const parsed = problemReportSchema.safeParse({ category, subject, description });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Check your report fields.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await apiFetch<{ id: string }>("/me/reports", {
        method: "POST",
        audience: "MEMBER",
        body: { ...parsed.data, attachment_file_id: attachmentFileId },
      });
      push("Report submitted.", "success");
      router.push(`/support/${created.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit report.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <MemberShell>
      <div className="max-w-2xl space-y-6">
        <SectionHeader
          eyebrow="Support"
          title="Report a problem"
          actions={
            <Link href="/support" className="text-[13px] text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]">
              Back to reports
            </Link>
          }
        />

        <Panel title="Issue details">
          <form onSubmit={handleSubmit} className="space-y-4">
            {error ? <InlineAlert tone="danger">{error}</InlineAlert> : null}

            <Field label="Category" htmlFor="rep-category" required>
              <Select id="rep-category" value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="EQUIPMENT">Equipment problem</option>
                <option value="TRAINER">Trainer behaviour</option>
                <option value="HYGIENE">Hygiene</option>
                <option value="FACILITY">Facility problem</option>
                <option value="OTHER">Other</option>
              </Select>
            </Field>

            <Field label="Subject" htmlFor="rep-subject" required>
              <Input
                id="rep-subject"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Brief summary of the issue"
              />
            </Field>

            <Field label="Description" htmlFor="rep-description" required>
              <Textarea
                id="rep-description"
                rows={5}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Describe where and what happened."
              />
            </Field>

            <Field label="Optional photo attachment (private)" htmlFor="rep-file">
              <FileDropzone
                id="rep-file"
                accept="image/jpeg,image/png,image/webp,application/pdf"
                maxSizeLabel="5 MB"
                disabled={uploading}
                selectedName={uploading ? "Uploading…" : fileName}
                onFileSelect={(f) => void uploadAttachment(f)}
              />
            </Field>

            <div className="flex justify-end gap-2 pt-2">
              <Link href="/support">
                <Button variant="quiet">Cancel</Button>
              </Link>
              <Button type="submit" loading={submitting} disabled={uploading}>
                Submit report
              </Button>
            </div>
          </form>
        </Panel>
      </div>
    </MemberShell>
  );
}
