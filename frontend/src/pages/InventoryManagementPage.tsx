import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Boxes,
  ClipboardCheck,
  ClipboardList,
  History,
  LayoutGrid,
  Plus,
  RotateCcw,
  ShieldAlert,
  SlidersHorizontal,
} from "lucide-react";
import { listCategoriesRequest } from "../api/categories";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import {
  getInventorySummary,
  listInventory,
  listStockLedger,
} from "../api/inventory";
import { listProductsRequest } from "../api/products";
import { listWarehousesRequest } from "../api/warehouses";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  Tabs,
  type TabItem,
} from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useWarehouseContext } from "../context/WarehouseContext";
import type { Category } from "../types/categories";
import type { ManagedCompany } from "../types/companies";
import type {
  InventoryBalanceItem,
  InventoryListFilters,
  InventorySummary,
  PaginatedResponse,
  StockLedgerFilters,
  StockLedgerItem,
} from "../types/inventory";
import type { Product } from "../types/products";
import type { Warehouse } from "../types/warehouses";
import { DocumentReversalsTab } from "../components/reversals/DocumentReversalsTab";
import { AdjustmentApprovalsTab } from "./inventory/AdjustmentApprovalsTab";
import { CycleCountingTab } from "./inventory/CycleCountingTab";
import { InventoryDetailDialog } from "./inventory/InventoryDetailDialog";
import { InventoryListingTab } from "./inventory/InventoryListingTab";
import { InventoryOverviewTab } from "./inventory/InventoryOverviewTab";
import { OpeningStockDialog } from "./inventory/OpeningStockDialog";
import { StockAdjustmentDialog } from "./inventory/StockAdjustmentDialog";
import { StockLedgerTab } from "./inventory/StockLedgerTab";

type InventoryTabId = "overview" | "listing" | "ledger" | "approvals" | "cycle-counts" | "reversals";

const INVENTORY_READ_ROLES = new Set([
  "superadmin",
  "company_admin",
  "warehouse_manager",
  "warehouse_staff",
]);

const DEFAULT_PAGE_SIZE = 20;

