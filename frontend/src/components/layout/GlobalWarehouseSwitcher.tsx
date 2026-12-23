import { Building2, ChevronDown, Warehouse } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { useWarehouseContext } from "../../context/WarehouseContext";

export function GlobalWarehouseSwitcher() {
  const { user } = useAuth();
  const {
    companies,
    warehouses,
    selectedCompanyId,
    selectedWarehouseId,
    setSelectedCompanyId,
    setSelectedWarehouseId,
    isLoading,
    error,
    isLockedToSingleWarehouse,
  } = useWarehouseContext();

  const isSuperAdmin = user?.role === "superadmin";

  if (error) {
    return (
      <div className="sp-warehouse-pill is-error" title={error}>
        <Warehouse size={16} strokeWidth={1.75} aria-hidden="true" />
        <span>Warehouses unavailable</span>
      </div>
    );
  }

  if (isLockedToSingleWarehouse) {
    const wh = warehouses[0];
    return (
      <div
        className="sp-warehouse-pill is-locked"
        title="Assigned warehouse (read-only scope)"
        data-testid="locked-warehouse-pill"
      >
        <Warehouse size={16} strokeWidth={1.75} aria-hidden="true" />
        <span>{wh ? `${wh.code} · ${wh.name}` : isLoading ? "Loading…" : "No warehouse"}</span>
      </div>
    );
  }

  return (
    <div className="sp-scope">
      {isSuperAdmin && companies.length > 0 ? (
        <label className="sp-warehouse-pill">
          <Building2 size={16} strokeWidth={1.75} aria-hidden="true" />
          <select
            aria-label="Global company filter"
            className="sp-scope-select"
            value={selectedCompanyId}
            onChange={(e) => setSelectedCompanyId(e.target.value)}
          >
            <option value="">All Companies</option>
            {companies.map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} · {c.name}
              </option>
            ))}
          </select>
          <ChevronDown className="sp-scope-chevron" size={16} strokeWidth={1.75} aria-hidden="true" />
        </label>
      ) : null}

      <label className="sp-warehouse-pill">
        <Warehouse size={16} strokeWidth={1.75} aria-hidden="true" />
        <select
          aria-label="Global warehouse switcher"
          className="sp-scope-select"
          value={selectedWarehouseId}
          disabled={isLoading}
          onChange={(e) => setSelectedWarehouseId(e.target.value)}
        >
          <option value="">{isLoading ? "Loading…" : "All Warehouses"}</option>
          {warehouses.map((w) => (
            <option key={w.id} value={w.id}>
              {w.code} · {w.name}
            </option>
          ))}
        </select>
        <ChevronDown className="sp-scope-chevron" size={16} strokeWidth={1.75} aria-hidden="true" />
      </label>
    </div>
  );
}
