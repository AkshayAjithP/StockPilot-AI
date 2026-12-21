import { useState } from "react";
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  PackageX,
  RefreshCw,
  ShieldCheck,
  Warehouse as WarehouseIcon,
} from "lucide-react";
import { ApiError } from "../../api/client";
import { getInventoryReconciliation } from "../../api/inventory";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  DataTable,
  EmptyState,
  FilterBar,
  Select,
  StatCard,
  StatusBadge,
  TableSkeleton,
} from "../../components/ui";
import type { ManagedCompany } from "../../types/companies";
import type {
  InventoryReconciliationResult,
  InventorySummary,
} from "../../types/inventory";
import type { Warehouse } from "../../types/warehouses";
import { formatQty, formatShortUom } from "../../utils/inventoryFormat";

interface InventoryOverviewTabProps {
  summary: InventorySummary | null;
  isLoading: boolean;
  loadError: string | null;
  onRetry: () => void;
  isSuperAdmin: boolean;
  canReconcile: boolean;
  canRecordOpeningStock: boolean;
  companies: ManagedCompany[];
  companyFilter: string;
  onCompanyFilterChange: (value: string) => void;
  warehouses: Warehouse[];
  warehouseFilter: string;
  onWarehouseFilterChange: (value: string) => void;
  onViewWarehouseStock: (warehouseId: string) => void;
  onOpenOpeningStock: () => void;
}

