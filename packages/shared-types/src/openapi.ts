/* eslint-disable */
// Auto-generated from FastAPI OpenAPI schema by scripts/generate_shared_types.py.
// Do not edit manually.

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: unknown;
    request_id: string;
  };
}

export type ApiPath =
  | "/api/v1/auth/member/logout"
  | "/api/v1/auth/member/otp/request"
  | "/api/v1/auth/member/otp/verify"
  | "/api/v1/auth/member/session"
  | "/api/v1/auth/member/sessions"
  | "/api/v1/auth/member/sessions/{session_id}"
  | "/api/v1/auth/owner/login"
  | "/api/v1/auth/owner/login/totp"
  | "/api/v1/auth/owner/logout"
  | "/api/v1/auth/owner/reauth"
  | "/api/v1/auth/owner/session"
  | "/api/v1/files/private/{file_id}"
  | "/api/v1/files/public/{key}"
  | "/api/v1/files/upload-intents"
  | "/api/v1/files/{file_id}"
  | "/api/v1/files/{file_id}/abort"
  | "/api/v1/files/{file_id}/complete"
  | "/api/v1/files/{file_id}/content"
  | "/api/v1/files/{file_id}/url"
  | "/api/v1/health/live"
  | "/api/v1/health/ready"
  | "/api/v1/me/activity"
  | "/api/v1/me/announcements"
  | "/api/v1/me/assistant/conversations"
  | "/api/v1/me/assistant/conversations/{conversation_id}"
  | "/api/v1/me/assistant/conversations/{conversation_id}/messages"
  | "/api/v1/me/attendance"
  | "/api/v1/me/attendance/calendar"
  | "/api/v1/me/attendance/qr-checkin"
  | "/api/v1/me/attendance/recent"
  | "/api/v1/me/attendance/self-report"
  | "/api/v1/me/attendance/streak"
  | "/api/v1/me/attendance/today"
  | "/api/v1/me/attendance/{attendance_id}/dispute"
  | "/api/v1/me/dashboard"
  | "/api/v1/me/data-requests"
  | "/api/v1/me/devices"
  | "/api/v1/me/devices/{device_id}"
  | "/api/v1/me/exercises"
  | "/api/v1/me/leaderboard"
  | "/api/v1/me/membership"
  | "/api/v1/me/membership/{membership_id}/events"
  | "/api/v1/me/merchandise/orders"
  | "/api/v1/me/merchandise/orders/{order_id}"
  | "/api/v1/me/merchandise/orders/{order_id}/cancel"
  | "/api/v1/me/merchandise/orders/{order_id}/confirm-pickup"
  | "/api/v1/me/notification-preferences"
  | "/api/v1/me/notifications"
  | "/api/v1/me/notifications/read-all"
  | "/api/v1/me/notifications/{notification_id}/read"
  | "/api/v1/me/payments"
  | "/api/v1/me/payments/orders"
  | "/api/v1/me/payments/verify"
  | "/api/v1/me/payments/{payment_id}"
  | "/api/v1/me/payments/{payment_id}/receipt"
  | "/api/v1/me/payments/{payment_id}/simulate"
  | "/api/v1/me/profile"
  | "/api/v1/me/profile/photo/{file_id}"
  | "/api/v1/me/profile/preferences"
  | "/api/v1/me/progress"
  | "/api/v1/me/progress/photos"
  | "/api/v1/me/progress/photos/{photo_id}"
  | "/api/v1/me/progress/photos/{photo_id}/url"
  | "/api/v1/me/progress/{entry_id}"
  | "/api/v1/me/quotes/today"
  | "/api/v1/me/reports"
  | "/api/v1/me/reports/{report_id}"
  | "/api/v1/me/reports/{report_id}/close"
  | "/api/v1/me/sessions/revoke-all"
  | "/api/v1/me/sessions/{session_id}"
  | "/api/v1/me/workouts/sessions"
  | "/api/v1/me/workouts/sessions/{session_id}/complete"
  | "/api/v1/me/workouts/sessions/{session_id}/miss"
  | "/api/v1/me/workouts/splits"
  | "/api/v1/me/workouts/splits/generate"
  | "/api/v1/me/workouts/splits/{split_id}"
  | "/api/v1/owner/alerts"
  | "/api/v1/owner/alerts/estimate"
  | "/api/v1/owner/alerts/{alert_id}"
  | "/api/v1/owner/alerts/{alert_id}/cancel"
  | "/api/v1/owner/alerts/{alert_id}/retry-failed"
  | "/api/v1/owner/analytics/attendance"
  | "/api/v1/owner/analytics/members"
  | "/api/v1/owner/analytics/merchandise"
  | "/api/v1/owner/analytics/overview"
  | "/api/v1/owner/analytics/reports"
  | "/api/v1/owner/analytics/revenue"
  | "/api/v1/owner/announcements"
  | "/api/v1/owner/announcements/{announcement_id}"
  | "/api/v1/owner/attendance"
  | "/api/v1/owner/attendance/disputes"
  | "/api/v1/owner/attendance/disputes/{dispute_id}"
  | "/api/v1/owner/attendance/disputes/{dispute_id}/resolve"
  | "/api/v1/owner/attendance/export.csv"
  | "/api/v1/owner/attendance/today"
  | "/api/v1/owner/attendance/{attendance_id}/reject"
  | "/api/v1/owner/attendance/{attendance_id}/verify"
  | "/api/v1/owner/audit-logs"
  | "/api/v1/owner/dashboard/summary"
  | "/api/v1/owner/data-requests"
  | "/api/v1/owner/data-requests/{data_request_id}"
  | "/api/v1/owner/forecast"
  | "/api/v1/owner/forecast/actuals"
  | "/api/v1/owner/forecast/models"
  | "/api/v1/owner/forecast/train"
  | "/api/v1/owner/knowledge"
  | "/api/v1/owner/knowledge/{article_id}"
  | "/api/v1/owner/members"
  | "/api/v1/owner/members/{member_id}"
  | "/api/v1/owner/members/{member_id}/attendance"
  | "/api/v1/owner/members/{member_id}/membership/activate-from-payment"
  | "/api/v1/owner/members/{member_id}/membership/cancel"
  | "/api/v1/owner/members/{member_id}/membership/extend"
  | "/api/v1/owner/members/{member_id}/membership/resume"
  | "/api/v1/owner/members/{member_id}/membership/suspend"
  | "/api/v1/owner/members/{member_id}/memberships"
  | "/api/v1/owner/members/{member_id}/notifications"
  | "/api/v1/owner/members/{member_id}/payments"
  | "/api/v1/owner/members/{member_id}/payments/offline"
  | "/api/v1/owner/members/{member_id}/progress"
  | "/api/v1/owner/members/{member_id}/progress/photos/{photo_id}/url"
  | "/api/v1/owner/members/{member_id}/reports"
  | "/api/v1/owner/merchandise/orders"
  | "/api/v1/owner/merchandise/orders/{order_id}"
  | "/api/v1/owner/merchandise/orders/{order_id}/record-payment"
  | "/api/v1/owner/merchandise/products"
  | "/api/v1/owner/merchandise/products/{product_id}"
  | "/api/v1/owner/merchandise/products/{product_id}/images"
  | "/api/v1/owner/merchandise/products/{product_id}/model"
  | "/api/v1/owner/merchandise/products/{product_id}/model/review"
  | "/api/v1/owner/merchandise/products/{product_id}/variants"
  | "/api/v1/owner/merchandise/stock-movements"
  | "/api/v1/owner/merchandise/variants/{variant_id}"
  | "/api/v1/owner/merchandise/variants/{variant_id}/stock"
  | "/api/v1/owner/payments"
  | "/api/v1/owner/payments/{payment_id}"
  | "/api/v1/owner/payments/{payment_id}/reconcile"
  | "/api/v1/owner/payments/{payment_id}/refund"
  | "/api/v1/owner/plans"
  | "/api/v1/owner/plans/{plan_id}"
  | "/api/v1/owner/qr-tokens"
  | "/api/v1/owner/qr-tokens/active"
  | "/api/v1/owner/quotes"
  | "/api/v1/owner/quotes/{quote_id}"
  | "/api/v1/owner/quotes/{quote_id}/publish"
  | "/api/v1/owner/reconciliation"
  | "/api/v1/owner/reports"
  | "/api/v1/owner/reports/stats"
  | "/api/v1/owner/reports/{report_id}"
  | "/api/v1/owner/settings"
  | "/api/v1/owner/users"
  | "/api/v1/owner/users/{user_id}"
  | "/api/v1/owner/users/{user_id}/reset-password"
  | "/api/v1/public/announcements"
  | "/api/v1/public/brand"
  | "/api/v1/public/merchandise/products"
  | "/api/v1/public/merchandise/products/{slug}"
  | "/api/v1/public/plans"
  | "/api/v1/public/quotes/today"
  | "/api/v1/webhooks/razorpay"
  | "/api/v1/webhooks/whatsapp";

