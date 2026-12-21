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
import { Alert, Button, Card, DataTable, EmptyState, FilterBar, PageHeader, Pagination, Select, StatusBadge, TableSkeleton, Tabs } from "../components/ui";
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
        activeId={activeTab}
        onChange={setActiveTab}
        items={[
          { id: "transfers", label: "Transfers" },
          { id: "in-transit", label: "In Transit" },
          { id: "receipts", label: "Receipts" },
        ]}
      />

      {activeTab === "transfers" && (
        <>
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
          <Card>
            {isLoading ? <TableSkeleton rows={5} columns={8} /> : data && data.items.length === 0 ? (
              <EmptyState title="No stock transfers found" description="Create a draft transfer between two warehouses." action={canCreateOrSubmit ? <Button onClick={() => { setEditing(null); setEditorOpen(true); }}><Plus size={16} /> New Transfer</Button> : undefined} />
            ) : (
              <>
                <DataTable>
                  <thead>
                    <tr><th>Transfer #</th><th>Source</th><th>Destination</th><th>Date</th><th>Status</th><th className="sp-num-cell">Dispatched</th><th className="sp-num-cell">Received</th><th className="sp-num-cell">In Transit</th><th style={{ textAlign: "right" }}>Actions</th></tr>
                  </thead>
                  <tbody>
                    {(data?.items ?? []).map((t) => (
                      <tr key={t.id}>
                        <td><strong className="sp-mono-code">{t.transfer_number}</strong></td>
                        <td>{t.source_warehouse.name} ({t.source_warehouse.code})</td>
                        <td>{t.destination_warehouse.name} ({t.destination_warehouse.code})</td>
                        <td>{t.transfer_date}</td>
                        <td><StatusBadge variant={TRANSFER_STATUS_META[t.status].variant} dot>{TRANSFER_STATUS_META[t.status].label}</StatusBadge></td>
                        <td className="sp-num-cell">{formatQty(t.total_dispatched_qty)}</td>
                        <td className="sp-num-cell">{formatQty(t.total_received_qty)}</td>
                        <td className="sp-num-cell">{formatQty(t.total_in_transit_qty)}</td>
                        <td>
                          <div style={{ display: "flex", gap: "var(--space-1)", justifyContent: "flex-end" }}>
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
                </DataTable>
                {data && <Pagination page={data.page} pageSize={data.page_size} totalItems={data.total} onPageChange={setPage} />}
              </>
            )}
          </Card>
        </>
      )}

      {activeTab === "in-transit" && (
        <Card>
          {isLoading ? <TableSkeleton rows={4} columns={7} /> : inTransit.length === 0 ? (
            <EmptyState title="No stock currently in transit" description="Dispatched transfer quantities awaiting destination receipt appear here." />
          ) : (
            <DataTable>
              <thead>
                <tr><th>Transfer #</th><th>From → To</th><th>Product</th><th className="sp-num-cell">Dispatched</th><th className="sp-num-cell">Accepted</th><th className="sp-num-cell">Rejected</th><th className="sp-num-cell">In Transit</th></tr>
              </thead>
              <tbody>
                {inTransit.map((it) => (
                  <tr key={it.transfer_line_id}>
                    <td><Button variant="ghost" size="sm" onClick={() => openDetail(it.transfer_id)}>{it.transfer_number}</Button></td>
                    <td>{it.source_warehouse.code} → {it.destination_warehouse.code}</td>
                    <td><strong>{it.product.name}</strong> <span className="sp-muted sp-mono-code">({it.product.sku})</span></td>
                    <td className="sp-num-cell">{formatQty(it.dispatched_qty)}</td>
                    <td className="sp-num-cell sp-qty-pos">{formatQty(it.received_accepted_qty)}</td>
                    <td className="sp-num-cell sp-qty-neg">{formatQty(it.received_rejected_qty)}</td>
                    <td className="sp-num-cell"><strong>{formatQty(it.in_transit_qty)}</strong></td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
        </Card>
      )}

      {activeTab === "receipts" && (
        <Card>
          {isLoading ? <TableSkeleton rows={4} columns={5} /> : receipts && receipts.items.length === 0 ? (
            <EmptyState title="No transfer receipts posted" description="Receive dispatched stock at a destination warehouse to see records here." />
          ) : (
            <>
              <DataTable>
                <thead>
                  <tr><th>Receipt #</th><th>Transfer #</th><th>Destination</th><th>Receipt Date</th><th>Received By</th><th className="sp-num-cell">Lines</th></tr>
                </thead>
                <tbody>
                  {(receipts?.items ?? []).map((r) => (
                    <tr key={r.id}>
                      <td><strong className="sp-mono-code">{r.receipt_number}</strong></td>
                      <td><Button variant="ghost" size="sm" onClick={() => openDetail(r.transfer_id)}>{r.transfer_number}</Button></td>
                      <td>{r.destination_warehouse.name} ({r.destination_warehouse.code})</td>
                      <td>{new Date(r.receipt_date).toLocaleString()}</td>
                      <td>{r.received_by.full_name}</td>
                      <td className="sp-num-cell">{r.lines.length}</td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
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
