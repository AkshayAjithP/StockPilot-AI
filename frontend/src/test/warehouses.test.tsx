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

function renderWarehouses() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/warehouses"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Warehouse Management page", () => {
  it("restricts regular users from managing warehouses", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(regularUserAuth), { status: 200 })
    );

    renderWarehouses();

    expect(
      await screen.findByRole("heading", { name: /administrator access required/i })
    ).toBeInTheDocument();
  });

  it("allows Super Admin to create, edit (with description), and deactivate a warehouse", async () => {
    const created = {
      id: "55555555-5555-5555-5555-555555555555",
      name: "Central Hub",
      code: "WH-CENTRAL-01",
      address: "450 Industrial Pkwy",
      description: "Primary pallet storage",
      is_active: true,
      created_at: "2026-12-19T12:30:00Z",
      updated_at: "2026-12-19T12:30:00Z",
    };

    const updated = {
      ...created,
      name: "Central Hub North",
      description: "Expanded cross-docking bay",
    };

    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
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
        if (url.includes("/api/v1/warehouses/paginated") && method === "GET") {
          return new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/warehouses") && method === "GET") {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.includes("/api/v1/warehouses") && method === "POST") {
          return new Response(JSON.stringify(created), { status: 201 });
        }
        if (url.includes("/api/v1/warehouses") && method === "PUT") {
          return new Response(JSON.stringify(updated), { status: 200 });
        }
        if (url.includes("/api/v1/warehouses") && method === "PATCH") {
          return new Response(JSON.stringify({ ...updated, is_active: false }), {
            status: 200,
          });
        }
        return new Response(null, { status: 404 });
      });

    const user = userEvent.setup();
    renderWarehouses();

    expect(await screen.findByText(/no warehouses yet/i)).toBeInTheDocument();

    // Create warehouse with description
    await user.click(screen.getByRole("button", { name: /add warehouse/i }));
    await user.type(screen.getByLabelText(/warehouse name/i), "Central Hub");
    await user.type(screen.getByLabelText(/warehouse code/i), "wh-central-01");
    await user.type(screen.getByLabelText(/location \/ address/i), "450 Industrial Pkwy");
    await user.type(screen.getByLabelText(/description/i), "Primary pallet storage");
    await user.click(screen.getByRole("button", { name: /create warehouse/i }));

    expect(await screen.findByText("Central Hub")).toBeInTheDocument();
    expect(screen.getByText("Primary pallet storage")).toBeInTheDocument();

    // Edit warehouse description
    await user.click(screen.getByRole("button", { name: /edit/i }));
    const nameInput = screen.getByLabelText(/warehouse name/i);
    const descInput = screen.getByLabelText(/description/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Central Hub North");
    await user.clear(descInput);
    await user.type(descInput, "Expanded cross-docking bay");
    await user.click(screen.getByRole("button", { name: /save changes/i }));

    expect(await screen.findByText("Central Hub North")).toBeInTheDocument();
    expect(screen.getByText("Expanded cross-docking bay")).toBeInTheDocument();

    // Deactivate warehouse
    await user.click(screen.getByRole("button", { name: /deactivate/i }));
    await waitFor(() => {
      expect(screen.getByText(/has been deactivated/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^activate$/i })).toBeInTheDocument();
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(6);
  });
});