export function InventoryOverviewTab({
  summary,
  isLoading,
  loadError,
  onRetry,
  isSuperAdmin,
  canReconcile,
  canRecordOpeningStock,
  companies,
  companyFilter,
  onCompanyFilterChange,
  warehouses,
  warehouseFilter,
  onWarehouseFilterChange,
  onViewWarehouseStock,
  onOpenOpeningStock,
}: InventoryOverviewTabProps) {
  const [reconLoading, setReconLoading] = useState(false);
  const [reconError, setReconError] = useState<string | null>(null);
  const [reconResult, setReconResult] =
    useState<InventoryReconciliationResult | null>(null);

  async function handleRunReconciliation() {
    setReconLoading(true);
    setReconError(null);
    try {
      const result = await getInventoryReconciliation({
        company_id: isSuperAdmin && companyFilter !== "all" ? companyFilter : undefined,
        warehouse_id: warehouseFilter !== "all" ? warehouseFilter : undefined,
      });
      setReconResult(result);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setReconError(err.message);
      } else {
        setReconError("Unable to run inventory reconciliation right now.");
      }
    } finally {
      setReconLoading(false);
    }
  }

  return (
    <div className="sp-inventory-stack">
      <Card padding="none" ariaLabel="Overview filters">
        <FilterBar>
          {isSuperAdmin && (
            <Select
              aria-label="Filter overview by company"
              className="sp-toolbar-select"
              value={companyFilter}
              onChange={(e) => onCompanyFilterChange(e.target.value)}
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
            aria-label="Filter overview by warehouse"
            className="sp-toolbar-select"
            value={warehouseFilter}
            onChange={(e) => onWarehouseFilterChange(e.target.value)}
          >
            <option value="all">All accessible warehouses</option>
            {warehouses.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} ({w.code})
              </option>
            ))}
          </Select>
        </FilterBar>
      </Card>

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

      <div className="sp-stat-grid" role="region" aria-label="Inventory KPI summary">
        <StatCard
          label="Products with Stock"
          value={summary ? summary.total_products.toLocaleString() : "—"}
          subtext={
            summary
              ? `${summary.stocked_sku_warehouse_pairs.toLocaleString()} SKU-warehouse pairs`
              : "Active balances"
          }
          icon={<Boxes size={16} />}
          tone="primary"
          isLoading={isLoading}
        />
        <StatCard
          label="Low Stock Alerts"
          value={summary ? summary.low_stock_count.toLocaleString() : "—"}
          subtext="At or below threshold"
          icon={<AlertTriangle size={16} />}
          tone={summary && summary.low_stock_count > 0 ? "warning" : "default"}
          isLoading={isLoading}
        />
        <StatCard
          label="Out of Stock"
          value={summary ? summary.out_of_stock_count.toLocaleString() : "—"}
          subtext="Zero available quantity"
          icon={<PackageX size={16} />}
          tone={summary && summary.out_of_stock_count > 0 ? "danger" : "default"}
          isLoading={isLoading}
        />
        <StatCard
          label="Active Warehouses"
          value={summary ? summary.active_warehouses.toLocaleString() : "—"}
          subtext="Within your current scope"
          icon={<WarehouseIcon size={16} />}
          tone="success"
          isLoading={isLoading}
        />
      </div>

      <Card padding="none" ariaLabel="Totals grouped by unit of measure">
        <CardHeader
          title="Stock Totals by Unit of Measure"
          description="Quantities are grouped by unit so mixed units (e.g., pcs, kg, L) are never combined into a single misleading figure."
        />
        {isLoading ? (
          <TableSkeleton rows={3} columns={5} />
        ) : !summary || summary.totals_by_uom.length === 0 ? (
          <EmptyState
            icon={<Boxes size={20} />}
            title="No stock balances yet"
            description="Record opening stock for a product and warehouse to start tracking live inventory levels."
            action={
              canRecordOpeningStock ? (
                <Button variant="primary" size="sm" onClick={onOpenOpeningStock}>
                  Record Opening Stock
                </Button>
              ) : undefined
            }
          />
        ) : (
          <DataTable>
            <thead>
              <tr>
                <th>Unit of Measure</th>
                <th style={{ textAlign: "right" }}>On-Hand</th>
                <th style={{ textAlign: "right" }}>Reserved</th>
                <th style={{ textAlign: "right" }}>Available</th>
                <th style={{ textAlign: "right" }}>Incoming</th>
              </tr>
            </thead>
            <tbody>
              {summary.totals_by_uom.map((row) => {
                const shortUnit = formatShortUom(row.unit_of_measure);
                return (
                  <tr key={row.unit_of_measure}>
                    <td>
                      <strong>{row.unit_of_measure}</strong>
                    </td>
                    <td className="sp-num-cell">
                      {formatQty(row.on_hand_qty)} {shortUnit}
                    </td>
                    <td className="sp-num-cell">
                      {formatQty(row.reserved_qty)} {shortUnit}
                    </td>
                    <td className="sp-num-cell">
                      <strong>
                        {formatQty(row.available_qty)} {shortUnit}
                      </strong>
                    </td>
                    <td className="sp-num-cell">
                      {formatQty(row.incoming_qty)} {shortUnit}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </DataTable>
        )}
      </Card>

      <Card padding="none" ariaLabel="Warehouse stock summary">
        <CardHeader
          title="Warehouse Stock Summary"
          description="Live SKU coverage and alert counts across each warehouse in your scope."
        />
        {isLoading ? (
          <TableSkeleton rows={3} columns={6} />
        ) : !summary || summary.warehouse_summaries.length === 0 ? (
          <EmptyState
            icon={<WarehouseIcon size={20} />}
            title="No warehouse stock data available"
            description="Warehouses will appear here once active locations and stock balances exist."
          />
        ) : (
          <DataTable>
            <thead>
              <tr>
                <th>Warehouse</th>
                <th>Code</th>
                <th>Status</th>
                <th style={{ textAlign: "right" }}>SKUs</th>
                <th style={{ textAlign: "right" }}>Low Stock</th>
                <th style={{ textAlign: "right" }}>Out of Stock</th>
                <th style={{ textAlign: "right" }}>Action</th>
              </tr>
            </thead>
            <tbody>
              {summary.warehouse_summaries.map((wh) => (
                <tr key={wh.warehouse_id}>
                  <td>
                    <strong>{wh.warehouse_name}</strong>
                  </td>
                  <td>
                    <span className="sp-mono-code">{wh.warehouse_code}</span>
                  </td>
                  <td>
                    <StatusBadge
                      variant={wh.is_active ? "success" : "neutral"}
                      dot
                    >
                      {wh.is_active ? "Active" : "Inactive"}
                    </StatusBadge>
                  </td>
                  <td className="sp-num-cell">{wh.sku_count.toLocaleString()}</td>
                  <td className="sp-num-cell">
                    {wh.low_stock_count > 0 ? (
                      <StatusBadge variant="warning">
                        {wh.low_stock_count}
                      </StatusBadge>
                    ) : (
                      "0"
                    )}
                  </td>
                  <td className="sp-num-cell">
                    {wh.out_of_stock_count > 0 ? (
                      <StatusBadge variant="danger">
                        {wh.out_of_stock_count}
                      </StatusBadge>
                    ) : (
                      "0"
                    )}
                  </td>
                  <td>
                    <div className="sp-table-actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => onViewWarehouseStock(wh.warehouse_id)}
                      >
                        View Stock
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        )}
      </Card>

      {canReconcile && (
        <Card padding="none" ariaLabel="Inventory ledger reconciliation">
          <CardHeader
            title="Ledger Reconciliation"
            description="Verify that every stored balance on-hand equals the sum of its immutable stock ledger entries."
            action={
              <Button
                variant="secondary"
                size="sm"
                onClick={handleRunReconciliation}
                isLoading={reconLoading}
              >
                <ShieldCheck size={14} />
                <span>Run Check</span>
              </Button>
            }
          />
          {reconError && (
            <div style={{ padding: "0 var(--space-5) var(--space-4)" }}>
              <Alert variant="danger" onDismiss={() => setReconError(null)}>
                {reconError}
              </Alert>
            </div>
          )}
          {reconResult && (
            <div style={{ padding: "0 var(--space-5) var(--space-5)" }}>
              <Alert
                variant={reconResult.mismatched_count === 0 ? "success" : "danger"}
              >
                <div style={{ display: "flex", alignItems: "center", gap: "var(--space-2)" }}>
                  {reconResult.mismatched_count === 0 && <CheckCircle2 size={14} aria-hidden="true" />}
                  <span>
                    Checked <strong>{reconResult.checked_pairs}</strong> SKU-warehouse pairs.{" "}
                    {reconResult.mismatched_count === 0
                      ? "All balances match their ledger totals exactly."
                      : `${reconResult.mismatched_count} discrepancy(ies) detected.`}
                  </span>
                </div>
              </Alert>

              {reconResult.mismatched_count > 0 && (
                <div style={{ marginTop: "var(--space-3)" }}>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Warehouse</th>
                        <th>SKU</th>
                        <th style={{ textAlign: "right" }}>Stored On-Hand</th>
                        <th style={{ textAlign: "right" }}>Ledger Sum</th>
                        <th style={{ textAlign: "right" }}>Difference</th>
                      </tr>
                    </thead>
                    <tbody>
                      {reconResult.items
                        .filter((item) => !item.is_reconciled)
                        .map((item) => (
                          <tr key={`${item.warehouse_id}-${item.product_id}`}>
                            <td className="sp-mono-code">{item.warehouse_code}</td>
                            <td className="sp-mono-code">{item.product_sku}</td>
                            <td className="sp-num-cell">{formatQty(item.balance_on_hand)}</td>
                            <td className="sp-num-cell">{formatQty(item.ledger_sum)}</td>
                            <td className="sp-num-cell sp-qty-neg">
                              {formatQty(item.difference)}
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </DataTable>
                </div>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
