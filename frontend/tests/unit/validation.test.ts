import { describe, expect, it } from "vitest";
import { passwordSchema, registerSchema } from "@/lib/validation";

describe("passwordSchema (mirrors backend policy)", () => {
  it.each([
    ["short1", false],
    ["onlyletterslongenough", false],
    ["123456789012", false],
    [" leading-space-123", false],
    ["Correct-Horse-42", true],
  ])("%s -> valid=%s", (pw, ok) => {
    expect(passwordSchema.safeParse(pw).success).toBe(ok);
  });
});

describe("registerSchema", () => {
  const base = {
    full_name: "Pat",
    email: "pat@example.org",
    role: "patient" as const,
    password: "Correct-Horse-42",
    confirm_password: "Correct-Horse-42",
    accept: true as const,
  };

  it("accepts a valid registration", () => {
    expect(registerSchema.safeParse(base).success).toBe(true);
  });

  it("rejects mismatched passwords on the confirm field", () => {
    const r = registerSchema.safeParse({ ...base, confirm_password: "Different-pass-99" });
    expect(r.success).toBe(false);
    expect(r.error?.issues[0].path).toEqual(["confirm_password"]);
  });

  it("requires the safety acknowledgement", () => {
    expect(registerSchema.safeParse({ ...base, accept: false }).success).toBe(false);
  });

  it("does not allow self-registering as admin", () => {
    expect(registerSchema.safeParse({ ...base, role: "admin" }).success).toBe(false);
  });
});
