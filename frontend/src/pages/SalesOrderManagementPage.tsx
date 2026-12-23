import { Eye, PackageMinus, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import { listCustomersRequest } from "../api/customers";
import { listProductsRequest } from "../api/products";
import { getSalesOrder, listGoodsIssues, listSalesOrders } from "../api/salesOrders";
import { listWarehousesRequest } from "../api/warehouses";
import { useAuth } from "../context/AuthContext";
import { useWarehouseContext } from "../context/WarehouseContext";
import type { ManagedCompany } from "../types/companies";
import type { Customer } from "../types/customers";
import type { Product } from "../types/products";
import type {
  GoodsIssue,
  PaginatedSOResponse,
  SOStatus,
  SalesOrderDetail,
  SalesOrderListItem,
} from "../types/salesOrders";
import type { Warehouse } from "../types/warehouses";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  FilterBar,
  FulfilmentMeter,
  PageHeader,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
  Tabs,
} from "../components/ui";
import { formatQty } from "../utils/inventoryFormat";
import { formatMoney } from "../utils/poFormat";
import { SO_STATUS_META } from "../utils/soFormat";
import { GoodsIssueDialog } from "./sales-orders/GoodsIssueDialog";
import { SODetailDialog } from "./sales-orders/SODetailDialog";
import { SOEditorDialog } from "./sales-orders/SOEditorDialog";
import { SalesHistoryTab } from "./sales-orders/SalesHistoryTab";

