import { useRef, useState } from "react";
import { History, RefreshCw, RotateCcw } from "lucide-react";
import { ApiError } from "../../api/client";
import { reverseStockAdjustment } from "../../api/inventory";
import {
  Alert,
  Button,
  Card,
  ConfirmDialog,
  DateTimeText,
  EmailText,
  EmptyState,
  FilterBar,
  Input,
  Pagination,
  SearchableSelect,
  Select,
  StatusBadge,
  TableSkeleton,
  TextWithCodes,
} from "../../components/ui";
import type { ManagedCompany } from "../../types/companies";
import type {
  MovementType,
  PaginatedResponse,
  StockLedgerFilters,
  StockLedgerItem,
} from "../../types/inventory";
import type { Product } from "../../types/products";
import type { Warehouse } from "../../types/warehouses";
import {
  formatDateTime,
  formatQty,
  formatReasonCode,
  formatShortUom,
  formatSignedQty,
  generateIdempotencyKey,
  getMovementTypeMeta,
  MOVEMENT_TYPE_OPTIONS,
} from "../../utils/inventoryFormat";

const REVERSIBLE_TYPES = new Set<MovementType>(["ADJUSTMENT_IN", "ADJUSTMENT_OUT"]);

interface StockLedgerTabProps {
  data: PaginatedResponse<StockLedgerItem> | null;
  isLoading: boolean;
  loadError: string | null;
  onRetry: () => void;
  filters: StockLedgerFilters;
  onFiltersChange: (patch: Partial<StockLedgerFilters>) => void;
  onResetFilters: () => void;
  isSuperAdmin: boolean;
  canReverse: boolean;
  companies: ManagedCompany[];
  warehouses: Warehouse[];
  products: Product[];
  onReversed: (message: string) => void;
}

