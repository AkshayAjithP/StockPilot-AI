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

function renderCategories() {
  return render(
    <MemoryRouter initialEntries={["/dashboard/categories"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Category Management page", () => {
  it("restricts regular users from managing categories", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(regularUserAuth), { status: 200 })
    );

    renderCategories();

    expect(
      await screen.findByRole("heading", { name: /administrator access required/i })
    ).toBeInTheDocument();
  });

  it("allows Super Admin to create, edit (with description), and deactivate a category", async () => {
    const created = {
      id: "66666666-6666-6666-6666-666666666666",
      name: "Electronics",
      code: "CAT-ELEC",
      description: "Sensors and control units",
      is_active: true,
      created_at: "2026-12-19T12:30:00Z",
      updated_at: "2026-12-19T12:30:00Z",
    };

    const updated = {
      ...created,
      name: "Industrial Electronics",
      description: "PLCs, sensors, and cables",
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
        if (url.includes("/api/v1/categories/paginated") && method === "GET") {
          return new Response(
            JSON.stringify({ items: [], total: 0, page: 1, page_size: 20, total_pages: 0 }),
            { status: 200 }
          );
        }
        if (url.includes("/api/v1/categories") && method === "GET") {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.includes("/api/v1/categories") && method === "POST") {
          return new Response(JSON.stringify(created), { status: 201 });
        }
        if (url.includes("/api/v1/categories") && method === "PUT") {
          return new Response(JSON.stringify(updated), { status: 200 });
        }
        if (url.includes("/api/v1/categories") && method === "PATCH") {
          return new Response(JSON.stringify({ ...updated, is_active: false }), {
            status: 200,
          });
        }
        return new Response(null, { status: 404 });
      });

    const user = userEvent.setup();
    renderCategories();

    expect(await screen.findByText(/no categories yet/i)).toBeInTheDocument();

    // Create category with description
    await user.click(screen.getByRole("button", { name: /add category/i }));
    await user.type(screen.getByLabelText(/category name/i), "Electronics");
    await user.type(screen.getByLabelText(/category code/i), "cat-elec");
    await user.type(screen.getByLabelText(/description/i), "Sensors and control units");
    await user.click(screen.getByRole("button", { name: /create category/i }));

    expect(await screen.findByText("Electronics")).toBeInTheDocument();
    expect(screen.getByText("Sensors and control units")).toBeInTheDocument();

    // Edit category description
    await user.click(screen.getByRole("button", { name: /edit/i }));
    const nameInput = screen.getByLabelText(/category name/i);
    const descInput = screen.getByLabelText(/description/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Industrial Electronics");
    await user.clear(descInput);
    await user.type(descInput, "PLCs, sensors, and cables");
    await user.click(screen.getByRole("button", { name: /save changes/i }));

    expect(await screen.findByText("Industrial Electronics")).toBeInTheDocument();
    expect(screen.getByText("PLCs, sensors, and cables")).toBeInTheDocument();

    // Deactivate category
    await user.click(screen.getByRole("button", { name: /deactivate/i }));
    await waitFor(() => {
      expect(screen.getByText(/has been deactivated/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^activate$/i })).toBeInTheDocument();
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(6);
  });
});
