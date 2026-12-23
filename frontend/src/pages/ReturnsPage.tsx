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
  CANCELLED: "neutral",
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
    <div className="sp-inventory-stack">
      <PageHeader
        title="Returns"
        subtitle="Manage partial and full Purchase Returns (against posted GRNs) and Sales Returns (against posted GIs)."
        actions={
          <Button variant="secondary" onClick={loadData} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      <Tabs
        className="sp-tabs-joined"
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

      <Card padding="none" className="sp-list-panel">
        <FilterBar>
          <div className="sp-list-filter">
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
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-return-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Return #</th>
                    <th role="columnheader">Source Doc</th>
                    <th role="columnheader">{tab === "purchase" ? "Supplier" : "Customer"}</th>
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader">Status</th>
                    <th role="columnheader">Actions</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {data.items.map((item) => (
                    <tr role="row" key={item.id}>
                      <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{item.return_number}</strong></td>
                      <td role="cell" data-label="Source Doc">
                        <div className="sp-mono-code">{item.source_document_number}</div>
                        <div className="sp-mono-code sp-doc-party-code">{item.order_number}</div>
                      </td>
                      <td role="cell" className="sp-doc-party" data-label={tab === "purchase" ? "Supplier" : "Customer"}>{item.party_name}</td>
                      <td role="cell" className="sp-mono-code" data-label="Warehouse">{item.warehouse_code}</td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={STATUS_VARIANTS[item.status] ?? "neutral"}>
                          {item.status}
                        </StatusBadge>
                      </td>
                      <td role="cell" className="sp-doc-actions">
                        <div>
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
              </table>
            </div>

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
        size="xl"
      >
        {selected && (
          <div className="sp-doc">
            <div className="sp-doc-header sp-doc-reason">
              <h4 className="sp-doc-heading">Reason</h4>
              <p>{selected.reason}</p>
            </div>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-doc-lines sp-return-lines" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Product</th>
                    <th role="columnheader" className="sp-num-cell sp-rule-left">{selected.return_type === "PURCHASE_RETURN" ? "Qty" : "Accepted / Rejected"}</th>
                    <th role="columnheader" className="sp-num-cell">Price Snapshot</th>
                    <th role="columnheader">Ledger Ref</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {selected.lines.map((ln) => (
                    <tr role="row" key={ln.id}>
                      <td role="cell" className="sp-line-product"><span className="sp-mono-code">{ln.product_sku}</span> — <strong>{ln.product_name}</strong></td>
                      <td
                        className="sp-num-cell sp-line-ordered sp-rule-left"
                        data-label={selected.return_type === "PURCHASE_RETURN" ? "Qty" : "Accepted / Rejected"}
                      >
                        {selected.return_type === "PURCHASE_RETURN"
                          ? ln.quantity
                          : `${ln.accepted_qty} / ${ln.rejected_qty}`}
                      </td>
                      <td role="cell" className="sp-num-cell sp-line-price" data-label="Price Snapshot">{ln.unit_price_snapshot ?? "—"}</td>
                      <td role="cell" className="sp-line-ref" data-label="Ledger Ref"><span className="sp-mono-code">{ln.ledger_entry_id ?? "—"}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}