export interface ActivatePaymentBody {
  "payment_id": string;
  "reason": string;
}

export interface AlertBody {
  "severity": "INFO" | "WARNING" | "CRITICAL";
  "title": string;
  "message": string;
  "audience"?: "ALL_MEMBERS" | "ACTIVE_MEMBERS";
  "channels": Array<"IN_APP" | "PUSH" | "WHATSAPP">;
}

export interface AnnouncementBody {
  "title": string;
  "body": string;
  "audience"?: string;
  "published_at"?: string | null;
  "expires_at"?: string | null;
}

export interface AnnouncementPatch {
  "title"?: string | null;
  "body"?: string | null;
  "audience"?: string | null;
  "active"?: boolean | null;
  "expires_at"?: string | null;
}

export interface AttendanceNoteBody {
  "note"?: string | null;
  "reason"?: string | null;
}

export interface CancelAlertBody {
  "reason": string;
}

export interface CheckinBody {
  "code": string;
}

export interface CloseBody {
  "reason"?: string | null;
}

export interface CompleteBody {
  "notes"?: string | null;
}

export interface ConversationBody {
  "title"?: string | null;
}

export interface CreateOrderBody {
  "plan_code": string;
}

export interface CustomDay {
  "weekday": number;
  "focus": string;
  "exercises"?: Array<CustomExercise>;
}

