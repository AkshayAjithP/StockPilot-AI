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
  DataTable,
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
    <div className="space-y-6">
      <PageHeader
        title="Inventory Valuation"
        subtitle="Moving Weighted Average Cost (WAC) carrying values, COGS, unvalued items, and immutable valuation movements."
        actions={
          <Button variant="secondary" size="sm" onClick={loadAll} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {error && <Alert variant="danger">{error}</Alert>}

      {summary && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard label="Total Inventory Value" value={`${summary.currency} ${summary.total_inventory_value}`} />
          <StatCard label="Total COGS" value={`${summary.currency} ${summary.total_cogs}`} />
          <StatCard label="Valued SKUs" value={String(summary.valued_sku_count)} />
          <StatCard label="Unvalued SKUs" value={String(summary.unvalued_sku_count)} />
        </div>
      )}

      <Tabs
        items={[
          { id: "balances", label: "Current Valuation" },
          { id: "movements", label: "Valuation Movements" },
        ]}
        activeId={tab}
        onChange={(id) => setTab(id as "balances" | "movements")}
      />

      <Card>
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
            <DataTable>
              <thead>
                <tr>
                  <th>Warehouse</th>
                  <th>Product</th>
                  <th>On-Hand</th>
                  <th>Avg Unit Cost</th>
                  <th>Total Value</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {summary.items.map((item) => (
                  <tr key={`${item.warehouse_id}-${item.product_id}`}>
                    <td>{item.warehouse_code}</td>
                    <td>
                      <div className="font-medium text-sm">{item.product_name}</div>
                      <div className="text-xs text-slate-500">{item.product_sku}</div>
                    </td>
                    <td className="font-mono text-xs">{item.on_hand_qty}</td>
                    <td className="font-mono text-xs">
                      {item.average_unit_cost ? `${item.currency} ${item.average_unit_cost}` : "—"}
                    </td>
                    <td className="font-mono text-xs">
                      {item.total_value ? `${item.currency} ${item.total_value}` : "—"}
                    </td>
                    <td>
                      <StatusBadge variant={item.is_valued ? "success" : "warning"}>
                        {item.is_valued ? "Valued" : "Unvalued"}
                      </StatusBadge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )
        ) : !movements || movements.items.length === 0 ? (
          <EmptyState
            icon={<Calculator size={22} />}
            title="No valuation movements yet"
            description="Receipts, issues (COGS), and opening valuations will appear here."
          />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>Warehouse</th>
                  <th>Product</th>
                  <th>Type</th>
                  <th>Qty</th>
                  <th>Unit Cost</th>
                  <th>Value</th>
                  <th>Reference</th>
                </tr>
              </thead>
              <tbody>
                {movements.items.map((m) => (
                  <tr key={m.id}>
                    <td>{m.warehouse_code}</td>
                    <td>{m.product_sku}</td>
                    <td className="text-xs">{m.movement_type}</td>
                    <td className="font-mono text-xs">{m.quantity}</td>
                    <td className="font-mono text-xs">{m.currency} {m.unit_cost}</td>
                    <td className="font-mono text-xs">{m.currency} {m.total_value}</td>
                    <td className="font-mono text-xs">{m.source_reference ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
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
