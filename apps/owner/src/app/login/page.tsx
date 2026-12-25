"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, Eye, EyeOff, KeyRound, ShieldCheck } from "lucide-react";
import { ApiError, AuthUser, apiFetch } from "@royal-gym/shared-types";
import { ownerLoginSchema } from "@royal-gym/validation";
import { BrandMark, Button, Field, InlineAlert, Input } from "@royal-gym/ui";

type OwnerStep = "CREDENTIALS" | "AUTHENTICATOR";
type OwnerLoginResponse = {
  mfa_required: boolean;
  challenge_token?: string;
  expires_at?: string;
  totp_enrollment?: { secret: string; otpauth_uri: string } | null;
};
type OwnerTotpResponse = {
  user: AuthUser;
  session_expires_at: string;
};

function safeNext(raw: string | null): string {
  return raw && raw.startsWith("/") && !raw.startsWith("//") ? raw : "/";
}

function errorText(error: unknown, fallback: string): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.status === 429 && error.retryAfter) {
    return `${error.message} Try again in ${error.retryAfter} seconds.`;
  }
  if (error.status >= 500) {
    return error.requestId === "-"
      ? "The sign-in service is temporarily unavailable. Please try again shortly."
      : `The sign-in service is temporarily unavailable. Reference: ${error.requestId}.`;
  }
  if (error.status === 0) return "Unable to reach the sign-in service. Check your connection and try again.";
  return error.message;
}

function OwnerLoginInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = safeNext(searchParams.get("next"));

  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [step, setStep] = React.useState<OwnerStep>("CREDENTIALS");
  const [challengeToken, setChallengeToken] = React.useState<string | null>(null);
  const [expiresAt, setExpiresAt] = React.useState<string | null>(null);
  const [secondsLeft, setSecondsLeft] = React.useState(0);
  const [enrollment, setEnrollment] = React.useState<OwnerLoginResponse["totp_enrollment"]>(null);
  const [code, setCode] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (!expiresAt) return;
    const updateRemaining = () => {
      const remaining = Math.max(Math.ceil((Date.parse(expiresAt) - Date.now()) / 1000), 0);
      setSecondsLeft(remaining);
      if (remaining === 0) {
        setChallengeToken(null);
        setExpiresAt(null);
        setEnrollment(null);
        setCode("");
        setStep("CREDENTIALS");
        setError("Your sign-in challenge expired. Enter your password to start again.");
      }
    };
    updateRemaining();
    const timer = window.setInterval(updateRemaining, 1000);
    return () => window.clearInterval(timer);
  }, [expiresAt]);

  const startOver = (message?: string) => {
    setChallengeToken(null);
    setExpiresAt(null);
    setEnrollment(null);
    setCode("");
    setStep("CREDENTIALS");
    setError(message ?? null);
  };

  const submitCredentials = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    const parsed = ownerLoginSchema.safeParse({ email, password });
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Enter your staff email and password.");
      return;
    }

    setLoading(true);
    try {
      const result = await apiFetch<OwnerLoginResponse>("/auth/owner/login", {
        method: "POST",
        audience: "OWNER",
        body: parsed.data,
      });
      setPassword("");
      if (!result.mfa_required || !result.challenge_token || !result.expires_at) {
        router.replace(nextPath);
        return;
      }
      setChallengeToken(result.challenge_token);
      setExpiresAt(result.expires_at);
      setEnrollment(result.totp_enrollment ?? null);
      setStep("AUTHENTICATOR");
    } catch (requestError) {
      setError(errorText(requestError, "Could not reach the sign-in service. Check your connection and try again."));
    } finally {
      setLoading(false);
    }
  };

  const submitCode = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (!challengeToken || secondsLeft <= 0) {
      startOver("Your sign-in challenge expired. Enter your password to start again.");
      return;
    }
    if (!/^\d{6}$/.test(code)) {
      setError("Enter the 6-digit code from your authenticator app.");
      return;
    }

    setLoading(true);
    try {
      await apiFetch<OwnerTotpResponse>("/auth/owner/login/totp", {
        method: "POST",
        audience: "OWNER",
        body: { challenge_token: challengeToken, code },
      });
      setCode("");
      router.replace(nextPath);
    } catch (requestError) {
      if (requestError instanceof ApiError && requestError.code === "CHALLENGE_EXPIRED") {
        startOver("Your sign-in challenge expired. Enter your password to start again.");
      } else {
        setCode("");
        setError(errorText(requestError, "Could not verify the code. Check your connection and try again."));
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <main id="main-content" className="relative min-h-screen overflow-hidden bg-[var(--rg-midnight)] text-[var(--rg-ivory)]">
      <div className="pointer-events-none absolute inset-0" aria-hidden="true">
        <div className="absolute right-[-12rem] top-[-18rem] h-[44rem] w-[44rem] rounded-full bg-[radial-gradient(circle,rgba(229,185,79,0.1),transparent_70%)]" />
        <div className="absolute bottom-[-20rem] left-[-16rem] h-[40rem] w-[40rem] rounded-full bg-[radial-gradient(circle,rgba(229,185,79,0.06),transparent_70%)]" />
      </div>

      <div className="relative mx-auto grid min-h-screen w-full max-w-[1440px] lg:grid-cols-12">
        <section className="flex flex-col justify-between border-b border-[var(--rg-border)] px-6 py-6 sm:px-10 lg:col-span-6 lg:border-b-0 lg:border-r lg:px-12 lg:py-10 xl:col-span-7">
          <header className="flex items-center justify-between gap-4">
            <BrandMark size="md" subtitle="Command Center" />
            <span className="rg-eyebrow hidden text-[9px] text-[var(--rg-stone)] sm:block">Restricted access</span>
          </header>

          <div className="py-12 lg:py-20">
            <div className="flex items-center gap-2.5">
              <span className="h-px w-8 bg-[var(--rg-gold)]" aria-hidden="true" />
              <p className="rg-eyebrow text-[var(--rg-gold)]">Owner Command Center</p>
            </div>
            <h1 className="rg-display mt-6 max-w-[12ch] text-[52px] leading-[0.96] sm:text-[68px] xl:text-[82px]">
              The floor,
              <br />
              <span className="rg-serif-italic text-[var(--rg-gold)]">in good order.</span>
            </h1>
            <p className="mt-7 max-w-[44ch] text-[14px] leading-7 text-[var(--rg-stone)] sm:text-[15px]">
              A secure operations console for the people responsible for the club.
            </p>

            <ol className="mt-10 space-y-4" aria-label="Two-step staff sign-in">
              <li className="flex items-center gap-3">
                <span className={`flex h-7 w-7 items-center justify-center rounded-full border text-[11px] font-semibold ${step === "CREDENTIALS" ? "border-[var(--rg-gold)] bg-[var(--rg-gold)] text-[var(--rg-midnight)]" : "border-[var(--rg-border-strong)] text-[var(--rg-gold)]"}`}>01</span>
                <span className={`text-[12px] ${step === "CREDENTIALS" ? "text-[var(--rg-ivory)]" : "text-[var(--rg-stone)]"}`}>Staff email and password</span>
              </li>
              <li className="flex items-center gap-3">
                <span className={`flex h-7 w-7 items-center justify-center rounded-full border text-[11px] font-semibold ${step === "AUTHENTICATOR" ? "border-[var(--rg-gold)] bg-[var(--rg-gold)] text-[var(--rg-midnight)]" : "border-[var(--rg-border)] text-[var(--rg-stone-dim)]"}`}>02</span>
                <span className={`text-[12px] ${step === "AUTHENTICATOR" ? "text-[var(--rg-ivory)]" : "text-[var(--rg-stone)]"}`}>Authenticator verification</span>
              </li>
            </ol>
          </div>

          <footer className="flex items-center justify-between gap-4 border-t border-[var(--rg-border)] pt-5 text-[10px] uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">
            <span>Imperial Noir · Owner Access</span>
            <span>Asia / Kolkata</span>
          </footer>
        </section>

        <section className="flex items-center justify-center px-5 py-12 sm:px-10 lg:col-span-6 lg:px-12 xl:col-span-5">
          <div className="w-full max-w-[440px]">
            <div className="mb-7 lg:hidden">
              <BrandMark size="md" subtitle="Command Center" />
            </div>
            <div className="mb-5 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-[var(--rg-gold)]">
              <span className="h-px w-6 bg-[var(--rg-gold)]" aria-hidden="true" />
              Authorized staff only
            </div>
            <div className="rounded-[var(--rg-radius-lg)] border border-[var(--rg-border-strong)] bg-[var(--rg-surface-raised)] p-5 shadow-[0_24px_64px_rgba(0,0,0,0.32)] sm:p-8">
              <div className="mb-7">
                <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[var(--rg-stone)]">
                  Step {step === "CREDENTIALS" ? "1" : "2"} of 2
                </p>
                <div className="mt-3 flex gap-1.5" role="progressbar" aria-label="Staff sign-in progress" aria-valuemin={1} aria-valuemax={2} aria-valuenow={step === "CREDENTIALS" ? 1 : 2}>
                  <span className="h-[3px] flex-1 rounded-full bg-[var(--rg-gold)]" aria-hidden="true" />
                  <span className={`h-[3px] flex-1 rounded-full ${step === "AUTHENTICATOR" ? "bg-[var(--rg-gold)]" : "bg-[var(--rg-border-strong)]"}`} aria-hidden="true" />
                </div>
                <h2 className="rg-display mt-5 text-[38px] leading-none sm:text-[42px]">
                  {step === "CREDENTIALS" ? "Owner sign in." : "Verify it’s you."}
                </h2>
                <p className="mt-3 text-[13px] leading-6 text-[var(--rg-stone)]">
                  {step === "CREDENTIALS"
                    ? "Enter your staff credentials to continue."
                    : "Enter the current 6-digit code from your authenticator app."}
                </p>
              </div>

              {error ? <InlineAlert tone="danger" className="mb-5">{error}</InlineAlert> : null}

              {step === "CREDENTIALS" ? (
                <form onSubmit={submitCredentials} className="space-y-4" noValidate>
                  <Field label="Staff email" htmlFor="owner-email" required>
                    <Input
                      id="owner-email"
                      name="email"
                      type="email"
                      autoComplete="username"
                      autoCapitalize="none"
                      spellCheck={false}
                      value={email}
                      onChange={(event) => setEmail(event.target.value)}
                      placeholder="owner@royalgym.in"
                      disabled={loading}
                      autoFocus
                    />
                  </Field>
                  <Field label="Password" htmlFor="owner-password" required>
                    <div className="relative">
                      <Input
                        id="owner-password"
                        name="password"
                        type={showPassword ? "text" : "password"}
                        autoComplete="current-password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        placeholder="Enter your password"
                        className="pr-11"
                        disabled={loading}
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((visible) => !visible)}
                        aria-label={showPassword ? "Hide password" : "Show password"}
                        aria-pressed={showPassword}
                        className="absolute right-1.5 top-1/2 inline-flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-[var(--rg-radius-sm)] text-[var(--rg-stone)] transition-colors hover:text-[var(--rg-ivory)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--rg-focus)]"
                      >
                        {showPassword ? <EyeOff className="h-4 w-4" aria-hidden="true" /> : <Eye className="h-4 w-4" aria-hidden="true" />}
                      </button>
                    </div>
                  </Field>
                  <Button type="submit" size="lg" loading={loading} className="w-full">
                    <KeyRound className="h-4 w-4" aria-hidden="true" />
                    Continue securely
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </form>
              ) : (
                <form onSubmit={submitCode} className="space-y-4" noValidate>
                  {enrollment ? (
                    <div className="rounded-[var(--rg-radius-md)] border border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)] p-4">
                      <p className="text-[12px] font-semibold text-[var(--rg-ivory)]">Set up your authenticator</p>
                      <p className="mt-1 text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                        Add this key to your authenticator app. It is shown once.
                      </p>
                      <code className="mt-3 block break-all rounded bg-[var(--rg-surface-inset)] px-3 py-2 font-mono text-[12px] tracking-[0.12em] text-[var(--rg-gold)]">
                        {enrollment.secret}
                      </code>
                    </div>
                  ) : null}
                  <Field label="Authenticator code" htmlFor="owner-totp-code" hint={`Challenge expires in ${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, "0")}.`} required>
                    <Input
                      id="owner-totp-code"
                      name="one-time-code"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      pattern="[0-9]{6}"
                      maxLength={6}
                      value={code}
                      onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                      placeholder="000000"
                      disabled={loading}
                      autoFocus
                    />
                  </Field>
                  <Button type="submit" size="lg" loading={loading} className="w-full">
                    <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                    Verify and enter
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                  <button
                    type="button"
                    onClick={() => startOver()}
                    disabled={loading}
                    className="inline-flex min-h-10 items-center gap-2 text-[11px] text-[var(--rg-stone)] hover:text-[var(--rg-ivory)] disabled:cursor-not-allowed"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                    Use different credentials
                  </button>
                </form>
              )}
            </div>

            <div className="mt-6 flex items-start gap-2.5 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-3.5 py-3">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
              <p className="text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                No public registration. Contact the Super Admin to provision or reset staff access.
              </p>
            </div>
            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--rg-border)] pt-5 text-[11px] text-[var(--rg-stone-dim)]">
              <span>Access is audited.</span>
              <span>Members use the Member Portal.</span>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}

export default function OwnerLoginPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-[var(--rg-midnight)]" aria-busy="true" />}>
      <OwnerLoginInner />
    </React.Suspense>
  );
}
