import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Undo2 } from "lucide-react";
import { ApiError } from "../api/client";
import {
  cancelPurchaseReturn,
  cancelSalesReturn,
  listPurchaseReturns,
  listSalesReturns,
  postPurchaseReturn,
  postSalesReturn,
  type PaginatedReturns,
  type ReturnItem,
} from "../api/returns";
import {
  Alert,
  Button,
  Card,
  DataTable,
  Dialog,
  EmptyState,
  FilterBar,
  FormField,
  PageHeader,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
  Tabs,
} from "../components/ui";
import { useAuth } from "../context/AuthContext";

type ReturnTab = "purchase" | "sales";

const STATUS_VARIANTS: Record<string, "neutral" | "success" | "danger"> = {
  DRAFT: "neutral",
  POSTED: "success",
  CANCELLED: "danger",
};

export function ReturnsPage() {
  const { user } = useAuth();
  const canWrite =
    user?.role === "superadmin" ||
    user?.role === "company_admin" ||
    user?.role === "warehouse_manager";

  const [tab, setTab] = useState<ReturnTab>("purchase");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<PaginatedReturns | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReturnItem | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res =
        tab === "purchase"
          ? await listPurchaseReturns(statusFilter, page)
          : await listSalesReturns(statusFilter, page);
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load returns.");
    } finally {
      setLoading(false);
    }
  }, [tab, statusFilter, page]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function handlePost(item: ReturnItem) {
    setBusyId(item.id);
    setError(null);
    try {
      if (item.return_type === "PURCHASE_RETURN") {
        await postPurchaseReturn(item.id);
      } else {
        await postSalesReturn(item.id);
      }
      setFeedback(`Posted ${item.return_number} and updated the immutable stock ledger.`);
      await loadData();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to post return.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleCancel(item: ReturnItem) {
    setBusyId(item.id);
    setError(null);
    try {
      if (item.return_type === "PURCHASE_RETURN") {
        await cancelPurchaseReturn(item.id, "Cancelled by user");
      } else {
        await cancelSalesReturn(item.id, "Cancelled by user");
      }
      setFeedback(`Cancelled ${item.return_number}.`);
      await loadData();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to cancel return.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Returns"
        subtitle="Manage partial and full Purchase Returns (against posted GRNs) and Sales Returns (against posted GIs)."
        actions={
          <Button variant="secondary" size="sm" onClick={loadData} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      <Tabs
        items={[
          { id: "purchase", label: "Purchase Returns" },
          { id: "sales", label: "Sales Returns" },
        ]}
        activeId={tab}
        onChange={(id) => {
          setTab(id as ReturnTab);
          setPage(1);
          setFeedback(null);
        }}
      />

      {feedback && <Alert variant="success">{feedback}</Alert>}
      {error && <Alert variant="danger">{error}</Alert>}

      <Card>
        <FilterBar>
          <div className="max-w-xs">
            <FormField label="Status">
              <Select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
              >
                <option value="all">All statuses</option>
                <option value="DRAFT">Draft</option>
                <option value="POSTED">Posted</option>
                <option value="CANCELLED">Cancelled</option>
              </Select>
            </FormField>
          </div>
        </FilterBar>

        {loading ? (
          <TableSkeleton rows={5} columns={6} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={<Undo2 size={22} />}
            title={`No ${tab === "purchase" ? "purchase" : "sales"} returns found`}
            description="Returns linked to posted Goods Receipts and Goods Issues will appear here."
          />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>Return #</th>
                  <th>Source Doc</th>
                  <th>{tab === "purchase" ? "Supplier" : "Customer"}</th>
                  <th>Warehouse</th>
                  <th>Status</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="font-mono text-xs">{item.return_number}</td>
                    <td>
                      <div className="font-mono text-xs">{item.source_document_number}</div>
                      <div className="text-xs text-slate-500">{item.order_number}</div>
                    </td>
                    <td>{item.party_name}</td>
                    <td>{item.warehouse_code}</td>
                    <td>
                      <StatusBadge variant={STATUS_VARIANTS[item.status] ?? "neutral"}>
                        {item.status}
                      </StatusBadge>
                    </td>
                    <td className="text-right">
                      <div className="flex justify-end gap-1">
                        <Button size="sm" variant="ghost" onClick={() => setSelected(item)}>
                          View
                        </Button>
                        {canWrite && item.status === "DRAFT" && (
                          <>
                            <Button
                              size="sm"
                              variant="secondary"
                              disabled={busyId === item.id}
                              onClick={() => handlePost(item)}
                            >
                              Post
                            </Button>
                            <Button
                              size="sm"
                              variant="danger"
                              disabled={busyId === item.id}
                              onClick={() => handleCancel(item)}
                            >
                              Cancel
                            </Button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </DataTable>

            <Pagination
              page={data.page}
              pageSize={data.page_size}
              totalItems={data.total}
              onPageChange={setPage}
            />
          </>
        )}
      </Card>

      <Dialog
        open={selected !== null}
        onClose={() => setSelected(null)}
        title={selected ? `${selected.return_number} Details` : ""}
        description={selected ? `${selected.source_document_number} · ${selected.order_number}` : undefined}
        size="lg"
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div>
              <div className="text-xs text-slate-500">Reason</div>
              <div>{selected.reason}</div>
            </div>
            <DataTable>
              <thead>
                <tr>
                  <th>Product</th>
                  <th>{selected.return_type === "PURCHASE_RETURN" ? "Qty" : "Accepted / Rejected"}</th>
                  <th>Price Snapshot</th>
                  <th>Ledger Ref</th>
                </tr>
              </thead>
              <tbody>
                {selected.lines.map((ln) => (
                  <tr key={ln.id}>
                    <td>{ln.product_sku} — {ln.product_name}</td>
                    <td className="font-mono text-xs">
                      {selected.return_type === "PURCHASE_RETURN"
                        ? ln.quantity
                        : `${ln.accepted_qty} / ${ln.rejected_qty}`}
                    </td>
                    <td className="font-mono text-xs">{ln.unit_price_snapshot ?? "—"}</td>
                    <td className="font-mono text-xs">{ln.ledger_entry_id ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          </div>
        )}
      </Dialog>
    </div>
  );
}
