import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace, push: vi.fn() }) }));

const login = vi.fn();
const register = vi.fn();
vi.mock("@/components/providers/auth-provider", () => ({
  useAuth: () => ({ login, register, status: "anonymous", user: null }),
}));

import { LoginForm } from "@/components/auth/login-form";
import { RegisterForm } from "@/components/auth/register-form";
import { ApiError } from "@/lib/api-client";

beforeEach(() => {
  replace.mockReset();
  login.mockReset();
  register.mockReset();
});

describe("LoginForm", () => {
  it("shows field errors and does not submit when empty", async () => {
    render(<LoginForm />);
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Enter your password.")).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
  });

  it("signs in and goes to the dashboard", async () => {
    login.mockResolvedValue({});
    render(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Email"), "pat@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "Correct-Horse-42");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(login).toHaveBeenCalledWith("pat@example.org", "Correct-Horse-42");
  });

  it("shows the server's error message on failure", async () => {
    login.mockRejectedValue(new ApiError(401, "unauthenticated", "Invalid email or password."));
    render(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Email"), "pat@example.org");
    await userEvent.type(screen.getByLabelText("Password"), "wrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
    expect(replace).not.toHaveBeenCalled();
  });
});

describe("RegisterForm", () => {
  async function fill(password = "Correct-Horse-42", confirm = password) {
    await userEvent.type(screen.getByLabelText("Full name"), "Pat Example");
    await userEvent.type(screen.getByLabelText("Email"), "pat@example.org");
    await userEvent.type(screen.getByLabelText("Password"), password);
    await userEvent.type(screen.getByLabelText("Confirm password"), confirm);
  }

  it("requires matching passwords and the safety acknowledgement", async () => {
    render(<RegisterForm />);
    await fill("Correct-Horse-42", "Correct-Horse-43");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Passwords do not match.")).toBeInTheDocument();
    expect(screen.getByText("Confirm you understand this before continuing.")).toBeInTheDocument();
    expect(register).not.toHaveBeenCalled();
  });

  it("registers with the chosen role", async () => {
    register.mockResolvedValue(undefined);
    render(<RegisterForm />);
    await userEvent.click(screen.getByLabelText(/Caregiver/));
    await fill();
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() =>
      expect(register).toHaveBeenCalledWith({
        email: "pat@example.org",
        password: "Correct-Horse-42",
        full_name: "Pat Example",
        role: "caregiver",
      }),
    );
    expect(replace).toHaveBeenCalledWith("/dashboard");
  });
});
