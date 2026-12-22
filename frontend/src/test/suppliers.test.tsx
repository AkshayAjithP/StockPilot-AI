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
    role: "user",
  },
};

function renderSuppliers() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/suppliers"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Supplier Management page", () => {
  it("restricts regular users from managing suppliers", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(regularUserAuth), { status: 200 })
    );

    renderSuppliers();

    expect(
      await screen.findByRole("heading", { name: /administrator access required/i })
    ).toBeInTheDocument();
  });

  it("allows Super Admin to create, edit, filter, and deactivate a supplier", async () => {
    const createdSupplier = {
      id: "sup-1",
      code: "SUP-APEX-01",
      name: "Apex Industrial Supplies",
      contact_person: "Priya Nair",
      email: "orders@apexsupplies.com",
      phone: "+1-555-010-2000",
      alternate_phone: null,
      address: "100 Commerce Way",
      city: "Austin",
      state: "TX",
      postal_code: "78701",
      country: "United States",
      tax_id: "TAX-998877",
      website: "https://apexsupplies.com",
      notes: "Preferred vendor",
      is_active: true,
      created_at: "2026-12-19T12:30:00Z",
      updated_at: "2026-12-19T12:30:00Z",
    };

    const updatedSupplier = {
      ...createdSupplier,
      name: "Apex Industrial LLC",
      contact_person: "Rohan Mehta",
    };

    let currentSuppliers: typeof createdSupplier[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.includes("/api/v1/auth/me")) {
        return new Response(JSON.stringify(superAdminAuth), { status: 200 });
      }
      if (url.includes("/api/v1/companies")) {
        return new Response(
          JSON.stringify([
            {
              id: "22222222-2222-2222-2222-222222222222",
              name: "Northstar Logistics",
              code: "NSL",
              is_active: true,
            },
          ]),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/suppliers/paginated") && method === "GET") {
        return new Response(
          JSON.stringify({
            items: currentSuppliers,
            total: currentSuppliers.length,
            page: 1,
            page_size: 20,
            total_pages: currentSuppliers.length ? 1 : 0,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/suppliers") && method === "GET") {
        return new Response(JSON.stringify(currentSuppliers), { status: 200 });
      }
      if (url.endsWith("/api/v1/suppliers") && method === "POST") {
        currentSuppliers = [createdSupplier];
        return new Response(JSON.stringify(createdSupplier), { status: 201 });
      }
      if (url.endsWith(`/api/v1/suppliers/${createdSupplier.id}`) && method === "PUT") {
        currentSuppliers = [updatedSupplier];
        return new Response(JSON.stringify(updatedSupplier), { status: 200 });
      }
      if (url.endsWith(`/api/v1/suppliers/${createdSupplier.id}/status`) && method === "PATCH") {
        const toggled = { ...updatedSupplier, is_active: false };
        currentSuppliers = [toggled];
        return new Response(JSON.stringify(toggled), { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    const user = userEvent.setup();
    renderSuppliers();

    expect(await screen.findByText(/no suppliers yet/i)).toBeInTheDocument();

    // Open Add Supplier form and verify required/optional indicators and validation
    await user.click(screen.getByRole("button", { name: /add supplier/i }));
    expect(screen.getByText(/required fields\. all other fields are optional\./i)).toBeInTheDocument();
    expect(screen.getAllByText("Optional").length).toBe(12);

    await user.click(screen.getByRole("button", { name: /create supplier/i }));
    expect(screen.getByText(/supplier code is required\./i)).toBeInTheDocument();
    expect(screen.getByText(/supplier name is required\./i)).toBeInTheDocument();

    await user.type(screen.getByLabelText(/supplier code/i), "sup-apex-01");
    await user.type(screen.getByLabelText(/supplier name/i), "Apex Industrial Supplies");
    await user.type(screen.getByLabelText(/contact person/i), "Priya Nair");
    await user.type(screen.getByLabelText(/^email$/i), "orders@apexsupplies.com");
    await user.type(screen.getByLabelText(/^phone$/i), "+1-555-010-2000");
    await user.type(screen.getByLabelText(/tax \/ gst registration number/i), "TAX-998877");
    await user.type(screen.getByLabelText(/notes/i), "Preferred vendor");
    await user.click(screen.getByRole("button", { name: /create supplier/i }));

    expect(await screen.findByText("Apex Industrial Supplies")).toBeInTheDocument();
    expect(screen.getByText("SUP-APEX-01")).toBeInTheDocument();

    // Edit supplier
    await user.click(screen.getByRole("button", { name: /edit/i }));
    const nameInput = screen.getByLabelText(/supplier name/i);
    const contactInput = screen.getByLabelText(/contact person/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Apex Industrial LLC");
    await user.clear(contactInput);
    await user.type(contactInput, "Rohan Mehta");
    await user.click(screen.getByRole("button", { name: /save changes/i }));

    expect(await screen.findByText("Apex Industrial LLC")).toBeInTheDocument();
    expect(screen.getByText("Rohan Mehta")).toBeInTheDocument();

    // Deactivate supplier
    await user.click(screen.getByRole("button", { name: /deactivate/i }));
    await waitFor(() => {
      expect(screen.getByText(/has been deactivated/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^activate$/i })).toBeInTheDocument();
  });
});
