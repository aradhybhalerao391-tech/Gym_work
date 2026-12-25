"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, Check, Eye, EyeOff, KeyRound, LogOut, ShieldCheck } from "lucide-react";
import { ApiError, MemberSessionPayload, apiFetch } from "@royal-gym/shared-types";
import { memberChangePasswordSchema, newMemberPasswordIssues } from "@royal-gym/validation";
import {
  BrandMark,
  Button,
  Field,
  InlineAlert,
  Input,
  Skeleton,
  useToast,
} from "@royal-gym/ui";

function safeNext(raw: string | null): string {
  return raw && raw.startsWith("/") && !raw.startsWith("//") && !raw.startsWith("/set-password") ? raw : "/";
}

const POLICY_RULES: Array<{ key: string; label: string; test: (p: string) => boolean }> = [
  { key: "length", label: "6–128 characters", test: (p) => p.length >= 6 && p.length <= 128 },
];

function SetPasswordInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { push } = useToast();
  const nextPath = safeNext(searchParams.get("next"));

  const [session, setSession] = React.useState<MemberSessionPayload | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [loadError, setLoadError] = React.useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [showPasswords, setShowPasswords] = React.useState(false);
  const [fieldErrors, setFieldErrors] = React.useState<{ current?: string; next?: string; confirm?: string; form?: string }>({});
  const [submitting, setSubmitting] = React.useState(false);
  const [signingOut, setSigningOut] = React.useState(false);

  const loadSession = React.useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await apiFetch<MemberSessionPayload>("/auth/member/session", { audience: "MEMBER" });
      setSession(data);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        router.replace(`/login?next=${encodeURIComponent("/set-password")}`);
        return;
      }
      setLoadError(err instanceof ApiError ? err.message : "Could not verify your session.");
    } finally {
      setLoading(false);
    }
  }, [router]);

  React.useEffect(() => {
    void loadSession();
  }, [loadSession]);

  const user = session?.user ?? null;
  const forced = Boolean(session?.must_change_password || user?.must_change_password);

  const policyIssues = React.useMemo(
    () =>
      newPassword
        ? newMemberPasswordIssues(newPassword, {
            username: user?.username ?? user?.email ?? null,
            fullName: user?.full_name ?? null,
          })
        : [],
    [newPassword, user?.username, user?.email, user?.full_name],
  );

  const identityRulesOk =
    Boolean(newPassword) &&
    policyIssues.every((issue) => !issue.startsWith("must not"));
  const charactersOk = POLICY_RULES.every((rule) => rule.test(newPassword));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFieldErrors({});
    const parsed = memberChangePasswordSchema.safeParse({
      current_password: currentPassword,
      new_password: newPassword,
      confirm_password: confirmPassword,
    });
    const nextErrors: { current?: string; next?: string; confirm?: string; form?: string } = {};
    if (!parsed.success) {
      for (const issue of parsed.error.issues) {
        const key = issue.path[0];
        if (key === "current_password") nextErrors.current = issue.message;
        else if (key === "new_password") nextErrors.next = issue.message;
        else if (key === "confirm_password") nextErrors.confirm = issue.message;
      }
    } else {
      if (!charactersOk || !identityRulesOk) {
        const identityIssue = policyIssues.find((i) => i.startsWith("must not"));
        nextErrors.next = identityIssue
          ? `New password ${identityIssue}.`
          : "New password does not meet all the requirements below.";
      }
      if (newPassword === currentPassword) {
        nextErrors.next = "New password must be different from your current password.";
      }
    }
    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    setSubmitting(true);
    try {
      await apiFetch<MemberSessionPayload>("/auth/member/change-password", {
        method: "POST",
        audience: "MEMBER",
        body: { current_password: currentPassword, new_password: newPassword },
      });
      // Clear sensitive input state immediately after the server confirms.
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      if (forced) {
        push("Password set. Welcome to the club.", "success");
        router.replace(nextPath);
      } else {
        push("Password updated. Other devices were signed out.", "success");
        router.replace("/profile");
      }
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.code === "INVALID_CURRENT_PASSWORD") {
          setFieldErrors({ current: err.message });
        } else if (err.code === "WEAK_PASSWORD") {
          setFieldErrors({ next: err.message });
        } else {
          setFieldErrors({ form: err.message });
        }
      } else {
        setFieldErrors({ form: "Could not update your password. Check your connection and try again." });
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleLogout = async () => {
    setSigningOut(true);
    try {
      await apiFetch("/auth/member/logout", { method: "POST", audience: "MEMBER" });
    } catch {
      // Clear locally regardless of network outcome.
    } finally {
      setSigningOut(false);
      router.replace("/login");
    }
  };

  return (
    <main id="main-content" className="relative min-h-screen bg-[var(--rg-midnight)]">
      <div className="mx-auto grid min-h-screen w-full max-w-[1360px] lg:grid-cols-12">
        {/* Editorial rail */}
        <section className="relative hidden overflow-hidden border-r border-[var(--rg-border)] bg-[#0B0C0F] p-12 lg:col-span-5 lg:flex lg:flex-col lg:justify-between">
          <div className="flex items-center justify-between">
            <BrandMark size="md" subtitle="Member Portal" />
            <span className="rg-eyebrow text-[9px] text-[var(--rg-stone-dim)]">Account security</span>
          </div>

          <div className="relative py-10">
            <div className="flex items-center gap-2.5">
              <span className="h-px w-8 bg-[var(--rg-gold)]" aria-hidden="true" />
              <p className="rg-eyebrow text-[var(--rg-gold)]">
                {forced ? "First entry" : "Private access"}
              </p>
            </div>
            <h1 className="rg-display mt-5 text-[56px] leading-[0.94] text-[var(--rg-ivory)] xl:text-[66px]">
              {forced ? (
                <>
                  Make it <span className="rg-serif-italic text-[var(--rg-gold)]">yours.</span>
                </>
              ) : (
                <>
                  Change your <span className="rg-serif-italic text-[var(--rg-gold)]">key.</span>
                </>
              )}
            </h1>
            <p className="mt-6 max-w-[42ch] text-[14px] leading-relaxed text-[var(--rg-stone)]">
              {forced
                ? "The club issued a temporary password to open your account. Replace it now with a private password only you know — it takes less than a minute."
                : "Choose a new password for your member account. All other signed-in devices will be signed out for your security."}
            </p>

            <div className="mt-9 space-y-4">
              <div className="flex items-start gap-3 border-l border-[var(--rg-border-gold)] pl-4">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                <div>
                  <p className="text-[12.5px] font-semibold text-[var(--rg-ivory)]">Argon2id protected</p>
                  <p className="mt-0.5 text-[12px] leading-relaxed text-[var(--rg-stone)]">
                    Passwords are never stored or logged in plain text.
                  </p>
                </div>
              </div>
              <div className="flex items-start gap-3 border-l border-[var(--rg-border)] pl-4">
                <KeyRound className="mt-0.5 h-4 w-4 shrink-0 text-[var(--rg-gold)]" aria-hidden="true" />
                <div>
                  <p className="text-[12.5px] font-semibold text-[var(--rg-ivory)]">Temporary password expires on use</p>
                  <p className="mt-0.5 text-[12px] leading-relaxed text-[var(--rg-stone)]">
                    Once replaced, the issued credentials stop working immediately.
                  </p>
                </div>
              </div>
            </div>
          </div>

          <p className="text-[10px] uppercase tracking-[0.2em] text-[var(--rg-stone-dim)]">
            Royal Gym · Imperial Noir
          </p>
        </section>

        {/* Form column */}
        <section className="flex items-center justify-center px-5 py-10 sm:px-10 lg:col-span-7 lg:py-14">
          <div className="w-full max-w-[460px]">
            <div className="mb-8 lg:hidden">
              <BrandMark size="md" subtitle="Member Portal" />
            </div>

            {loading ? (
              <div className="space-y-5">
                <Skeleton className="h-4 w-28" />
                <Skeleton className="h-12 w-3/4" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-12 w-full" />
              </div>
            ) : loadError ? (
              <div className="space-y-4">
                <InlineAlert tone="danger" title="Could not load your account">
                  {loadError}
                </InlineAlert>
                <Button variant="secondary" onClick={() => void loadSession()}>
                  Try again
                </Button>
              </div>
            ) : user ? (
              <>
                {forced ? (
                  <div className="mb-7 flex items-center gap-3">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-[var(--rg-border-gold)] bg-[var(--rg-gold-wash)] text-[var(--rg-gold)]">
                      <KeyRound className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div>
                      <p className="rg-eyebrow text-[9px] text-[var(--rg-gold)]">Step 2 of 2 · Secure your account</p>
                      <p className="mt-1 text-[13px] text-[var(--rg-stone)]">
                        {user.full_name}
                        {user.username ? ` · @${user.username}` : user.phone ? ` · ${user.phone}` : ""}
                      </p>
                    </div>
                  </div>
                ) : (
                  <div className="mb-7">
                    <Link
                      href="/profile"
                      className="inline-flex items-center gap-1.5 text-[12px] text-[var(--rg-stone)] transition-colors hover:text-[var(--rg-gold)]"
                    >
                      <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Back to profile</span>
                    </Link>
                  </div>
                )}

                <h2 className="rg-display text-[40px] leading-[1.02] text-[var(--rg-ivory)]">
                  {forced ? "Set your private password" : "Change password"}
                </h2>
                <p className="mt-3 text-[13px] leading-relaxed text-[var(--rg-stone)]">
                  {forced
                    ? "Enter the temporary password from the club, then choose a strong password you have not used elsewhere."
                    : "Confirm your current password, then choose a new one."}
                </p>

                {fieldErrors.form ? (
                  <div className="mt-5">
                    <InlineAlert tone="danger">{fieldErrors.form}</InlineAlert>
                  </div>
                ) : null}

                <form onSubmit={handleSubmit} className="mt-7 space-y-5" noValidate>
                  <Field
                    label={forced ? "Temporary password" : "Current password"}
                    htmlFor="current-password"
                    error={fieldErrors.current}
                    required
                  >
                    <Input
                      id="current-password"
                      name="current-password"
                      type={showPasswords ? "text" : "password"}
                      autoComplete="current-password"
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                      placeholder={forced ? "The password issued by the club" : "Your current password"}
                      disabled={submitting}
                      autoFocus
                    />
                  </Field>

                  <Field label="New password" htmlFor="new-password" error={fieldErrors.next} required>
                    <Input
                      id="new-password"
                      name="new-password"
                      type={showPasswords ? "text" : "password"}
                      autoComplete="new-password"
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      placeholder="Create a strong password"
                      disabled={submitting}
                    />
                  </Field>

                  {/* Requirements checklist */}
                  <div className="rounded-[var(--rg-radius-sm)] border border-[var(--rg-border)] bg-[var(--rg-surface-inset)] p-4">
                    <p className="rg-eyebrow mb-3 text-[8.5px] text-[var(--rg-stone-dim)]">Password requirements</p>
                    <ul className="grid gap-2 sm:grid-cols-2">
                      {POLICY_RULES.map((rule) => {
                        const ok = rule.test(newPassword);
                        return (
                          <li key={rule.key} className="flex items-center gap-2 text-[12px]">
                            <span
                              className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                                ok
                                  ? "border-[rgba(140,184,154,0.5)] bg-[rgba(140,184,154,0.14)] text-[var(--rg-success)]"
                                  : "border-[var(--rg-border-strong)] text-transparent"
                              }`}
                              aria-hidden="true"
                            >
                              <Check className="h-2.5 w-2.5" />
                            </span>
                            <span className={ok ? "text-[var(--rg-ivory)]" : "text-[var(--rg-stone)]"}>{rule.label}</span>
                          </li>
                        );
                      })}
                      <li className="flex items-center gap-2 text-[12px] sm:col-span-2">
                        <span
                          className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                            newPassword && newPassword !== currentPassword
                              ? "border-[rgba(140,184,154,0.5)] bg-[rgba(140,184,154,0.14)] text-[var(--rg-success)]"
                              : "border-[var(--rg-border-strong)] text-transparent"
                          }`}
                          aria-hidden="true"
                        >
                          <Check className="h-2.5 w-2.5" />
                        </span>
                        <span className={newPassword && newPassword !== currentPassword ? "text-[var(--rg-ivory)]" : "text-[var(--rg-stone)]"}>
                          Different from your current password
                        </span>
                      </li>
                    </ul>
                    <button
                      type="button"
                      onClick={() => setShowPasswords((v) => !v)}
                      className="mt-3 inline-flex cursor-pointer items-center gap-1.5 text-[11.5px] text-[var(--rg-stone)] transition-colors hover:text-[var(--rg-ivory)]"
                    >
                      {showPasswords ? <EyeOff className="h-3.5 w-3.5" aria-hidden="true" /> : <Eye className="h-3.5 w-3.5" aria-hidden="true" />}
                      <span>{showPasswords ? "Hide passwords" : "Show passwords"}</span>
                    </button>
                  </div>

                  <Field label="Confirm new password" htmlFor="confirm-password" error={fieldErrors.confirm} required>
                    <Input
                      id="confirm-password"
                      name="confirm-password"
                      type={showPasswords ? "text" : "password"}
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Re-enter your new password"
                      disabled={submitting}
                    />
                  </Field>

                  <Button type="submit" size="lg" loading={submitting} className="w-full">
                    {forced ? "Set password and enter the club" : "Update password"}
                  </Button>
                </form>

                <div className="mt-8 flex items-center justify-between border-t border-[var(--rg-border)] pt-5">
                  <span className="text-[11.5px] text-[var(--rg-stone-dim)]">
                    Signed in as {user.full_name}
                  </span>
                  <Button size="sm" variant="quiet" loading={signingOut} onClick={() => void handleLogout()}>
                    <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Sign out</span>
                  </Button>
                </div>
              </>
            ) : null}
          </div>
        </section>
      </div>
    </main>
  );
}

export default function SetPasswordPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-[var(--rg-midnight)]" />}>
      <SetPasswordInner />
    </React.Suspense>
  );
}
