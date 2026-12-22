import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../context/AuthContext";
import type { ManagedUser } from "../types/users";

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
    assigned_warehouse_ids: [],
  },
  csrf_token: "test-csrf-token",
};

const staffAuth = {
  ...superAdminAuth,
  user: {
    ...superAdminAuth.user,
    id: "33333333-3333-3333-3333-333333333333",
    email: "staff@northstar-logistics.com",
    full_name: "Warehouse Staff",
    role: "warehouse_staff",
    assigned_warehouse_ids: ["aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"],
  },
};

const metadataFixture = {
  creatable_roles: [
    "superadmin",
    "company_admin",
    "warehouse_manager",
    "warehouse_staff",
  ],
  companies: [
    {
      id: "22222222-2222-2222-2222-222222222222",
      name: "Northstar Logistics",
      code: "NSL",
      is_active: true,
    },
  ],
  warehouses: [
    {
      id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
      company_id: "22222222-2222-2222-2222-222222222222",
      name: "North Hub",
      code: "WH-NORTH",
      is_active: true,
    },
    {
      id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      company_id: "22222222-2222-2222-2222-222222222222",
      name: "South Hub",
      code: "WH-SOUTH",
      is_active: true,
    },
  ],
};

const initialUsers: ManagedUser[] = [
  {
    id: superAdminAuth.user.id,
    company_id: superAdminAuth.user.company.id,
    full_name: superAdminAuth.user.full_name,
    email: superAdminAuth.user.email,
    role: "superadmin",
    is_active: true,
    created_at: "2026-12-19T10:00:00Z",
    company: metadataFixture.companies[0],
    assigned_warehouse_ids: [],
    assigned_warehouses: [],
  },
];

