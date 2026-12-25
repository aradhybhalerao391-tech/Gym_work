import * as React from "react";
import QRCode from "qrcode";
import { Table2, BarChart3 } from "lucide-react";
import { Button } from "./Button";
import { EmptyState, Panel } from "./Layout";

export interface ChartFrameProps {
  title: string;
  unit?: string;
  description?: string;
  controls?: React.ReactNode;
  empty?: boolean;
  emptyMessage?: string;
  tableHeaders?: string[];
  tableRows?: Array<Array<React.ReactNode>>;
  children: React.ReactNode;
}

export function ChartFrame({
  title,
  unit,
  description,
  controls,
  empty = false,
  emptyMessage = "No data in this range.",
  tableHeaders,
  tableRows,
  children,
}: ChartFrameProps) {
  const [showTable, setShowTable] = React.useState(false);
  const canToggleTable = Boolean(tableHeaders && tableRows && tableRows.length > 0);

  return (
    <Panel
      title={
        <span>
          {title}
          {unit ? <span className="ml-2 text-[11px] font-normal uppercase tracking-[0.1em] text-[var(--rg-stone-dim)]">({unit})</span> : null}
        </span>
      }
      description={description}
      actions={
        <div className="flex items-center gap-2">
          {controls}
          {canToggleTable ? (
            <Button
              size="sm"
              variant="quiet"
              aria-pressed={showTable}
              onClick={() => setShowTable((v) => !v)}
            >
              {showTable ? (
                <>
                  <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Chart</span>
                </>
              ) : (
                <>
                  <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Table</span>
                </>
              )}
            </Button>
          ) : null}
        </div>
      }
    >
      {empty ? (
        <EmptyState title="No data yet" description={emptyMessage} />
      ) : showTable && tableHeaders && tableRows ? (
        <div className="max-h-72 overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead className="border-b border-[var(--rg-border)] text-[10px] uppercase tracking-[0.12em] text-[var(--rg-stone-dim)]">
              <tr>
                {tableHeaders.map((h) => (
                  <th key={h} scope="col" className="py-2 pr-4 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--rg-border)]">
              {tableRows.map((row, idx) => (
                <tr key={idx}>
                  {row.map((cell, ci) => (
                    <td key={ci} className="py-2 pr-4 text-[var(--rg-ivory-dim)] rg-tnum">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="w-full">{children}</div>
      )}
    </Panel>
  );
}

export function CountdownRing({
  secondsRemaining,
  totalSeconds,
}: {
  secondsRemaining: number;
  totalSeconds: number;
}) {
  const safeTotal = Math.max(totalSeconds, 1);
  const clamped = Math.max(0, Math.min(secondsRemaining, safeTotal));
  const r = 18;
  const c = 2 * Math.PI * r;
  const offset = c * (1 - clamped / safeTotal);

  return (
    <div className="inline-flex items-center gap-2.5" aria-live="polite">
      <svg width="44" height="44" viewBox="0 0 44 44" aria-hidden="true" className="-rotate-90">
        <circle cx="22" cy="22" r={r} fill="none" stroke="rgba(245,240,230,0.12)" strokeWidth="3" />
        <circle
          cx="22"
          cy="22"
          r={r}
          fill="none"
          stroke={clamped > 10 ? "#E5B94F" : "#E4A857"}
          strokeWidth="3"
          strokeDasharray={c}
          strokeDashoffset={offset}
          strokeLinecap="round"
        />
      </svg>
      <span className="text-[13px] font-semibold text-[var(--rg-ivory)] rg-tnum">
        {clamped > 0 ? `Valid for ${clamped}s` : "Expired"}
      </span>
    </div>
  );
}

export function QRCanvas({
  payload,
  expired = false,
  size = 220,
}: {
  payload: string | null;
  expired?: boolean;
  size?: number;
}) {
  const canvasRef = React.useRef<HTMLCanvasElement | null>(null);
  const [renderError, setRenderError] = React.useState(false);

  React.useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !payload) return;
    let active = true;
    QRCode.toCanvas(
      canvas,
      payload,
      {
        width: size,
        margin: 2,
        color: { dark: "#08090B", light: "#F5F0E6" },
      },
      (err) => {
        if (active) setRenderError(Boolean(err));
      },
    );
    return () => {
      active = false;
    };
  }, [payload, size]);

  return (
    <div
      className="relative inline-flex items-center justify-center rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[#F5F0E6] p-3 shadow-[0_20px_50px_-24px_rgba(229,185,79,0.45)]"
      style={{ width: size + 24, height: size + 24 }}
    >
      {payload && !renderError ? (
        <canvas
          ref={canvasRef}
          aria-label="Gym check-in QR code"
          className={expired ? "opacity-20 grayscale transition-opacity" : "transition-opacity"}
        />
      ) : (
        <div className="px-3 text-center text-[12px] text-[var(--rg-midnight)]">
          {renderError ? "Unable to render QR image; use the short code below." : "No active QR code."}
        </div>
      )}
      {expired && payload ? (
        <div className="absolute inset-0 flex items-center justify-center rounded-[var(--rg-radius-md)] bg-[rgba(8,9,11,0.82)] px-4 text-center">
          <span className="text-[13px] font-semibold text-[var(--rg-ivory)]">
            Code expired — generate a new one
          </span>
        </div>
      ) : null}
    </div>
  );
}
