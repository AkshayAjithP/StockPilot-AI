import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ActiveSessionsSection } from "../components/account/ActiveSessionsSection";

const mockClearSession = vi.fn();
const mockNavigate = vi.fn();

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({ clearSession: mockClearSession }),
}));

vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => mockNavigate };
});

const mockList = vi.fn();
const mockRevokeOne = vi.fn();
const mockRevokeOthers = vi.fn();

vi.mock("../api/auth", () => ({
  listActiveSessionsRequest: (...args: unknown[]) => mockList(...args),
  revokeSessionRequest: (...args: unknown[]) => mockRevokeOne(...args),
  revokeOtherSessionsRequest: (...args: unknown[]) => mockRevokeOthers(...args),
}));

const twoSessions = {
  total: 2,
  sessions: [
    {
      id: "sess-current",
      is_current: true,
      created_at: "2026-12-22T09:00:00Z",
      last_activity_at: "2026-12-22T10:00:00Z",
      expires_at: "2026-12-22T21:00:00Z",
      remember_me: false,
      browser: "Chrome",
      platform: "macOS",
      device_description: "Chrome on Mac",
      ip_address: "127.0.0.1",
    },
    {
      id: "sess-other",
      is_current: false,
      created_at: "2026-12-22T08:00:00Z",
      last_activity_at: "2026-12-22T09:30:00Z",
      expires_at: "2026-12-22T20:00:00Z",
      remember_me: false,
      browser: "Firefox",
      platform: "Windows",
      device_description: "Firefox on Windows PC",
      ip_address: "10.0.0.5",
    },
  ],
};

describe("ActiveSessionsSection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders active sessions with current indicator and device metadata", async () => {
    mockList.mockResolvedValue(twoSessions);
    render(
      <MemoryRouter>
        <ActiveSessionsSection />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Chrome on Mac")).toBeInTheDocument();
    });
    expect(screen.getByText("Current session")).toBeInTheDocument();
    expect(screen.getByText("Firefox on Windows PC")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /revoke all other sessions \(1\)/i })).toBeInTheDocument();
  });

  it("revokes an individual other session after confirmation", async () => {
    mockList.mockResolvedValue(twoSessions);
    mockRevokeOne.mockResolvedValue({ message: "Session revoked successfully.", revoked_current: false });
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <ActiveSessionsSection />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Firefox on Windows PC")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /^revoke$/i }));
    await waitFor(() => {
      expect(screen.getByText("Revoke session?")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /revoke session/i }));

    await waitFor(() => {
      expect(mockRevokeOne).toHaveBeenCalledWith("sess-other");
      expect(screen.getByText("Session revoked successfully.")).toBeInTheDocument();
    });
    expect(screen.queryByText("Firefox on Windows PC")).not.toBeInTheDocument();
  });

  it("revokes all other sessions with confirmation", async () => {
    mockList.mockResolvedValue(twoSessions);
    mockRevokeOthers.mockResolvedValue({ message: "Revoked 1 other active session.", revoked_count: 1 });
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <ActiveSessionsSection />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /revoke all other sessions \(1\)/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /revoke all other sessions \(1\)/i }));
    await waitFor(() => {
      expect(screen.getByText("Revoke all other sessions?")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: /revoke 1 session/i }));

    await waitFor(() => {
      expect(mockRevokeOthers).toHaveBeenCalled();
      expect(screen.getByText("Revoked 1 other active session.")).toBeInTheDocument();
    });
  });

  it("logs out and redirects to login when revoking current session", async () => {
    mockList.mockResolvedValue({ total: 1, sessions: [twoSessions.sessions[0]] });
    mockRevokeOne.mockResolvedValue({ message: "Current session revoked.", revoked_current: true });
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <ActiveSessionsSection />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /sign out this session/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /sign out this session/i }));
    await user.click(screen.getByRole("button", { name: /^sign out$/i }));

    await waitFor(() => {
      expect(mockClearSession).toHaveBeenCalled();
      expect(mockNavigate).toHaveBeenCalledWith("/login", expect.objectContaining({ replace: true }));
    });
  });

  it("shows empty and error states cleanly", async () => {
    mockList.mockResolvedValue({ total: 0, sessions: [] });
    const { unmount } = render(
      <MemoryRouter>
        <ActiveSessionsSection />
      </MemoryRouter>
    );
    await waitFor(() => {
      expect(screen.getByText(/no active sessions found/i)).toBeInTheDocument();
    });
    unmount();

    mockList.mockRejectedValue(new Error("Network failure"));
    render(
      <MemoryRouter>
        <ActiveSessionsSection />
      </MemoryRouter>
    );
    await waitFor(() => {
      expect(screen.getByText(/unable to load active sessions/i)).toBeInTheDocument();
    });
  });
});
