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

function renderWithRouter(initialEntry = "/login") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("StockPilot AI authentication and routing", () => {
  it("renders the login form with required fields", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Authentication required." }), { status: 401 })
    );

    renderWithRouter("/login");

    expect(await screen.findByRole("heading", { name: /welcome back/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/email address/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^password$/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /show password/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/remember me/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign in/i })).toBeInTheDocument();
  });

  it("validates empty and invalid email inputs before submitting", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Authentication required." }), { status: 401 })
    );
    const user = userEvent.setup();

    renderWithRouter("/login");
    await screen.findByRole("heading", { name: /welcome back/i });

    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(screen.getByText(/email address is required/i)).toBeInTheDocument();
    expect(screen.getByText(/password is required/i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/email address/i), "not-an-email");
    await user.type(screen.getByLabelText(/^password$/i), "secret123");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(screen.getByText(/enter a valid email address/i)).toBeInTheDocument();
    // Only the initial /auth/me check should have been called
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("displays authentication error message on invalid credentials", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Authentication required." }), { status: 401 })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid email or password." }), { status: 401 })
      );
    const user = userEvent.setup();

    renderWithRouter("/login");
    await screen.findByRole("heading", { name: /welcome back/i });

    await user.type(screen.getByLabelText(/email address/i), "admin@northstar-logistics.com");
    await user.type(screen.getByLabelText(/^password$/i), "wrong-password");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid email or password/i);
  });

  it("redirects unauthenticated users away from protected dashboard routes", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: "Authentication required." }), { status: 401 })
    );

    renderWithRouter("/dashboard");

    expect(await screen.findByRole("heading", { name: /welcome back/i })).toBeInTheDocument();
  });

  it("allows an authenticated user to log out and return to login", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify(mockAuthUser), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ message: "Signed out successfully." }), { status: 200 })
      );
    const user = userEvent.setup();

    renderWithRouter("/dashboard");

    expect(
      await screen.findByRole("heading", { name: /welcome, system administrator/i })
    ).toBeInTheDocument();

    // Open user menu and sign out
    await user.click(screen.getByRole("button", { name: /user profile menu/i }));
    await user.click(screen.getByRole("menuitem", { name: /sign out/i }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: /welcome back/i })).toBeInTheDocument();
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[1][0])).toContain("/api/v1/auth/logout");
  });
});
