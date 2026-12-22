import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

const mockAuthUser = {
  user: {
    id: "11111111-1111-1111-1111-111111111111",
    email: "admin@northstar-logistics.com",
    full_name: "System Administrator",
    role: "admin",
    is_active: true,
    last_login_at: "2026-12-19T12:00:00Z",
    company: {
      id: "22222222-2222-2222-2222-222222222222",
      name: "Northstar Logistics",
      slug: "northstar-logistics",
    },
  },
  csrf_token: "test-csrf-token",
};

function renderWithRouter(initialEntry = "/dashboard/account-settings") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Account Settings page", () => {
  it("opens Account Settings from the profile menu and updates username", async () => {
    const updatedUser = {
      ...mockAuthUser,
      user: {
        ...mockAuthUser.user,
        email: "superadmin@northstar-logistics.com",
      },
    };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me/username")) {
        return Promise.resolve(new Response(JSON.stringify(updatedUser), { status: 200 }));
      }
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(mockAuthUser), { status: 200 }));
      }
      if (url.includes("/api/v1/reports/overview")) {
        return Promise.resolve(new Response(JSON.stringify({ detail: "Skipped" }), { status: 503 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });
    const user = userEvent.setup();

    renderWithRouter("/dashboard");

    await user.click(await screen.findByRole("button", { name: /user profile menu/i }));
    await user.click(screen.getByRole("menuitem", { name: /account settings/i }));

    expect(await screen.findByRole("heading", { name: /account settings/i })).toBeInTheDocument();

    const emailInput = screen.getByLabelText(/new username \(email address\)/i);
    await user.clear(emailInput);
    await user.type(emailInput, "superadmin@northstar-logistics.com");
    await user.click(screen.getByRole("button", { name: /save username/i }));

    expect(await screen.findByText(/username updated successfully/i)).toBeInTheDocument();
    expect(screen.getByText("superadmin@northstar-logistics.com")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some((call) => String(call[0]).includes("/api/v1/auth/me/username"))
    ).toBe(true);
  });

  it("validates blank and mismatched password fields on the frontend", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/sessions")) {
        return Promise.resolve(new Response(JSON.stringify({ sessions: [], total: 0 }), { status: 200 }));
      }
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(mockAuthUser), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });
    const user = userEvent.setup();

    renderWithRouter("/dashboard/account-settings");
    await screen.findByRole("heading", { name: /account settings/i });

    await user.click(screen.getByRole("button", { name: /update password/i }));
    expect(screen.getByText(/current password is required/i)).toBeInTheDocument();
    expect(screen.getByText(/new password is required/i)).toBeInTheDocument();
    expect(screen.getByText(/please confirm your new password/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/^current password$/i), "OldPassword1");
    await user.type(screen.getByLabelText(/^new password$/i), "NewPassword123");
    await user.type(screen.getByLabelText(/^confirm new password$/i), "Mismatch123");
    await user.click(screen.getByRole("button", { name: /update password/i }));

    expect(
      screen.getByText(/new password and confirmation password do not match/i)
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some((call) => String(call[0]).includes("/api/v1/auth/change-password"))
    ).toBe(false);
  });

  it("changes password and redirects to login with a re-authentication notice", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/change-password")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              message: "Password updated successfully. All active sessions have been revoked. Please sign in again.",
            }),
            { status: 200 }
          )
        );
      }
      if (url.includes("/api/v1/auth/sessions")) {
        return Promise.resolve(new Response(JSON.stringify({ sessions: [], total: 0 }), { status: 200 }));
      }
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(mockAuthUser), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify({}), { status: 200 }));
    });
    const user = userEvent.setup();

    renderWithRouter("/dashboard/account-settings");
    await screen.findByRole("heading", { name: /account settings/i });

    await user.type(screen.getByLabelText(/^current password$/i), "OldPassword1");
    await user.type(screen.getByLabelText(/^new password$/i), "NewPassword123");
    await user.type(screen.getByLabelText(/^confirm new password$/i), "NewPassword123");
    await user.click(screen.getByRole("button", { name: /update password/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /welcome back/i })).toBeInTheDocument();
    });
    expect(screen.getByText(/all active sessions have been revoked/i)).toBeInTheDocument();
  });
});
