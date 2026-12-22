import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuditLogsPage } from "../pages/AuditLogsPage";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockFetchAuditLogs = vi.fn();
vi.mock("../api/auditLogs", () => ({
  fetchAuditLogs: (...args: unknown[]) => mockFetchAuditLogs(...args),
}));

const mockListCompanies = vi.fn();
vi.mock("../api/companies", () => ({
  listCompaniesRequest: (...args: unknown[]) => mockListCompanies(...args),
}));

const mockListWarehouses = vi.fn();
vi.mock("../api/warehouses", () => ({
  listWarehousesRequest: (...args: unknown[]) => mockListWarehouses(...args),
}));

const samplePage = {
  items: [
    {
      id: "evt-1",
      event_id: "evt_abc123",
      occurred_at: "2026-12-22T10:00:00Z",
      actor_user_id: "u1",
      actor_email_snapshot: "admin@test.com",
      actor_role_snapshot: "superadmin",
      company_id: null,
      company_name_snapshot: null,
      warehouse_id: null,
      action: "auth.login.succeeded",
      entity_type: "session",
      entity_id: "s1",
      entity_label: "admin@test.com",
      outcome: "SUCCESS",
      request_id: "req-xyz",
      source: "API",
      metadata_json: { remember_me: false },
      changes_json: {},
    },
  ],
  total: 1,
  page: 1,
  page_size: 25,
  total_pages: 1,
};

describe("AuditLogsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockListCompanies.mockResolvedValue([]);
    mockListWarehouses.mockResolvedValue([]);
  });

  it("blocks Warehouse Staff from viewing audit logs", () => {
    mockUseAuth.mockReturnValue({ user: { role: "warehouse_staff" } });
    render(
      <MemoryRouter>
        <AuditLogsPage />
      </MemoryRouter>
    );
    expect(screen.getByText(/access restricted/i)).toBeInTheDocument();
    expect(mockFetchAuditLogs).not.toHaveBeenCalled();
  });

  it("renders audit events and opens detail modal for Super Admin", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "superadmin" } });
    mockFetchAuditLogs.mockResolvedValue(samplePage);
    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <AuditLogsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("auth.login.succeeded")).toBeInTheDocument();
    });
    expect(screen.getAllByText("admin@test.com").length).toBeGreaterThanOrEqual(1);

    await user.click(screen.getByRole("button", { name: /view/i }));
    await waitFor(() => {
      expect(screen.getByText("Audit Event Details")).toBeInTheDocument();
    });
    expect(screen.getByText("req-xyz")).toBeInTheDocument();
  });

  it("shows empty state when no events match", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "company_admin" } });
    mockFetchAuditLogs.mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 25,
      total_pages: 0,
    });

    render(
      <MemoryRouter>
        <AuditLogsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/no audit events found/i)).toBeInTheDocument();
    });
  });

  it("shows error state when API fails", async () => {
    mockUseAuth.mockReturnValue({ user: { role: "superadmin" } });
    mockFetchAuditLogs.mockRejectedValue(new Error("Server error"));

    render(
      <MemoryRouter>
        <AuditLogsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Server error")).toBeInTheDocument();
    });
  });
});