export interface CustomExercise {
  "exercise_id"?: string | null;
  "exercise_name"?: string | null;
  "sets"?: number;
  "reps"?: string;
}

export interface CustomSplitBody {
  "name": string;
  "days": Array<CustomDay>;
}

export interface DataRequestBody {
  "type": "ACCESS" | "CORRECTION" | "ERASURE";
  "details"?: string | null;
}

export interface DataRequestPatch {
  "status": "IN_PROGRESS" | "COMPLETED" | "REJECTED";
  "resolution_notes": string;
}

export interface DeviceBody {
  "token": string;
  "platform"?: string;
}

export interface DisputeBody {
  "reason": string;
}

export interface DisputeResolveBody {
  "status": "RESOLVED" | "REJECTED";
  "note": string;
}

export interface EntryBody {
  "entry_date"?: string | null;
  "recorded_on"?: string | null;
  "weight_kg"?: number | null;
  "body_fat_pct"?: number | null;
  "chest_cm"?: number | null;
  "waist_cm"?: number | null;
  "hips_cm"?: number | null;
  "arms_cm"?: number | null;
  "notes"?: string | null;
}

export interface ExtendBody {
  "days": number;
  "reason": string;
  "membership_id"?: string | null;
}

export interface GenerateBody {
  "available_days": Array<number>;
  "days_per_week"?: number | null;
  "avoid_consecutive_muscles"?: boolean;
}

