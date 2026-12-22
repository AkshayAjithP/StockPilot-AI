import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

const managerAuth = {
  user: {
    id: "44444444-4444-4444-4444-444444444444",
    email: "mgr@northstar.com",
    full_name: "Warehouse Manager",
    role: "warehouse_manager",
    is_active: true,
    last_login_at: "2026-12-20T10:00:00Z",
    company: {
      id: "22222222-2222-2222-2222-222222222222",
      name: "Northstar Logistics",
      slug: "northstar-logistics",
    },
    assigned_warehouse_ids: ["wh-1"],
  },
  csrf_token: "test-csrf",
};

const staffAuth = {
  ...managerAuth,
  user: {
    ...managerAuth.user,
    id: "55555555-5555-5555-5555-555555555555",
    email: "staff@northstar.com",
    full_name: "Warehouse Staff",
    role: "warehouse_staff",
  },
};

const sampleWarehouses = [
  {
    id: "wh-1",
    company_id: managerAuth.user.company.id,
    name: "Assigned Hub",
    code: "WH-1",
    address: "Dock 1",
    description: "Assigned site",
    is_active: true,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
  },
];

describe("Read-only RBAC for Warehouse Manager and Warehouse Staff", () => {
  it("shows read-only Warehouses and permitted nav items for Warehouse Manager", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(managerAuth), { status: 200 });
        }
        if (url.includes("/api/v1/warehouses/paginated")) {
          return new Response(
            JSON.stringify({
              items: sampleWarehouses,
              total: sampleWarehouses.length,
              page: 1,
              page_size: 20,
              total_pages: sampleWarehouses.length ? 1 : 0,
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/warehouses")) {
          return new Response(JSON.stringify(sampleWarehouses), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/warehouses"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(await screen.findByText("Assigned Hub")).toBeInTheDocument();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /add warehouse/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^edit$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /deactivate/i })).not.toBeInTheDocument();

    // Permitted sidebar items
    expect(screen.getByRole("link", { name: /^Warehouses$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Categories$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Products$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Suppliers$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^User Management$/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Companies$/i })).not.toBeInTheDocument();
  });

  it("hides Suppliers and blocks direct Suppliers access for Warehouse Staff", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(staffAuth), { status: 200 });
        }
        return new Response(JSON.stringify([]), { status: 200 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/suppliers"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(
      await screen.findByRole("heading", { name: /administrator access required/i })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Warehouses$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Categories$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Products$/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Suppliers$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^User Management$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Companies$/i })).not.toBeInTheDocument();
  });
});
