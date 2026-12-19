import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

const superAdminAuth = {
  user: {
    id: "11111111-1111-1111-1111-111111111111",
    email: "admin@northstar-logistics.com",
    full_name: "System Administrator",
    role: "superadmin",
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

const regularUserAuth = {
  ...superAdminAuth,
  user: {
    ...superAdminAuth.user,
    id: "33333333-3333-3333-3333-333333333333",
    email: "staff@northstar-logistics.com",
    full_name: "Warehouse Staff",
    role: "user",
  },
};

const initialUsers = [
  {
    id: superAdminAuth.user.id,
    full_name: superAdminAuth.user.full_name,
    email: superAdminAuth.user.email,
    role: "superadmin",
    is_active: true,
    last_login_at: null,
    created_at: "2026-12-19T10:00:00Z",
  },
];

function renderUserManagement() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/user-management"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("User Management page", () => {
  it("blocks regular users with an access-restricted message", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(regularUserAuth), { status: 200 })
    );

    renderUserManagement();

    expect(
      await screen.findByRole("heading", { name: /super admin access required/i })
    ).toBeInTheDocument();
  });

  it("allows Super Admin to create a user and toggle their active status", async () => {
    const createdUser = {
      id: "44444444-4444-4444-4444-444444444444",
      full_name: "Jordan Lee",
      email: "jordan@northstar-logistics.com",
      role: "user",
      is_active: true,
      last_login_at: null,
      created_at: "2026-12-19T12:30:00Z",
    };

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify(superAdminAuth), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(initialUsers), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(createdUser), { status: 201 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...createdUser, is_active: false }), { status: 200 })
      );

    const user = userEvent.setup();
    renderUserManagement();

    expect(await screen.findByText("admin@northstar-logistics.com")).toBeInTheDocument();

    // Open Add User form and create a user
    await user.click(screen.getByRole("button", { name: /add user/i }));
    await user.type(screen.getByLabelText(/full name/i), "Jordan Lee");
    await user.type(screen.getByLabelText(/email address \(username\)/i), "jordan@northstar-logistics.com");
    await user.type(screen.getByLabelText(/^initial password$/i), "JordanPass123");
    await user.click(screen.getByRole("button", { name: /create user/i }));

    expect(await screen.findByText("jordan@northstar-logistics.com")).toBeInTheDocument();

    // Deactivate newly created user (self button must remain disabled)
    const deactivateButtons = screen.getAllByRole("button", { name: /deactivate/i });
    expect(deactivateButtons[0]).not.toBeDisabled();
    expect(deactivateButtons[1]).toBeDisabled();

    await user.click(deactivateButtons[0]);

    await waitFor(() => {
      expect(screen.getByText(/jordan lee has been deactivated/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^activate$/i })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });
});
