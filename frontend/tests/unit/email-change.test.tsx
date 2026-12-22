import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const svc = vi.hoisted(() => ({ requestEmailChange: vi.fn(), confirmEmailChange: vi.fn() }));
vi.mock("@/services/auth", () => ({ authService: svc }));

import { ConfirmEmailChange } from "@/components/auth/account-recovery";
import { EmailForm } from "@/components/settings/email-form";
import { ApiError } from "@/lib/api-client";

const TOKEN = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcde";
const GENERIC = "If the new address can be used, we have sent a confirmation link to it.";

function at(path: string) {
  window.history.replaceState(null, "", path);
}

beforeEach(() => Object.values(svc).forEach((f) => f.mockReset()));
afterEach(() => at("/"));

describe("EmailForm", () => {
  it("shows the current address and the server's generic answer", async () => {
    svc.requestEmailChange.mockResolvedValue({ message: GENERIC });
    render(<EmailForm currentEmail="pat@example.org" />);
    expect(screen.getByText("pat@example.org")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("New e-mail address"), "new@example.org");
    await userEvent.type(screen.getByLabelText("Current password"), "Correct-Horse-42");
    await userEvent.click(screen.getByRole("button", { name: "Send confirmation link" }));
    expect(await screen.findByText(GENERIC)).toBeInTheDocument();
    expect(svc.requestEmailChange).toHaveBeenCalledWith("new@example.org", "Correct-Horse-42");
  });

  it("validates before sending", async () => {
    render(<EmailForm currentEmail="pat@example.org" />);
    await userEvent.click(screen.getByRole("button", { name: "Send confirmation link" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your current password.")).toBeInTheDocument();
    expect(svc.requestEmailChange).not.toHaveBeenCalled();
  });

  it("shows a wrong-password error", async () => {
    svc.requestEmailChange.mockRejectedValue(new ApiError(400, "invalid_password", "Current password is incorrect."));
    render(<EmailForm currentEmail="pat@example.org" />);
    await userEvent.type(screen.getByLabelText("New e-mail address"), "new@example.org");
    await userEvent.type(screen.getByLabelText("Current password"), "nope");
    await userEvent.click(screen.getByRole("button", { name: "Send confirmation link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Current password is incorrect.");
  });
});

describe("ConfirmEmailChange", () => {
  it("waits for a click, then confirms with the link's token and clears it", async () => {
    at(`/confirm-email-change#token=${TOKEN}`);
    svc.confirmEmailChange.mockResolvedValue({ message: "E-mail address changed." });
    render(<ConfirmEmailChange />);
    const button = await screen.findByRole("button", { name: "Confirm new address" });
    expect(svc.confirmEmailChange).not.toHaveBeenCalled(); // never on page load
    await userEvent.click(button);
    expect(await screen.findByRole("status")).toHaveTextContent("E-mail address changed.");
    expect(svc.confirmEmailChange).toHaveBeenCalledWith(TOKEN);
    expect(window.location.href).not.toContain(TOKEN);
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  });

  it("explains an expired link", async () => {
    at(`/confirm-email-change#token=${TOKEN}`);
    svc.confirmEmailChange.mockRejectedValue(
      new ApiError(400, "invalid_or_expired_link", "This link is invalid or has expired. Request a new one."),
    );
    render(<ConfirmEmailChange />);
    await userEvent.click(await screen.findByRole("button", { name: "Confirm new address" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("invalid or has expired");
  });

  it("without a token, shows no confirm button", async () => {
    at("/confirm-email-change");
    render(<ConfirmEmailChange />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("incomplete or invalid"));
    expect(screen.queryByRole("button", { name: "Confirm new address" })).toBeNull();
  });
});