export function StockLedgerTab({
  data,
  isLoading,
  loadError,
  onRetry,
  filters,
  onFiltersChange,
  onResetFilters,
  isSuperAdmin,
  canReverse,
  companies,
  warehouses,
  products,
  onReversed,
}: StockLedgerTabProps) {
  const [reverseTarget, setReverseTarget] = useState<StockLedgerItem | null>(null);
  const [isReversing, setIsReversing] = useState(false);
  const [reverseError, setReverseError] = useState<string | null>(null);
  const reverseKeyRef = useRef<string | null>(null);
  const inFlightRef = useRef(false);

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const page = filters.page ?? 1;
  const pageSize = filters.page_size ?? 20;

  const hasActiveFilters = Boolean(
    (filters.search && filters.search.trim()) ||
      (filters.company_id && filters.company_id !== "all") ||
      (filters.warehouse_id && filters.warehouse_id !== "all") ||
      (filters.product_id && filters.product_id !== "all") ||
      (filters.movement_type && filters.movement_type !== "all") ||
      filters.date_from ||
      filters.date_to
  );

  const productOptions = products.map((p) => ({
    value: p.id,
    label: `${p.name} (${p.sku})`,
    description: p.unit_of_measure,
    keywords: `${p.sku} ${p.barcode ?? ""}`,
  }));

  function openReverseDialog(entry: StockLedgerItem) {
    setReverseError(null);
    reverseKeyRef.current = generateIdempotencyKey();
    setReverseTarget(entry);
  }

  function closeReverseDialog() {
    if (isReversing) return;
    setReverseTarget(null);
    setReverseError(null);
    reverseKeyRef.current = null;
  }

  async function handleConfirmReverse() {
    if (!reverseTarget || inFlightRef.current) return;
    inFlightRef.current = true;
    setIsReversing(true);
    setReverseError(null);
    try {
      const key = reverseKeyRef.current ?? generateIdempotencyKey();
      reverseKeyRef.current = key;
      await reverseStockAdjustment(
        reverseTarget.id,
        {
          reason_code: "REVERSAL",
          remarks: `Reversal of ${reverseTarget.movement_type} entry ${reverseTarget.id}`,
        },
        key
      );
      const sku = reverseTarget.product.sku;
      const wh = reverseTarget.warehouse.code;
      setReverseTarget(null);
      reverseKeyRef.current = null;
      onReversed(`Reversed adjustment for ${sku} at ${wh}.`);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setReverseError(err.message);
      } else {
        setReverseError("Unable to reverse this adjustment. Please try again.");
      }
    } finally {
      inFlightRef.current = false;
      setIsReversing(false);
    }
  }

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

      {reverseError && !reverseTarget && (
        <Alert variant="danger" onDismiss={() => setReverseError(null)}>
          {reverseError}
        </Alert>
      )}

      <Card padding="none" className="sp-list-panel sp-list-panel-open" ariaLabel="Stock ledger history">
        <FilterBar
          searchValue={filters.search ?? ""}
          onSearchChange={(value) => onFiltersChange({ search: value, page: 1 })}
          searchPlaceholder="Search reference, SKU, or remarks…"
          searchAriaLabel="Search stock ledger"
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
              aria-label="Filter ledger by company"
              className="sp-toolbar-select"
              value={filters.company_id ?? "all"}
              onChange={(e) =>
                onFiltersChange({
                  company_id: e.target.value,
                  warehouse_id: "all",
                  product_id: "",
                  page: 1,
                })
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
            aria-label="Filter ledger by warehouse"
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
          <div className="sp-list-filter">
            <SearchableSelect
              ariaLabel="Filter ledger by product"
              placeholder="All products"
              searchPlaceholder="Search product or SKU…"
              allowClear
              options={productOptions}
              value={filters.product_id && filters.product_id !== "all" ? filters.product_id : ""}
              onChange={(value) =>
                onFiltersChange({ product_id: value || "all", page: 1 })
              }
            />
          </div>
          <Select
            aria-label="Filter ledger by movement type"
            className="sp-toolbar-select"
            value={filters.movement_type ?? "all"}
            onChange={(e) =>
              onFiltersChange({
                movement_type: e.target.value as "all" | MovementType,
                page: 1,
              })
            }
          >
            <option value="all">All movements</option>
            {MOVEMENT_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </Select>
          <Input
            type="date"
            aria-label="From date"
            title="From date"
            className="sp-date-filter"
            value={filters.date_from ?? ""}
            onChange={(e) =>
              onFiltersChange({ date_from: e.target.value || undefined, page: 1 })
            }
          />
          <Input
            type="date"
            aria-label="To date"
            title="To date"
            className="sp-date-filter"
            value={filters.date_to ?? ""}
            onChange={(e) =>
              onFiltersChange({ date_to: e.target.value || undefined, page: 1 })
            }
          />
        </FilterBar>

        {isLoading ? (
          <TableSkeleton rows={6} columns={9} />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<History size={22} />}
            title={
              hasActiveFilters
                ? "No ledger entries match your filters"
                : "No stock movements recorded yet"
            }
            description={
              hasActiveFilters
                ? "Try widening your date range or clearing active filters."
                : "Every opening stock entry, adjustment, and reversal will appear here as an immutable audit trail."
            }
            action={
              hasActiveFilters ? (
                <Button variant="secondary" size="sm" onClick={onResetFilters}>
                  Clear filters
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-doc-table sp-ledger-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Date</th>
                    <th role="columnheader">Product</th>
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader">Movement</th>
                    <th role="columnheader">Reference / Reason</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">Qty Change</th>
                    <th role="columnheader" className="sp-num-cell">Prev Bal</th>
                    <th role="columnheader" className="sp-num-cell">New Bal</th>
                    <th role="columnheader" className="sp-rule-left">Performed By</th>
                    {canReverse && <th role="columnheader">Actions</th>}
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {items.map((entry) => {
                    const meta = getMovementTypeMeta(entry.movement_type);
                    const unit = formatShortUom(entry.product.unit_of_measure);
                    const isNegative = String(entry.quantity_delta).trim().startsWith("-");
                    const isReversible =
                      canReverse &&
                      REVERSIBLE_TYPES.has(entry.movement_type) &&
                      entry.adjustment_status !== "REVERSED" &&
                      !entry.reversal_of_ledger_id;

                    return (
                      <tr role="row" key={entry.id}>
                        <td role="cell" className="sp-doc-date" data-label="Date">
                          <div><DateTimeText text={formatDateTime(entry.created_at)} /></div>
                          <div className="sp-doc-meta">Txn: <DateTimeText text={formatDateTime(entry.transaction_date)} /></div>
                        </td>
                        <td role="cell" className="sp-doc-party">
                          <strong>
                            {entry.product.name}
                          </strong>
                          <div className="sp-mono-code">{entry.product.sku}</div>
                        </td>
                        <td role="cell" className="sp-doc-site" data-label="Warehouse">
                          <div>{entry.warehouse.name}</div>
                          <div className="sp-mono-code">{entry.warehouse.code}</div>
                        </td>
                        <td role="cell" className="sp-doc-status">
                          <div className="sp-ledger-badges">
                            <StatusBadge variant={meta.variant}>{meta.label}</StatusBadge>
                            {entry.adjustment_status === "REVERSED" && (
                              <StatusBadge variant="neutral">Reversed</StatusBadge>
                            )}
                          </div>
                        </td>
                        <td role="cell" className="sp-ledger-ref" data-label="Reference / Reason">
                          <div className="sp-ledger-doc">
                            {entry.reference_label ??
                              formatReasonCode(entry.reason_code)}
                          </div>
                          {entry.remarks && (
                            <div className="sp-doc-meta" title={entry.remarks}>
                              <TextWithCodes text={entry.remarks} />
                            </div>
                          )}
                        </td>
                        <td role="cell"
                          className={`sp-num-cell sp-ledger-change sp-rule-left ${isNegative ? "sp-qty-out" : "sp-qty-pos"}`}
                          data-label="Qty Change"
                        >
                          {formatSignedQty(entry.quantity_delta)} {unit}
                        </td>
                        <td role="cell" className="sp-num-cell sp-ledger-prev" data-label="Prev Bal">
                          {formatQty(entry.previous_balance)} {unit}
                        </td>
                        <td role="cell" className="sp-num-cell sp-ledger-new" data-label="New Bal">
                          <strong>
                            {formatQty(entry.new_balance)} {unit}
                          </strong>
                        </td>
                        <td role="cell" className="sp-ledger-by sp-rule-left" data-label="Performed By">
                          <div>{entry.created_by_user?.full_name ?? "—"}</div>
                          {entry.created_by_user?.email && (
                            <div className="sp-doc-meta">
                              <EmailText email={entry.created_by_user.email} />
                            </div>
                          )}
                        </td>
                        {canReverse && (
                          <td role="cell" className="sp-doc-actions">
                            <div>
                              {isReversible && (
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={() => openReverseDialog(entry)}
                                  title="Create a compensating reversal entry"
                                >
                                  <RotateCcw size={14} />
                                  <span>Reverse</span>
                                </Button>
                              )}
                            </div>
                          </td>
                        )}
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

      {reverseTarget && (
        <ConfirmDialog
          open={Boolean(reverseTarget)}
          onClose={closeReverseDialog}
          onConfirm={handleConfirmReverse}
          title="Reverse Stock Adjustment"
          description={
            reverseError
              ? `${reverseError} — Retry will reuse the same idempotency key.`
              : `This posts a new compensating reversal entry for ${reverseTarget.product.name} (${reverseTarget.product.sku}) at ${reverseTarget.warehouse.name} offsetting ${formatSignedQty(reverseTarget.quantity_delta)} ${formatShortUom(reverseTarget.product.unit_of_measure)}. The original ledger entry remains immutable.`
          }
          confirmLabel="Post Reversal"
          variant="danger"
          isLoading={isReversing}
        />
      )}
    </div>
  );
}