describe("User Management page", () => {
  it("allows Super Admin to create a Warehouse Manager with multiple warehouses", async () => {
    let users = [...initialUsers];
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return new Response(JSON.stringify(superAdminAuth), { status: 200 });
      }
      if (url.endsWith("/api/v1/users/metadata")) {
        return new Response(JSON.stringify(metadataFixture), { status: 200 });
      }
      if (url.includes("/api/v1/users") && init?.method === "POST") {
        const body = JSON.parse(String(init.body));
        const created = {
          id: "44444444-4444-4444-4444-444444444444",
          company_id: body.company_id ?? metadataFixture.companies[0].id,
          full_name: body.full_name,
          email: body.email.toLowerCase(),
          role: body.role,
          is_active: body.is_active,
          created_at: "2026-12-19T11:00:00Z",
          company: metadataFixture.companies[0],
          assigned_warehouse_ids: body.warehouse_ids,
          assigned_warehouses: metadataFixture.warehouses.filter((w) =>
            body.warehouse_ids.includes(w.id)
          ),
        };
        users = [created, ...users];
        return new Response(JSON.stringify(created), { status: 201 });
      }
      if (url.includes("/api/v1/users/paginated")) {
        return new Response(
          JSON.stringify({
            items: users,
            total: users.length,
            page: 1,
            page_size: 20,
            total_pages: users.length ? 1 : 0,
          }),
          { status: 200 }
        );
      }
      if (url.includes("/api/v1/users")) {
        return new Response(JSON.stringify(users), { status: 200 });
      }
      return new Response(null, { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/dashboard/user-management"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(await screen.findByText("admin@northstar-logistics.com")).toBeInTheDocument();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /add user/i }));

    await user.type(screen.getByLabelText(/full name/i), "Maya Patel");
    await user.type(screen.getByLabelText(/email address/i), "maya@northstar.com");
    await user.type(screen.getByLabelText(/initial password/i), "UserPassword123");
    await user.selectOptions(screen.getByLabelText(/^role/i), "warehouse_manager");

    // Multi-select checkboxes appear for Warehouse Manager
    await user.click(screen.getByLabelText(/WH-NORTH/i));
    await user.click(screen.getByLabelText(/WH-SOUTH/i));
    await user.click(screen.getByRole("button", { name: /create user/i }));

    await waitFor(() => {
      expect(screen.getByText("maya@northstar.com")).toBeInTheDocument();
      expect(screen.getByText(/Created user Maya Patel/i)).toBeInTheDocument();
    });
  });

  it("enforces single-warehouse validation for Warehouse Staff", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(superAdminAuth), { status: 200 });
        }
        if (url.endsWith("/api/v1/users/metadata")) {
          return new Response(JSON.stringify(metadataFixture), { status: 200 });
        }
        if (url.includes("/api/v1/users/paginated")) {
          return new Response(
            JSON.stringify({
              items: initialUsers,
              total: initialUsers.length,
              page: 1,
              page_size: 20,
              total_pages: initialUsers.length ? 1 : 0,
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/users")) {
          return new Response(JSON.stringify(initialUsers), { status: 200 });
        }
        return new Response(null, { status: 404 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/user-management"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await screen.findByText("admin@northstar-logistics.com");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /add user/i }));

    await user.type(screen.getByLabelText(/full name/i), "Sam Staff");
    await user.type(screen.getByLabelText(/email address/i), "sam@northstar.com");
    await user.type(screen.getByLabelText(/initial password/i), "UserPassword123");
    await user.click(screen.getByRole("button", { name: /create user/i }));

    expect(
      await screen.findByText(/Warehouse Staff must be assigned to exactly one warehouse/i)
    ).toBeInTheDocument();
  });

  it("blocks Warehouse Staff from User Management and hides admin nav items", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(staffAuth), { status: 200 });
        }
        return new Response(null, { status: 404 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/user-management"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/You do not have permission to access User Management/i)
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /User Management/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Companies/i })).not.toBeInTheDocument();
  });

  it("filters warehouses strictly by selected company, clears on change, handles empty/inactive states, and loads edit mode", async () => {
    const multiCompanyMetadata = {
      creatable_roles: metadataFixture.creatable_roles,
      companies: [
        ...metadataFixture.companies,
        {
          id: "33333333-3333-3333-3333-333333333333",
          name: "Pacific Corp",
          code: "PAC",
          is_active: true,
        },
        {
          id: "44444444-4444-4444-4444-444444444444",
          name: "Empty Co",
          code: "EMP",
          is_active: true,
        },
      ],
      warehouses: [
        ...metadataFixture.warehouses,
        {
          id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
          company_id: "22222222-2222-2222-2222-222222222222",
          name: "Closed Hub",
          code: "WH-CLOSED",
          is_active: false,
        },
        {
          id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
          company_id: "33333333-3333-3333-3333-333333333333",
          name: "Pacific Hub",
          code: "PAC-HUB",
          is_active: true,
        },
      ],
    };

    const existingManager: ManagedUser = {
      id: "55555555-5555-5555-5555-555555555555",
      company_id: "22222222-2222-2222-2222-222222222222",
      full_name: "Existing Manager",
      email: "mgr@northstar-logistics.com",
      role: "warehouse_manager",
      is_active: true,
      created_at: "2026-12-19T10:30:00Z",
      company: multiCompanyMetadata.companies[0],
      assigned_warehouse_ids: ["aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"],
      assigned_warehouses: [multiCompanyMetadata.warehouses[0]],
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/v1/auth/me")) {
          return new Response(JSON.stringify(superAdminAuth), { status: 200 });
        }
        if (url.endsWith("/api/v1/users/metadata")) {
          return new Response(JSON.stringify(multiCompanyMetadata), { status: 200 });
        }
        if (url.includes("/api/v1/users/paginated")) {
          const all = [...initialUsers, existingManager];
          return new Response(
            JSON.stringify({
              items: all,
              total: all.length,
              page: 1,
              page_size: 20,
              total_pages: 1,
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/users")) {
          return new Response(JSON.stringify([...initialUsers, existingManager]), {
            status: 200,
          });
        }
        return new Response(null, { status: 404 });
      })
    );

    render(
      <MemoryRouter initialEntries={["/dashboard/user-management"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await screen.findByText("Existing Manager");
    const user = userEvent.setup();

    // Edit mode loads existing company and warehouse assignments
    const editButtons = screen.getAllByRole("button", { name: /^edit$/i });
    await user.click(editButtons[1]);
    const companySelect = screen.getByLabelText(/^company/i);
    expect(companySelect).toHaveValue(
      "22222222-2222-2222-2222-222222222222"
    );
    expect(screen.getByLabelText(/WH-NORTH/i)).toBeChecked();
    expect(screen.queryByLabelText(/PAC-HUB/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/WH-CLOSED/i)).not.toBeInTheDocument();

    // Switching to Pacific Corp clears WH-NORTH and shows only PAC-HUB
    await user.selectOptions(
      companySelect,
      "33333333-3333-3333-3333-333333333333"
    );
    expect(screen.queryByLabelText(/WH-NORTH/i)).not.toBeInTheDocument();
    expect(screen.getByLabelText(/PAC-HUB/i)).not.toBeChecked();

    // Switching to Company Admin previews PAC-HUB as automatically accessible
    await user.selectOptions(screen.getByLabelText(/^role/i), "company_admin");
    expect(screen.getByText(/PAC-HUB · Pacific Hub/i)).toBeInTheDocument();

    // Switching to Warehouse Staff on Empty Co shows empty state and disables select
    await user.selectOptions(screen.getByLabelText(/^role/i), "warehouse_staff");
    await user.selectOptions(
      companySelect,
      "44444444-4444-4444-4444-444444444444"
    );
    expect(
      screen.getByText(/No active warehouses available for the selected company/i)
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/assigned warehouse/i)).toBeDisabled();

    // Clearing company disables staff select and shows prompt
    await user.selectOptions(companySelect, "");
    expect(screen.getByLabelText(/assigned warehouse/i)).toBeDisabled();
  });
});
