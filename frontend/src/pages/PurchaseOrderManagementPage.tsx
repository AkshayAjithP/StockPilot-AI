import { Eye, PackageCheck, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { listCompaniesRequest } from "../api/companies";
import { listProductsRequest } from "../api/products";
import {
  getPurchaseOrder,
  listGoodsReceipts,
  listPurchaseOrders,
} from "../api/purchaseOrders";
import { listSuppliersRequest } from "../api/suppliers";
import { listWarehousesRequest } from "../api/warehouses";
import { useAuth } from "../context/AuthContext";
import { useWarehouseContext } from "../context/WarehouseContext";
import type { ManagedCompany } from "../types/companies";
import type { Product } from "../types/products";
import type {
  GoodsReceipt,
  POStatus,
  PaginatedPOResponse,
  PurchaseOrderDetail,
  PurchaseOrderListItem,
} from "../types/purchaseOrders";
import type { Supplier } from "../types/suppliers";
import type { Warehouse } from "../types/warehouses";
import {
  Alert,
  Button,
  Card,
  DataTable,
  EmptyState,
  FilterBar,
  PageHeader,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
  Tabs,
} from "../components/ui";
import { formatQty } from "../utils/inventoryFormat";
import { PO_STATUS_META, formatMoney } from "../utils/poFormat";
import { GoodsReceiptDialog } from "./purchase-orders/GoodsReceiptDialog";
import { PODetailDialog } from "./purchase-orders/PODetailDialog";
import { POEditorDialog } from "./purchase-orders/POEditorDialog";
import { PurchaseHistoryTab } from "./purchase-orders/PurchaseHistoryTab";

export function PurchaseOrderManagementPage() {
  const { user } = useAuth();
  const {
    selectedCompanyId: globalCompanyId,
    selectedWarehouseId: globalWarehouseId,
  } = useWarehouseContext();
  const role = user?.role ?? "";
  const isSuperAdmin = role === "superadmin";
  const canAdmin = role === "superadmin" || role === "company_admin";
  const canCreateOrSubmit = canAdmin || role === "warehouse_manager";
  const canReceive = true;

  const [activeTab, setActiveTab] = useState("orders");
  const [companyId, setCompanyId] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<POStatus | "">("");
  const [supplierFilter, setSupplierFilter] = useState("");
  const [warehouseFilter, setWarehouseFilter] = useState("");
  const [page, setPage] = useState(1);

  useEffect(() => {
    if (isSuperAdmin && globalCompanyId) {
      setCompanyId(globalCompanyId);
    }
  }, [isSuperAdmin, globalCompanyId]);

  useEffect(() => {
    setWarehouseFilter(globalWarehouseId);
    setPage(1);
    setReceiptsPageNum(1);
  }, [globalWarehouseId]);

  const [companies, setCompanies] = useState<ManagedCompany[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [products, setProducts] = useState<Product[]>([]);

  const [poPage, setPoPage] = useState<PaginatedPOResponse<PurchaseOrderListItem> | null>(null);
  const [receiptsPage, setReceiptsPage] = useState<PaginatedPOResponse<GoodsReceipt> | null>(null);
  const [receiptsPageNum, setReceiptsPageNum] = useState(1);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editingPO, setEditingPO] = useState<PurchaseOrderDetail | null>(null);
  const [detailPO, setDetailPO] = useState<PurchaseOrderDetail | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [receivingPO, setReceivingPO] = useState<PurchaseOrderDetail | null>(null);
  const [receiveOpen, setReceiveOpen] = useState(false);

  useEffect(() => {
    const cid = isSuperAdmin && companyId ? companyId : undefined;
    Promise.all([
      isSuperAdmin ? listCompaniesRequest().catch(() => []) : Promise.resolve([]),
      role !== "warehouse_staff" ? listSuppliersRequest({ company_id: cid }).catch(() => []) : Promise.resolve([]),
      listWarehousesRequest(cid).catch(() => []),
      listProductsRequest({ company_id: cid }).catch(() => []),
    ]).then(([c, s, w, p]) => {
      setCompanies(c);
      setSuppliers(s);
      setWarehouses(w);
      setProducts(p);
    });
  }, [isSuperAdmin, companyId, role]);

  const loadOrders = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await listPurchaseOrders({
        company_id: isSuperAdmin && companyId ? companyId : undefined,
        search: search || undefined,
        status: statusFilter || undefined,
        supplier_id: supplierFilter || undefined,
        warehouse_id: warehouseFilter || undefined,
        page,
        page_size: 20,
      });
      setPoPage(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load purchase orders.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyId, search, statusFilter, supplierFilter, warehouseFilter, page]);

  const loadReceipts = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await listGoodsReceipts({
        company_id: isSuperAdmin && companyId ? companyId : undefined,
        warehouse_id: warehouseFilter || undefined,
        supplier_id: supplierFilter || undefined,
        page: receiptsPageNum,
        page_size: 20,
      });
      setReceiptsPage(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load goods receipts.");
    } finally {
      setIsLoading(false);
    }
  }, [isSuperAdmin, companyId, warehouseFilter, supplierFilter, receiptsPageNum]);

  useEffect(() => {
    if (activeTab === "orders") loadOrders();
    if (activeTab === "receipts") loadReceipts();
  }, [activeTab, loadOrders, loadReceipts]);

  const openDetail = async (poId: string) => {
    setError(null);
    try {
      const full = await getPurchaseOrder(poId, isSuperAdmin && companyId ? companyId : undefined);
      setDetailPO(full);
      setDetailOpen(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load purchase order details.");
    }
  };

  const openReceive = async (poId: string) => {
    setError(null);
    try {
      const full = await getPurchaseOrder(poId, isSuperAdmin && companyId ? companyId : undefined);
      setReceivingPO(full);
      setReceiveOpen(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to open goods receipt form.");
    }
  };

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Purchase Orders"
        subtitle="Manage procurement orders, approval workflow, goods receipts, and purchase history."
        actions={
          canCreateOrSubmit ? (
            <Button
              onClick={() => {
                setEditingPO(null);
                setEditorOpen(true);
              }}
            >
              <Plus size={16} /> New Purchase Order
            </Button>
          ) : undefined
        }
      />

      {notice && (
        <Alert variant="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Alert>
      )}
      {error && (
        <Alert variant="danger" onDismiss={() => setError(null)}>
          {error}
        </Alert>
      )}

      <Tabs
        activeId={activeTab}
        onChange={setActiveTab}
        items={[
          { id: "orders", label: "Purchase Orders" },
          { id: "receipts", label: "Goods Receipts" },
          { id: "history", label: "Purchase History" },
        ]}
      />

      {activeTab === "orders" && (
        <>
          <FilterBar
            searchValue={search}
            onSearchChange={(val) => {
              setSearch(val);
              setPage(1);
            }}
            searchPlaceholder="Search PO # or supplier..."
          >
            {isSuperAdmin && (
              <Select
                value={companyId}
                onChange={(e) => {
                  setCompanyId(e.target.value);
                  setSupplierFilter("");
                  setWarehouseFilter("");
                  setPage(1);
                }}
              >
                <option value="">All companies</option>
                {companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </Select>
            )}
            <Select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as POStatus | "");
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              {(Object.keys(PO_STATUS_META) as POStatus[]).map((st) => (
                <option key={st} value={st}>
                  {PO_STATUS_META[st].label}
                </option>
              ))}
            </Select>
            {suppliers.length > 0 && (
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
                    {s.name}
                  </option>
                ))}
              </Select>
            )}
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
          </FilterBar>

          <Card>
            {isLoading ? (
              <TableSkeleton rows={6} columns={8} />
            ) : poPage && poPage.items.length === 0 ? (
              <EmptyState
                title="No purchase orders found"
                description="Create your first draft purchase order or adjust your filters."
                action={
                  canCreateOrSubmit ? (
                    <Button
                      onClick={() => {
                        setEditingPO(null);
                        setEditorOpen(true);
                      }}
                    >
                      <Plus size={16} /> New Purchase Order
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <>
                <DataTable>
                  <thead>
                    <tr>
                      <th>PO #</th>
                      <th>Supplier</th>
                      <th>Warehouse</th>
                      <th>PO Date</th>
                      <th>ETA</th>
                      <th>Status</th>
                      <th className="sp-num-cell">Received / Ordered</th>
                      <th className="sp-num-cell">Total</th>
                      <th style={{ textAlign: "right" }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(poPage?.items ?? []).map((r) => (
                      <tr key={r.id}>
                        <td><strong className="sp-mono-code">{r.po_number}</strong></td>
                        <td>
                          <div>{r.supplier.name}</div>
                          <div className="sp-muted" style={{ fontSize: "var(--text-xs)" }}>
                            {r.supplier.code}
                          </div>
                        </td>
                        <td>{r.warehouse.name} ({r.warehouse.code})</td>
                        <td>{r.po_date}</td>
                        <td>{r.expected_delivery_date ?? "—"}</td>
                        <td>
                          <StatusBadge variant={PO_STATUS_META[r.status].variant} dot>
                            {PO_STATUS_META[r.status].label}
                          </StatusBadge>
                        </td>
                        <td className="sp-num-cell">
                          {formatQty(r.total_received_qty)} / {formatQty(r.total_ordered_qty)}
                        </td>
                        <td className="sp-num-cell">{formatMoney(r.grand_total, r.currency_code)}</td>
                        <td>
                          <div style={{ display: "flex", gap: "var(--space-1)", justifyContent: "flex-end" }}>
                            <Button variant="ghost" size="sm" onClick={() => openDetail(r.id)}>
                              <Eye size={14} /> View
                            </Button>
                            {canReceive &&
                              (r.status === "APPROVED" || r.status === "PARTIALLY_RECEIVED") && (
                                <Button variant="secondary" size="sm" onClick={() => openReceive(r.id)}>
                                  <PackageCheck size={14} /> Receive
                                </Button>
                              )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
                {poPage && (
                  <Pagination
                    page={poPage.page}
                    pageSize={poPage.page_size}
                    totalItems={poPage.total}
                    onPageChange={setPage}
                  />
                )}
              </>
            )}
          </Card>
        </>
      )}

      {activeTab === "receipts" && (
        <Card>
          {isLoading ? (
            <TableSkeleton rows={6} columns={7} />
          ) : receiptsPage && receiptsPage.items.length === 0 ? (
            <EmptyState
              title="No goods receipts posted"
              description="Approve a purchase order and record a receipt to see it here."
            />
          ) : (
            <>
              <DataTable>
                <thead>
                  <tr>
                    <th>Receipt #</th>
                    <th>PO #</th>
                    <th>Warehouse</th>
                    <th>Receipt Date</th>
                    <th>Received By</th>
                    <th className="sp-num-cell">Lines</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(receiptsPage?.items ?? []).map((r) => (
                    <tr key={r.id}>
                      <td><strong className="sp-mono-code">{r.receipt_number}</strong></td>
                      <td>
                        <Button variant="ghost" size="sm" onClick={() => openDetail(r.purchase_order_id)}>
                          {r.po_number}
                        </Button>
                      </td>
                      <td>{r.warehouse.name} ({r.warehouse.code})</td>
                      <td>{new Date(r.receipt_date).toLocaleString()}</td>
                      <td>{r.received_by.full_name}</td>
                      <td className="sp-num-cell">{r.lines.length}</td>
                      <td><StatusBadge variant="success">{r.status}</StatusBadge></td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
              {receiptsPage && (
                <Pagination
                  page={receiptsPage.page}
                  pageSize={receiptsPage.page_size}
                  totalItems={receiptsPage.total}
                  onPageChange={setReceiptsPageNum}
                />
              )}
            </>
          )}
        </Card>
      )}

      {activeTab === "history" && (
        <PurchaseHistoryTab
          isSuperAdmin={isSuperAdmin}
          canAdmin={canAdmin}
          companyId={companyId}
          companies={companies}
          suppliers={suppliers}
          warehouses={warehouses}
          products={products}
        />
      )}

      <POEditorDialog
        isOpen={editorOpen}
        onClose={() => setEditorOpen(false)}
        editingPO={editingPO}
        isSuperAdmin={isSuperAdmin}
        companies={companies}
        suppliers={suppliers}
        warehouses={warehouses}
        products={products}
        defaultCompanyId={companyId}
        onSaved={(saved) => {
          setNotice(`Saved draft Purchase Order ${saved.po_number}.`);
          setDetailPO(saved);
          loadOrders();
        }}
      />

      <PODetailDialog
        isOpen={detailOpen}
        onClose={() => setDetailOpen(false)}
        po={detailPO}
        currentUserId={user?.id ?? ""}
        canCreateOrSubmit={canCreateOrSubmit}
        canAdmin={canAdmin}
        canReceive={canReceive}
        onUpdated={(updated) => {
          setDetailPO(updated);
          setNotice(`Updated Purchase Order ${updated.po_number} (${PO_STATUS_META[updated.status].label}).`);
          loadOrders();
          if (activeTab === "receipts") loadReceipts();
        }}
        onEditDraft={(po) => {
          setDetailOpen(false);
          setEditingPO(po);
          setEditorOpen(true);
        }}
        onReceiveGoods={(po) => {
          setDetailOpen(false);
          setReceivingPO(po);
          setReceiveOpen(true);
        }}
      />

      <GoodsReceiptDialog
        isOpen={receiveOpen}
        onClose={() => setReceiveOpen(false)}
        po={receivingPO}
        canOverrideOverReceive={canAdmin}
        onPosted={(receipt) => {
          setNotice(`Posted Goods Receipt ${receipt.receipt_number} for ${receipt.po_number}.`);
          loadOrders();
          if (activeTab === "receipts") loadReceipts();
        }}
      />
    </div>
  );
}
