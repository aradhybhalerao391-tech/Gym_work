"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, Eye, EyeOff, ShieldCheck } from "lucide-react";
import { ApiError, AuthUser, MemberSessionPayload, apiFetch } from "@royal-gym/shared-types";
import { memberLoginSchema } from "@royal-gym/validation";
import { BrandMark, Button, Field, InlineAlert, Input } from "@royal-gym/ui";

type SignInMode = "PASSWORD" | "MOBILE_CODE";
type OtpRequestResponse = {
  message: string;
  resend_after: number;
  expires_in: number;
  dev_notice?: string;
};
type OtpVerifyResponse = {
  user: AuthUser;
  must_change_password?: boolean;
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

function MemberLoginInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = safeNext(searchParams.get("next"));

  const [mode, setMode] = React.useState<SignInMode>("PASSWORD");
  const [identifier, setIdentifier] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [phone, setPhone] = React.useState("");
  const [fullName, setFullName] = React.useState("");
  const [profileRequired, setProfileRequired] = React.useState(false);
  const [otpStep, setOtpStep] = React.useState<"PHONE" | "CODE">("PHONE");
  const [code, setCode] = React.useState("");
  const [resendAfter, setResendAfter] = React.useState(0);
  const [otpNotice, setOtpNotice] = React.useState<string | null>(null);
  const [errorMessage, setErrorMessage] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);

  React.useEffect(() => {
    if (resendAfter <= 0) return;
    const timer = window.setInterval(() => setResendAfter((seconds) => Math.max(seconds - 1, 0)), 1000);
    return () => window.clearInterval(timer);
  }, [resendAfter]);

  const continueToMemberApp = (session: MemberSessionPayload | OtpVerifyResponse) => {
    const mustChangePassword = Boolean(session.must_change_password || session.user.must_change_password);
    router.replace(
      mustChangePassword
        ? `/set-password?next=${encodeURIComponent(nextPath)}`
        : nextPath,
    );
  };

  const submitPassword = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);
    const parsed = memberLoginSchema.safeParse({ identifier, password });
    if (!parsed.success) {
      setErrorMessage(parsed.error.issues[0]?.message ?? "Enter your username, email or mobile number and password.");
      return;
    }

    setSubmitting(true);
    try {
      const session = await apiFetch<MemberSessionPayload>("/auth/member/login", {
        method: "POST",
        audience: "MEMBER",
        body: parsed.data,
      });
      setPassword("");
      continueToMemberApp(session);
    } catch (error) {
      setErrorMessage(errorText(error, "Could not reach the sign-in service. Check your connection and try again."));
    } finally {
      setSubmitting(false);
    }
  };

  const requestCode = async (event?: React.FormEvent<HTMLFormElement>) => {
    event?.preventDefault();
    setErrorMessage(null);
    setOtpNotice(null);
    const digits = phone.replace(/\D/g, "");
    if (digits.length < 10 || digits.length > 14) {
      setErrorMessage("Enter a valid Indian mobile number.");
      return;
    }
    if (profileRequired && fullName.trim().length < 2) {
      setErrorMessage("Enter your full name to create your member account.");
      return;
    }

    setSubmitting(true);
    try {
      const response = await apiFetch<OtpRequestResponse>("/auth/member/otp/request", {
        method: "POST",
        audience: "MEMBER",
        body: {
          phone,
          ...(fullName.trim() ? { full_name: fullName.trim() } : {}),
        },
      });
      setOtpStep("CODE");
      setCode("");
      setResendAfter(response.resend_after);
      setOtpNotice(response.dev_notice ?? response.message);
    } catch (error) {
      setErrorMessage(errorText(error, "Could not request a sign-in code. Check your connection and try again."));
    } finally {
      setSubmitting(false);
    }
  };

  const verifyCode = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);
    if (!/^\d{6}$/.test(code)) {
      setErrorMessage("Enter the 6-digit code.");
      return;
    }

    setSubmitting(true);
    try {
      const session = await apiFetch<OtpVerifyResponse>("/auth/member/otp/verify", {
        method: "POST",
        audience: "MEMBER",
        body: { phone, code },
      });
      continueToMemberApp(session);
    } catch (error) {
      if (error instanceof ApiError && error.code === "PROFILE_REQUIRED") {
        setProfileRequired(true);
        setOtpStep("PHONE");
        setCode("");
        setErrorMessage("Add your name, then request a new code to finish creating your account.");
      } else if (error instanceof ApiError && error.code === "PASSWORD_CHANGE_REQUIRED") {
        setMode("PASSWORD");
        setOtpStep("PHONE");
        setErrorMessage("Use your club-issued username and temporary password to continue.");
      } else {
        setCode("");
        setErrorMessage(errorText(error, "Could not verify the code. Check your connection and try again."));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const changeMode = (nextMode: SignInMode) => {
    setMode(nextMode);
    setErrorMessage(null);
    setOtpNotice(null);
    setOtpStep("PHONE");
    setCode("");
  };

  return (
    <main id="main-content" className="relative min-h-screen overflow-hidden bg-[var(--rg-midnight)] text-[var(--rg-ivory)]">
      <div className="pointer-events-none absolute inset-0" aria-hidden="true">
        <div className="absolute -left-48 top-[-12rem] h-[34rem] w-[34rem] rounded-full bg-[radial-gradient(circle,rgba(229,185,79,0.12),transparent_68%)]" />
        <div className="absolute bottom-[-20rem] right-[-10rem] h-[42rem] w-[42rem] rounded-full bg-[radial-gradient(circle,rgba(229,185,79,0.07),transparent_70%)]" />
      </div>

      <div className="relative mx-auto grid min-h-screen w-full max-w-[1440px] lg:grid-cols-12">
        <section className="flex flex-col justify-between border-b border-[var(--rg-border)] px-6 py-6 sm:px-10 lg:col-span-6 lg:border-b-0 lg:border-r lg:px-12 lg:py-10 xl:col-span-7">
          <header className="flex items-center justify-between gap-4">
            <BrandMark size="md" subtitle="Member Portal" />
            <span className="rg-eyebrow hidden text-[9px] text-[var(--rg-stone)] sm:block">Est. Discipline</span>
          </header>

          <div className="py-12 lg:py-20">
            <div className="flex items-center gap-2.5">
              <span className="h-px w-8 bg-[var(--rg-gold)]" aria-hidden="true" />
              <p className="rg-eyebrow text-[var(--rg-gold)]">The house of strength</p>
            </div>
            <h1 className="rg-display mt-6 max-w-[11ch] text-[52px] leading-[0.96] sm:text-[68px] xl:text-[82px]">
              Your work.
              <br />
              <span className="rg-serif-italic text-[var(--rg-gold)]">Your place.</span>
            </h1>
            <p className="mt-7 max-w-[44ch] text-[14px] leading-7 text-[var(--rg-stone)] sm:text-[15px]">
              A private member space for your membership, verified visits, training and progress — all in one place.
            </p>
            <div className="mt-10 flex items-center gap-3 text-[11px] uppercase tracking-[0.18em] text-[var(--rg-stone-dim)]">
              <span className="h-px w-8 bg-[var(--rg-border-strong)]" aria-hidden="true" />
              One club. One standard.
            </div>
          </div>

          <footer className="flex items-center justify-between gap-4 border-t border-[var(--rg-border)] pt-5 text-[10px] uppercase tracking-[0.16em] text-[var(--rg-stone-dim)]">
            <span>Imperial Noir · Member Access</span>
            <span>Asia / Kolkata</span>
          </footer>
        </section>

        <section className="flex items-center justify-center px-5 py-12 sm:px-10 lg:col-span-6 lg:px-12 xl:col-span-5">
          <div className="w-full max-w-[440px]">
            <div className="mb-7 lg:hidden">
              <BrandMark size="md" subtitle="Member Portal" />
            </div>
            <div className="mb-5 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-[var(--rg-gold)]">
              <span className="h-px w-6 bg-[var(--rg-gold)]" aria-hidden="true" />
              Members only
            </div>
            <div className="rounded-[var(--rg-radius-lg)] border border-[var(--rg-border-strong)] bg-[var(--rg-surface-raised)] p-5 shadow-[0_24px_64px_rgba(0,0,0,0.32)] sm:p-8">
              <div className="mb-7">
                <h2 className="rg-display text-[38px] leading-none sm:text-[42px]">Welcome back.</h2>
                <p className="mt-3 text-[13px] leading-6 text-[var(--rg-stone)]">
                  Sign in to your member account.
                </p>
              </div>

              <div className="mb-6 grid grid-cols-2 border-b border-[var(--rg-border)]" role="group" aria-label="Member sign-in method">
                <button
                  type="button"
                  aria-pressed={mode === "PASSWORD"}
                  onClick={() => changeMode("PASSWORD")}
                  className={`min-h-11 border-b-2 px-2 text-[12px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--rg-focus)] ${
                    mode === "PASSWORD"
                      ? "border-[var(--rg-gold)] text-[var(--rg-ivory)]"
                      : "border-transparent text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]"
                  }`}
                >
                  Username &amp; password
                </button>
                <button
                  type="button"
                  aria-pressed={mode === "MOBILE_CODE"}
                  onClick={() => changeMode("MOBILE_CODE")}
                  className={`min-h-11 border-b-2 px-2 text-[12px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--rg-focus)] ${
                    mode === "MOBILE_CODE"
                      ? "border-[var(--rg-gold)] text-[var(--rg-ivory)]"
                      : "border-transparent text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]"
                  }`}
                >
                  Mobile code
                </button>
              </div>

              {errorMessage ? (
                <InlineAlert tone="danger" className="mb-5">
                  {errorMessage}
                </InlineAlert>
              ) : null}

              {mode === "PASSWORD" ? (
                <form onSubmit={submitPassword} className="space-y-4" noValidate>
                  <Field label="Username, email or mobile" htmlFor="member-identifier" required>
                    <Input
                      id="member-identifier"
                      name="username"
                      autoComplete="username"
                      autoCapitalize="none"
                      spellCheck={false}
                      value={identifier}
                      onChange={(event) => setIdentifier(event.target.value)}
                      placeholder="Your club username or email"
                      disabled={submitting}
                      autoFocus
                    />
                  </Field>
                  <Field label="Password" htmlFor="member-password" required>
                    <div className="relative">
                      <Input
                        id="member-password"
                        name="password"
                        type={showPassword ? "text" : "password"}
                        autoComplete="current-password"
                        value={password}
                        onChange={(event) => setPassword(event.target.value)}
                        placeholder="Enter your password"
                        className="pr-11"
                        disabled={submitting}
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
                  <Button type="submit" size="lg" loading={submitting} className="mt-2 w-full">
                    Sign in to the club
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                  <div className="flex items-start gap-2.5 rounded-[var(--rg-radius-md)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] px-3.5 py-3">
                    <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                    <p className="text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                      First sign-in? Use the one-time password provided by the club desk. You will be asked to set a personal password.
                    </p>
                  </div>
                </form>
              ) : otpStep === "PHONE" ? (
                <form onSubmit={requestCode} className="space-y-4" noValidate>
                  {profileRequired ? (
                    <Field label="Full name" htmlFor="member-full-name" required>
                      <Input
                        id="member-full-name"
                        autoComplete="name"
                        value={fullName}
                        onChange={(event) => setFullName(event.target.value)}
                        placeholder="As registered at the club"
                        disabled={submitting}
                        autoFocus
                      />
                    </Field>
                  ) : null}
                  <Field label="Mobile number" htmlFor="member-phone" hint="Use the 10-digit number registered with the club." required>
                    <Input
                      id="member-phone"
                      type="tel"
                      inputMode="tel"
                      autoComplete="tel-national"
                      value={phone}
                      onChange={(event) => setPhone(event.target.value)}
                      placeholder="98765 43210"
                      disabled={submitting}
                      autoFocus={!profileRequired}
                    />
                  </Field>
                  <Button type="submit" size="lg" loading={submitting} className="w-full">
                    Send sign-in code
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                  <p className="text-[11.5px] leading-relaxed text-[var(--rg-stone)]">
                    If this number can receive messages, a one-time code will be sent. Club-issued temporary passwords must be used on the password tab.
                  </p>
                </form>
              ) : (
                <form onSubmit={verifyCode} className="space-y-4" noValidate>
                  <div className="mb-5 border-l-2 border-[var(--rg-gold)] pl-3">
                    <p className="text-[12px] font-semibold text-[var(--rg-ivory)]">Check your messages</p>
                    <p className="mt-1 text-[11.5px] text-[var(--rg-stone)]">Enter the 6-digit code for {phone}.</p>
                  </div>
                  {otpNotice ? <InlineAlert tone="info" className="mb-4">{otpNotice}</InlineAlert> : null}
                  <Field label="6-digit code" htmlFor="member-otp-code" required>
                    <Input
                      id="member-otp-code"
                      name="one-time-code"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      pattern="[0-9]{6}"
                      maxLength={6}
                      value={code}
                      onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                      placeholder="••••••"
                      disabled={submitting}
                      autoFocus
                    />
                  </Field>
                  <Button type="submit" size="lg" loading={submitting} className="w-full">
                    Verify and enter
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Button>
                  <div className="flex items-center justify-between gap-3 text-[11px]">
                    <button
                      type="button"
                      onClick={() => void requestCode()}
                      disabled={submitting || resendAfter > 0}
                      className="min-h-10 text-[var(--rg-gold)] underline-offset-4 hover:underline disabled:cursor-not-allowed disabled:text-[var(--rg-stone-dim)]"
                    >
                      {resendAfter > 0 ? `Resend in ${resendAfter}s` : "Send a new code"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setOtpStep("PHONE");
                        setCode("");
                        setErrorMessage(null);
                      }}
                      className="inline-flex min-h-10 items-center gap-1 text-[var(--rg-stone)] hover:text-[var(--rg-ivory)]"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                      Change number
                    </button>
                  </div>
                </form>
              )}
            </div>

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 text-[11px] text-[var(--rg-stone-dim)]">
              <span>Need access? Ask the club desk.</span>
              <span>Staff use the Command Center.</span>
            </div>
          </div>
        </section>
      </div>
    </main>
  );
}

export default function MemberLoginPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-[var(--rg-midnight)]" aria-busy="true" />}>
      <MemberLoginInner />
    </React.Suspense>
  );
}
