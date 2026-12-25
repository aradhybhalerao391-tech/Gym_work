"use client";

import * as React from "react";
import { Check, Dumbbell, Sparkles, X } from "lucide-react";
import { ApiError, apiFetch, formatIstDate } from "@royal-gym/shared-types";
import {
  Button,
  Dialog,
  EmptyState,
  ErrorState,
  Field,
  InlineAlert,
  Input,
  Panel,
  SectionHeader,
  Skeleton,
  StatusBadge,
  Switch,
  useToast,
} from "@royal-gym/ui";
import { MemberShell } from "@/components/MemberShell";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

interface SplitItem {
  id: string;
  day_of_week: number;
  focus: string;
  exercise_name: string;
  muscle_group: string;
  sets: number;
  reps: string;
}

interface WorkoutSplit {
  id: string;
  name: string;
  days_per_week: number;
  available_days: number[];
  rules_note: string;
  active: boolean;
  items: SplitItem[];
}

interface WorkoutSession {
  id: string;
  split_id: string | null;
  planned_date: string;
  focus: string;
  status: string;
  notes: string | null;
}

export default function MemberWorkoutsPage() {
  const { push } = useToast();
  const [splits, setSplits] = React.useState<WorkoutSplit[]>([]);
  const [sessions, setSessions] = React.useState<WorkoutSession[]>([]);
  const [disclaimer, setDisclaimer] = React.useState<string>("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<ApiError | null>(null);

  const [genOpen, setGenOpen] = React.useState(false);
  const [availDays, setAvailDays] = React.useState<number[]>([0, 1, 3, 4, 5]);
  const [daysPerWeek, setDaysPerWeek] = React.useState(4);
  const [avoidConsec, setAvoidConsec] = React.useState(true);
  const [generating, setGenerating] = React.useState(false);

  const [missSessionId, setMissSessionId] = React.useState<string | null>(null);
  const [rescheduleDate, setRescheduleDate] = React.useState("");

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sp, se] = await Promise.all([
        apiFetch<{ data: WorkoutSplit[]; disclaimer: string }>("/me/workouts/splits", { audience: "MEMBER" }),
        apiFetch<{ data: WorkoutSession[] }>("/me/workouts/sessions", { audience: "MEMBER" }),
      ]);
      setSplits(sp.data);
      setDisclaimer(sp.disclaimer);
      setSessions(se.data);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load workouts.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const generateSplit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (availDays.length === 0) {
      push("Select at least one available training day.", "danger");
      return;
    }
    setGenerating(true);
    try {
      await apiFetch("/me/workouts/splits/generate", {
        method: "POST",
        audience: "MEMBER",
        body: {
          available_days: availDays,
          days_per_week: Math.min(daysPerWeek, availDays.length),
          avoid_consecutive_muscles: avoidConsec,
        },
      });
      setGenOpen(false);
      push("Workout split planned and upcoming sessions scheduled.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not generate split.", "danger");
    } finally {
      setGenerating(false);
    }
  };

  const completeSession = async (id: string) => {
    try {
      await apiFetch(`/me/workouts/sessions/${id}/complete`, {
        method: "POST",
        audience: "MEMBER",
        body: {},
      });
      push("Session marked completed.", "success");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update session.", "danger");
    }
  };

  const missSession = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!missSessionId) return;
    try {
      await apiFetch(`/me/workouts/sessions/${missSessionId}/miss`, {
        method: "POST",
        audience: "MEMBER",
        body: { reschedule_to: rescheduleDate || null },
      });
      setMissSessionId(null);
      setRescheduleDate("");
      push(rescheduleDate ? "Session rescheduled." : "Session marked missed.", "info");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Could not update session.", "danger");
    }
  };

  const activeSplit = splits.find((s) => s.active) ?? null;

  return (
    <MemberShell>
      <div className="space-y-8">
        <SectionHeader
          eyebrow="Workouts"
          title="Splits & scheduled sessions"
          description={disclaimer || "Rule-based planning aid only — not medical or physiotherapy advice."}
          actions={
            <Button onClick={() => setGenOpen(true)}>
              <Sparkles className="h-4 w-4" aria-hidden="true" />
              Plan a split for me
            </Button>
          }
        />

        {loading ? (
          <Skeleton className="h-64 w-full" />
        ) : error ? (
          <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
        ) : (
          <>
            {/* Upcoming / recent sessions */}
            <Panel title="Scheduled sessions" description="Complete or reschedule missed sessions.">
              {sessions.length === 0 ? (
                <EmptyState
                  icon={<Dumbbell className="h-5 w-5" />}
                  title="No workout sessions scheduled"
                  description="Plan a split using your available weekdays to schedule sessions."
                  action={<Button onClick={() => setGenOpen(true)}>Plan a split</Button>}
                />
              ) : (
                <ul className="divide-y divide-[var(--rg-border)]">
                  {sessions.slice(0, 14).map((ws) => (
                    <li key={ws.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <StatusBadge status={ws.status} />
                        <div>
                          <div className="text-[14px] font-medium text-[var(--rg-ivory)]">{ws.focus}</div>
                          <div className="text-[12px] text-[var(--rg-stone)]">{formatIstDate(ws.planned_date)}</div>
                        </div>
                      </div>
                      {ws.status === "PLANNED" || ws.status === "RESCHEDULED" ? (
                        <div className="flex items-center gap-2">
                          <Button size="sm" variant="secondary" onClick={() => void completeSession(ws.id)}>
                            <Check className="h-3.5 w-3.5" aria-hidden="true" />
                            Complete
                          </Button>
                          <Button size="sm" variant="quiet" onClick={() => setMissSessionId(ws.id)}>
                            <X className="h-3.5 w-3.5" aria-hidden="true" />
                            Miss / Reschedule
                          </Button>
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </Panel>

            {/* Active split breakdown */}
            {activeSplit ? (
              <Panel title={`Active split: ${activeSplit.name}`} description={activeSplit.rules_note}>
                <div className="grid md:grid-cols-2 gap-4">
                  {Array.from(new Set(activeSplit.items.map((i) => i.day_of_week))).map((dow) => {
                    const dayItems = activeSplit.items.filter((i) => i.day_of_week === dow);
                    return (
                      <div
                        key={dow}
                        className="rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] p-4"
                      >
                        <div className="flex items-center justify-between mb-2">
                          <span className="text-[13px] font-semibold text-[var(--rg-gold)]">{DAY_NAMES[dow]}</span>
                          <span className="text-[12px] font-medium text-[var(--rg-ivory)]">{dayItems[0]?.focus}</span>
                        </div>
                        <ul className="space-y-1.5 text-[13px]">
                          {dayItems.map((ex) => (
                            <li key={ex.id} className="flex justify-between gap-2 text-[var(--rg-stone)]">
                              <span className="text-[var(--rg-ivory)]">{ex.exercise_name}</span>
                              <span className="rg-tnum shrink-0">{ex.sets} × {ex.reps}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    );
                  })}
                </div>
              </Panel>
            ) : null}
          </>
        )}

        <Dialog open={genOpen} onClose={() => setGenOpen(false)} title="Plan a workout split" description="Transparent rule-based scheduler using the gym exercise catalog.">
          <form onSubmit={generateSplit} className="space-y-4">
            <InlineAlert tone="info">Planning aid only, not medical advice.</InlineAlert>
            <div>
              <div className="text-[13px] font-medium text-[var(--rg-ivory)] mb-2">Available days</div>
              <div className="flex flex-wrap gap-2">
                {DAY_NAMES.map((label, idx) => {
                  const selected = availDays.includes(idx);
                  return (
                    <button
                      key={label}
                      type="button"
                      onClick={() =>
                        setAvailDays((prev) =>
                          prev.includes(idx) ? prev.filter((d) => d !== idx) : [...prev, idx].sort(),
                        )
                      }
                      className={`px-3 py-1.5 rounded-[var(--rg-radius-sm)] border text-[13px] cursor-pointer ${
                        selected
                          ? "bg-[var(--rg-gold)] text-[var(--rg-obsidian)] border-[var(--rg-gold)] font-semibold"
                          : "bg-[var(--rg-surface-inset)] text-[var(--rg-stone)] border-[var(--rg-border)]"
                      }`}
                    >
                      {label}
                    </button>
                  );
                })}
              </div>
            </div>
            <Field label="Target training days per week" htmlFor="days-per-week">
              <Input
                id="days-per-week"
                type="number"
                min={1}
                max={Math.max(1, availDays.length)}
                value={daysPerWeek}
                onChange={(e) => setDaysPerWeek(Number.parseInt(e.target.value || "1", 10))}
              />
            </Field>
            <Switch
              label="Avoid training same muscle group on consecutive days"
              checked={avoidConsec}
              onCheckedChange={setAvoidConsec}
            />
            <div className="flex justify-end gap-2">
              <Button variant="quiet" onClick={() => setGenOpen(false)}>Cancel</Button>
              <Button type="submit" loading={generating}>Generate split</Button>
            </div>
          </form>
        </Dialog>

        <Dialog open={Boolean(missSessionId)} onClose={() => setMissSessionId(null)} title="Miss or reschedule session">
          <form onSubmit={missSession} className="space-y-4">
            <Field label="Reschedule to date (optional)" htmlFor="reschedule-date" hint="Leave empty to mark missed without rescheduling.">
              <Input id="reschedule-date" type="date" value={rescheduleDate} onChange={(e) => setRescheduleDate(e.target.value)} />
            </Field>
            <div className="flex justify-end gap-2">
              <Button variant="quiet" onClick={() => setMissSessionId(null)}>Cancel</Button>
              <Button type="submit">Confirm</Button>
            </div>
          </form>
        </Dialog>
      </div>
    </MemberShell>
  );
}
