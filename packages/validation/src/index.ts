import { z } from "zod";

export const indianPhoneSchema = z
  .string()
  .trim()
  .transform((val) => val.replace(/[\s\-()]/g, ""))
  .refine((val) => {
    let digits = val;
    if (digits.startsWith("+91")) digits = digits.slice(3);
    else if (digits.startsWith("0091")) digits = digits.slice(4);
    else if (digits.startsWith("91") && digits.length === 12) digits = digits.slice(2);
    else if (digits.startsWith("0") && digits.length === 11) digits = digits.slice(1);
    return /^[6-9]\d{9}$/.test(digits);
  }, "Enter a valid 10-digit Indian mobile number.");

export const otpCodeSchema = z
  .string()
  .trim()
  .regex(/^\d{6}$/, "Enter the 6-digit verification code.");

export const memberOtpRequestSchema = z.object({
  phone: indianPhoneSchema,
  full_name: z
    .string()
    .trim()
    .optional()
    .refine((v) => !v || v.length >= 2, "Enter your full name (at least 2 characters)."),
});

export const memberOtpVerifySchema = z.object({
  phone: indianPhoneSchema,
  code: otpCodeSchema,
});

export const memberProfileSchema = z.object({
  full_name: z.string().trim().min(2, "Full name must be at least 2 characters.").max(120),
  email: z.string().trim().email("Enter a valid email address.").or(z.literal("")).optional(),
  date_of_birth: z.string().optional(),
  gender: z.string().max(32).optional(),
  address: z.string().max(255).optional(),
  city: z.string().max(80).optional(),
  emergency_contact: z.string().max(120).optional(),
});

export const leaderboardNameSchema = z
  .string()
  .trim()
  .min(2, "Display name must be 2–24 characters.")
  .max(24, "Display name must be 2–24 characters.")
  .refine((v) => !v.includes("@") && (v.match(/\d/g)?.length ?? 0) < 6, "Display name cannot be a phone number or email.");

export const problemReportSchema = z.object({
  category: z.enum(["EQUIPMENT", "TRAINER", "HYGIENE", "FACILITY", "OTHER"]),
  subject: z.string().trim().min(3, "Subject must be at least 3 characters.").max(140),
  description: z.string().trim().min(10, "Please describe the issue in at least 10 characters.").max(3000),
});

export const progressEntrySchema = z.object({
  entry_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, "Select a valid date."),
  weight_kg: z.number().min(20).max(350).nullable().optional(),
  body_fat_pct: z.number().min(2).max(75).nullable().optional(),
  chest_cm: z.number().min(40).max(200).nullable().optional(),
  waist_cm: z.number().min(40).max(200).nullable().optional(),
  hips_cm: z.number().min(40).max(200).nullable().optional(),
  arms_cm: z.number().min(15).max(80).nullable().optional(),
  notes: z.string().max(1000).optional(),
});

export const qrCheckinSchema = z.object({
  code: z.string().trim().min(4, "Enter the 8-character gym code or scan payload.").max(200),
});

export const ownerLoginSchema = z.object({
  email: z.string().trim().email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

export const ownerTotpSchema = z.object({
  code: z
    .string()
    .trim()
    .regex(/^\d{6}$/, "Enter the 6-digit authenticator code."),
});

export const extendMembershipSchema = z.object({
  days: z.number().int().min(1, "Extend by at least 1 day.").max(365, "Cannot extend more than 365 days at once."),
  reason: z.string().trim().min(3, "Provide a reason (at least 3 characters).").max(500),
});

export const offlinePaymentSchema = z.object({
  plan_code: z.string().min(2, "Select a plan."),
  method: z.enum(["CASH", "OTHER"]),
  reference: z.string().max(120).optional(),
  paid_on: z.string().regex(/^\d{4}-\d{2}-\d{2}$/).optional(),
  notes: z.string().max(1000).optional(),
  amount_inr: z.number().positive().optional(),
});

export const alertComposeSchema = z.object({
  severity: z.enum(["INFO", "WARNING", "CRITICAL"]),
  title: z.string().trim().min(3, "Title must be at least 3 characters.").max(140),
  message: z.string().trim().min(3, "Message must be at least 3 characters.").max(1000),
  audience: z.enum(["ALL_MEMBERS", "ACTIVE_MEMBERS"]),
  channels: z.array(z.enum(["IN_APP", "PUSH", "WHATSAPP"])).min(1, "Select at least one delivery channel."),
});

export const usernameSchema = z
  .string()
  .trim()
  .toLowerCase()
  .regex(
    /^[a-z0-9._-]{3,64}$/,
    "Username must be 3–64 characters using lowercase letters, numbers, dots, underscores or hyphens.",
  );

export const memberLoginSchema = z.object({
  identifier: z.string().trim().min(1, "Enter your email or phone number.").max(254),
  password: z.string().min(1, "Enter your password.").max(200),
});

export interface MemberPasswordContext {
  username?: string | null;
  fullName?: string | null;
}

/** Simple member password policy: 6–128 characters. */
export function newMemberPasswordIssues(password: string, _context: MemberPasswordContext = {}): string[] {
  const issues: string[] = [];
  if (password.length < 6 || password.length > 128) issues.push("6–128 characters");
  return issues;
}

export const memberChangePasswordSchema = z
  .object({
    current_password: z.string().min(1, "Enter your current password.").max(256),
    new_password: z.string().min(6, "Password must be at least 6 characters.").max(128, "Password must be 128 characters or fewer."),
    confirm_password: z.string().min(1, "Re-enter your new password."),
  })
  .refine((data) => data.new_password === data.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
  });

export const ownerMemberCreateSchema = z.object({
  full_name: z.string().trim().min(2, "Full name must be at least 2 characters.").max(120),
  phone: indianPhoneSchema,
  email: z
    .string()
    .trim()
    .toLowerCase()
    .email("Enter a valid email address.")
    .or(z.literal(""))
    .optional(),
  username: z
    .string()
    .trim()
    .toLowerCase()
    .regex(
      /^[a-z0-9._-]{3,64}$/,
      "Username must be 3–64 characters using lowercase letters, numbers, dots, underscores or hyphens.",
    )
    .or(z.literal(""))
    .optional(),
});

export const ownerResetCredentialsSchema = z.object({
  username: z
    .string()
    .trim()
    .toLowerCase()
    .regex(
      /^[a-z0-9._-]{3,64}$/,
      "Username must be 3–64 characters using lowercase letters, numbers, dots, underscores or hyphens.",
    )
    .or(z.literal(""))
    .optional(),
  new_password: z
    .string()
    .trim()
    .min(6, "Password must be at least 6 characters.")
    .max(128, "Password must be 128 characters or fewer.")
    .or(z.literal(""))
    .optional(),
});
