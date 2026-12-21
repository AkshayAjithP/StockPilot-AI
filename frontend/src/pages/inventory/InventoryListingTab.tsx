import { Boxes, Eye, History, RefreshCw, SlidersHorizontal } from "lucide-react";
import {
  Alert,
  Button,
  Card,
  DataTable,
  EmptyState,
  FilterBar,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../../components/ui";
import type { Category } from "../../types/categories";
import type { ManagedCompany } from "../../types/companies";
import type {
  InventoryBalanceItem,
  InventoryListFilters,
  PaginatedResponse,
  StockStatus,
} from "../../types/inventory";
import type { Warehouse } from "../../types/warehouses";
import {
  formatQty,
  formatShortUom,
  getStockStatusMeta,
  STOCK_STATUS_OPTIONS,
} from "../../utils/inventoryFormat";

interface InventoryListingTabProps {
  data: PaginatedResponse<InventoryBalanceItem> | null;
  isLoading: boolean;
  loadError: string | null;
  onRetry: () => void;
  filters: InventoryListFilters;
  onFiltersChange: (patch: Partial<InventoryListFilters>) => void;
  onResetFilters: () => void;
  isSuperAdmin: boolean;
  canAdjust: boolean;
  canSetThreshold: boolean;
  canRecordOpeningStock: boolean;
  companies: ManagedCompany[];
  categories: Category[];
  warehouses: Warehouse[];
  onViewDetail: (item: InventoryBalanceItem) => void;
  onViewLedger: (item: InventoryBalanceItem) => void;
  onAdjustItem: (item: InventoryBalanceItem) => void;
  onOpenOpeningStock: () => void;
}

export function InventoryListingTab({
  data,
  isLoading,
  loadError,
  onRetry,
  filters,
  onFiltersChange,
  onResetFilters,
  isSuperAdmin,
  canAdjust,
  canSetThreshold,
  canRecordOpeningStock,
  companies,
  categories,
  warehouses,
  onViewDetail,
  onViewLedger,
  onAdjustItem,
  onOpenOpeningStock,
}: InventoryListingTabProps) {
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const page = filters.page ?? 1;
  const pageSize = filters.page_size ?? 20;

  const hasActiveFilters = Boolean(
    (filters.search && filters.search.trim()) ||
      (filters.company_id && filters.company_id !== "all") ||
      (filters.category_id && filters.category_id !== "all") ||
      (filters.warehouse_id && filters.warehouse_id !== "all") ||
      (filters.stock_status && filters.stock_status !== "all")
  );

  return (
    <div className="sp-inventory-stack">
      {loadError && (
        <Alert variant="danger">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "var(--space-3)", flexWrap: "wrap" }}>
            <span>{loadError}</span>
            <Button variant="secondary" size="sm" onClick={onRetry}>
              <RefreshCw size={14} />
              <span>Retry</span>
            </Button>
          </div>
        </Alert>
      )}

      <Card padding="none" ariaLabel="Inventory stock listing">
        <FilterBar
          searchValue={filters.search ?? ""}
          onSearchChange={(value) => onFiltersChange({ search: value, page: 1 })}
          searchPlaceholder="Search product name, SKU, or barcode…"
          searchAriaLabel="Search inventory balances"
          rightSlot={
            hasActiveFilters ? (
              <Button variant="ghost" size="sm" onClick={onResetFilters}>
                Clear filters
              </Button>
            ) : undefined
          }
        >
          {isSuperAdmin && (
            <Select
              aria-label="Filter by company"
              className="sp-toolbar-select"
              value={filters.company_id ?? "all"}
              onChange={(e) =>
                onFiltersChange({ company_id: e.target.value, warehouse_id: "all", page: 1 })
              }
            >
              <option value="all">All companies</option>
              {companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}
          <Select
            aria-label="Filter by warehouse"
            className="sp-toolbar-select"
            value={filters.warehouse_id ?? "all"}
            onChange={(e) =>
              onFiltersChange({ warehouse_id: e.target.value, page: 1 })
            }
          >
            <option value="all">All warehouses</option>
            {warehouses.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} ({w.code})
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter by category"
            className="sp-toolbar-select"
            value={filters.category_id ?? "all"}
            onChange={(e) =>
              onFiltersChange({ category_id: e.target.value, page: 1 })
            }
          >
            <option value="all">All categories</option>
            {categories.map((cat) => (
              <option key={cat.id} value={cat.id}>
                {cat.name}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter by stock status"
            className="sp-toolbar-select"
            value={filters.stock_status ?? "all"}
            onChange={(e) =>
              onFiltersChange({
                stock_status: e.target.value as "all" | StockStatus,
                page: 1,
              })
            }
          >
            {STOCK_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </Select>
        </FilterBar>

        {isLoading ? (
          <TableSkeleton rows={6} columns={9} />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Boxes size={22} />}
            title={
              hasActiveFilters
                ? "No stock balances match your filters"
                : "No inventory records found"
            }
            description={
              hasActiveFilters
                ? "Try adjusting your search query or clearing one or more filters."
                : "Record opening stock to initialize inventory balances for your products and warehouses."
            }
            action={
              hasActiveFilters ? (
                <Button variant="secondary" size="sm" onClick={onResetFilters}>
                  Clear filters
                </Button>
              ) : canRecordOpeningStock ? (
                <Button variant="primary" size="sm" onClick={onOpenOpeningStock}>
                  Record Opening Stock
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>Product</th>
                  <th>SKU</th>
                  <th>Category</th>
                  <th>Warehouse</th>
                  <th style={{ textAlign: "right" }}>On-Hand</th>
                  <th style={{ textAlign: "right" }}>Reserved</th>
                  <th style={{ textAlign: "right" }}>Available</th>
                  <th style={{ textAlign: "right" }}>Incoming</th>
                  <th>Status</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const statusMeta = getStockStatusMeta(item.stock_status);
                  const unit = formatShortUom(item.product.unit_of_measure);
                  return (
                    <tr key={item.id}>
                      <td>
                        <div style={{ fontWeight: "var(--font-medium)" }}>
                          {item.product.name}
                        </div>
                        <div className="sp-field-hint">{item.product.unit_of_measure}</div>
                      </td>
                      <td>
                        <span className="sp-mono-code">{item.product.sku}</span>
                      </td>
                      <td>{item.product.category_name ?? "—"}</td>
                      <td>
                        <div>{item.warehouse.name}</div>
                        <div className="sp-mono-code">{item.warehouse.code}</div>
                      </td>
                      <td className="sp-num-cell">
                        {formatQty(item.on_hand_qty)} {unit}
                      </td>
                      <td className="sp-num-cell">
                        {formatQty(item.reserved_qty)} {unit}
                      </td>
                      <td className="sp-num-cell">
                        <strong>
                          {formatQty(item.available_qty)} {unit}
                        </strong>
                      </td>
                      <td className="sp-num-cell">
                        {formatQty(item.incoming_qty)} {unit}
                      </td>
                      <td>
                        <StatusBadge variant={statusMeta.variant} dot>
                          {statusMeta.label}
                        </StatusBadge>
                      </td>
                      <td>
                        <div className="sp-table-actions">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => onViewDetail(item)}
                            title={
                              canSetThreshold
                                ? "View balance details and edit low-stock threshold"
                                : "View balance details"
                            }
                          >
                            <Eye size={14} />
                            <span>Detail</span>
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => onViewLedger(item)}
                          >
                            <History size={14} />
                            <span>Ledger</span>
                          </Button>
                          {canAdjust && (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => onAdjustItem(item)}
                              disabled={!item.product.is_active || !item.warehouse.is_active}
                              title={
                                !item.product.is_active || !item.warehouse.is_active
                                  ? "Cannot adjust inactive product or warehouse"
                                  : "Post a stock adjustment"
                              }
                            >
                              <SlidersHorizontal size={14} />
                              <span>Adjust</span>
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </DataTable>

            <Pagination
              page={page}
              pageSize={pageSize}
              totalItems={total}
              onPageChange={(nextPage) => onFiltersChange({ page: nextPage })}
            />
          </>
        )}
      </Card>
    </div>
  );
}
