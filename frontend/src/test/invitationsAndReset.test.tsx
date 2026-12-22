import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("G-04 Forgot Password, Reset Password, and Accept Invitation", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("navigates from Login to Forgot Password and shows generic success message", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Unauthorized" }), { status: 401 }));
      }
      if (url.includes("/api/v1/auth/forgot-password")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              message: "If an account exists for this email, password reset instructions will be sent.",
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });

    const user = userEvent.setup();
    renderApp("/login");

    await user.click(await screen.findByRole("link", { name: /forgot password\?/i }));
    expect(await screen.findByRole("heading", { name: /forgot password/i })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/email address/i), "someone@example.com");
    await user.click(screen.getByRole("button", { name: /send reset instructions/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      /if an account exists for this email/i
    );
  });

  it("validates mismatched password and submits Reset Password successfully", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Unauthorized" }), { status: 401 }));
      }
      if (url.includes("/api/v1/auth/reset-password")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              message: "Your password has been reset successfully. You can now sign in with your new password.",
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });

    const user = userEvent.setup();
    renderApp("/reset-password?token=valid-sample-token-1234567890");

    await user.type(await screen.findByLabelText(/^new password$/i), "StrongPass!99");
    await user.type(screen.getByLabelText(/^confirm new password$/i), "Mismatch!99");
    await user.click(screen.getByRole("button", { name: /reset password/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);

    await user.clear(screen.getByLabelText(/^confirm new password$/i));
    await user.type(screen.getByLabelText(/^confirm new password$/i), "StrongPass!99");
    await user.click(screen.getByRole("button", { name: /reset password/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/reset successfully/i);
  });

  it("validates invitation link and activates account", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Unauthorized" }), { status: 401 }));
      }
      if (url.includes("/api/v1/invitations/validate")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              valid: true,
              email: "newuser@example.com",
              role: "company_admin",
              company_name: "Alpha Corp",
              expires_at: "2026-12-25T10:00:00Z",
            }),
            { status: 200 }
          )
        );
      }
      if (url.includes("/api/v1/invitations/accept")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ message: "Account activated successfully. You can now sign in." }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });

    const user = userEvent.setup();
    renderApp("/accept-invitation?token=valid-invite-token-1234567890");

    await waitFor(() => {
      expect(screen.getByText(/alpha corp/i)).toBeInTheDocument();
    });
    await user.type(screen.getByLabelText(/full name/i), "Jane Doe");
    await user.type(screen.getByLabelText(/^new password$/i), "StrongPass!42");
    await user.type(screen.getByLabelText(/^confirm password$/i), "StrongPass!42");
    await user.click(screen.getByRole("button", { name: /activate account/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/account activated successfully/i);
  });
});
