export * from "./openapi";

export type Audience = "MEMBER" | "OWNER";

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;
  requestId: string;
  retryAfter?: number;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    details?: unknown;
    requestId: string;
    retryAfter?: number;
  }) {
    super(params.message);
    this.name = "ApiError";
    this.status = params.status;
    this.code = params.code;
    this.details = params.details;
    this.requestId = params.requestId;
    this.retryAfter = params.retryAfter;
  }
}

export function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|; )${escaped}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

export interface ApiFetchOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  audience?: Audience;
  idempotencyKey?: string;
  timeoutMs?: number;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: ApiFetchOptions = {},
): Promise<T> {
  const { body, audience = "MEMBER", idempotencyKey, timeoutMs = 5000, headers: initHeaders, method = "GET", signal: externalSignal, ...rest } = options;
  const headers = new Headers(initHeaders);

  const isFormOrBinary =
    typeof Blob !== "undefined" && (body instanceof Blob || body instanceof ArrayBuffer || body instanceof FormData);

  if (body !== undefined && !isFormOrBinary && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const upperMethod = method.toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(upperMethod)) {
    const csrfCookieName = audience === "OWNER" ? "rg_owner_csrf" : "rg_member_csrf";
    const csrf = readCookie(csrfCookieName);
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
    if (idempotencyKey && !headers.has("Idempotency-Key")) {
      headers.set("Idempotency-Key", idempotencyKey);
    }
  }

  const url = path.startsWith("/api/v1") || path.startsWith("http") ? path : `/api/v1${path.startsWith("/") ? path : `/${path}`}`;

  const controller = new AbortController();
  let timedOut = false;
  const timeoutId =
    timeoutMs > 0
      ? globalThis.setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, timeoutMs)
      : undefined;

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  let response: Response;
  let text = "";
  try {
    response = await fetch(url, {
      ...rest,
      method: upperMethod,
      headers,
      credentials: "include",
      signal: controller.signal,
      body: body === undefined ? undefined : isFormOrBinary ? (body as BodyInit) : JSON.stringify(body),
    });
    if (response.status !== 204) {
      text = await response.text();
    }
  } catch (err) {
    if (timedOut) {
      throw new ApiError({
        status: 504,
        code: "REQUEST_TIMEOUT",
        message: "The server took too long to respond. Please check if the backend is running and try again.",
        requestId: "-",
      });
    }
    if (externalSignal?.aborted) throw err;
    throw new ApiError({
      status: 0,
      code: "NETWORK_ERROR",
      message: "Unable to reach the server. Check your connection and try again.",
      requestId: "-",
    });
  } finally {
    if (timeoutId !== undefined) globalThis.clearTimeout(timeoutId);
    if (externalSignal) externalSignal.removeEventListener("abort", onExternalAbort);
  }

  const requestId = response.headers.get("X-Request-Id") ?? "-";
  const retryHeader = response.headers.get("Retry-After");
  const retryAfter = retryHeader ? Number.parseInt(retryHeader, 10) : undefined;

  if (response.status === 204) {
    return undefined as T;
  }

  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    const errObj =
      parsed && typeof parsed === "object" && "error" in parsed
        ? (parsed as { error: { code?: string; message?: string; details?: unknown; request_id?: string } }).error
        : null;
    if (
      audience === "MEMBER" &&
      errObj?.code === "PASSWORD_CHANGE_REQUIRED" &&
      typeof window !== "undefined" &&
      !window.location.pathname.startsWith("/set-password") &&
      !path.includes("/auth/member/change-password")
    ) {
      window.location.replace("/set-password");
    }
    throw new ApiError({
      status: response.status,
      code: errObj?.code ?? `HTTP_${response.status}`,
      message:
        errObj?.message ??
        (response.status >= 500
          ? "The service is temporarily unavailable. Please try again shortly."
          : "The request could not be completed. Check the submitted information and try again."),
      details: errObj?.details,
      requestId: errObj?.request_id ?? requestId,
      retryAfter: Number.isFinite(retryAfter) ? retryAfter : undefined,
    });
  }

  return parsed as T;
}

export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `rg-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function formatInr(amount: string | number | null | undefined, decimals = 2): string {
  if (amount === null || amount === undefined || amount === "") return "₹0.00";
  const num = typeof amount === "number" ? amount : Number.parseFloat(amount);
  if (!Number.isFinite(num)) return `₹${String(amount)}`;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(num);
}

export function formatIstDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = iso.length === 10 ? new Date(`${iso}T00:00:00+05:30`) : new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(d);
}

export function formatIstDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
    }).format(d) + " IST"
  );
}

export function formatIstTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return (
    new Intl.DateTimeFormat("en-IN", {
      timeZone: "Asia/Kolkata",
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
    }).format(d) + " IST"
  );
}

// Common domain response interfaces aligned with backend serializers

export interface AuthUser {
  id: string;
  role: "MEMBER" | "TRAINER" | "OWNER" | "SUPER_ADMIN";
  full_name: string;
  phone: string | null;
  email: string | null;
  username?: string | null;
  must_change_password?: boolean;
  created_at: string | null;
}

export interface MemberCredentials {
  username: string;
  temporary_password: string;
}

export interface MemberSessionPayload {
  user: AuthUser;
  must_change_password: boolean;
  expires_at?: string | null;
  session_id?: string;
  audience?: string;
}

export interface OwnerMemberSummary {
  id: string;
  full_name: string;
  phone: string;
  email: string | null;
  username?: string | null;
  must_change_password?: boolean;
  status: string;
  joined_at: string | null;
  effective_status: string;
  membership?: MembershipRecord | null;
  scheduled?: MembershipRecord | null;
}

export interface OwnerMemberAccount {
  username: string | null;
  must_change_password: boolean;
  has_password: boolean;
  password_changed_at: string | null;
  active_sessions: number;
}

export interface PlanSummary {
  id: string;
  code: string;
  name: string;
  price: string;
  price_inr?: string;
  duration_days: number;
  active: boolean;
  sort_order: number;
  description?: string;
}

export interface MembershipRecord {
  id: string;
  member_user_id: string;
  plan_id: string;
  plan_code: string;
  plan_name: string;
  price: string;
  duration_days: number;
  starts_on: string;
  ends_on: string;
  status: "SCHEDULED" | "ACTIVE" | "SUSPENDED" | "EXPIRED" | "CANCELLED";
  effective_status?: string;
  source: string;
  days_remaining: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface PaymentRecord {
  id: string;
  member_user_id: string;
  purpose: string;
  provider: string;
  status: "CREATED" | "PENDING" | "CAPTURED" | "FAILED" | "REFUNDED" | "PARTIALLY_REFUNDED";
  amount: string;
  refunded_amount: string;
  refundable_amount: string;
  currency: string;
  membership_id: string | null;
  plan_id: string | null;
  plan_code: string | null;
  plan_name: string | null;
  plan_duration_days: number | null;
  provider_order_id: string | null;
  provider_payment_id: string | null;
  method: string | null;
  signature_verified: boolean;
  simulated: boolean;
  notes: string | null;
  created_at: string | null;
  captured_at: string | null;
  failed_at: string | null;
  member?: { id: string; full_name: string; phone: string | null };
}

export interface AttendanceRecord {
  id: string;
  member_user_id: string;
  business_date: string;
  status: "VERIFIED" | "SELF_REPORTED" | "PENDING" | "REJECTED";
  method: "QR" | "MANUAL" | "SELF_REPORT";
  checked_in_at: string;
  verified: boolean;
  notes: string | null;
  created_at: string | null;
  member?: { id: string; full_name: string; phone: string | null };
}
