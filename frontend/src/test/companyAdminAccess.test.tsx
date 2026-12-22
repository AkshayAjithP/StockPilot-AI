import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";

const companyAdminAuth = {
  user: {
    id: "22222222-2222-2222-2222-222222222222",
    email: "ca@pacific.com",
    full_name: "Pacific Company Admin",
    role: "company_admin",
    is_active: true,
    last_login_at: "2026-12-20T09:00:00Z",
    company: {
      id: "33333333-3333-3333-3333-333333333333",
      name: "Pacific Corp",
      slug: "pacific-corp",
    },
    assigned_warehouse_ids: [],
  },
  csrf_token: "test-csrf-token",
};

describe("Company Admin operational access", () => {
  it("renders Warehouses, Categories, Products, and Suppliers for Company Admin and hides Companies nav", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(companyAdminAuth), { status: 200 });
        }
        if (url.includes("/api/v1/warehouses/paginated")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "w1",
                  company_id: companyAdminAuth.user.company.id,
                  name: "Pacific Hub",
                  code: "WH-PAC",
                  address: "Dock 1",
                  description: null,
                  is_active: true,
                  created_at: "2026-12-20T09:00:00Z",
                },
              ],
              total: 1,
              page: 1,
              page_size: 20,
              total_pages: 1,
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/warehouses")) {
          return new Response(
            JSON.stringify([
              {
                id: "w1",
                company_id: companyAdminAuth.user.company.id,
                name: "Pacific Hub",
                code: "WH-PAC",
                address: "Dock 1",
                description: null,
                is_active: true,
                created_at: "2026-12-20T09:00:00Z",
              },
            ]),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/categories/paginated")) {
          return new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }), { status: 200 });
        }
        if (url.includes("/api/v1/categories")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.includes("/api/v1/products/paginated")) {
          return new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }), { status: 200 });
        }
        if (url.includes("/api/v1/products")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.includes("/api/v1/suppliers/paginated")) {
          return new Response(JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }), { status: 200 });
        }
        if (url.includes("/api/v1/suppliers")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        return new Response(null, { status: 404 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/warehouses"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(await screen.findByText("Pacific Hub")).toBeInTheDocument();
    expect(screen.queryByText(/access required/i)).not.toBeInTheDocument();

    // Sidebar shows Warehouses, Categories, Products, Suppliers, User Management, but hides Companies
    expect(screen.getByRole("link", { name: /^Warehouses$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Categories$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Products$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Suppliers$/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^User Management$/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Companies$/i })).not.toBeInTheDocument();
  });

  it("still blocks Company Admin from Companies management page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(companyAdminAuth), { status: 200 });
        }
        return new Response(null, { status: 404 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/companies"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/Super Admin access required/i)
    ).toBeInTheDocument();
  });
});
