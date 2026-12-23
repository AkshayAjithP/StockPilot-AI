import { useCallback, useEffect, useState } from "react";
import { Calculator, RefreshCw } from "lucide-react";
import { ApiError } from "../api/client";
import { useWarehouseContext } from "../context/WarehouseContext";
import {
  fetchValuationMovements,
  fetchValuationSummary,
  type PaginatedValuationMovements,
  type ValuationSummary,
} from "../api/valuation";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  Pagination,
  StatCard,
  StatusBadge,
  TableSkeleton,
  Tabs,
} from "../components/ui";

export function ValuationPage() {
  const { selectedCompanyId, selectedWarehouseId } = useWarehouseContext();
  const [tab, setTab] = useState<"balances" | "movements">("balances");
  const [summary, setSummary] = useState<ValuationSummary | null>(null);
  const [movements, setMovements] = useState<PaginatedValuationMovements | null>(null);
  const [movPage, setMovPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sumRes, movRes] = await Promise.all([
        fetchValuationSummary({
          company_id: selectedCompanyId || undefined,
          warehouse_id: selectedWarehouseId || undefined,
        }),
        fetchValuationMovements(movPage, 20, {
          company_id: selectedCompanyId || undefined,
          warehouse_id: selectedWarehouseId || undefined,
        }),
      ]);
      setSummary(sumRes);
      setMovements(movRes);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load inventory valuation.");
    } finally {
      setLoading(false);
    }
  }, [movPage, selectedCompanyId, selectedWarehouseId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Inventory Valuation"
        subtitle="Moving Weighted Average Cost (WAC) carrying values, COGS, unvalued items, and immutable valuation movements."
        actions={
          <Button variant="secondary" onClick={loadAll} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {error && <Alert variant="danger">{error}</Alert>}

      {summary && (
        <Card padding="none" className="sp-list-panel">
          <div className="sp-stat-grid is-money">
            <StatCard label="Total Inventory Value" value={`${summary.currency} ${summary.total_inventory_value}`} />
            <StatCard label="Total COGS" value={`${summary.currency} ${summary.total_cogs}`} />
            <StatCard label="Valued SKUs" value={String(summary.valued_sku_count)} />
            <StatCard label="Unvalued SKUs" value={String(summary.unvalued_sku_count)} />
          </div>
        </Card>
      )}

      <Tabs
        className="sp-tabs-joined"
        items={[
          { id: "balances", label: "Current Valuation" },
          { id: "movements", label: "Valuation Movements" },
        ]}
        activeId={tab}
        onChange={(id) => setTab(id as "balances" | "movements")}
      />

      <Card padding="none" className="sp-list-panel">
        {loading ? (
          <TableSkeleton rows={5} columns={6} />
        ) : tab === "balances" ? (
          !summary || summary.items.length === 0 ? (
            <EmptyState
              icon={<Calculator size={22} />}
              title="No inventory balances found"
              description="Valuation balances will appear as inventory is received or valued."
            />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader">Product</th>
                    <th role="columnheader" className="sp-num-cell">On-Hand</th>
                    <th role="columnheader" className="sp-num-cell">Avg Unit Cost</th>
                    <th role="columnheader" className="sp-num-cell">Total Value</th>
                    <th role="columnheader">Status</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {summary.items.map((item) => (
                    <tr role="row" key={`${item.warehouse_id}-${item.product_id}`}>
                      <td role="cell" className="sp-mono-code" data-label="Warehouse">{item.warehouse_code}</td>
                      <td role="cell" className="sp-doc-party" data-label="Product">
                        <strong>{item.product_name}</strong>
                        <div className="sp-mono-code">{item.product_sku}</div>
                      </td>
                      <td role="cell" className="sp-num-cell" data-label="On-Hand">{item.on_hand_qty}</td>
                      <td role="cell" className="sp-num-cell" data-label="Avg Unit Cost">
                        {item.average_unit_cost ? `${item.currency} ${item.average_unit_cost}` : "—"}
                      </td>
                      <td role="cell" className="sp-num-cell sp-doc-total" data-label="Total Value">
                        {item.total_value ? `${item.currency} ${item.total_value}` : "—"}
                      </td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={item.is_valued ? "success" : "warning"}>
                          {item.is_valued ? "Valued" : "Unvalued"}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : !movements || movements.items.length === 0 ? (
          <EmptyState
            icon={<Calculator size={22} />}
            title="No valuation movements yet"
            description="Receipts, issues (COGS), and opening valuations will appear here."
          />
        ) : (
          <>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader">Product</th>
                    <th role="columnheader">Type</th>
                    <th role="columnheader" className="sp-num-cell">Qty</th>
                    <th role="columnheader" className="sp-num-cell">Unit Cost</th>
                    <th role="columnheader" className="sp-num-cell">Value</th>
                    <th role="columnheader">Reference</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {movements.items.map((m) => (
                    <tr role="row" key={m.id}>
                      <td role="cell" className="sp-mono-code" data-label="Warehouse">{m.warehouse_code}</td>
                      <td role="cell" className="sp-mono-code" data-label="Product">{m.product_sku}</td>
                      <td role="cell" data-label="Type">{m.movement_type}</td>
                      <td role="cell" className="sp-num-cell" data-label="Qty">{m.quantity}</td>
                      <td role="cell" className="sp-num-cell" data-label="Unit Cost">{m.currency} {m.unit_cost}</td>
                      <td role="cell" className="sp-num-cell sp-doc-total" data-label="Value">{m.currency} {m.total_value}</td>
                      <td role="cell" className="sp-mono-code sp-rec-ref" data-label="Reference">{m.source_reference ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={movements.page}
              pageSize={movements.page_size}
              totalItems={movements.total}
              onPageChange={setMovPage}
            />
          </>
        )}
      </Card>
    </div>
  );
}
