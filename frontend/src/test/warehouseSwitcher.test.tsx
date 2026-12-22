import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GlobalWarehouseSwitcher } from "../components/layout/GlobalWarehouseSwitcher";
import { WarehouseProvider } from "../context/WarehouseContext";

const mockUseAuth = vi.fn();
vi.mock("../context/AuthContext", () => ({
  useAuth: () => mockUseAuth(),
}));

const mockListCompanies = vi.fn();
vi.mock("../api/companies", () => ({
  listCompaniesRequest: () => mockListCompanies(),
}));

const mockListWarehouses = vi.fn();
vi.mock("../api/warehouses", () => ({
  listWarehousesRequest: (cid?: string) => mockListWarehouses(cid),
}));

describe("GlobalWarehouseSwitcher (G-11)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
  });

  it("allows Company Admin to switch warehouses and persists selection", async () => {
    mockUseAuth.mockReturnValue({
      user: { id: "u1", role: "company_admin", company: { id: "c1", name: "Co1" } },
    });
    mockListWarehouses.mockResolvedValue([
      { id: "w1", code: "WH1", name: "Main" },
      { id: "w2", code: "WH2", name: "North" },
    ]);

    render(
      <WarehouseProvider>
        <GlobalWarehouseSwitcher />
      </WarehouseProvider>
    );

    const select = await screen.findByLabelText("Global warehouse switcher");
    await waitFor(() => expect(screen.getByText("WH1 · Main")).toBeInTheDocument());
    fireEvent.change(select, { target: { value: "w2" } });
    expect((select as HTMLSelectElement).value).toBe("w2");
    expect(window.localStorage.getItem("sp:wh-scope:u1")).toContain("w2");
  });

  it("locks Warehouse Staff to their single assigned warehouse", async () => {
    mockUseAuth.mockReturnValue({
      user: { id: "u2", role: "warehouse_staff", company: { id: "c1", name: "Co1" } },
    });
    mockListWarehouses.mockResolvedValue([{ id: "w1", code: "WH1", name: "Main" }]);

    render(
      <WarehouseProvider>
        <GlobalWarehouseSwitcher />
      </WarehouseProvider>
    );

    expect(await screen.findByTestId("locked-warehouse-pill")).toHaveTextContent("WH1 · Main");
  });
});
