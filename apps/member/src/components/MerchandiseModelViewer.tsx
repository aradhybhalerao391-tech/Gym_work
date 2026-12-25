"use client";

import * as React from "react";
import { OrbitControls, useGLTF, useProgress } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import {
  Eye,
  EyeOff,
  Pause,
  Play,
  RotateCcw,
  RotateCw,
  Scan,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Button, IconButton } from "@royal-gym/ui";

interface MerchandiseModelViewerProps {
  src: string;
  productName: string;
}

interface ModelErrorBoundaryState {
  hasError: boolean;
}

class ModelErrorBoundary extends React.Component<
  React.PropsWithChildren<{ onRetry?: () => void }>,
  ModelErrorBoundaryState
> {
  state: ModelErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ModelErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error) {
    console.error("Merchandise model failed to render.", error);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="flex h-full min-h-[22rem] flex-col items-center justify-center gap-4 px-6 text-center"
        >
          <p className="max-w-[36ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">
            The 3D preview could not be loaded in this browser. You can still choose a size and
            reserve the item.
          </p>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              this.setState({ hasError: false });
              this.props.onRetry?.();
            }}
          >
            Try loading 3D again
          </Button>
        </div>
      );
    }

    return this.props.children;
  }
}

function ShirtModel({
  src,
  rotation,
  zoom,
}: {
  src: string;
  rotation: number;
  zoom: number;
}) {
  const { scene } = useGLTF(src, false, true);

  return (
    <group rotation={[0, (rotation * Math.PI) / 180, 0]} scale={zoom / 100}>
      <primitive object={scene} />
    </group>
  );
}

function ModelLoadingIndicator() {
  const { active, progress } = useProgress();

  if (!active) return null;

  return (
    <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center">
      <span
        role="status"
        aria-live="polite"
        className="rounded-[var(--rg-radius-sm)] border border-[var(--rg-border-gold)] bg-[rgba(8,9,11,0.88)] px-3.5 py-2 text-[12px] text-[var(--rg-ivory)] shadow-[var(--rg-shadow-panel)]"
      >
        Loading 3D preview… {Math.round(progress)}%
      </span>
    </div>
  );
}

