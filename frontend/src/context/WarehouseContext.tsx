import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { listCompaniesRequest } from "../api/companies";
import { listWarehousesRequest } from "../api/warehouses";
import type { ManagedCompany } from "../types/companies";
import type { Warehouse } from "../types/warehouses";
import { useAuth } from "./AuthContext";

interface PersistedScope {
  companyId: string;
  warehouseId: string;
}

interface WarehouseContextValue {
  companies: ManagedCompany[];
  warehouses: Warehouse[];
  selectedCompanyId: string;
  selectedWarehouseId: string;
  setSelectedCompanyId: (id: string) => void;
  setSelectedWarehouseId: (id: string) => void;
  isLoading: boolean;
  error: string | null;
  isLockedToSingleWarehouse: boolean;
}

const WarehouseContext = createContext<WarehouseContextValue | null>(null);

function storageKey(userId: string): string {
  return `sp:wh-scope:${userId}`;
}

function readPersisted(userId: string): PersistedScope {
  try {
    const raw = window.localStorage.getItem(storageKey(userId));
    if (!raw) return { companyId: "", warehouseId: "" };
    const parsed = JSON.parse(raw) as Partial<PersistedScope>;
    return {
      companyId: typeof parsed.companyId === "string" ? parsed.companyId : "",
      warehouseId: typeof parsed.warehouseId === "string" ? parsed.warehouseId : "",
    };
  } catch {
    return { companyId: "", warehouseId: "" };
  }
}

function writePersisted(userId: string, scope: PersistedScope): void {
  try {
    window.localStorage.setItem(storageKey(userId), JSON.stringify(scope));
  } catch {
    // Ignore storage quota / privacy mode errors
  }
}

export function WarehouseProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "superadmin";
  const isStaff = user?.role === "warehouse_staff";

  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [selectedCompanyId, setSelectedCompanyIdState] = useState("");
  const [selectedWarehouseId, setSelectedWarehouseIdState] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Restore user-scoped selection when user changes
  useEffect(() => {
    if (!user?.id) {
      setCompanies([]);
      setWarehouses([]);
      setSelectedCompanyIdState("");
      setSelectedWarehouseIdState("");
      return;
    }
    const persisted = readPersisted(user.id);
    setSelectedCompanyIdState(isSuperAdmin ? persisted.companyId : (user.company?.id ?? ""));
    setSelectedWarehouseIdState(persisted.warehouseId);
  }, [user?.id, isSuperAdmin, user?.company?.id]);

  // Fetch companies for superadmin only
  useEffect(() => {
    if (!user?.id || !isSuperAdmin) return;
    let active = true;
    listCompaniesRequest()
      .then((list) => {
        if (!active || !Array.isArray(list)) return;
        setCompanies(list.filter((c) => c.is_active));
        setSelectedCompanyIdState((prev) =>
          prev && !list.some((c) => c.id === prev) ? "" : prev
        );
      })
      .catch(() => {
        // Non-fatal: warehouse switcher degrades gracefully
      });
    return () => {
      active = false;
    };
  }, [user?.id, isSuperAdmin]);

  // Fetch authorized warehouses (strictly enforced by backend RBAC)
  useEffect(() => {
    if (!user?.id) return;
    let active = true;
    setIsLoading(true);
    setError(null);

    const queryCompany = isSuperAdmin && selectedCompanyId ? selectedCompanyId : undefined;
    listWarehousesRequest(queryCompany)
      .then((list) => {
        if (!active) return;
        const safeList = Array.isArray(list) ? list : [];
        setWarehouses(safeList);
        setSelectedWarehouseIdState((prev) => {
          if (isStaff && safeList.length === 1) {
            return safeList[0].id;
          }
          if (prev && !safeList.some((w) => w.id === prev)) {
            return "";
          }
          return prev;
        });
      })
      .catch(() => {
        if (!active) return;
        setError("Unable to load warehouses");
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => {
      active = false;
    };
  }, [user?.id, isSuperAdmin, isStaff, selectedCompanyId]);

  const setSelectedCompanyId = useCallback(
    (id: string) => {
      setSelectedCompanyIdState(id);
      setSelectedWarehouseIdState("");
      if (user?.id) {
        writePersisted(user.id, { companyId: id, warehouseId: "" });
      }
    },
    [user?.id]
  );

  const setSelectedWarehouseId = useCallback(
    (id: string) => {
      if (isStaff && warehouses.length <= 1) return;
      if (id && !warehouses.some((w) => w.id === id)) return;
      setSelectedWarehouseIdState(id);
      if (user?.id) {
        writePersisted(user.id, {
          companyId: isSuperAdmin ? selectedCompanyId : (user.company?.id ?? ""),
          warehouseId: id,
        });
      }
    },
    [isStaff, isSuperAdmin, selectedCompanyId, user?.company?.id, user?.id, warehouses]
  );

  const value = useMemo<WarehouseContextValue>(
    () => ({
      companies,
      warehouses,
      selectedCompanyId,
      selectedWarehouseId,
      setSelectedCompanyId,
      setSelectedWarehouseId,
      isLoading,
      error,
      isLockedToSingleWarehouse: isStaff && warehouses.length <= 1,
    }),
    [
      companies,
      warehouses,
      selectedCompanyId,
      selectedWarehouseId,
      setSelectedCompanyId,
      setSelectedWarehouseId,
      isLoading,
      error,
      isStaff,
    ]
  );

  return <WarehouseContext.Provider value={value}>{children}</WarehouseContext.Provider>;
}

const DEFAULT_FALLBACK: WarehouseContextValue = {
  companies: [],
  warehouses: [],
  selectedCompanyId: "",
  selectedWarehouseId: "",
  setSelectedCompanyId: () => {},
  setSelectedWarehouseId: () => {},
  isLoading: false,
  error: null,
  isLockedToSingleWarehouse: false,
};

export function useWarehouseContext(): WarehouseContextValue {
  return useContext(WarehouseContext) ?? DEFAULT_FALLBACK;
}