export interface HTTPValidationError {
  "detail"?: Array<ValidationError>;
}

export interface ImageBody {
  "file_id": string;
  "alt_text"?: string;
  "sort_order"?: number | null;
  "is_primary"?: boolean;
}

export interface KnowledgeBody {
  "slug": string;
  "title": string;
  "category"?: string;
  "language"?: string;
  "body"?: string | null;
  "body_markdown"?: string | null;
  "published"?: boolean;
  "is_published"?: boolean | null;
}

export interface KnowledgePatch {
  "title"?: string | null;
  "category"?: string | null;
  "language"?: string | null;
  "body"?: string | null;
  "body_markdown"?: string | null;
  "published"?: boolean | null;
  "is_published"?: boolean | null;
}

export interface ManualAttendanceBody {
  "member_user_id": string;
  "business_date"?: string | null;
  "note": string;
  "action"?: "VERIFY" | "REJECT";
}

export interface MemberPatch {
  "status"?: string | null;
  "notes"?: string | null;
}

export interface MessageBody {
  "content": string;
}

export interface MissBody {
  "reschedule_to"?: string | null;
}

export interface ModelBody {
  "file_id": string;
}

export interface ModelReviewBody {
  "approve": boolean;
}

export interface NotificationPrefsBody {
  "push_enabled"?: boolean | null;
  "whatsapp_enabled"?: boolean | null;
  "sms_enabled"?: boolean | null;
  "email_enabled"?: boolean | null;
  "push_opt_in"?: boolean | null;
  "whatsapp_opt_in"?: boolean | null;
  "sms_opt_in"?: boolean | null;
  "email_opt_in"?: boolean | null;
  "quiet_hours_start"?: number | null;
  "quiet_hours_end"?: number | null;
  "language"?: string | null;
}

export interface NotifyBody {
  "title": string;
  "body": string;
}

export interface OfflinePaymentBody {
  "plan_code": string;
  "method"?: "CASH" | "OTHER";
  "reference"?: string | null;
  "paid_on"?: string | null;
  "notes"?: string | null;
  "amount_inr"?: number | string | null;
}

export interface OrderBody {
  "items": Array<OrderItemBody>;
  "notes"?: string | null;
}

export interface OrderItemBody {
  "variant_id": string;
  "quantity": number;
}

export interface OrderStatusBody {
  "status": string;
  "reason"?: string | null;
}

export interface OtpRequestBody {
  "phone": string;
  "full_name"?: string | null;
}

export interface OtpVerifyBody {
  "phone": string;
  "code": string;
}

export interface OwnerLoginBody {
  "email": string;
  "password": string;
}

export interface OwnerReauthBody {
  "password": string;
  "code": string;
}

export interface OwnerTotpBody {
  "challenge_token": string;
  "code": string;
}

export interface OwnerUserBody {
  "full_name": string;
  "email": string;
  "role": "OWNER" | "SUPER_ADMIN";
  "password": string;
  "phone"?: string | null;
}

export interface OwnerUserPatch {
  "full_name"?: string | null;
  "role"?: "OWNER" | "SUPER_ADMIN" | null;
  "status"?: "ACTIVE" | "SUSPENDED" | null;
}

export interface PhotoBody {
  "file_id": string;
  "taken_on"?: string | null;
  "pose"?: string;
}

export interface PlanBody {
  "code": string;
  "name": string;
  "price_inr"?: number | string | null;
  "price"?: number | string | null;
  "duration_days": number;
  "active"?: boolean;
  "is_active"?: boolean | null;
}

