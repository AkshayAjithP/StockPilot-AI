import { ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import { getProductSalesHistory, getReservationReconciliation, getSalesHistory } from "../../api/salesOrders";
import type { Customer } from "../../types/customers";
import type { Product } from "../../types/products";
import type { ProductSalesHistoryItem, ReservationReconciliationResult, SalesHistorySummary } from "../../types/salesOrders";
import type { Warehouse } from "../../types/warehouses";
import { Alert, Button, Card, CardHeader, DataTable, EmptyState, FilterBar, Input, Pagination, SearchableSelect, Select, StatCard, StatusBadge } from "../../components/ui";
import { formatQty } from "../../utils/inventoryFormat";
import { formatMoney } from "../../utils/poFormat";
import { SO_STATUS_META } from "../../utils/soFormat";

interface SalesHistoryTabProps {
  isSuperAdmin: boolean;
  canAdmin: boolean;
  companyId: string;
  customers: Customer[];
  warehouses: Warehouse[];
  products: Product[];
}

export function SalesHistoryTab({
  isSuperAdmin,
  canAdmin,
  companyId,
  customers,
  warehouses,
  products,
}: SalesHistoryTabProps) {
  const [customerFilter, setCustomerFilter] = useState("");
  const [warehouseFilter, setWarehouseFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [history, setHistory] = useState<SalesHistorySummary | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedProductId, setSelectedProductId] = useState("");
  const [priceHistory, setPriceHistory] = useState<ProductSalesHistoryItem[]>([]);
  const [recon, setRecon] = useState<ReservationReconciliationResult | null>(null);
  const [isReconLoading, setIsReconLoading] = useState(false);

  const load = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setHistory(
        await getSalesHistory({
          company_id: isSuperAdmin && companyId ? companyId : undefined,
          customer_id: customerFilter || undefined,
          warehouse_id: warehouseFilter || undefined,
          date_from: dateFrom || undefined,
          date_to: dateTo || undefined,
          page,
          page_size: 20,
        })
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load sales history.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyId, customerFilter, warehouseFilter, dateFrom, dateTo, page]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!selectedProductId) { setPriceHistory([]); return; }
    let cancelled = false;
    getProductSalesHistory(selectedProductId, { company_id: isSuperAdmin && companyId ? companyId : undefined })
      .then((res) => { if (!cancelled) setPriceHistory(res.items); })
      .catch(() => { if (!cancelled) setPriceHistory([]); });
    return () => { cancelled = true; };
  }, [selectedProductId, isSuperAdmin, companyId]);

  const handleRecon = async () => {
    setIsReconLoading(true);
    setError(null);
    try {
      setRecon(await getReservationReconciliation(isSuperAdmin && companyId ? companyId : undefined, warehouseFilter || undefined));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reservation reconciliation failed.");
    } finally {
      setIsReconLoading(false);
    }
  };

  return (
    <div className="sp-inventory-stack">
      {error && <Alert variant="danger">{error}</Alert>}
      <div className="sp-stat-grid">
        <StatCard label="Sales Orders" value={history?.so_count ?? 0} isLoading={isLoading} />
        <StatCard label="Total Sales (excl. Cancelled)" value={formatMoney(history?.total_amount ?? "0", history?.currency_code ?? "INR")} tone="primary" isLoading={isLoading} />
      </div>

      <FilterBar>
        <Select value={customerFilter} onChange={(e) => { setCustomerFilter(e.target.value); setPage(1); }}>
          <option value="">All customers</option>
          {customers.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
        </Select>
        <Select value={warehouseFilter} onChange={(e) => { setWarehouseFilter(e.target.value); setPage(1); }}>
          <option value="">All warehouses</option>
          {warehouses.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
        </Select>
        <Input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); setPage(1); }} className="sp-date-filter" />
        <Input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); setPage(1); }} className="sp-date-filter" />
      </FilterBar>

      <Card>
        <CardHeader title="Customer & Date Sales History" />
        {history && history.items.length === 0 ? (
          <EmptyState title="No sales history found" description="Adjust filters or create a sales order." />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>SO #</th><th>Date</th><th>Customer</th><th>Warehouse</th><th>Status</th><th className="sp-num-cell">Grand Total</th>
                </tr>
              </thead>
              <tbody>
                {(history?.items ?? []).map((r) => (
                  <tr key={r.id}>
                    <td><strong className="sp-mono-code">{r.so_number}</strong></td>
                    <td>{r.order_date}</td>
                    <td>{r.customer.name}</td>
                    <td>{r.warehouse.name} ({r.warehouse.code})</td>
                    <td><StatusBadge variant={SO_STATUS_META[r.status].variant} dot>{SO_STATUS_META[r.status].label}</StatusBadge></td>
                    <td className="sp-num-cell">{formatMoney(r.grand_total, r.currency_code)}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
            {history && <Pagination page={history.page} pageSize={history.page_size} totalItems={history.total} onPageChange={setPage} />}
          </>
        )}
      </Card>

      <Card>
        <CardHeader title="Product Selling Price History" description="Compare historical selling prices across Sales Orders." />
        <div style={{ padding: "0 var(--space-4) var(--space-4)", maxWidth: 380 }}>
          <SearchableSelect options={products.map((p) => ({ value: p.id, label: p.name, sublabel: p.sku }))} value={selectedProductId} onChange={setSelectedProductId} placeholder="Select a product..." allowClear />
        </div>
        {selectedProductId && priceHistory.length > 0 && (
          <DataTable>
            <thead>
              <tr><th>Date</th><th>SO #</th><th>Customer</th><th className="sp-num-cell">Ordered</th><th className="sp-num-cell">Fulfilled</th><th className="sp-num-cell">Unit Price</th><th className="sp-num-cell">Total</th></tr>
            </thead>
            <tbody>
              {priceHistory.map((r) => (
                <tr key={`${r.sales_order_id}-${r.unit_price}`}>
                  <td>{r.order_date}</td>
                  <td><span className="sp-mono-code">{r.so_number}</span></td>
                  <td>{r.customer.name}</td>
                  <td className="sp-num-cell">{formatQty(r.ordered_qty)}</td>
                  <td className="sp-num-cell">{formatQty(r.fulfilled_qty)}</td>
                  <td className="sp-num-cell">{formatMoney(r.unit_price, r.currency_code)}</td>
                  <td className="sp-num-cell">{formatMoney(r.line_total, r.currency_code)}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        )}
      </Card>

      {canAdmin && (
        <Card>
          <CardHeader
            title="Reservation Reconciliation"
            description="Read-only check comparing inventory_balances.reserved_qty against active Sales Order reservations."
            action={
              <Button variant="secondary" size="sm" onClick={handleRecon} isLoading={isReconLoading}>
                <ShieldCheck size={14} /> Run Check
              </Button>
            }
          />
          {recon && (
            <div style={{ padding: "0 var(--space-4) var(--space-4)" }}>
              <Alert variant={recon.mismatched_count === 0 ? "success" : "warning"}>
                Checked {recon.checked_pairs} balance/SO pair(s).{" "}
                {recon.mismatched_count === 0 ? "All reserved quantities reconcile cleanly." : `${recon.mismatched_count} discrepancy(ies) detected.`}
              </Alert>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
