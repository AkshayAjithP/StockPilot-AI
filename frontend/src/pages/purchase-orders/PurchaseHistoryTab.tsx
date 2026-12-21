import { ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../../api/client";
import {
  getIncomingReconciliation,
  getProductPurchaseHistory,
  getPurchaseHistory,
} from "../../api/purchaseOrders";
import type { ManagedCompany } from "../../types/companies";
import type { Product } from "../../types/products";
import type { Supplier } from "../../types/suppliers";
import type { Warehouse } from "../../types/warehouses";
import type {
  IncomingReconciliationResult,
  ProductPriceHistoryItem,
  PurchaseHistorySummary,
} from "../../types/purchaseOrders";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  DataTable,
  EmptyState,
  FilterBar,
  Input,
  Pagination,
  SearchableSelect,
  Select,
  StatCard,
  StatusBadge,
} from "../../components/ui";
import { formatQty } from "../../utils/inventoryFormat";
import { PO_STATUS_META, formatMoney } from "../../utils/poFormat";

interface PurchaseHistoryTabProps {
  isSuperAdmin: boolean;
  canAdmin: boolean;
  companyId: string;
  companies: ManagedCompany[];
  suppliers: Supplier[];
  warehouses: Warehouse[];
  products: Product[];
}

export function PurchaseHistoryTab({
  isSuperAdmin,
  canAdmin,
  companyId,
  companies,
  suppliers,
  warehouses,
  products,
}: PurchaseHistoryTabProps) {
  const [supplierFilter, setSupplierFilter] = useState("");
  const [warehouseFilter, setWarehouseFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [history, setHistory] = useState<PurchaseHistorySummary | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedProductId, setSelectedProductId] = useState("");
  const [priceHistory, setPriceHistory] = useState<ProductPriceHistoryItem[]>([]);
  const [isPriceLoading, setIsPriceLoading] = useState(false);

  const [recon, setRecon] = useState<IncomingReconciliationResult | null>(null);
  const [isReconLoading, setIsReconLoading] = useState(false);

  const loadHistory = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await getPurchaseHistory({
        company_id: isSuperAdmin && companyId ? companyId : undefined,
        supplier_id: supplierFilter || undefined,
        warehouse_id: warehouseFilter || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        page,
        page_size: 20,
      });
      setHistory(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load purchase history.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyId, supplierFilter, warehouseFilter, dateFrom, dateTo, page]);

  useEffect(() => {
    loadHistory();
  }, [loadHistory]);

  useEffect(() => {
    if (!selectedProductId) {
      setPriceHistory([]);
      return;
    }
    let cancelled = false;
    setIsPriceLoading(true);
    getProductPurchaseHistory(selectedProductId, {
      company_id: isSuperAdmin && companyId ? companyId : undefined,
      page_size: 20,
    })
      .then((res) => {
        if (!cancelled) setPriceHistory(res.items);
      })
      .catch(() => {
        if (!cancelled) setPriceHistory([]);
      })
      .finally(() => {
        if (!cancelled) setIsPriceLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedProductId, isSuperAdmin, companyId]);

  const handleRunRecon = async () => {
    setIsReconLoading(true);
    setError(null);
    try {
      const res = await getIncomingReconciliation(
        isSuperAdmin && companyId ? companyId : undefined,
        warehouseFilter || undefined
      );
      setRecon(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reconciliation check failed.");
    } finally {
      setIsReconLoading(false);
    }
  };

  return (
    <div className="sp-inventory-stack">
      {error && <Alert variant="danger">{error}</Alert>}

      <div className="sp-stat-grid">
        <StatCard label="Purchase Orders" value={history?.po_count ?? 0} isLoading={isLoading} />
        <StatCard
          label="Total Spend (excl. Cancelled)"
          value={formatMoney(history?.total_amount ?? "0", history?.currency_code ?? "INR")}
          tone="primary"
          isLoading={isLoading}
        />
      </div>

      <FilterBar>
        {isSuperAdmin && (
          <Select value={companyId} disabled>
            <option value="">
              {companyId
                ? companies.find((c) => c.id === companyId)?.name ?? "Selected company"
                : "All companies (use top filter)"}
            </option>
          </Select>
        )}
        <Select
          value={supplierFilter}
          onChange={(e) => {
            setSupplierFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All suppliers</option>
          {suppliers.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} ({s.code})
            </option>
          ))}
        </Select>
        <Select
          value={warehouseFilter}
          onChange={(e) => {
            setWarehouseFilter(e.target.value);
            setPage(1);
          }}
        >
          <option value="">All warehouses</option>
          {warehouses.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name} ({w.code})
            </option>
          ))}
        </Select>
        <Input
          type="date"
          value={dateFrom}
          onChange={(e) => {
            setDateFrom(e.target.value);
            setPage(1);
          }}
          className="sp-date-filter"
          aria-label="From date"
        />
        <Input
          type="date"
          value={dateTo}
          onChange={(e) => {
            setDateTo(e.target.value);
            setPage(1);
          }}
          className="sp-date-filter"
          aria-label="To date"
        />
      </FilterBar>

      <Card>
        <CardHeader title="Supplier & Date Purchase History" />
        {history && history.items.length === 0 ? (
          <EmptyState title="No purchase history found" description="Adjust filters or create a purchase order." />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>PO #</th>
                  <th>Date</th>
                  <th>Supplier</th>
                  <th>Warehouse</th>
                  <th>Status</th>
                  <th className="sp-num-cell">Grand Total</th>
                </tr>
              </thead>
              <tbody>
                {(history?.items ?? []).map((r) => (
                  <tr key={r.id}>
                    <td><strong className="sp-mono-code">{r.po_number}</strong></td>
                    <td>{r.po_date}</td>
                    <td>{r.supplier.name}</td>
                    <td>{r.warehouse.name} ({r.warehouse.code})</td>
                    <td>
                      <StatusBadge variant={PO_STATUS_META[r.status].variant} dot>
                        {PO_STATUS_META[r.status].label}
                      </StatusBadge>
                    </td>
                    <td className="sp-num-cell">{formatMoney(r.grand_total, r.currency_code)}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
            {history && (
              <Pagination
                page={history.page}
                pageSize={history.page_size}
                totalItems={history.total}
                onPageChange={setPage}
              />
            )}
          </>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Product Unit Price History"
          description="Compare historical supplier prices across previous purchase orders."
        />
        <div style={{ padding: "0 var(--space-4) var(--space-4)", maxWidth: 380 }}>
          <SearchableSelect
            options={products.map((p) => ({ value: p.id, label: p.name, sublabel: p.sku }))}
            value={selectedProductId}
            onChange={setSelectedProductId}
            placeholder="Select a product to inspect unit prices..."
            allowClear
          />
        </div>
        {selectedProductId && !isPriceLoading && priceHistory.length === 0 && (
          <EmptyState title="No PO history for this product" description="This product has not appeared on any purchase orders yet." />
        )}
        {selectedProductId && priceHistory.length > 0 && (
          <DataTable>
            <thead>
              <tr>
                <th>Date</th>
                <th>PO #</th>
                <th>Supplier</th>
                <th className="sp-num-cell">Ordered Qty</th>
                <th className="sp-num-cell">Unit Price</th>
                <th className="sp-num-cell">Line Total</th>
              </tr>
            </thead>
            <tbody>
              {priceHistory.map((r) => (
                <tr key={`${r.purchase_order_id}-${r.po_date}-${r.unit_price}`}>
                  <td>{r.po_date}</td>
                  <td><span className="sp-mono-code">{r.po_number}</span></td>
                  <td>{r.supplier.name}</td>
                  <td className="sp-num-cell">{formatQty(r.ordered_qty)}</td>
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
            title="Incoming Stock Reconciliation"
            description="Read-only check comparing inventory_balances.incoming_qty against outstanding Approved PO quantities."
            action={
              <Button variant="secondary" size="sm" onClick={handleRunRecon} isLoading={isReconLoading}>
                <ShieldCheck size={14} /> Run Check
              </Button>
            }
          />
          {recon && (
            <div style={{ padding: "0 var(--space-4) var(--space-4)" }}>
              <Alert variant={recon.mismatched_count === 0 ? "success" : "warning"}>
                Checked {recon.checked_pairs} balance/PO pair(s).{" "}
                {recon.mismatched_count === 0
                  ? "All incoming quantities match outstanding approved PO lines."
                  : `${recon.mismatched_count} discrepancy(ies) detected.`}
              </Alert>
              {recon.mismatched_count > 0 && (
                <div style={{ marginTop: "var(--space-3)" }}>
                  <DataTable>
                    <thead>
                      <tr>
                        <th>Warehouse</th>
                        <th>SKU</th>
                        <th className="sp-num-cell">Balance Incoming</th>
                        <th className="sp-num-cell">PO Outstanding</th>
                        <th className="sp-num-cell">Difference</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recon.items
                        .filter((i) => !i.is_reconciled)
                        .map((r) => (
                          <tr key={`${r.warehouse_id}-${r.product_id}`}>
                            <td>{r.warehouse_code}</td>
                            <td>{r.product_sku}</td>
                            <td className="sp-num-cell">{formatQty(r.balance_incoming_qty)}</td>
                            <td className="sp-num-cell">{formatQty(r.po_outstanding_qty)}</td>
                            <td className="sp-num-cell">{formatQty(r.difference)}</td>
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
