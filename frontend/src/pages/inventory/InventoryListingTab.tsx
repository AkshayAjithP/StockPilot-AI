import { Boxes, Eye, History, RefreshCw, SlidersHorizontal } from "lucide-react";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  FilterBar,
  Pagination,
  Select,
  StatusBadge,
  StockLevelBar,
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
          <div className="sp-alert-row">
            <span>{loadError}</span>
            <Button variant="secondary" size="sm" onClick={onRetry}>
              <RefreshCw size={14} />
              <span>Retry</span>
            </Button>
          </div>
        </Alert>
      )}

      <Card padding="none" className="sp-list-panel" ariaLabel="Inventory stock listing">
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
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-doc-table sp-stock-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Product</th>
                    <th role="columnheader">SKU</th>
                    <th role="columnheader">Category</th>
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">On-Hand</th>
                    <th role="columnheader" className="sp-num-cell">Reserved</th>
                    <th role="columnheader" className="sp-num-cell">Available</th>
                    <th role="columnheader" className="sp-num-cell">Incoming</th>
                    <th role="columnheader" className="sp-rule-left">Status</th>
                    <th role="columnheader">Actions</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {items.map((item) => {
                    const statusMeta = getStockStatusMeta(item.stock_status);
                    const unit = formatShortUom(item.product.unit_of_measure);
                    return (
                      <tr role="row" key={item.id}>
                        <td role="cell" className="sp-doc-party">
                          <strong>
                            {item.product.name}
                          </strong>
                          <div className="sp-doc-party-code">{item.product.unit_of_measure}</div>
                        </td>
                        <td role="cell" className="sp-stock-sku" data-label="SKU">
                          <span className="sp-mono-code">{item.product.sku}</span>
                        </td>
                        <td role="cell" className="sp-stock-category" data-label="Category">{item.product.category_name ?? "—"}</td>
                        <td role="cell" className="sp-doc-site" data-label="Warehouse">
                          <div>{item.warehouse.name}</div>
                          <div className="sp-mono-code">{item.warehouse.code}</div>
                        </td>
                        <td role="cell" className="sp-num-cell sp-stock-onhand sp-rule-left" data-label="On-Hand">
                        {formatQty(item.on_hand_qty)} {unit}
                        <StockLevelBar onHand={item.on_hand_qty} threshold={item.low_stock_threshold} />
                        </td>
                        <td role="cell" className="sp-num-cell sp-stock-reserved" data-label="Reserved">
                          {formatQty(item.reserved_qty)} {unit}
                        </td>
                        <td role="cell" className="sp-num-cell sp-stock-available" data-label="Available">
                          <strong>
                            {formatQty(item.available_qty)} {unit}
                          </strong>
                        </td>
                        <td role="cell" className="sp-num-cell sp-stock-incoming" data-label="Incoming">
                          {formatQty(item.incoming_qty)} {unit}
                        </td>
                        <td role="cell" className="sp-doc-status sp-rule-left">
                          <StatusBadge variant={statusMeta.variant} dot>
                            {statusMeta.label}
                          </StatusBadge>
                        </td>
                        <td role="cell" className="sp-doc-actions">
                          <div>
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
              </table>
            </div>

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