export default function MerchandiseModelViewer({
  src,
  productName,
}: MerchandiseModelViewerProps) {
  const [rotation, setRotation] = React.useState(0);
  const [zoom, setZoom] = React.useState(100);
  const [reducedMotion, setReducedMotion] = React.useState(false);
  const [autoRotate, setAutoRotate] = React.useState(false);
  const [webgl, setWebgl] = React.useState<"checking" | "supported" | "unsupported">(
    "checking",
  );
  const [retryCount, setRetryCount] = React.useState(0);
  const controlId = React.useId();

  React.useEffect(() => {
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const updatePreference = () => {
      setReducedMotion(preference.matches);
      if (preference.matches) setAutoRotate(false);
    };

    updatePreference();
    preference.addEventListener("change", updatePreference);
    return () => preference.removeEventListener("change", updatePreference);
  }, []);

  React.useEffect(() => {
    let supported = false;
    try {
      const canvas = document.createElement("canvas");
      const gl =
        canvas.getContext("webgl2", { failIfMajorPerformanceCaveat: false }) ||
        canvas.getContext("webgl", { failIfMajorPerformanceCaveat: false });
      supported = Boolean(gl);
      gl?.getExtension("WEBGL_lose_context")?.loseContext();
    } catch {
      supported = false;
    }
    setWebgl(supported ? "supported" : "unsupported");
  }, []);

  React.useEffect(() => {
    if (webgl !== "supported") return;
    try {
      useGLTF.preload(src, false, true);
    } catch {
      // The in-canvas loader owns the visible error state.
    }
  }, [src, webgl]);

  const setAngle = (next: number) => {
    setAutoRotate(false);
    setRotation(Math.max(-180, Math.min(180, next)));
  };

  const nudge = (delta: number) => {
    setAutoRotate(false);
    setRotation((current) => {
      const next = current + delta;
      return next > 180 ? next - 360 : next < -180 ? next + 360 : next;
    });
  };

  const reset = () => {
    setAutoRotate(false);
    setRotation(0);
    setZoom(100);
  };

  const spinning = autoRotate && !reducedMotion;

  return (
    <section role="group" aria-label={`Interactive 3D preview of ${productName}`} className="space-y-3.5">
      <div className="relative h-[24rem] overflow-hidden rounded-[var(--rg-radius-md)] border border-[var(--rg-border-strong)] bg-[#07080A] sm:h-[29rem] xl:h-[32rem]">
        {/* Studio backdrop — pure CSS, no fabricated product imagery */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              "radial-gradient(60% 62% at 50% 38%, rgba(229,185,79,0.13) 0%, rgba(28,26,22,0.5) 42%, rgba(7,8,10,0) 72%), radial-gradient(90% 70% at 50% 110%, rgba(8,9,11,0) 40%, rgba(0,0,0,0.55) 100%)",
          }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 bottom-0 h-28 bg-gradient-to-t from-[#07080A] via-[#07080A]/55 to-transparent"
        />

        {/* Stage labels */}
        <div className="pointer-events-none absolute left-3.5 top-3.5 z-10 flex items-center gap-2">
          <span className="rg-eyebrow inline-flex items-center gap-1.5 rounded-[3px] border border-[var(--rg-border-gold)] bg-[rgba(8,9,11,0.74)] px-2.5 py-1 text-[8.5px] text-[var(--rg-gold)] backdrop-blur-sm">
            <Scan className="h-3 w-3" aria-hidden="true" />
            3D garment study
          </span>
        </div>
        <span className="pointer-events-none absolute right-3.5 top-3.5 z-10 hidden rounded-[3px] border border-[var(--rg-border)] bg-[rgba(8,9,11,0.7)] px-2.5 py-1 text-[9.5px] uppercase tracking-[0.14em] text-[var(--rg-stone)] backdrop-blur-sm sm:inline">
          {Math.round(rotation)}°
        </span>

        {/* View controls */}
        <div className="absolute inset-x-3.5 bottom-3.5 z-10 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1 rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[rgba(8,9,11,0.78)] p-1 backdrop-blur-md">
            <button
              type="button"
              onClick={() => setAngle(0)}
              aria-pressed={rotation === 0 && !spinning}
              className={`h-8 rounded-[3px] px-3 text-[11.5px] font-semibold transition-colors cursor-pointer ${
                rotation === 0 && !spinning
                  ? "bg-[var(--rg-gold)] text-[var(--rg-midnight)]"
                  : "text-[var(--rg-ivory-dim)] hover:bg-[var(--rg-gold-wash)] hover:text-[var(--rg-ivory)]"
              }`}
            >
              Front
            </button>
            <button
              type="button"
              onClick={() => setAngle(180)}
              aria-pressed={rotation === 180 && !spinning}
              className={`h-8 rounded-[3px] px-3 text-[11.5px] font-semibold transition-colors cursor-pointer ${
                rotation === 180 && !spinning
                  ? "bg-[var(--rg-gold)] text-[var(--rg-midnight)]"
                  : "text-[var(--rg-ivory-dim)] hover:bg-[var(--rg-gold-wash)] hover:text-[var(--rg-ivory)]"
              }`}
            >
              Back
            </button>
            <span className="mx-0.5 h-4 w-px bg-[var(--rg-border)]" aria-hidden="true" />
            <IconButton
              label="Rotate left 45 degrees"
              variant="ghost"
              onClick={() => nudge(-45)}
              className="h-8 w-8 text-[var(--rg-ivory-dim)] hover:text-[var(--rg-gold)]"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            </IconButton>
            <IconButton
              label="Rotate right 45 degrees"
              variant="ghost"
              onClick={() => nudge(45)}
              className="h-8 w-8 text-[var(--rg-ivory-dim)] hover:text-[var(--rg-gold)]"
            >
              <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
            </IconButton>
          </div>

          <div className="flex items-center gap-1 rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[rgba(8,9,11,0.78)] p-1 backdrop-blur-md">
            <IconButton
              label={spinning ? "Pause auto-rotation" : "Start slow auto-rotation"}
              variant="ghost"
              disabled={reducedMotion}
              title={reducedMotion ? "Auto-rotation is off because reduced motion is enabled" : undefined}
              onClick={() => setAutoRotate((v) => !v)}
              className="h-8 w-8 text-[var(--rg-ivory-dim)] hover:text-[var(--rg-gold)]"
            >
              {spinning ? (
                <Pause className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </IconButton>
            <IconButton
              label="Reset 3D view"
              variant="ghost"
              onClick={reset}
              className="h-8 w-8 text-[var(--rg-ivory-dim)] hover:text-[var(--rg-gold)]"
            >
              <Eye className="h-3.5 w-3.5" aria-hidden="true" />
            </IconButton>
          </div>
        </div>

        {webgl === "checking" ? (
          <div className="flex h-full items-center justify-center">
            <span className="text-[12.5px] text-[var(--rg-stone)]">Preparing interactive 3D preview…</span>
          </div>
        ) : webgl === "unsupported" ? (
          <div role="alert" className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
            <EyeOff className="h-5 w-5 text-[var(--rg-gold)]" aria-hidden="true" />
            <p className="max-w-[36ch] text-[13px] leading-relaxed text-[var(--rg-stone)]">
              This browser does not support WebGL, so the interactive 3D preview cannot be shown.
              Size, stock and reservation still work normally.
            </p>
          </div>
        ) : (
          <>
            <ModelErrorBoundary key={`${src}-${retryCount}`} onRetry={() => setRetryCount((c) => c + 1)}>
              <Canvas
                aria-hidden="true"
                camera={{ position: [0, 0.53, 2.8], fov: 32 }}
                dpr={[1, 1.5]}
                frameloop={spinning ? "always" : "demand"}
                gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}
                fallback={
                  <div className="flex h-full items-center justify-center p-6 text-center text-[13px] text-[var(--rg-stone)]">
                    This browser does not support the interactive 3D preview.
                  </div>
                }
              >
                <ambientLight intensity={1.35} />
                <hemisphereLight args={["#f5f0e6", "#101114", 0.85]} />
                <directionalLight color="#fff8e8" intensity={2.35} position={[2, 3, 2]} />
                <directionalLight color="#E5B94F" intensity={1.15} position={[-2, 1, -2]} />
                <React.Suspense fallback={null}>
                  <ShirtModel src={src} rotation={rotation} zoom={zoom} />
                </React.Suspense>
                <OrbitControls
                  enableDamping={!reducedMotion}
                  dampingFactor={0.08}
                  enablePan={false}
                  rotateSpeed={0.72}
                  zoomSpeed={0.7}
                  autoRotate={spinning}
                  autoRotateSpeed={1.05}
                  target={[0, 0.53, 0]}
                  minDistance={1.2}
                  maxDistance={3.5}
                  minPolarAngle={Math.PI / 2 - 0.62}
                  maxPolarAngle={Math.PI / 2 + 0.42}
                />
              </Canvas>
            </ModelErrorBoundary>
            <ModelLoadingIndicator />
          </>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <label htmlFor={`${controlId}-rotation`} className="block space-y-1.5">
          <span className="flex items-center justify-between text-[11.5px] text-[var(--rg-stone)]">
            <span>Rotate view</span>
            <span className="rg-tnum text-[var(--rg-ivory-dim)]">{rotation}°</span>
          </span>
          <input
            id={`${controlId}-rotation`}
            type="range"
            min={-180}
            max={180}
            step={5}
            value={rotation}
            aria-valuetext={`${rotation} degrees`}
            onChange={(event) => {
              setAutoRotate(false);
              setRotation(Number(event.target.value));
            }}
            className="h-1.5 w-full cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[var(--rg-gold)]"
            style={{ accentColor: "var(--rg-gold)" }}
          />
        </label>
        <label htmlFor={`${controlId}-zoom`} className="block space-y-1.5">
          <span className="flex items-center justify-between text-[11.5px] text-[var(--rg-stone)]">
            <span className="inline-flex items-center gap-1.5">
              <ZoomOut className="h-3 w-3" aria-hidden="true" />
              Zoom
              <ZoomIn className="h-3 w-3" aria-hidden="true" />
            </span>
            <span className="rg-tnum text-[var(--rg-ivory-dim)]">{zoom}%</span>
          </span>
          <input
            id={`${controlId}-zoom`}
            type="range"
            min={85}
            max={125}
            step={5}
            value={zoom}
            aria-valuetext={`${zoom} percent`}
            onChange={(event) => setZoom(Number(event.target.value))}
            className="h-1.5 w-full cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[var(--rg-gold)]"
            style={{ accentColor: "var(--rg-gold)" }}
          />
        </label>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] leading-relaxed text-[var(--rg-stone-dim)]">
        <span>Drag to orbit, scroll or pinch to zoom, or use the controls above with a keyboard.</span>
        <span className="inline-flex items-center gap-1.5">
          {reducedMotion ? (
            <>
              <EyeOff className="h-3 w-3" aria-hidden="true" />
              Reduced motion respected
            </>
          ) : (
            <>
              <Eye className="h-3 w-3" aria-hidden="true" />
              Interactive WebGL preview
            </>
          )}
        </span>
      </div>
    </section>
  );
}
