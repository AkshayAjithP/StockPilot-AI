import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../context/AuthContext";
import { SettingsPage } from "../pages/SettingsPage";
import type { CompanySettings } from "../types/settings";

const sampleSettings: CompanySettings = {
  company_id: "co-1",
  company_code: "ALPHA",
  company_name: "Alpha Logistics",
  base_currency: "INR",
  timezone: "UTC",
  fiscal_year_start_month: 4,
  default_warehouse_id: "wh-1",
  default_warehouse: { id: "wh-1", code: "WH-1", name: "Main Hub", is_active: true },
  negative_stock_policy: "BLOCK",
  purchase_order_prefix: "PO",
  sales_order_prefix: "SO",
  stock_transfer_prefix: "TR",
  costing_available: false,
  costing_note: "Perpetual inventory costing is not yet available.",
  security_policy: {
    password_hashing: "Argon2id",
    csrf_protection_enabled: true,
    session_ttl_hours: 12,
    remember_me_ttl_days: 30,
    login_max_failed_attempts: 5,
    login_account_lockout_minutes: 15,
    login_ip_max_failed_attempts: 20,
    login_ip_window_minutes: 15,
  },
  created_at: null,
  updated_at: null,
};

function makeAuth(role: string) {
  return {
    user: {
      id: "u-1",
      email: "admin@alpha.com",
      full_name: "Alpha Admin",
      role,
      is_active: true,
      last_login_at: "2026-12-22T05:00:00Z",
      company: role === "superadmin" ? null : { id: "co-1", name: "Alpha Logistics", slug: "alpha" },
    },
    csrf_token: "csrf-123",
  };
}

function renderSettings() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/settings"]}>
      <AuthProvider>
        <SettingsPage />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("SettingsPage (G-03)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Company Admin settings, tracks unsaved changes, and saves updates", async () => {
    let savedBody: string | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuth("company_admin")), { status: 200 }));
      }
      if (url.includes("/api/v1/warehouses")) {
        return Promise.resolve(
          new Response(JSON.stringify([{ id: "wh-1", code: "WH-1", name: "Main Hub", is_active: true }]), { status: 200 })
        );
      }
      if (url.includes("/api/v1/settings/company") && init?.method === "PUT") {
        savedBody = String(init.body ?? "");
        return Promise.resolve(
          new Response(JSON.stringify({ ...sampleSettings, base_currency: "USD" }), { status: 200 })
        );
      }
      if (url.includes("/api/v1/settings/company")) {
        return Promise.resolve(new Response(JSON.stringify(sampleSettings), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    const user = userEvent.setup();
    renderSettings();

    const currency = await screen.findByLabelText(/base currency/i);
    expect(screen.queryByLabelText(/target company/i)).not.toBeInTheDocument();
    expect(screen.getByText(/all changes saved/i)).toBeInTheDocument();

    await user.selectOptions(currency, "USD");
    expect(screen.getByText(/you have unsaved changes/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /save settings/i }));
    expect(await screen.findByText(/settings saved successfully/i)).toBeInTheDocument();
    expect(savedBody).toContain('"base_currency":"USD"');
  });

  it("shows company selector for Super Admin and validates distinct document prefixes", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuth("superadmin")), { status: 200 }));
      }
      if (url.includes("/api/v1/companies")) {
        return Promise.resolve(
          new Response(JSON.stringify([{ id: "co-1", code: "ALPHA", name: "Alpha Logistics", is_active: true }]), { status: 200 })
        );
      }
      if (url.includes("/api/v1/warehouses")) {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url.includes("/api/v1/settings/company")) {
        return Promise.resolve(new Response(JSON.stringify(sampleSettings), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    const user = userEvent.setup();
    renderSettings();

    expect(await screen.findByLabelText(/target company/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /documents/i }));

    const soInput = await screen.findByLabelText(/sales order prefix/i);
    await user.clear(soInput);
    await user.type(soInput, "PO");
    await user.click(screen.getByRole("button", { name: /save settings/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/must be distinct/i);
  });

  it("blocks Warehouse Manager from editing company settings and links to Account Settings", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuth("warehouse_manager")), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    renderSettings();

    expect(await screen.findByText(/only be managed by a company admin or super admin/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /account settings/i })).toHaveAttribute(
      "href",
      "/dashboard/account-settings"
    );
  });

  it("shows read-only security policy and honest costing unavailable notice", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/me")) {
        return Promise.resolve(new Response(JSON.stringify(makeAuth("company_admin")), { status: 200 }));
      }
      if (url.includes("/api/v1/warehouses")) {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
      }
      if (url.includes("/api/v1/settings/company")) {
        return Promise.resolve(new Response(JSON.stringify(sampleSettings), { status: 200 }));
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    });

    const user = userEvent.setup();
    renderSettings();

    await screen.findByLabelText(/base currency/i);
    await user.click(screen.getByRole("tab", { name: /inventory/i }));
    expect(await screen.findByText(/perpetual inventory costing \(fifo/i)).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /security/i }));
    await waitFor(() => {
      expect(screen.getByText("Argon2id")).toBeInTheDocument();
      expect(screen.getByText(/5 attempts \/ 15 min/i)).toBeInTheDocument();
    });
  });
});
