"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { ApiError, AuthUser, MemberSessionPayload, apiFetch } from "@royal-gym/shared-types";

export interface MemberSessionState {
  loading: boolean;
  user: AuthUser | null;
  mustChangePassword: boolean;
  error: ApiError | null;
  refresh: () => Promise<void>;
}

export function useMemberSession({ redirectIfUnauthenticated = true } = {}): MemberSessionState {
  const router = useRouter();
  const pathname = usePathname();
  const pathnameRef = React.useRef(pathname);
  pathnameRef.current = pathname;

  const [loading, setLoading] = React.useState(true);
  const [user, setUser] = React.useState<AuthUser | null>(null);
  const [mustChangePassword, setMustChangePassword] = React.useState(false);
  const [error, setError] = React.useState<ApiError | null>(null);

  const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    let settled = false;
    const hardTimeout = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      setUser(null);
      setMustChangePassword(false);
      setError(
        new ApiError({
          status: 504,
          code: "SESSION_TIMEOUT",
          message: "Session check timed out. The Royal Gym server may be offline or unreachable.",
          requestId: "-",
        }),
      );
      setLoading(false);
    }, 5000);
    try {
      const data = await apiFetch<MemberSessionPayload>("/auth/member/session", {
        audience: "MEMBER",
        timeoutMs: 5000,
      });
      if (settled) return;
      settled = true;
      setUser(data.user);
      setMustChangePassword(Boolean(data.must_change_password));
    } catch (err) {
      if (settled) return;
      settled = true;
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setUser(null);
        setMustChangePassword(false);
        const current = pathnameRef.current;
        if (redirectIfUnauthenticated && current !== "/login" && !current.startsWith("/set-password")) {
          const next = current && current !== "/" ? `?next=${encodeURIComponent(current)}` : "";
          router.replace(`/login${next}`);
        }
      } else if (err instanceof ApiError) {
        setUser(null);
        setError(
          err.status >= 500
            ? new ApiError({
                status: err.status,
                code: err.code,
                message: "The server could not verify your session. Try again later or sign in again.",
                requestId: err.requestId,
              })
            : err,
        );
      } else {
        setUser(null);
        setError(
          new ApiError({
            status: 0,
            code: "NETWORK_ERROR",
            message: "Unable to reach the Royal Gym server.",
            requestId: "-",
          }),
        );
      }
    } finally {
      window.clearTimeout(hardTimeout);
      setLoading(false);
    }
  }, [redirectIfUnauthenticated, router]);

  React.useEffect(() => {
    void load();
  }, [load]);

  return { loading, user, mustChangePassword, error, refresh: load };
}