export interface PlanPatch {
  "name"?: string | null;
  "price_inr"?: number | string | null;
  "price"?: number | string | null;
  "duration_days"?: number | null;
  "active"?: boolean | null;
  "is_active"?: boolean | null;
}

export interface PreferencesBody {
  "language"?: "EN" | "HI" | "MR" | "HINGLISH" | null;
  "leaderboard_opt_in"?: boolean | null;
  "leaderboard_name"?: string | null;
  "progress_sharing"?: "PRIVATE" | "SUMMARY" | "PHOTOS" | null;
  "push_opt_in"?: boolean | null;
  "whatsapp_opt_in"?: boolean | null;
  "sms_opt_in"?: boolean | null;
  "email_opt_in"?: boolean | null;
  "quiet_hours_start"?: number | null;
  "quiet_hours_end"?: number | null;
}

export interface ProductBody {
  "slug": string;
  "name": string;
  "description"?: string;
}

export interface ProductPatch {
  "name"?: string | null;
  "description"?: string | null;
  "active"?: boolean | null;
  "is_active"?: boolean | null;
}

export interface ProfileUpdateBody {
  "full_name"?: string | null;
  "email"?: string | null;
  "date_of_birth"?: string | null;
  "gender"?: string | null;
  "address"?: string | null;
  "city"?: string | null;
  "emergency_contact"?: string | null;
}

export interface QuoteBody {
  "text_en": string;
  "text_hi"?: string | null;
  "text_mr"?: string | null;
  "text_hinglish"?: string | null;
  "author"?: string | null;
  "source"?: string | null;
  "license"?: string | null;
  "image_file_id"?: string | null;
  "scheduled_for"?: string | null;
}

export interface QuotePatch {
  "text_en"?: string | null;
  "text_hi"?: string | null;
  "text_mr"?: string | null;
  "text_hinglish"?: string | null;
  "author"?: string | null;
  "source"?: string | null;
  "license"?: string | null;
  "image_file_id"?: string | null;
  "scheduled_for"?: string | null;
  "active"?: boolean | null;
}

export interface ReasonBody {
  "reason": string;
  "membership_id"?: string | null;
}

export interface RecordPaymentBody {
  "method"?: string;
  "reference"?: string | null;
  "notes"?: string | null;
}

export interface RefundBody {
  "amount_inr": number | string;
  "reason": string;
}

export interface ReportBody {
  "category": string;
  "subject": string;
  "description": string;
  "attachment_file_id"?: string | null;
}

export interface ReportUpdateBody {
  "status"?: string | null;
  "priority"?: string | null;
  "response"?: string | null;
}

export interface ResetPasswordBody {
  "new_password": string;
}

export interface SelfReportBody {
  "prompt_id": string;
  "response": "YES" | "NO";
}

export interface SettingItem {
  "key": string;
  "value": unknown;
}

export interface SettingsBody {
  "settings": Array<SettingItem>;
}

export interface SimulateBody {
  "outcome"?: "success" | "failure" | "pending";
}

export interface SplitPatch {
  "name"?: string | null;
  "active"?: boolean | null;
}

export interface StockBody {
  "delta": number;
  "reason": string;
  "note": string;
}

export interface UploadIntentBody {
  "purpose": string;
  "filename": string;
  "content_type": string;
  "size_bytes": number;
}

export interface ValidationError {
  "loc": Array<string | number>;
  "msg": string;
  "type": string;
  "input"?: unknown;
  "ctx"?: Record<string, unknown>;
}

export interface VariantBody {
  "size": string;
  "sku": string;
  "price"?: number | string | null;
  "price_inr"?: number | string | null;
  "stock_on_hand"?: number;
}

export interface VariantPatch {
  "price"?: number | string | null;
  "price_inr"?: number | string | null;
  "active"?: boolean | null;
  "is_active"?: boolean | null;
}

export interface VerifyBody {
  "razorpay_order_id": string;
  "razorpay_payment_id": string;
  "razorpay_signature": string;
}
