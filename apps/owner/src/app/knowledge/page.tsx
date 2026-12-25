"use client";

import * as React from "react";
import { Plus } from "lucide-react";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import {
  Button,
  DataTable,
  Dialog,
  Field,
  Input,
  SectionHeader,
  Select,
  StatusBadge,
  Switch,
  Textarea,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";

interface ArticleRow {
  id: string;
  slug: string;
  title: string;
  category: string;
  language: string;
  body: string;
  published: boolean;
  updated_at: string | null;
}

export default function OwnerKnowledgePage() {
  const { push } = useToast();
  const [rows, setRows] = React.useState<ArticleRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [open, setOpen] = React.useState(false);
  const [form, setForm] = React.useState({
    slug: "",
    title: "",
    category: "FAQ",
    language: "EN",
    body: "",
    published: true,
  });

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: ArticleRow[] }>("/owner/knowledge", { audience: "OWNER" });
      setRows(res.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load knowledge articles.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const createArticle = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiFetch("/owner/knowledge", {
        method: "POST",
        audience: "OWNER",
        body: form,
      });
      setOpen(false);
      setForm({ slug: "", title: "", category: "FAQ", language: "EN", body: "", published: true });
      push("Knowledge article saved.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not save article.", "danger");
    }
  };

  const togglePublish = async (row: ArticleRow) => {
    await apiFetch(`/owner/knowledge/${row.id}`, {
      method: "PATCH",
      audience: "OWNER",
      body: { published: !row.published },
    });
    push(row.published ? "Article unpublished." : "Article published.", "info");
    await load();
  };

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Assistant Knowledge"
        title="Published gym knowledge base"
        description="The automated member assistant retrieves answers strictly from published articles here."
        actions={
          <Button size="sm" onClick={() => setOpen(true)}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add article
          </Button>
        }
      />

      <DataTable
        caption="Knowledge base articles"
        rows={rows}
        rowKey={(r) => r.id}
        loading={loading}
        error={error ? { message: error.message, requestId: error.requestId } : null}
        onRetry={() => void load()}
        emptyTitle="No knowledge articles yet"
        emptyDescription="Add timings, policies, equipment notes, and FAQs so the assistant can answer member questions."
        columns={[
          { key: "title", header: "Title", render: (r) => <span className="font-medium">{r.title}</span> },
          { key: "category", header: "Category", render: (r) => r.category },
          { key: "lang", header: "Lang", render: (r) => r.language },
          { key: "pub", header: "Status", render: (r) => <StatusBadge status={r.published ? "ACTIVE" : "CANCELLED"} label={r.published ? "Published" : "Draft"} /> },
          { key: "upd", header: "Updated", render: (r) => formatIstDateTime(r.updated_at) },
          {
            key: "act",
            header: "",
            align: "right",
            render: (r) => (
              <Button size="sm" variant="quiet" onClick={() => void togglePublish(r)}>
                {r.published ? "Unpublish" : "Publish"}
              </Button>
            ),
          },
        ]}
      />

      <Dialog open={open} onClose={() => setOpen(false)} title="Create knowledge article" maxWidthClass="max-w-xl">
        <form onSubmit={createArticle} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Slug" htmlFor="kb-slug" required>
              <Input id="kb-slug" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} placeholder="gym-timings" required />
            </Field>
            <Field label="Category" htmlFor="kb-cat">
              <Select id="kb-cat" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                <option value="TIMINGS">Timings</option>
                <option value="MEMBERSHIP">Membership</option>
                <option value="ATTENDANCE">Attendance</option>
                <option value="PRIVACY">Privacy</option>
                <option value="MERCHANDISE">Merchandise</option>
                <option value="FAQ">FAQ</option>
              </Select>
            </Field>
          </div>
          <Field label="Title" htmlFor="kb-title" required>
            <Input id="kb-title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
          </Field>
          <Field label="Content (Markdown / plain text)" htmlFor="kb-body" required>
            <Textarea id="kb-body" rows={6} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} required />
          </Field>
          <Switch label="Publish immediately" checked={form.published} onCheckedChange={(v) => setForm({ ...form, published: v })} />
          <div className="flex justify-end gap-2">
            <Button variant="quiet" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit">Save article</Button>
          </div>
        </form>
      </Dialog>
    </OwnerShell>
  );
}
