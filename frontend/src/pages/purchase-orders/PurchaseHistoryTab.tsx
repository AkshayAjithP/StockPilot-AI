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

      <Card padding="none" className="sp-list-panel">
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

        <div className="sp-list-summary">
          <StatCard label="Purchase Orders" value={history?.po_count ?? 0} isLoading={isLoading} />
          <StatCard
            label="Total Spend (excl. Cancelled)"
            value={formatMoney(history?.total_amount ?? "0", history?.currency_code ?? "INR")}
            tone="primary"
            isLoading={isLoading}
          />
        </div>

        <CardHeader title="Supplier & Date Purchase History" />
        {history && history.items.length === 0 ? (
          <EmptyState title="No purchase history found" description="Adjust filters or create a purchase order." />
        ) : (
          <>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-history-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">PO #</th>
                    <th role="columnheader">Date</th>
                    <th role="columnheader">Supplier</th>
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader">Status</th>
                    <th role="columnheader" className="sp-num-cell">Grand Total</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {(history?.items ?? []).map((r) => (
                    <tr role="row" key={r.id}>
                      <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{r.po_number}</strong></td>
                      <td role="cell" className="sp-doc-date" data-label="Date">{r.po_date}</td>
                      <td role="cell" className="sp-doc-party" data-label="Supplier">{r.supplier.name}</td>
                      <td role="cell" className="sp-doc-site" data-label="Warehouse">{r.warehouse.name} <span>({r.warehouse.code})</span></td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={PO_STATUS_META[r.status].variant} dot>
                          {PO_STATUS_META[r.status].label}
                        </StatusBadge>
                      </td>
                      <td role="cell" className="sp-num-cell" data-label="Grand Total">{formatMoney(r.grand_total, r.currency_code)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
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

      <Card padding="none" className="sp-list-panel sp-list-panel-open">
        <CardHeader
          title="Product Unit Price History"
          description="Compare historical supplier prices across previous purchase orders."
        />
        <div className="sp-list-picker">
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
          <div className="sp-table-wrap">
            <table className="sp-table sp-ruled-list sp-record-table" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader">Date</th>
                  <th role="columnheader">PO #</th>
                  <th role="columnheader">Supplier</th>
                  <th role="columnheader" className="sp-num-cell">Ordered Qty</th>
                  <th role="columnheader" className="sp-num-cell">Unit Price</th>
                  <th role="columnheader" className="sp-num-cell">Line Total</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {priceHistory.map((r) => (
                  <tr role="row" key={`${r.purchase_order_id}-${r.po_date}-${r.unit_price}`}>
                    <td role="cell" className="sp-doc-date" data-label="Date">{r.po_date}</td>
                    <td role="cell" data-label="PO #"><span className="sp-mono-code">{r.po_number}</span></td>
                    <td role="cell" className="sp-doc-party" data-label="Supplier">{r.supplier.name}</td>
                    <td role="cell" className="sp-num-cell" data-label="Ordered Qty">{formatQty(r.ordered_qty)}</td>
                    <td role="cell" className="sp-num-cell" data-label="Unit Price">{formatMoney(r.unit_price, r.currency_code)}</td>
                    <td role="cell" className="sp-num-cell" data-label="Line Total">{formatMoney(r.line_total, r.currency_code)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {canAdmin && (
        <Card padding="none" className="sp-list-panel">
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
            <div className="sp-list-note">
              <Alert variant={recon.mismatched_count === 0 ? "success" : "warning"}>
                Checked {recon.checked_pairs} balance/PO pair(s).{" "}
                {recon.mismatched_count === 0
                  ? "All incoming quantities match outstanding approved PO lines."
                  : `${recon.mismatched_count} discrepancy(ies) detected.`}
              </Alert>
              {recon.mismatched_count > 0 && (
                <div className="sp-lines-panel">
                  <div className="sp-table-wrap">
                    <table className="sp-table sp-ruled-list sp-record-table" role="table">
                      <thead role="rowgroup">
                        <tr role="row">
                          <th role="columnheader">Warehouse</th>
                          <th role="columnheader">SKU</th>
                          <th role="columnheader" className="sp-num-cell">Balance Incoming</th>
                          <th role="columnheader" className="sp-num-cell">PO Outstanding</th>
                          <th role="columnheader" className="sp-num-cell">Difference</th>
                        </tr>
                      </thead>
                      <tbody role="rowgroup">
                        {recon.items
                          .filter((i) => !i.is_reconciled)
                          .map((r) => (
                            <tr role="row" key={`${r.warehouse_id}-${r.product_id}`}>
                              <td role="cell" className="sp-mono-code" data-label="Warehouse">{r.warehouse_code}</td>
                              <td role="cell" className="sp-mono-code" data-label="SKU">{r.product_sku}</td>
                              <td role="cell" className="sp-num-cell" data-label="Balance Incoming">{formatQty(r.balance_incoming_qty)}</td>
                              <td role="cell" className="sp-num-cell" data-label="PO Outstanding">{formatQty(r.po_outstanding_qty)}</td>
                              <td role="cell" className="sp-num-cell" data-label="Difference">{formatQty(r.difference)}</td>
                            </tr>
                          ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
