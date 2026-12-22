import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn() }) }));

const login = vi.fn();
const register = vi.fn();
vi.mock("@/components/providers/auth-provider", () => ({
  useAuth: () => ({ login, register, status: "anonymous", user: null }),
}));

const svc = vi.hoisted(() => ({
  requestPasswordReset: vi.fn(),
  requestVerification: vi.fn(),
  confirmPasswordReset: vi.fn(),
  confirmEmail: vi.fn(),
}));
vi.mock("@/services/auth", () => ({ authService: svc }));

import { EmailLinkForm, ResetPasswordForm, VerifyEmail } from "@/components/auth/account-recovery";
import { LoginForm } from "@/components/auth/login-form";
import { ApiError } from "@/lib/api-client";
import { clearLinkToken, readLinkToken } from "@/lib/link-token";

const TOKEN = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcde";
const GENERIC = "If an account can use this address, we have sent it a link.";

function at(path: string) {
  window.history.replaceState(null, "", path);
}

beforeEach(() => {
  for (const f of [replace, login, register, ...Object.values(svc)]) f.mockReset();
});
afterEach(() => at("/"));

describe("link token", () => {
  it("is read from the fragment and removed from the address bar once used", () => {
    at(`/reset-password#token=${TOKEN}`);
    expect(readLinkToken()).toBe(TOKEN);
    clearLinkToken();
    expect(window.location.hash).toBe("");
    expect(window.location.href).not.toContain(TOKEN);
    expect(readLinkToken()).toBeNull();
  });

  it("rejects malformed tokens", () => {
    at("/reset-password#token=<script>");
    expect(readLinkToken()).toBeNull();
    at("/reset-password");
    expect(readLinkToken()).toBeNull();
  });
});

describe("EmailLinkForm", () => {
  it("shows the server's generic answer, never whether the account exists", async () => {
    svc.requestPasswordReset.mockResolvedValue({ message: GENERIC });
    render(<EmailLinkForm purpose="reset" />);
    await userEvent.type(screen.getByLabelText("Email"), "someone@example.org");
    await userEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByRole("status")).toHaveTextContent(GENERIC);
    expect(svc.requestPasswordReset).toHaveBeenCalledWith("someone@example.org");
  });

  it("validates the address before sending", async () => {
    render(<EmailLinkForm purpose="verify" />);
    await userEvent.click(screen.getByRole("button", { name: "Send a new link" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(svc.requestVerification).not.toHaveBeenCalled();
  });
});

describe("ResetPasswordForm", () => {
  it("sets a new password with the link's token", async () => {
    at(`/reset-password#token=${TOKEN}`);
    svc.confirmPasswordReset.mockResolvedValue({ message: "Password changed." });
    render(<ResetPasswordForm />);
    await userEvent.type(await screen.findByLabelText("New password"), "Brand-New-Horse-12");
    await userEvent.type(screen.getByLabelText("Confirm new password"), "Brand-New-Horse-12");
    await userEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Password changed.");
    expect(svc.confirmPasswordReset).toHaveBeenCalledWith(TOKEN, "Brand-New-Horse-12");
    expect(window.location.href).not.toContain(TOKEN); // cleared once used
  });

  it("explains an expired link and offers a new one", async () => {
    at(`/reset-password#token=${TOKEN}`);
    svc.confirmPasswordReset.mockRejectedValue(
      new ApiError(400, "invalid_or_expired_link", "This link is invalid or has expired. Request a new one."),
    );
    render(<ResetPasswordForm />);
    await userEvent.type(await screen.findByLabelText("New password"), "Brand-New-Horse-12");
    await userEvent.type(screen.getByLabelText("Confirm new password"), "Brand-New-Horse-12");
    await userEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("invalid or has expired");
    expect(screen.getByRole("link", { name: "Request a new link" })).toHaveAttribute("href", "/forgot-password");
  });

  it("without a token, asks for a new link instead of showing the form", async () => {
    at("/reset-password");
    render(<ResetPasswordForm />);
    expect(await screen.findByRole("button", { name: "Send reset link" })).toBeInTheDocument();
    expect(screen.queryByLabelText("New password")).toBeNull();
  });
});

describe("VerifyEmail", () => {
  it("confirms the address from the link", async () => {
    at(`/verify-email#token=${TOKEN}`);
    svc.confirmEmail.mockResolvedValue({ message: "E-mail address confirmed. You can sign in." });
    render(<VerifyEmail />);
    await waitFor(() => expect(svc.confirmEmail).toHaveBeenCalledWith(TOKEN));
    expect(await screen.findByText("E-mail address confirmed. You can sign in.")).toBeInTheDocument();
  });

  it("without a link, says to check the inbox and offers a resend", async () => {
    at("/verify-email");
    render(<VerifyEmail />);
    expect(await screen.findByText(/We sent a confirmation link/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send a new link" })).toBeInTheDocument();
    expect(svc.confirmEmail).not.toHaveBeenCalled();
  });
});

describe("LoginForm with an unconfirmed address", () => {
  it("sends the user to the confirmation page", async () => {
    login.mockRejectedValue(new ApiError(403, "email_not_verified", "Confirm your e-mail address to continue."));
    render(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Email"), "pat@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "Correct-Horse-42");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/verify-email"));
  });

  it("links to password reset", () => {
    render(<LoginForm />);
    expect(screen.getByRole("link", { name: "Forgot your password?" })).toHaveAttribute("href", "/forgot-password");
  });
});
