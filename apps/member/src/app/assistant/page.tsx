"use client";

import * as React from "react";
import Link from "next/link";
import { Bot, Plus, Send } from "lucide-react";
import { ApiError, apiFetch, formatIstDateTime } from "@royal-gym/shared-types";
import {
  AssistantMessage,
  Button,
  EmptyState,
  ErrorState,
  InlineAlert,
  Input,
  Panel,
  SectionHeader,
  Skeleton,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

interface ConversationSummary {
  id: string;
  title: string | null;
  updated_at: string | null;
}

interface ThreadMessage {
  id: string;
  role: "USER" | "ASSISTANT";
  content: string;
  citations?: Array<{ title?: string; slug?: string }>;
  created_at: string | null;
}

export default function MemberAssistantPage() {
  const [conversations, setConversations] = React.useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const [messages, setMessages] = React.useState<ThreadMessage[]>([]);
  const [notice, setNotice] = React.useState<string>("");
  const [input, setInput] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [sendError, setSendError] = React.useState<string | null>(null);

  const loadThread = React.useCallback(async (id: string) => {
    const detail = await apiFetch<{ id: string; messages: ThreadMessage[] }>(`/me/assistant/conversations/${id}`, {
      audience: "MEMBER",
    });
    setActiveId(detail.id);
    setMessages(detail.messages);
  }, []);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ data: ConversationSummary[]; automated_notice: string }>(
        "/me/assistant/conversations",
        { audience: "MEMBER" },
      );
      setConversations(res.data);
      setNotice(res.automated_notice);
      if (res.data.length > 0 && !activeId) {
        await loadThread(res.data[0].id);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load assistant.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [activeId, loadThread]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const startConversation = async () => {
    const created = await apiFetch<ConversationSummary>("/me/assistant/conversations", {
      method: "POST",
      audience: "MEMBER",
      body: { title: "New conversation" },
    });
    setConversations((prev) => [created, ...prev]);
    setActiveId(created.id);
    setMessages([]);
    return created.id;
  };

  const sendMessage = async (textOverride?: string) => {
    const content = (textOverride ?? input).trim();
    if (content.length < 2) return;
    setSendError(null);
    setSending(true);
    try {
      const convId = activeId ?? (await startConversation());
      await apiFetch(`/me/assistant/conversations/${convId}/messages`, {
        method: "POST",
        audience: "MEMBER",
        body: { content },
      });
      setInput("");
      await loadThread(convId);
    } catch (err) {
      setSendError(err instanceof ApiError ? err.message : "Could not send message.");
    } finally {
      setSending(false);
    }
  };

  return (
    <MemberShell>
      <div className="space-y-6">
        <SectionHeader
          eyebrow="Gym Assistant"
          title="Automated assistant"
          description={notice || "Answers from information published by ROYAL GYM. Not a human or medical coach."}
          actions={
            <Button size="sm" variant="secondary" onClick={() => void startConversation()}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              New chat
            </Button>
          }
        />

        {loading ? (
          <Skeleton className="h-80 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : (
          <div className="grid lg:grid-cols-12 gap-6">
            {/* History */}
            <aside className="lg:col-span-4">
              <Panel title="Conversations" padded={false}>
                {conversations.length === 0 ? (
                  <div className="p-4 text-[13px] text-[var(--rg-stone)]">
                    No conversations yet. Ask a question to begin.
                  </div>
                ) : (
                  <ul className="divide-y divide-[var(--rg-border)]">
                    {conversations.map((c) => (
                      <li key={c.id}>
                        <button
                          type="button"
                          onClick={() => void loadThread(c.id)}
                          className={`w-full text-left px-4 py-3 text-[13px] cursor-pointer transition-colors ${
                            c.id === activeId
                              ? "bg-[rgba(214,181,109,0.08)] text-[var(--rg-gold)] font-medium"
                              : "text-[var(--rg-ivory)] hover:bg-[rgba(242,239,231,0.04)]"
                          }`}
                        >
                          <div className="truncate">{c.title || "Conversation"}</div>
                          <div className="text-[11px] text-[var(--rg-stone)] mt-0.5">{formatIstDateTime(c.updated_at)}</div>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            </aside>

            {/* Thread */}
            <section className="lg:col-span-8">
              <Panel
                title={
                  <span className="inline-flex items-center gap-2 text-[14px]">
                    <Bot className="h-4 w-4 text-[var(--rg-gold)]" aria-hidden="true" />
                    <span>Automated assistant · answers from published gym knowledge</span>
                  </span>
                }
              >
                <div className="space-y-4 min-h-[300px] max-h-[460px] overflow-y-auto pr-1">
                  {messages.length === 0 ? (
                    <EmptyState
                      title="Ask about plans, check-in, or policies"
                      description="If the gym hasn't published an answer yet, the assistant will let you know and point you to Support."
                      action={
                        <div className="flex flex-wrap justify-center gap-2">
                          <Button size="sm" variant="secondary" onClick={() => void sendMessage("How much is the monthly plan?")}>
                            Monthly plan price
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => void sendMessage("How does QR check-in work?")}>
                            How QR check-in works
                          </Button>
                        </div>
                      }
                    />
                  ) : (
                    messages.map((m) => (
                      <AssistantMessage
                        key={m.id}
                        role={m.role}
                        content={m.content}
                        citations={m.citations}
                        timestamp={formatIstDateTime(m.created_at)}
                      />
                    ))
                  )}
                </div>

                {sendError ? <InlineAlert tone="danger" className="mt-4">{sendError}</InlineAlert> : null}

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void sendMessage();
                  }}
                  className="mt-4 pt-4 border-t border-[var(--rg-border)] flex items-center gap-2.5"
                >
                  <Input
                    aria-label="Ask the assistant"
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    placeholder="Ask about plans, QR check-in, progress privacy, or merchandise…"
                    disabled={sending}
                  />
                  <Button type="submit" loading={sending}>
                    <Send className="h-4 w-4" aria-hidden="true" />
                    Send
                  </Button>
                </form>

                <p className="mt-3 text-[12px] text-[var(--rg-stone)]">
                  Need staff help?{" "}
                  <Link href="/support/new" className="text-[var(--rg-gold)] hover:underline">
                    Submit a problem report
                  </Link>
                  .
                </p>
              </Panel>
            </section>
          </div>
        )}
      </div>
    </MemberShell>
  );
}
