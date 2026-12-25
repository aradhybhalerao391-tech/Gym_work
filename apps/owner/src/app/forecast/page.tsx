"use client";

import * as React from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BrainCircuit } from "lucide-react";
import { ApiError, apiFetch, formatIstDate, formatIstDateTime, newIdempotencyKey } from "@royal-gym/shared-types";
import {
  Button,
  ChartFrame,
  ErrorState,
  Field,
  InlineAlert,
  Input,
  KeyValueList,
  Panel,
  ProgressBar,
  SectionHeader,
  Skeleton,
  StatusBadge,
  useToast,
} from "@royal-gym/ui";
import { OwnerShell } from "@/components/OwnerShell";
import { Reveal } from "@/components/Motion";

interface ForecastResponse {
  status: "OK" | "NO_MODEL" | "MODEL_ARTIFACT_MISSING" | "INSUFFICIENT_DATA";
  target_date: string;
  message?: string;
  disclaimer?: string;
  data_sufficiency?: {
    sufficient: boolean;
    available: { weeks: number; records: number; first_date: string | null; last_date: string | null };
    required: { weeks: number; records: number };
  };
  model?: {
    version: string;
    algorithm: string;
    trained_at: string;
    training_start: string;
    training_end: string;
    sample_count: number;
    mae: string;
    rmse: string;
  };
  predictions: Array<{
    hour: number;
    predicted: string;
    lower: string | null;
    upper: string | null;
  }>;
}

export default function OwnerForecastPage() {
  const { push } = useToast();
  const [targetDate, setTargetDate] = React.useState(new Date().toISOString().slice(0, 10));
  const [data, setData] = React.useState<ForecastResponse | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [training, setTraining] = React.useState(false);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<ForecastResponse>(`/owner/forecast?date=${targetDate}`, { audience: "OWNER" });
      setData(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load crowd forecast.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, [targetDate]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const trainModel = async () => {
    setTraining(true);
    try {
      const res = await apiFetch<{ status: string; message: string }>("/owner/forecast/train", {
        method: "POST",
        audience: "OWNER",
        idempotencyKey: newIdempotencyKey(),
        body: {},
      });
      push(res.message, res.status === "TRAINED" ? "success" : "info");
      await load();
    } catch (err) {
      push(err instanceof ApiError ? err.message : "Training failed.", "danger");
    } finally {
      setTraining(false);
    }
  };

  const suff = data?.data_sufficiency;

  return (
    <OwnerShell>
      <SectionHeader
        eyebrow="Crowd prediction"
        title="Reading the floor before it fills"
        description="Hourly attendance forecast trained strictly on verified check-ins with time-based holdout evaluation. No model claims accuracy beyond its holdout metrics."
        actions={
          <div className="flex items-end gap-3">
            <Field label="Target date" htmlFor="fc-date">
              <Input id="fc-date" type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} />
            </Field>
            <Button loading={training} onClick={() => void trainModel()}>
              <BrainCircuit className="h-4 w-4" aria-hidden="true" />
              Train model
            </Button>
          </div>
        }
      />

      {loading ? (
        <Skeleton className="h-72 w-full" />
      ) : error ? (
        <ErrorState message={error.message} requestId={error.requestId} onRetry={() => void load()} />
      ) : data ? (
        <>
          <Reveal>
          {suff ? (
            <Panel
              title="Data sufficiency check"
              actions={<StatusBadge status={suff.sufficient ? "ACTIVE" : "WARNING"} label={suff.sufficient ? "Sufficient history" : "Insufficient history"} />}
            >
              <div className="grid md:grid-cols-2 gap-4">
                <div>
                  <div className="flex justify-between text-[13px] mb-1.5">
                    <span>Weeks of verified history</span>
                    <span className="rg-tnum">{suff.available.weeks} / {suff.required.weeks} weeks</span>
                  </div>
                  <ProgressBar value={suff.available.weeks} max={suff.required.weeks} label="Weeks sufficiency" />
                </div>
                <div>
                  <div className="flex justify-between text-[13px] mb-1.5">
                    <span>Verified check-in records</span>
                    <span className="rg-tnum">{suff.available.records} / {suff.required.records} records</span>
                  </div>
                  <ProgressBar value={suff.available.records} max={suff.required.records} label="Records sufficiency" />
                </div>
              </div>
            </Panel>
          ) : null}
          </Reveal>

          {data.status !== "OK" ? (
            <InlineAlert tone="warning" title={`Forecast status: ${data.status}`}>
              {data.message || "Not enough verified attendance history to forecast honestly yet."}
            </InlineAlert>
          ) : (
            <>
              {data.disclaimer ? <InlineAlert tone="info">{data.disclaimer}</InlineAlert> : null}

              <div className="grid lg:grid-cols-12 gap-6">
                <div className="lg:col-span-8">
                  <ChartFrame
                    title={`Predicted hourly check-ins (${formatIstDate(data.target_date)})`}
                    unit="members"
                    empty={data.predictions.length === 0}
                    tableHeaders={["Hour (IST)", "Predicted", "Interval"]}
                    tableRows={data.predictions.map((p) => [
                      `${String(p.hour).padStart(2, "0")}:00`,
                      p.predicted,
                      `${p.lower ?? "—"} – ${p.upper ?? "—"}`,
                    ])}
                  >
                    <div className="h-72 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={data.predictions.map((p) => ({ hour: p.hour, predicted: Number(p.predicted) }))}>
                          <CartesianGrid stroke="rgba(245,240,230,0.08)" strokeDasharray="3 3" />
                          <XAxis dataKey="hour" stroke="#A19B8E" fontSize={11} tickFormatter={(h) => `${h}:00`} />
                          <YAxis stroke="#A19B8E" fontSize={11} allowDecimals={false} />
                          <Tooltip contentStyle={{ backgroundColor: "#0F1013", border: "1px solid rgba(245,240,230,0.17)", color: "#F5F0E6" }} />
                          <Bar dataKey="predicted" name="Predicted visits" fill="#E5B94F" radius={[2, 2, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </ChartFrame>
                </div>

                <div className="lg:col-span-4">
                  {data.model ? (
                    <Panel title="Active model evaluation">
                      <KeyValueList
                        items={[
                          { label: "Version", value: <span className="rg-mono text-[11px]">{data.model.version}</span> },
                          { label: "Algorithm", value: data.model.algorithm },
                          { label: "Window", value: `${data.model.training_start} → ${data.model.training_end}` },
                          { label: "Samples", value: data.model.sample_count },
                          { label: "Holdout MAE", value: data.model.mae },
                          { label: "Holdout RMSE", value: data.model.rmse },
                          { label: "Trained at", value: formatIstDateTime(data.model.trained_at) },
                        ]}
                      />
                    </Panel>
                  ) : null}
                </div>
              </div>
            </>
          )}
        </>
      ) : null}
    </OwnerShell>
  );
}