export function SalesOrderManagementPage() {
  const { user } = useAuth();
  const {
    selectedCompanyId: globalCompanyId,
    selectedWarehouseId: globalWarehouseId,
  } = useWarehouseContext();
  const role = user?.role ?? "";
  const isSuperAdmin = role === "superadmin";
  const canAdmin = role === "superadmin" || role === "company_admin";
  const canCreateOrSubmit = canAdmin || role === "warehouse_manager";
  const canFulfil = true;

  const [activeTab, setActiveTab] = useState("orders");
  const [companyId, setCompanyId] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<SOStatus | "">("");
  const [customerFilter, setCustomerFilter] = useState("");
  const [warehouseFilter, setWarehouseFilter] = useState("");
  const [page, setPage] = useState(1);
  const [giPage, setGiPage] = useState(1);

  useEffect(() => {
    if (isSuperAdmin && globalCompanyId) {
      setCompanyId(globalCompanyId);
    }
  }, [isSuperAdmin, globalCompanyId]);

  useEffect(() => {
    setWarehouseFilter(globalWarehouseId);
    setPage(1);
    setGiPage(1);
  }, [globalWarehouseId]);

  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<Product[]>([]);

  const [ordersData, setOrdersData] = useState<PaginatedSOResponse<SalesOrderListItem> | null>(null);
  const [giData, setGiData] = useState<PaginatedSOResponse<GoodsIssue> | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editingSO, setEditingSO] = useState<SalesOrderDetail | null>(null);
  const [detailSO, setDetailSO] = useState<SalesOrderDetail | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [issueSO, setIssueSO] = useState<SalesOrderDetail | null>(null);
  const [issueOpen, setIssueOpen] = useState(false);

  useEffect(() => {
    const cid = isSuperAdmin && companyId ? companyId : undefined;
    Promise.all([
      isSuperAdmin ? listCompaniesRequest().catch(() => []) : Promise.resolve([]),
      listCustomersRequest({ company_id: cid }).catch(() => []),
      listWarehousesRequest(cid).catch(() => []),
      listProductsRequest({ company_id: cid }).catch(() => []),
    ]).then(([c, cust, w, p]) => {
      setCompanies(c);
      setCustomers(cust);
      setWarehouses(w);
      setProducts(p);
    });
  }, [isSuperAdmin, companyId]);

  const loadOrders = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setOrdersData(
        await listSalesOrders({
          company_id: isSuperAdmin && companyId ? companyId : undefined,
          search: search || undefined,
          status: statusFilter || undefined,
          customer_id: customerFilter || undefined,
          warehouse_id: warehouseFilter || undefined,
          page,
          page_size: 20,
        })
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load sales orders.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyId, search, statusFilter, customerFilter, warehouseFilter, page]);

  const loadGIs = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setGiData(
        await listGoodsIssues({
          company_id: isSuperAdmin && companyId ? companyId : undefined,
          customer_id: customerFilter || undefined,
          warehouse_id: warehouseFilter || undefined,
          page: giPage,
          page_size: 20,
        })
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load goods issues.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyId, customerFilter, warehouseFilter, giPage]);

  useEffect(() => {
    if (activeTab === "orders") loadOrders();
    if (activeTab === "issues") loadGIs();
  }, [activeTab, loadOrders, loadGIs]);

  const openDetail = async (id: string) => {
    try {
      setDetailSO(await getSalesOrder(id, isSuperAdmin && companyId ? companyId : undefined));
      setDetailOpen(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load sales order.");
    }
  };

  const openIssue = async (id: string) => {
    try {
      setIssueSO(await getSalesOrder(id, isSuperAdmin && companyId ? companyId : undefined));
      setIssueOpen(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to open Goods Issue dialog.");
    }
  };

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Sales Orders"
        subtitle="Manage customer orders, approvals, stock reservations, fulfilment, and Goods Issues."
        actions={
          canCreateOrSubmit ? (
            <Button onClick={() => { setEditingSO(null); setEditorOpen(true); }}>
              <Plus size={16} /> New Sales Order
            </Button>
          ) : undefined
        }
      />

      {notice && <Alert variant="success" onDismiss={() => setNotice(null)}>{notice}</Alert>}
      {error && <Alert variant="danger" onDismiss={() => setError(null)}>{error}</Alert>}

      <Tabs
        className="sp-tabs-joined"
        activeId={activeTab}
        onChange={setActiveTab}
        items={[
          { id: "orders", label: "Sales Orders" },
          { id: "issues", label: "Goods Issues" },
          { id: "history", label: "Sales History" },
        ]}
      />

      {activeTab === "orders" && (
        <Card padding="none" className="sp-list-panel">
          <FilterBar
            searchValue={search}
            onSearchChange={(v) => { setSearch(v); setPage(1); }}
            searchPlaceholder="Search SO # or customer..."
          >
            {isSuperAdmin && (
              <Select value={companyId} onChange={(e) => { setCompanyId(e.target.value); setCustomerFilter(""); setWarehouseFilter(""); setPage(1); }}>
                <option value="">All companies</option>
                {companies.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.code})</option>)}
              </Select>
            )}
            <Select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value as SOStatus | ""); setPage(1); }}>
              <option value="">All statuses</option>
              {(Object.keys(SO_STATUS_META) as SOStatus[]).map((st) => (
                <option key={st} value={st}>{SO_STATUS_META[st].label}</option>
              ))}
            </Select>
            <Select value={customerFilter} onChange={(e) => { setCustomerFilter(e.target.value); setPage(1); }}>
              <option value="">All customers</option>
              {customers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
            <Select value={warehouseFilter} onChange={(e) => { setWarehouseFilter(e.target.value); setPage(1); }}>
              <option value="">All warehouses</option>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.code})</option>)}
            </Select>
          </FilterBar>

          {isLoading ? (
            <TableSkeleton rows={6} columns={8} />
          ) : ordersData && ordersData.items.length === 0 ? (
            <EmptyState
              title="No sales orders found"
              description="Create your first draft sales order or adjust your filters."
              action={canCreateOrSubmit ? <Button onClick={() => { setEditingSO(null); setEditorOpen(true); }}><Plus size={16} /> New Sales Order</Button> : undefined}
            />
          ) : (
            <>
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-doc-table sp-so-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader" className="sp-rule-right">SO #</th>
                      <th role="columnheader">Customer</th>
                      <th role="columnheader">Warehouse</th>
                      <th role="columnheader">Order Date</th>
                      <th role="columnheader">Status</th>
                      <th role="columnheader" className="sp-num-cell sp-rule-left">Fulfilled / Ordered</th>
                      <th role="columnheader" className="sp-num-cell">Reserved</th>
                      <th role="columnheader" className="sp-num-cell">Total</th>
                      <th role="columnheader">Actions</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {(ordersData?.items ?? []).map((r) => (
                      <tr role="row" key={r.id}>
                        <td role="cell" className="sp-doc-number sp-rule-right"><strong className="sp-mono-code">{r.so_number}</strong></td>
                        <td role="cell" className="sp-doc-party">
                          <div>{r.customer.name}</div>
                          <div className="sp-doc-party-code">{r.customer.code}</div>
                        </td>
                        <td role="cell" className="sp-doc-site">{r.warehouse.name} <span>({r.warehouse.code})</span></td>
                        <td role="cell" className="sp-doc-date" data-label="Order Date">{r.order_date}</td>
                        <td role="cell" className="sp-doc-status"><StatusBadge variant={SO_STATUS_META[r.status].variant} dot>{SO_STATUS_META[r.status].label}</StatusBadge></td>
                        <td role="cell" className="sp-num-cell sp-doc-qty sp-rule-left" data-label="Fulfilled / Ordered">
                          {formatQty(r.total_fulfilled_qty)} / {formatQty(r.total_ordered_qty)}
                          <FulfilmentMeter value={r.total_fulfilled_qty} total={r.total_ordered_qty} />
                        </td>
                        <td role="cell" className="sp-num-cell sp-doc-due" data-label="Reserved">{formatQty(r.total_reserved_qty)}</td>
                        <td role="cell" className="sp-num-cell sp-doc-total" data-label="Total">{formatMoney(r.grand_total, r.currency_code)}</td>
                        <td role="cell" className="sp-doc-actions">
                          <div>
                            <Button variant="ghost" size="sm" onClick={() => openDetail(r.id)}><Eye size={14} /> View</Button>
                            {canFulfil && (r.status === "APPROVED" || r.status === "PARTIALLY_FULFILLED") && (
                              <Button variant="secondary" size="sm" onClick={() => openIssue(r.id)}><PackageMinus size={14} /> Issue</Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {ordersData && <Pagination page={ordersData.page} pageSize={ordersData.page_size} totalItems={ordersData.total} onPageChange={setPage} />}
            </>
          )}
        </Card>
      )}

      {activeTab === "issues" && (
        <Card padding="none" className="sp-list-panel">
          {isLoading ? (
            <TableSkeleton rows={5} columns={6} />
          ) : giData && giData.items.length === 0 ? (
            <EmptyState title="No Goods Issues posted" description="Approve a Sales Order and issue goods to see records here." />
          ) : (
            <>
              <div className="sp-table-wrap">
                <table className="sp-table sp-ruled-list sp-record-table sp-receipt-table" role="table">
                  <thead role="rowgroup">
                    <tr role="row">
                      <th role="columnheader">Issue #</th>
                      <th role="columnheader">SO #</th>
                      <th role="columnheader">Warehouse</th>
                      <th role="columnheader">Issue Date</th>
                      <th role="columnheader">Issued By</th>
                      <th role="columnheader" className="sp-num-cell">Lines</th>
                      <th role="columnheader">Status</th>
                    </tr>
                  </thead>
                  <tbody role="rowgroup">
                    {(giData?.items ?? []).map((g) => (
                      <tr role="row" key={g.id}>
                        <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{g.issue_number}</strong></td>
                        <td role="cell" data-label="SO #"><Button variant="ghost" size="sm" className="sp-mono-code sp-cell-link" onClick={() => openDetail(g.sales_order_id)}>{g.so_number}</Button></td>
                        <td role="cell" className="sp-doc-site" data-label="Warehouse">{g.warehouse.name} <span>({g.warehouse.code})</span></td>
                        <td role="cell" className="sp-doc-date" data-label="Issue Date">{new Date(g.issue_date).toLocaleString()}</td>
                        <td role="cell" className="sp-rec-by" data-label="Issued By">{g.issued_by.full_name}</td>
                        <td role="cell" className="sp-num-cell" data-label="Lines">{g.lines.length}</td>
                        <td role="cell" className="sp-rec-mark"><StatusBadge variant="success">{g.status}</StatusBadge></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {giData && <Pagination page={giData.page} pageSize={giData.page_size} totalItems={giData.total} onPageChange={setGiPage} />}
            </>
          )}
        </Card>
      )}

      {activeTab === "history" && (
        <SalesHistoryTab
          isSuperAdmin={isSuperAdmin}
          canAdmin={canAdmin}
          companyId={companyId}
          customers={customers}
          warehouses={warehouses}
          products={products}
        />
      )}

      <SOEditorDialog
        isOpen={editorOpen}
        onClose={() => setEditorOpen(false)}
        editingSO={editingSO}
        isSuperAdmin={isSuperAdmin}
        companies={companies}
        customers={customers}
        warehouses={warehouses}
        products={products}
        defaultCompanyId={companyId}
        onSaved={(saved) => {
          setNotice(`Saved draft Sales Order ${saved.so_number}.`);
          setDetailSO(saved);
          loadOrders();
        }}
      />

      <SODetailDialog
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
        so={detailSO}
        currentUserId={user?.id ?? ""}
        canCreateOrSubmit={canCreateOrSubmit}
        canAdmin={canAdmin}
        canFulfil={canFulfil}
        onUpdated={(updated) => {
          setDetailSO(updated);
          setNotice(`Updated Sales Order ${updated.so_number} (${SO_STATUS_META[updated.status].label}).`);
          loadOrders();
          if (activeTab === "issues") loadGIs();
        }}
        onEditDraft={(so) => { setDetailOpen(false); setEditingSO(so); setEditorOpen(true); }}
        onGoodsIssue={(so) => { setDetailOpen(false); setIssueSO(so); setIssueOpen(true); }}
      />

      <GoodsIssueDialog
        isOpen={issueOpen}
        onClose={() => setIssueOpen(false)}
        so={issueSO}
        onPosted={(gi) => {
          setNotice(`Posted Goods Issue ${gi.issue_number} for ${gi.so_number}.`);
          loadOrders();
          if (activeTab === "issues") loadGIs();
        }}
      />
    </div>
  );
}
