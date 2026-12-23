import { Eye, PackageCheck, Plus, Truck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import { listProductsRequest } from "../api/products";
import { getTransfer, listInTransit, listTransferReceipts, listTransfers } from "../api/stockTransfers";
import { listWarehousesRequest } from "../api/warehouses";
import { useAuth } from "../context/AuthContext";
import type { ManagedCompany } from "../types/companies";
import type { Product } from "../types/products";
import type {
  InTransitItem,
  PaginatedTransferResponse,
  StockTransferDetail,
  StockTransferListItem,
  StockTransferReceipt,
  TransferStatus,
} from "../types/stockTransfers";
import type { Warehouse } from "../types/warehouses";
import { Alert, Button, Card, EmptyState, FilterBar, PageHeader, Pagination, Select, StatusBadge, TableSkeleton, Tabs } from "../components/ui";
import { formatQty } from "../utils/inventoryFormat";
import { TRANSFER_STATUS_META, TransferDetailDialog } from "./stock-transfers/TransferDetailDialog";
import { TransferDispatchDialog } from "./stock-transfers/TransferDispatchDialog";
import { TransferEditorDialog } from "./stock-transfers/TransferEditorDialog";
import { TransferReceiptDialog } from "./stock-transfers/TransferReceiptDialog";

export function StockTransferManagementPage() {
  const { user } = useAuth();
  const role = user?.role ?? "";
  const isSuperAdmin = role === "superadmin";
  const canAdmin = role === "superadmin" || role === "company_admin";
  const canCreateOrSubmit = canAdmin || role === "warehouse_manager";
  const assignedWarehouseIds = user?.assigned_warehouse_ids ?? [];

  const [activeTab, setActiveTab] = useState("transfers");
  const [companyId, setCompanyId] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<TransferStatus | "">("");
  const [page, setPage] = useState(1);
  const [recPage, setRecPage] = useState(1);

  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [data, setData] = useState<PaginatedTransferResponse<StockTransferListItem> | null>(null);
  const [inTransit, setInTransit] = useState<InTransitItem[]>([]);
  const [receipts, setReceipts] = useState<PaginatedTransferResponse<StockTransferReceipt> | null>(null);

  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editing, setEditing] = useState<StockTransferDetail | null>(null);
  const [detail, setDetail] = useState<StockTransferDetail | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [dispatching, setDispatching] = useState<StockTransferDetail | null>(null);
  const [dispatchOpen, setDispatchOpen] = useState(false);
  const [receiving, setReceiving] = useState<StockTransferDetail | null>(null);
  const [receiveOpen, setReceiveOpen] = useState(false);

  useEffect(() => {
    const cid = isSuperAdmin && companyId ? companyId : undefined;
    Promise.all([
      isSuperAdmin ? listCompaniesRequest().catch(() => []) : Promise.resolve([]),
      listWarehousesRequest(cid).catch(() => []),
      listProductsRequest({ company_id: cid }).catch(() => []),
    ]).then(([c, w, p]) => { setCompanies(c); setWarehouses(w); setProducts(p); });
  }, [isSuperAdmin, companyId]);

  const loadTransfers = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setData(await listTransfers({ company_id: isSuperAdmin && companyId ? companyId : undefined, search: search || undefined, status: statusFilter || undefined, page, page_size: 20 }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load stock transfers.");
    } finally { setIsLoading(false); }
  }, [isSuperAdmin, companyId, search, statusFilter, page]);

  const loadInTransit = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try { setInTransit(await listInTransit(isSuperAdmin && companyId ? companyId : undefined)); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load in-transit stock."); }
    finally { setIsLoading(false); }
  }, [isSuperAdmin, companyId]);

  const loadReceipts = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try { setReceipts(await listTransferReceipts({ company_id: isSuperAdmin && companyId ? companyId : undefined, page: recPage, page_size: 20 })); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load receipts."); }
    finally { setIsLoading(false); }
  }, [isSuperAdmin, companyId, recPage]);

  useEffect(() => {
    if (activeTab === "transfers") loadTransfers();
    if (activeTab === "in-transit") loadInTransit();
    if (activeTab === "receipts") loadReceipts();
  }, [activeTab, loadTransfers, loadInTransit, loadReceipts]);

  const openDetail = async (id: string) => {
    try { setDetail(await getTransfer(id, isSuperAdmin && companyId ? companyId : undefined)); setDetailOpen(true); }
    catch (err) { setError(err instanceof ApiError ? err.message : "Failed to load transfer details."); }
  };

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Stock Transfers"
        subtitle="Inter-warehouse transfers with dispatch, in-transit tracking, and partial/full destination receipts."
        actions={canCreateOrSubmit ? <Button onClick={() => { setEditing(null); setEditorOpen(true); }}><Plus size={16} /> New Transfer</Button> : undefined}
      />

      {notice && <Alert variant="success" onDismiss={() => setNotice(null)}>{notice}</Alert>}
      {error && <Alert variant="danger" onDismiss={() => setError(null)}>{error}</Alert>}

      <Tabs
        className="sp-tabs-joined"
        activeId={activeTab}
        onChange={setActiveTab}
        items={[
          { id: "transfers", label: "Transfers" },
          { id: "in-transit", label: "In Transit" },
          { id: "receipts", label: "Receipts" },
        ]}
      />

      {activeTab === "transfers" && (
        <Card padding="none" className="sp-list-panel">
          <FilterBar searchValue={search} onSearchChange={(v) => { setSearch(v); setPage(1); }} searchPlaceholder="Search transfer # or reason...">
            {isSuperAdmin && (
              <Select value={companyId} onChange={(e) => { setCompanyId(e.target.value); setPage(1); }}>
                <option value="">All companies</option>
                {companies.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </Select>
            )}
            <Select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value as TransferStatus | ""); setPage(1); }}>
              <option value="">All statuses</option>
              {(Object.keys(TRANSFER_STATUS_META) as TransferStatus[]).map((s) => <option key={s} value={s}>{TRANSFER_STATUS_META[s].label}</option>)}
            </Select>
          </FilterBar>

          {isLoading ? <TableSkeleton rows={5} columns={8} /> : data && data.items.length === 0 ? (
            <EmptyState title="No stock transfers found" description="Create a draft transfer between two warehouses." action={canCreateOrSubmit ? <Button onClick={() => { setEditing(null); setEditorOpen(true); }}><Plus size={16} /> New Transfer</Button> : undefined} />
          ) : (
            <>
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-doc-table sp-tr-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader" className="sp-rule-right">Transfer #</th>
                      <th role="columnheader">Source</th>
                      <th role="columnheader">Destination</th>
                      <th role="columnheader">Date</th>
                      <th role="columnheader">Status</th>
                      <th role="columnheader" className="sp-num-cell sp-rule-left">Dispatched</th>
                      <th role="columnheader" className="sp-num-cell">Received</th>
                      <th role="columnheader" className="sp-num-cell">In Transit</th>
                      <th role="columnheader">Actions</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {(data?.items ?? []).map((t) => (
                      <tr role="row" key={t.id}>
                        <td role="cell" className="sp-doc-number sp-rule-right"><strong className="sp-mono-code">{t.transfer_number}</strong></td>
                        <td role="cell" className="sp-doc-site sp-doc-from" data-label="Source">{t.source_warehouse.name} <span>({t.source_warehouse.code})</span></td>
                        <td role="cell" className="sp-doc-site" data-label="Destination">{t.destination_warehouse.name} <span>({t.destination_warehouse.code})</span></td>
                        <td role="cell" className="sp-doc-date" data-label="Date">{t.transfer_date}</td>
                        <td role="cell" className="sp-doc-status"><StatusBadge variant={TRANSFER_STATUS_META[t.status].variant} dot>{TRANSFER_STATUS_META[t.status].label}</StatusBadge></td>
                        <td role="cell" className="sp-num-cell sp-doc-qty sp-rule-left" data-label="Dispatched">{formatQty(t.total_dispatched_qty)}</td>
                        <td role="cell" className="sp-num-cell sp-doc-due" data-label="Received">{formatQty(t.total_received_qty)}</td>
                        <td role="cell" className="sp-num-cell sp-doc-total" data-label="In Transit">{formatQty(t.total_in_transit_qty)}</td>
                        <td role="cell" className="sp-doc-actions">
                          <div>
                            <Button variant="ghost" size="sm" onClick={() => openDetail(t.id)}><Eye size={14} /> View</Button>
                            {["APPROVED", "PARTIALLY_RECEIVED"].includes(t.status) && (canAdmin || assignedWarehouseIds.includes(t.source_warehouse.id)) && (
                              <Button variant="secondary" size="sm" onClick={async () => { const full = await getTransfer(t.id); setDispatching(full); setDispatchOpen(true); }}><Truck size={14} /> Dispatch</Button>
                            )}
                            {["APPROVED", "PARTIALLY_RECEIVED"].includes(t.status) && Number(t.total_in_transit_qty) > 0 && (canAdmin || assignedWarehouseIds.includes(t.destination_warehouse.id)) && (
                              <Button variant="secondary" size="sm" onClick={async () => { const full = await getTransfer(t.id); setReceiving(full); setReceiveOpen(true); }}><PackageCheck size={14} /> Receive</Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data && <Pagination page={data.page} pageSize={data.page_size} totalItems={data.total} onPageChange={setPage} />}
            </>
          )}
        </Card>
      )}

      {activeTab === "in-transit" && (
        <Card padding="none" className="sp-list-panel">
          {isLoading ? <TableSkeleton rows={4} columns={7} /> : inTransit.length === 0 ? (
            <EmptyState title="No stock currently in transit" description="Dispatched transfer quantities awaiting destination receipt appear here." />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-transit-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Transfer #</th>
                    <th role="columnheader">From → To</th>
                    <th role="columnheader">Product</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">Dispatched</th>
                    <th role="columnheader" className="sp-num-cell">Accepted</th>
                    <th role="columnheader" className="sp-num-cell">Rejected</th>
                    <th role="columnheader" className="sp-num-cell">In Transit</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {inTransit.map((it) => (
                    <tr role="row" key={it.transfer_line_id}>
                      <td role="cell" className="sp-rec-lead"><Button variant="ghost" size="sm" className="sp-mono-code sp-cell-link" onClick={() => openDetail(it.transfer_id)}>{it.transfer_number}</Button></td>
                      <td role="cell" className="sp-transit-route">{it.source_warehouse.code} → {it.destination_warehouse.code}</td>
                      <td role="cell" className="sp-line-product"><strong>{it.product.name}</strong> <span className="sp-muted sp-mono-code">({it.product.sku})</span></td>
                      <td role="cell" className="sp-num-cell sp-rule-left" data-label="Dispatched">{formatQty(it.dispatched_qty)}</td>
                      <td role="cell" className="sp-num-cell sp-qty-pos" data-label="Accepted">{formatQty(it.received_accepted_qty)}</td>
                      <td role="cell" className="sp-num-cell sp-qty-neg" data-label="Rejected">{formatQty(it.received_rejected_qty)}</td>
                      <td role="cell" className="sp-num-cell" data-label="In Transit"><strong>{formatQty(it.in_transit_qty)}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {activeTab === "receipts" && (
        <Card padding="none" className="sp-list-panel">
          {isLoading ? <TableSkeleton rows={4} columns={5} /> : receipts && receipts.items.length === 0 ? (
            <EmptyState title="No transfer receipts posted" description="Receive dispatched stock at a destination warehouse to see records here." />
          ) : (
            <>
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-record-table sp-receipt-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader">Receipt #</th>
                      <th role="columnheader">Transfer #</th>
                      <th role="columnheader">Destination</th>
                      <th role="columnheader">Receipt Date</th>
                      <th role="columnheader">Received By</th>
                      <th role="columnheader" className="sp-num-cell">Lines</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {(receipts?.items ?? []).map((r) => (
                      <tr role="row" key={r.id}>
                        <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{r.receipt_number}</strong></td>
                        <td role="cell" data-label="Transfer #"><Button variant="ghost" size="sm" className="sp-mono-code sp-cell-link" onClick={() => openDetail(r.transfer_id)}>{r.transfer_number}</Button></td>
                        <td role="cell" className="sp-doc-site" data-label="Destination">{r.destination_warehouse.name} <span>({r.destination_warehouse.code})</span></td>
                        <td role="cell" className="sp-doc-date" data-label="Receipt Date">{new Date(r.receipt_date).toLocaleString()}</td>
                        <td role="cell" className="sp-rec-by" data-label="Received By">{r.received_by.full_name}</td>
                        <td role="cell" className="sp-num-cell" data-label="Lines">{r.lines.length}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {receipts && <Pagination page={receipts.page} pageSize={receipts.page_size} totalItems={receipts.total} onPageChange={setRecPage} />}
            </>
          )}
        </Card>
      )}

      <TransferEditorDialog isOpen={editorOpen} onClose={() => setEditorOpen(false)} editing={editing} isSuperAdmin={isSuperAdmin} companies={companies} warehouses={warehouses} products={products} defaultCompanyId={companyId} onSaved={(t) => { setNotice(`Saved draft transfer ${t.transfer_number}.`); loadTransfers(); }} />
      <TransferDetailDialog isOpen={detailOpen} onClose={() => setDetailOpen(false)} transfer={detail} currentUserId={user?.id ?? ""} assignedWarehouseIds={assignedWarehouseIds} canCreateOrSubmit={canCreateOrSubmit} canAdmin={canAdmin} onUpdated={(t) => { setDetail(t); setNotice(`Updated ${t.transfer_number} (${TRANSFER_STATUS_META[t.status].label}).`); loadTransfers(); }} onEditDraft={(t) => { setDetailOpen(false); setEditing(t); setEditorOpen(true); }} onDispatch={(t) => { setDetailOpen(false); setDispatching(t); setDispatchOpen(true); }} onReceive={(t) => { setDetailOpen(false); setReceiving(t); setReceiveOpen(true); }} />
      <TransferDispatchDialog isOpen={dispatchOpen} onClose={() => setDispatchOpen(false)} transfer={dispatching} canOverride={canAdmin} onDispatched={(d) => { setNotice(`Dispatched ${d.dispatch_number} for ${d.transfer_number}.`); loadTransfers(); }} />
      <TransferReceiptDialog isOpen={receiveOpen} onClose={() => setReceiveOpen(false)} transfer={receiving} onReceived={(r) => { setNotice(`Posted receipt ${r.receipt_number} for ${r.transfer_number}.`); loadTransfers(); }} />
    </div>
  );
}
