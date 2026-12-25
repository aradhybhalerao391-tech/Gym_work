"use client";

import * as React from "react";
import { Plus } from "lucide-react";
import { ApiError, apiFetch } from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  Dialog,
  Field,
  Input,
  SectionHeader,
  StatusBadge,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface QuoteRow {
  id: string;
  text: string;
  texts: { EN: string; HI?: string | null; MR?: string | null; HINGLISH?: string | null };
  author: string | null;
  source: string | null;
  license: string | null;
  active: boolean;
  published: boolean;
}

export default function OwnerQuotesPage() {
  const { push } = useToast();
  const [rows, setRows] = React.useState<QuoteRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [open, setOpen] = React.useState(false);
  const [form, setForm] = React.useState({
    text_en: "",
    text_hi: "",
    text_mr: "",
    text_hinglish: "",
    author: "ROYAL GYM",
    source: "Gym floor motto",
    license: "Owned by ROYAL GYM",
  });

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: QuoteRow[] }>("/owner/quotes", { audience: "OWNER" });
      setRows(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load quotes.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const createQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/owner/quotes", {
        method: "POST",
        audience: "OWNER",
        body: {
          text_en: form.text_en,
          text_hi: form.text_hi || null,
          text_mr: form.text_mr || null,
          text_hinglish: form.text_hinglish || null,
          author: form.author || null,
          source: form.source || null,
          license: form.license || null,
        },
      });
      setOpen(false);
      setForm({ ...form, text_en: "", text_hi: "", text_mr: "", text_hinglish: "" });
      push("Quote saved.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not save quote.", "danger");
    }
  };

  const publishQuote = async (id: string) => {
    await apiFetch(`/owner/quotes/${id}/publish`, { method: "POST", audience: "OWNER" });
    push("Quote published.", "success");
    await load();
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Engagement"
        title="Motivational quotes"
        description="Supports English, Hindi, Marathi, and Hinglish. Attributed authors require a verified source/license."
        actions={
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            New quote
          </Button>
        }
      />

      <DataTable
        caption="Motivational quotes"
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading}
        error={error ? { message: error.message, requestId: error.requestId } : null}
        onRetry={() => void load()}
        emptyTitle="No quotes added"
        emptyDescription="Create gym mottos or licensed quotes in English, Hindi, Marathi, and Hinglish."
        columns={[
          { key: "text", header: "English text", render: (r) => r.texts.EN },
          {
            key: "langs",
            header: "Languages",
            render: (r) =>
              [r.texts.EN && "EN", r.texts.HI && "HI", r.texts.MR && "MR", r.texts.HINGLISH && "Hinglish"]
                .filter(Boolean)
                .join(", "),
          },
          { key: "author", header: "Attribution", render: (r) => r.author ?? "—" },
          { key: "status", header: "State", render: (r) => <StatusBadge status={r.published ? "ACTIVE" : "PENDING"} label={r.published ? "Published" : "Draft"} /> },
          {
            key: "act",
            header: "",
            align: "right",
            render: (r) =>
              !r.published ? (
                <Button size="sm" variant="secondary" onClick={() => void publishQuote(r.id)}>
                  Publish
                </Button>
              ) : (
                "—"
              ),
          },
        ]}
      />

      <Dialog open={open} onClose={() => setOpen(false)} title="Create quote" maxWidthClass="max-w-xl">
        <form onSubmit={createQuote} className="space-y-4">
          <Field label="English (required)" htmlFor="q-en" required>
            <Textarea id="q-en" rows={2} value={form.text_en} onChange={(e) => setForm({ ...form, text_en: e.target.value })} required />
          </Field>
          <Field label="Hindi (हिंदी)" htmlFor="q-hi">
            <Textarea id="q-hi" rows={2} value={form.text_hi} onChange={(e) => setForm({ ...form, text_hi: e.target.value })} />
          </Field>
          <Field label="Marathi (मराठी)" htmlFor="q-mr">
            <Textarea id="q-mr" rows={2} value={form.text_mr} onChange={(e) => setForm({ ...form, text_mr: e.target.value })} />
          </Field>
          <Field label="Hinglish" htmlFor="q-hg">
            <Textarea id="q-hg" rows={2} value={form.text_hinglish} onChange={(e) => setForm({ ...form, text_hinglish: e.target.value })} />
          </Field>
          <div className="grid grid-cols-3 gap-3">
            <Field label="Author" htmlFor="q-author">
              <Input id="q-author" value={form.author} onChange={(e) => setForm({ ...form, author: e.target.value })} />
            </Field>
            <Field label="Source" htmlFor="q-source">
              <Input id="q-source" value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} />
            </Field>
            <Field label="License" htmlFor="q-lic">
              <Input id="q-lic" value={form.license} onChange={(e) => setForm({ ...form, license: e.target.value })} />
            </Field>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit">Save quote</Button>
          </div>
        </form>
      </Dialog>
    </OwnerShell>
  );
}
