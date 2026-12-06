import { z } from "zod";

// Mirrors backend/app/schemas/user.py::validate_password_strength
export const passwordSchema = z
  .string()
  .min(12, "Use at least 12 characters.")
  .max(128, "Use 128 characters or fewer.")
  .regex(/[A-Za-z]/, "Include at least one letter.")
  .regex(/\d/, "Include at least one number.")
  .refine((v) => v.trim() === v, "Remove spaces at the start or end.");

/** Run the "passwords match" check even while other fields are still invalid. */
function bothFilled(field: string) {
  return (payload: { value: unknown }) => {
    const v = payload.value as Record<string, unknown>;
    return typeof v?.[field] === "string" && typeof v?.confirm_password === "string" && v.confirm_password !== "";
  };
}

export const loginSchema = z.object({
  email: z.email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});
export type LoginValues = z.infer<typeof loginSchema>;

export const registerSchema = z
  .object({
    full_name: z.string().trim().min(1, "Enter your name.").max(200),
    email: z.email("Enter a valid email address."),
    role: z.enum(["patient", "caregiver", "healthcare_professional"]),
    password: passwordSchema,
    confirm_password: z.string(),
    accept: z.literal(true, { error: "Confirm you understand this before continuing." }),
  })
  .refine((v) => v.password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
    when: bothFilled("password"),
  });
export type RegisterValues = z.infer<typeof registerSchema>;

export const passwordChangeSchema = z
  .object({
    current_password: z.string().min(1, "Enter your current password."),
    new_password: passwordSchema,
    confirm_password: z.string(),
  })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
    when: bothFilled("new_password"),
  });
export type PasswordChangeValues = z.infer<typeof passwordChangeSchema>;

export const emailChangeSchema = z.object({
  new_email: z.email("Enter a valid email address."),
  current_password: z.string().min(1, "Enter your current password."),
});
export type EmailChangeValues = z.infer<typeof emailChangeSchema>;

export const emailOnlySchema = z.object({ email: z.email("Enter a valid email address.") });
export type EmailOnlyValues = z.infer<typeof emailOnlySchema>;

export const passwordResetSchema = z
  .object({ new_password: passwordSchema, confirm_password: z.string() })
  .refine((v) => v.new_password === v.confirm_password, {
    path: ["confirm_password"],
    message: "Passwords do not match.",
    when: bothFilled("new_password"),
  });
export type PasswordResetValues = z.infer<typeof passwordResetSchema>;