export function InventoryManagementPage() {
  const { user: currentUser } = useAuth();
  const {
    selectedCompanyId: globalCompanyId,
    selectedWarehouseId: globalWarehouseId,
  } = useWarehouseContext();
  const role = currentUser?.role ?? "";

  const isSuperAdmin = role === "superadmin";
  const isCompanyAdmin = role === "company_admin";
  const isWarehouseManager = role === "warehouse_manager";

  const canRead = INVENTORY_READ_ROLES.has(role);
  const canRecordOpeningStock = isSuperAdmin || isCompanyAdmin;
  const canSetThreshold = isSuperAdmin || isCompanyAdmin;
  const canReconcile = isSuperAdmin || isCompanyAdmin;
  const canAdjust = isSuperAdmin || isCompanyAdmin || isWarehouseManager;
  const canReverse = isSuperAdmin || isCompanyAdmin || isWarehouseManager;

  const [activeTab, setActiveTab] = useState<InventoryTabId>("overview");
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  // Reference master data
  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [allWarehouses, setAllWarehouses] = useState<Warehouse[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [products, setProducts] = useState<Product[]>([]);

  // Overview state
  const [overviewCompanyFilter, setOverviewCompanyFilter] = useState("all");
  const [overviewWarehouseFilter, setOverviewWarehouseFilter] = useState("all");
  const [summary, setSummary] = useState<InventorySummary | null>(null);

  useEffect(() => {
    const nextWh = globalWarehouseId || "all";
    setOverviewWarehouseFilter(nextWh);
    setListingFilters((prev) => ({ ...prev, warehouse_id: nextWh, page: 1 }));
    setLedgerFilters((prev) => ({ ...prev, warehouse_id: nextWh, page: 1 }));
  }, [globalWarehouseId]);

  useEffect(() => {
    if (!isSuperAdmin) return;
    const nextCo = globalCompanyId || "all";
    setOverviewCompanyFilter(nextCo);
    setListingFilters((prev) => ({ ...prev, company_id: nextCo, page: 1 }));
    setLedgerFilters((prev) => ({ ...prev, company_id: nextCo, page: 1 }));
  }, [isSuperAdmin, globalCompanyId]);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  // Listing state
  const [listingFilters, setListingFilters] = useState<InventoryListFilters>({
    company_id: "all",
    warehouse_id: "all",
    category_id: "all",
    stock_status: "all",
    search: "",
    page: 1,
    page_size: DEFAULT_PAGE_SIZE,
  });
  const [listingData, setListingData] =
    useState<PaginatedResponse<InventoryBalanceItem> | null>(null);
  const [listingLoading, setListingLoading] = useState(false);
  const [listingError, setListingError] = useState<string | null>(null);

  // Ledger state
  const [ledgerFilters, setLedgerFilters] = useState<StockLedgerFilters>({
    company_id: "all",
    warehouse_id: "all",
    product_id: "all",
    movement_type: "all",
    search: "",
    page: 1,
    page_size: DEFAULT_PAGE_SIZE,
  });
  const [ledgerData, setLedgerData] =
    useState<PaginatedResponse<StockLedgerItem> | null>(null);
  const [ledgerLoading, setLedgerLoading] = useState(false);
  const [ledgerError, setLedgerError] = useState<string | null>(null);

  // Dialogs
  const [openingOpen, setOpeningOpen] = useState(false);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [adjustTarget, setAdjustTarget] = useState<InventoryBalanceItem | null>(
    null
  );
  const [detailItem, setDetailItem] = useState<InventoryBalanceItem | null>(null);

  // Scope warehouses to assigned set when present for non-admin roles
  const scopedWarehouses = useMemo(() => {
    const assigned = currentUser?.assigned_warehouse_ids;
    if (
      !isSuperAdmin &&
      !isCompanyAdmin &&
      Array.isArray(assigned) &&
      assigned.length > 0
    ) {
      const allowed = new Set(assigned);
      return allWarehouses.filter((w) => allowed.has(w.id));
    }
    return allWarehouses;
  }, [allWarehouses, currentUser?.assigned_warehouse_ids, isSuperAdmin, isCompanyAdmin]);

  // Load master data once
  useEffect(() => {
    if (!canRead) return;
    let active = true;

    if (isSuperAdmin) {
      listCompaniesRequest()
        .then((res) => {
          if (active) setCompanies(res);
        })
        .catch(() => {});
    }

    listWarehousesRequest()
      .then((res) => {
        if (active) setAllWarehouses(res);
      })
      .catch(() => {});

    listCategoriesRequest()
      .then((res) => {
        if (active) setCategories(res);
      })
      .catch(() => {});

    listProductsRequest()
      .then((res) => {
        if (active) setProducts(res);
      })
      .catch(() => {});

    return () => {
      active = false;
    };
  }, [canRead, isSuperAdmin]);

  // Fetch Overview summary
  const fetchSummary = useCallback(async () => {
    if (!canRead) return;
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const data = await getInventorySummary({
        company_id:
          isSuperAdmin && overviewCompanyFilter !== "all"
            ? overviewCompanyFilter
            : undefined,
        warehouse_id:
          overviewWarehouseFilter !== "all"
            ? overviewWarehouseFilter
            : undefined,
      });
      setSummary(data);
    } catch (err: unknown) {
      setSummaryError(
        err instanceof ApiError
          ? err.message
          : "Unable to load inventory overview."
      );
    } finally {
      setSummaryLoading(false);
    }
  }, [canRead, isSuperAdmin, overviewCompanyFilter, overviewWarehouseFilter]);

  useEffect(() => {
    if (canRead && activeTab === "overview") {
      fetchSummary();
    }
  }, [canRead, activeTab, fetchSummary, refreshTick]);

  // Fetch Listing balances
  const fetchListing = useCallback(async () => {
    if (!canRead) return;
    setListingLoading(true);
    setListingError(null);
    try {
      const data = await listInventory({
        ...listingFilters,
        company_id: isSuperAdmin ? listingFilters.company_id : undefined,
      });
      setListingData(data);
    } catch (err: unknown) {
      setListingError(
        err instanceof ApiError
          ? err.message
          : "Unable to load inventory balances."
      );
    } finally {
      setListingLoading(false);
    }
  }, [canRead, isSuperAdmin, listingFilters]);

  useEffect(() => {
    if (canRead && activeTab === "listing") {
      fetchListing();
    }
  }, [canRead, activeTab, fetchListing, refreshTick]);

  // Fetch Stock Ledger
  const fetchLedger = useCallback(async () => {
    if (!canRead) return;
    setLedgerLoading(true);
    setLedgerError(null);
    try {
      const data = await listStockLedger({
        ...ledgerFilters,
        company_id: isSuperAdmin ? ledgerFilters.company_id : undefined,
      });
      setLedgerData(data);
    } catch (err: unknown) {
      setLedgerError(
        err instanceof ApiError ? err.message : "Unable to load stock ledger."
      );
    } finally {
      setLedgerLoading(false);
    }
  }, [canRead, isSuperAdmin, ledgerFilters]);

  useEffect(() => {
    if (canRead && activeTab === "ledger") {
      fetchLedger();
    }
  }, [canRead, activeTab, fetchLedger, refreshTick]);

  function handleMutationSuccess(message: string) {
    setActionSuccess(message);
    setRefreshTick((t) => t + 1);
  }

  function handleOpenAdjust(item?: InventoryBalanceItem) {
    setActionSuccess(null);
    setAdjustTarget(item ?? null);
    setAdjustOpen(true);
  }

  function handleViewWarehouseStock(warehouseId: string) {
    setListingFilters((prev) => ({
      ...prev,
      company_id: isSuperAdmin ? overviewCompanyFilter : prev.company_id,
      warehouse_id: warehouseId,
      page: 1,
    }));
    setActiveTab("listing");
  }

  function handleViewLedgerForItem(item: InventoryBalanceItem) {
    setLedgerFilters((prev) => ({
      ...prev,
      company_id: isSuperAdmin ? item.company_id : prev.company_id,
      warehouse_id: item.warehouse_id,
      product_id: item.product_id,
      page: 1,
    }));
    setActiveTab("ledger");
  }

  const tabs: TabItem<InventoryTabId>[] = [
    { id: "overview", label: "Overview", icon: <LayoutGrid size={15} /> },
    {
      id: "listing",
      label: "Stock Listing",
      icon: <Boxes size={15} />,
      badge: listingData ? listingData.total : undefined,
    },
    { id: "ledger", label: "Stock Ledger", icon: <History size={15} /> },
    { id: "approvals", label: "Adjustment Approvals", icon: <ClipboardCheck size={15} /> },
    { id: "cycle-counts", label: "Cycle Counting", icon: <ClipboardList size={15} /> },
    { id: "reversals", label: "GRN/GI Reversals", icon: <RotateCcw size={15} /> },
  ];

  if (!canRead) {
    return (
      <div className="sp-inventory-stack">
        <PageHeader
          title="Inventory"
          subtitle="Real-time stock visibility across all warehouse locations."
        />
        <Card padding="none" ariaLabel="Access denied">
          <EmptyState
            icon={<ShieldAlert size={22} />}
            title="Access restricted"
            description="Your account role does not have permission to view inventory balances."
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Inventory"
        subtitle="Real-time stock balances, immutable movement ledger, opening stock, and stock adjustments."
        actions={
          <>
            {canRecordOpeningStock && (
              <Button
                variant="secondary"
                onClick={() => {
                  setActionSuccess(null);
                  setOpeningOpen(true);
                }}
              >
                <Plus size={16} />
                <span>Opening Stock</span>
              </Button>
            )}
            {canAdjust && (
              <Button variant="primary" onClick={() => handleOpenAdjust()}>
                <SlidersHorizontal size={16} />
                <span>Adjust Stock</span>
              </Button>
            )}
          </>
        }
      />

      {actionSuccess && (
        <Alert variant="success" onDismiss={() => setActionSuccess(null)}>
          {actionSuccess}
        </Alert>
      )}

      <Tabs
        className="sp-tabs-joined"
        items={tabs}
        activeId={activeTab}
        onChange={setActiveTab}
        ariaLabel="Inventory workspace views"
      />

      {activeTab === "overview" && (
        <InventoryOverviewTab
          summary={summary}
          isLoading={summaryLoading}
          loadError={summaryError}
          onRetry={fetchSummary}
          isSuperAdmin={isSuperAdmin}
          canReconcile={canReconcile}
          canRecordOpeningStock={canRecordOpeningStock}
          companies={companies}
          companyFilter={overviewCompanyFilter}
          onCompanyFilterChange={(val) => {
            setOverviewCompanyFilter(val);
            setOverviewWarehouseFilter("all");
          }}
          warehouses={scopedWarehouses}
          warehouseFilter={overviewWarehouseFilter}
          onWarehouseFilterChange={setOverviewWarehouseFilter}
          onViewWarehouseStock={handleViewWarehouseStock}
          onOpenOpeningStock={() => {
            setActionSuccess(null);
            setOpeningOpen(true);
          }}
        />
      )}

      {activeTab === "listing" && (
        <InventoryListingTab
          data={listingData}
          isLoading={listingLoading}
          loadError={listingError}
          onRetry={fetchListing}
          filters={listingFilters}
          onFiltersChange={(patch) =>
            setListingFilters((prev) => ({ ...prev, ...patch }))
          }
          onResetFilters={() =>
            setListingFilters({
              company_id: "all",
              warehouse_id: "all",
              category_id: "all",
              stock_status: "all",
              search: "",
              page: 1,
              page_size: DEFAULT_PAGE_SIZE,
            })
          }
          isSuperAdmin={isSuperAdmin}
          canAdjust={canAdjust}
          canSetThreshold={canSetThreshold}
          canRecordOpeningStock={canRecordOpeningStock}
          companies={companies}
          categories={categories}
          warehouses={scopedWarehouses}
          onViewDetail={(item) => setDetailItem(item)}
          onViewLedger={handleViewLedgerForItem}
          onAdjustItem={(item) => handleOpenAdjust(item)}
          onOpenOpeningStock={() => {
            setActionSuccess(null);
            setOpeningOpen(true);
          }}
        />
      )}

      {activeTab === "ledger" && (
        <StockLedgerTab
          data={ledgerData}
          isLoading={ledgerLoading}
          loadError={ledgerError}
          onRetry={fetchLedger}
          filters={ledgerFilters}
          onFiltersChange={(patch) =>
            setLedgerFilters((prev) => ({ ...prev, ...patch }))
          }
          onResetFilters={() =>
            setLedgerFilters({
              company_id: "all",
              warehouse_id: "all",
              product_id: "all",
              movement_type: "all",
              search: "",
              date_from: undefined,
              date_to: undefined,
              page: 1,
              page_size: DEFAULT_PAGE_SIZE,
            })
          }
          isSuperAdmin={isSuperAdmin}
          canReverse={canReverse}
          companies={companies}
          warehouses={scopedWarehouses}
          products={products}
          onReversed={handleMutationSuccess}
        />
      )}

      {activeTab === "approvals" && (
        <AdjustmentApprovalsTab
          warehouses={scopedWarehouses}
          products={products}
          onInventoryChanged={() => setRefreshTick((tick) => tick + 1)}
        />
      )}

      {activeTab === "cycle-counts" && (
        <CycleCountingTab
          warehouses={scopedWarehouses}
          products={products}
          onInventoryChanged={() => setRefreshTick((tick) => tick + 1)}
        />
      )}

      {activeTab === "reversals" && (
        <DocumentReversalsTab warehouses={scopedWarehouses} />
      )}

      <InventoryDetailDialog
        open={Boolean(detailItem)}
        item={detailItem}
        canSetThreshold={canSetThreshold}
        canAdjust={canAdjust}
        onClose={() => setDetailItem(null)}
        onAdjust={(item) => handleOpenAdjust(item)}
        onThresholdUpdated={handleMutationSuccess}
      />

      {canRecordOpeningStock && (
        <OpeningStockDialog
          open={openingOpen}
          onClose={() => setOpeningOpen(false)}
          isSuperAdmin={isSuperAdmin}
          companies={companies}
          warehouses={scopedWarehouses}
          products={products}
          defaultCompanyId={
            activeTab === "overview"
              ? overviewCompanyFilter
              : listingFilters.company_id
          }
          onSuccess={handleMutationSuccess}
        />
      )}

      {canAdjust && (
        <StockAdjustmentDialog
          open={adjustOpen}
          onClose={() => {
            setAdjustOpen(false);
            setAdjustTarget(null);
          }}
          isSuperAdmin={isSuperAdmin}
          companies={companies}
          warehouses={scopedWarehouses}
          products={products}
          defaultCompanyId={
            activeTab === "overview"
              ? overviewCompanyFilter
              : listingFilters.company_id
          }
          initialItem={adjustTarget}
          onSuccess={handleMutationSuccess}
        />
      )}
    </div>
  );
}
