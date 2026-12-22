import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";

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
    role: "user",
  },
};

function renderCompanies() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/companies"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Company Management page", () => {
  it("restricts regular users from managing companies", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(regularUserAuth), { status: 200 })
    );

    renderCompanies();

    expect(
      await screen.findByRole("heading", { name: /super admin access required/i })
    ).toBeInTheDocument();
  });

  it("allows Super Admin to create, view, edit, and deactivate a company", async () => {
    const currentCompany: ManagedCompany = {
      id: superAdminAuth.user.company.id,
      code: "NORTHSTAR-LOGISTICS",
      name: "Northstar Logistics",
      slug: "northstar-logistics",
      email: null,
      phone: null,
      website: null,
      tax_id: null,
      address: null,
      city: null,
      state: null,
      postal_code: null,
      country: null,
      description: null,
      is_active: true,
      created_at: "2026-12-19T10:00:00Z",
      updated_at: "2026-12-19T10:00:00Z",
    };

    const createdCompany = {
      id: "comp-2",
      code: "COMP-PACIFIC",
      name: "Pacific Freight Corp",
      slug: "comp-pacific",
      email: "ops@pacificfreight.com",
      phone: "+1-555-014-3000",
      website: "https://pacificfreight.com",
      tax_id: "GST-88291044",
      address: "750 Harbor Blvd",
      city: "Seattle",
      state: "WA",
      postal_code: "98101",
      country: "United States",
      description: "West coast freight partner.",
      is_active: true,
      created_at: "2026-12-19T12:30:00Z",
      updated_at: "2026-12-19T12:30:00Z",
    };

    const updatedCompany = {
      ...createdCompany,
      name: "Pacific Freight Global",
      city: "Portland",
    };

    let currentList: ManagedCompany[] = [currentCompany];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/auth/me")) {
        return new Response(JSON.stringify(superAdminAuth), { status: 200 });
      }
      if (url.endsWith(`/api/v1/companies/${createdCompany.id}`) && method === "GET") {
        return new Response(JSON.stringify(updatedCompany), { status: 200 });
      }
      if (url.includes("/api/v1/companies/paginated") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: currentList,
            total: currentList.length,
            page: 1,
            page_size: 20,
            total_pages: currentList.length ? 1 : 0,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/companies") && method === "GET") {
        return new Response(JSON.stringify(currentList), { status: 200 });
      }
      if (url.endsWith("/api/v1/companies") && method === "POST") {
        currentList = [createdCompany, currentCompany];
        return new Response(JSON.stringify(createdCompany), { status: 201 });
      }
      if (url.endsWith(`/api/v1/companies/${createdCompany.id}`) && method === "PUT") {
        currentList = [updatedCompany, currentCompany];
        return new Response(JSON.stringify(updatedCompany), { status: 200 });
      }
      if (url.endsWith(`/api/v1/companies/${createdCompany.id}/status`) && method === "PATCH") {
        const toggled = { ...updatedCompany, is_active: false };
        currentList = [toggled, currentCompany];
        return new Response(JSON.stringify(toggled), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    const user = userEvent.setup();
    renderCompanies();

    expect(await screen.findByText("NORTHSTAR-LOGISTICS")).toBeInTheDocument();

    // Open Add Company form and verify required/optional labels and validation
    await user.click(screen.getByRole("button", { name: /add company/i }));
    expect(screen.getByText(/required fields\. all other fields are optional\./i)).toBeInTheDocument();
    expect(screen.getAllByText("Optional").length).toBe(10);

    await user.click(screen.getByRole("button", { name: /create company/i }));
    expect(screen.getByText(/company code is required\./i)).toBeInTheDocument();
    expect(screen.getByText(/company name is required\./i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/company code/i), "comp-pacific");
    await user.type(screen.getByLabelText(/company name/i), "Pacific Freight Corp");
    await user.type(screen.getByLabelText(/^email$/i), "ops@pacificfreight.com");
    await user.type(screen.getByLabelText(/description/i), "West coast freight partner.");
    await user.click(screen.getByRole("button", { name: /create company/i }));

    expect(await screen.findByText("Pacific Freight Corp")).toBeInTheDocument();
    expect(screen.getByText("COMP-PACIFIC")).toBeInTheDocument();

    // Edit newly created company (first Edit button)
    const editButtons = screen.getAllByRole("button", { name: /edit/i });
    await user.click(editButtons[0]);
    const nameInput = screen.getByLabelText(/company name/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Pacific Freight Global");
    await user.click(screen.getByRole("button", { name: /save changes/i }));

    expect(await screen.findByText("Pacific Freight Global")).toBeInTheDocument();

    // View company details
    const viewButtons = screen.getAllByRole("button", { name: /view/i });
    await user.click(viewButtons[0]);
    expect(await screen.findByText(/west coast freight partner\./i)).toBeInTheDocument();

    // Deactivate newly created company (current company's Deactivate button remains disabled)
    const deactivateButtons = screen.getAllByRole("button", { name: /deactivate/i });
    expect(deactivateButtons[0]).not.toBeDisabled();
    expect(deactivateButtons[1]).toBeDisabled();
    await user.click(deactivateButtons[0]);

    await waitFor(() => {
      expect(screen.getByText(/has been deactivated/i)).toBeInTheDocument();
    });
  });

  it("requires exact company name before enabling permanent delete confirmation", async () => {
    const otherCompany: ManagedCompany = {
      id: "comp-del-1",
      code: "DEL-CO",
      name: "Disposable Org",
      slug: "del-co",
      email: null,
      phone: null,
      website: null,
      tax_id: null,
      address: null,
      city: null,
      state: null,
      postal_code: null,
      country: null,
      description: null,
      is_active: true,
      created_at: "2026-12-19T10:00:00Z",
      updated_at: "2026-12-19T10:00:00Z",
    };

    let currentList: ManagedCompany[] = [otherCompany];
    let deletedPayload: string | null = null;
    let deletedCsrf: string | null = null;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/auth/me")) {
        return new Response(JSON.stringify(superAdminAuth), { status: 200 });
      }
      if (url.includes("/api/v1/companies/paginated") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: currentList,
            total: currentList.length,
            page: 1,
            page_size: 20,
            total_pages: currentList.length ? 1 : 0,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/companies") && method === "GET") {
        return new Response(JSON.stringify(currentList), { status: 200 });
      }
      if (url.endsWith(`/api/v1/companies/${otherCompany.id}`) && method === "DELETE") {
        deletedPayload = String(init?.body ?? "");
        const h = new Headers(init?.headers);
        deletedCsrf = h.get("X-CSRF-Token");
        currentList = [];
        return new Response(
          JSON.stringify({
            deleted_company_id: otherCompany.id,
            deleted_company_code: otherCompany.code,
            deleted_company_name: otherCompany.name,
            audit_id: "audit-1",
            result: "SUCCESS",
            deleted_counts: { companies: 1 },
            created_at: "2026-12-21T00:00:00Z",
          }),
          { status: 200 }
        );
      }
      return new Response("Not Found", { status: 404 });
    });

    const user = userEvent.setup();
    renderCompanies();

    expect(await screen.findByText("Disposable Org")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^delete$/i }));

    const confirmBtn = await screen.findByRole("button", { name: /permanently delete company/i });
    expect(confirmBtn).toBeDisabled();

    const confirmInput = screen.getByLabelText(/type.*disposable org.*to confirm/i);
    await user.type(confirmInput, "Wrong Name");
    expect(confirmBtn).toBeDisabled();

    await user.clear(confirmInput);
    await user.type(confirmInput, "Disposable Org");
    expect(confirmBtn).not.toBeDisabled();

    await user.click(confirmBtn);
    await waitFor(() => {
      expect(screen.getByText(/permanently deleted company "disposable org"/i)).toBeInTheDocument();
    });
    expect(deletedPayload).toBe(JSON.stringify({ confirmation_name: "Disposable Org" }));
    expect(deletedCsrf).toBe("test-csrf-token");
  });
});
