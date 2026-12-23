import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Check, ClipboardCheck, Plus, RefreshCw, X } from "lucide-react";
import {
  approveAdjustmentRequest,
  cancelAdjustmentRequest,
  createAdjustmentRequest,
  listAdjustmentRequests,
  rejectAdjustmentRequest,
} from "../../api/adjustmentRequests";
import { ApiError } from "../../api/client";
import {
  Alert,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  Dialog,
  EmptyState,
  FilterBar,
  FormField,
  Input,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
  Textarea,
} from "../../components/ui";
import { useAuth } from "../../context/AuthContext";
import type {
  AdjustmentRequestItem,
  AdjustmentRequestReasonCode,
  AdjustmentRequestType,
  PaginatedAdjustmentRequests,
} from "../../types/adjustmentRequests";
import type { Product } from "../../types/products";
import type { Warehouse } from "../../types/warehouses";
import { formatReasonCode } from "../../utils/inventoryFormat";

interface AdjustmentApprovalsTabProps {
  warehouses: Warehouse[];
  products: Product[];
  onInventoryChanged: () => void;
}

const REASON_OPTIONS: { value: AdjustmentRequestReasonCode; label: string }[] = [
  { value: "CYCLE_COUNT", label: "Cycle Count" },
  { value: "DAMAGED", label: "Damaged" },
  { value: "EXPIRED", label: "Expired" },
  { value: "FOUND", label: "Found" },
  { value: "THEFT_LOSS", label: "Theft / Loss" },
  { value: "DATA_CORRECTION", label: "Data Correction" },
];

const STATUS_VARIANTS: Record<string, "warning" | "success" | "danger" | "neutral"> = {
  PENDING_APPROVAL: "warning",
  APPROVED: "success",
  REJECTED: "danger",
  CANCELLED: "neutral",
};

const PAGE_SIZE = 20;

export function AdjustmentApprovalsTab({
  warehouses,
  products,
  onInventoryChanged,
}: AdjustmentApprovalsTabProps) {
  const { user } = useAuth();
  const role = user?.role ?? "";
  const isApprover =
    role === "superadmin" || role === "company_admin" || role === "warehouse_manager";

  const [data, setData] = useState<PaginatedAdjustmentRequests | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState("all");
  const [warehouseFilter, setWarehouseFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  // Create request dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [formWhId, setFormWhId] = useState("");
  const [formProdId, setFormProdId] = useState("");
  const [formType, setFormType] = useState<AdjustmentRequestType>("DECREASE");
  const [formQty, setFormQty] = useState("");
  const [formReason, setFormReason] = useState<AdjustmentRequestReasonCode>("CYCLE_COUNT");
  const [formNotes, setFormNotes] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Detail & decision dialogs
  const [selected, setSelected] = useState<AdjustmentRequestItem | null>(null);
  const [approveTarget, setApproveTarget] = useState<AdjustmentRequestItem | null>(null);
  const [rejectTarget, setRejectTarget] = useState<AdjustmentRequestItem | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [rejectError, setRejectError] = useState<string | null>(null);
  const [cancelTarget, setCancelTarget] = useState<AdjustmentRequestItem | null>(null);
  const [decisionBusy, setDecisionBusy] = useState(false);

  const loadRequests = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listAdjustmentRequests({
        status: statusFilter,
        warehouse_id: warehouseFilter,
        search: search.trim() || undefined,
        page,
        page_size: PAGE_SIZE,
      });
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load adjustment requests.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, warehouseFilter, search, page]);

  useEffect(() => {
    loadRequests();
  }, [loadRequests]);

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (!formWhId || !formProdId || !formQty || Number(formQty) <= 0) {
      setFormError("Warehouse, product, and a positive quantity are required.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await createAdjustmentRequest({
        warehouse_id: formWhId,
        product_id: formProdId,
        adjustment_type: formType,
        quantity: formQty.trim(),
        reason_code: formReason,
        notes: formNotes.trim() || undefined,
      });
      setCreateOpen(false);
      setFormQty("");
      setFormNotes("");
      setFeedback(`Adjustment request ${created.request_number} submitted for approval. Stock is unchanged until approved.`);
      await loadRequests();
    } catch (err: unknown) {
      setFormError(err instanceof ApiError ? err.message : "Failed to submit adjustment request.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApproveConfirm() {
    if (!approveTarget) return;
    const target = approveTarget;
    setApproveTarget(null);
    setDecisionBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await approveAdjustmentRequest(target.id);
      setFeedback(
        updated.replayed
          ? `Request ${updated.request_number} was already approved.`
          : `Approved ${updated.request_number}. Stock ledger updated atomically.`
      );
      await loadRequests();
      onInventoryChanged();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to approve request.");
    } finally {
      setDecisionBusy(false);
    }
  }

  async function handleRejectSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!rejectTarget) return;
    if (rejectReason.trim().length < 3) {
      setRejectError("Rejection reason must be at least 3 characters.");
      return;
    }
    setDecisionBusy(true);
    setRejectError(null);
    setError(null);
    try {
      const updated = await rejectAdjustmentRequest(rejectTarget.id, rejectReason.trim());
      setRejectTarget(null);
      setRejectReason("");
      setFeedback(`Rejected ${updated.request_number}. No stock changes were made.`);
      await loadRequests();
    } catch (err: unknown) {
      setRejectError(err instanceof ApiError ? err.message : "Failed to reject request.");
    } finally {
      setDecisionBusy(false);
    }
  }

  async function handleCancelConfirm() {
    if (!cancelTarget) return;
    const target = cancelTarget;
    setCancelTarget(null);
    setDecisionBusy(true);
    setError(null);
    try {
      const updated = await cancelAdjustmentRequest(target.id);
      setFeedback(`Cancelled ${updated.request_number}. No stock changes were made.`);
      await loadRequests();
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to cancel request.");
    } finally {
      setDecisionBusy(false);
    }
  }

  return (
    <div className="sp-inventory-stack">
      <Card padding="none" className="sp-list-panel">
        <CardHeader
          title="Stock Adjustment Approval Queue"
          description="Submitted requests do not modify stock until reviewed and approved by another authorized user."
          action={
            <div className="sp-doc-buttons">
                <Button variant="secondary" size="sm" onClick={loadRequests} disabled={loading}>
                  <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
                  Refresh
                </Button>
                <Button size="sm" onClick={() => setCreateOpen(true)}>
                  <Plus size={14} aria-hidden="true" />
                  Request Adjustment
                </Button>
            </div>
          }
        />

        {(feedback || error) && (
          <div className="sp-list-note sp-inventory-stack">
            {feedback && <Alert variant="success">{feedback}</Alert>}
            {error && <Alert variant="danger">{error}</Alert>}
          </div>
        )}

        <FilterBar>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <FormField label="Search">
              <Input
                placeholder="Request #, SKU, product..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </FormField>
            <FormField label="Status">
              <Select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
              >
                <option value="all">All statuses</option>
                <option value="PENDING_APPROVAL">Pending Approval</option>
                <option value="APPROVED">Approved</option>
                <option value="REJECTED">Rejected</option>
                <option value="CANCELLED">Cancelled</option>
              </Select>
            </FormField>
            <FormField label="Warehouse">
              <Select
                value={warehouseFilter}
                onChange={(e) => {
                  setWarehouseFilter(e.target.value);
                  setPage(1);
                }}
              >
                <option value="all">All authorized warehouses</option>
                {warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.code} — {w.name}
                  </option>
                ))}
              </Select>
            </FormField>
          </div>
        </FilterBar>

        {loading ? (
          <TableSkeleton rows={5} columns={7} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={<ClipboardCheck size={22} />}
            title="No adjustment requests found"
            description="Submit a stock adjustment request when physical stock differs from the system balance."
          />
        ) : (
          <>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-approval-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Request #</th>
                    <th role="columnheader">Product</th>
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader" className="sp-num-cell">Change</th>
                    <th role="columnheader" className="sp-num-cell">Expected After</th>
                    <th role="columnheader">Status</th>
                    <th role="columnheader">Actions</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {data.items.map((item) => {
                    const isPending = item.status === "PENDING_APPROVAL";
                    const isOwn = item.requested_by.id === user?.id;
                    const canApproveThis = isPending && isApprover && !isOwn;
                    const canRejectThis = isPending && isApprover;
                    const canCancelThis = isPending && (isOwn || isApprover);
                    return (
                      <tr role="row" key={item.id}>
                        <td role="cell" className="sp-rec-lead sp-rec-long"><strong className="sp-mono-code">{item.request_number}</strong></td>
                        <td role="cell" className="sp-doc-party" data-label="Product">
                          <strong>{item.product.name}</strong>
                          <div className="sp-mono-code">{item.product.sku}</div>
                        </td>
                        <td role="cell" className="sp-mono-code sp-approval-site" data-label="Warehouse">{item.warehouse.code}</td>
                        <td role="cell" className="sp-num-cell sp-approval-change" data-label="Change">
                          <strong className={item.adjustment_type === "INCREASE" ? "sp-qty-pos" : "sp-qty-out"}>
                            {item.adjustment_type === "INCREASE" ? `+${item.quantity}` : `-${item.quantity}`}
                          </strong>
                          <div className="sp-doc-meta">{formatReasonCode(item.reason_code)}</div>
                          <div className="sp-doc-meta">{item.requested_by.full_name}</div>
                        </td>
                        <td role="cell" className="sp-num-cell sp-approval-after" data-label="Expected After">{item.expected_on_hand_after}</td>
                        <td role="cell" className="sp-rec-mark">
                          <StatusBadge variant={STATUS_VARIANTS[item.status] ?? "neutral"}>
                            {item.status.replace("_", " ")}
                          </StatusBadge>
                        </td>
                        <td role="cell" className="sp-doc-actions">
                          <div>
                            <Button variant="ghost" size="sm" onClick={() => setSelected(item)}>
                              View
                            </Button>
                            {canApproveThis && (
                              <Button
                                variant="secondary"
                                size="sm"
                                disabled={decisionBusy}
                                onClick={() => setApproveTarget(item)}
                              >
                                <Check size={14} aria-hidden="true" />
                                Approve
                              </Button>
                            )}
                            {canRejectThis && (
                              <Button
                                variant="danger"
                                size="sm"
                                disabled={decisionBusy}
                                onClick={() => {
                                  setRejectTarget(item);
                                  setRejectReason("");
                                  setRejectError(null);
                                }}
                              >
                                <X size={14} aria-hidden="true" />
                                Reject
                              </Button>
                            )}
                            {canCancelThis && !canRejectThis && (
                              <Button
                                variant="ghost"
                                size="sm"
                                disabled={decisionBusy}
                                onClick={() => setCancelTarget(item)}
                              >
                                Cancel
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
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

      {/* Create Request Dialog */}
      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Request Stock Adjustment"
        description="Submitting a request does not alter inventory. An authorized approver must review it."
      >
        <form onSubmit={handleCreateSubmit} className="sp-form-stack">
          {formError && <Alert variant="danger">{formError}</Alert>}
          <FormField label="Warehouse" required>
            <Select value={formWhId} onChange={(e) => setFormWhId(e.target.value)}>
              <option value="">Select warehouse...</option>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Product" required>
            <Select value={formProdId} onChange={(e) => setFormProdId(e.target.value)}>
              <option value="">Select product...</option>
              {products.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} — {p.name}
                </option>
              ))}
            </Select>
          </FormField>
          <div className="sp-form-grid">
            <FormField label="Adjustment Type" required>
              <Select
                value={formType}
                onChange={(e) => setFormType(e.target.value as AdjustmentRequestType)}
              >
                <option value="DECREASE">Decrease (-)</option>
                <option value="INCREASE">Increase (+)</option>
              </Select>
            </FormField>
            <FormField label="Quantity" required>
              <Input
                type="number"
                step="0.0001"
                min="0.0001"
                placeholder="e.g. 5"
                value={formQty}
                onChange={(e) => setFormQty(e.target.value)}
              />
            </FormField>
          </div>
          <FormField label="Reason" required>
            <Select
              value={formReason}
              onChange={(e) => setFormReason(e.target.value as AdjustmentRequestReasonCode)}
            >
              {REASON_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Notes">
            <Textarea
              rows={3}
              placeholder="Explain the discrepancy..."
              value={formNotes}
              onChange={(e) => setFormNotes(e.target.value)}
            />
          </FormField>
          <div className="sp-form-actions">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" isLoading={submitting}>
              Submit for Approval
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Detail Dialog */}
      <Dialog
        open={selected !== null}
        onClose={() => setSelected(null)}
        title="Adjustment Request Details"
        description={selected?.request_number}
        size="lg"
      >
        {selected && (
          <div className="sp-doc">
            <div className="sp-doc-header">
              <div className="sp-doc-bar">
                <div className="sp-doc-facts">
                  <span>Status</span>
                  <StatusBadge variant={STATUS_VARIANTS[selected.status] ?? "neutral"}>
                    {selected.status.replace("_", " ")}
                  </StatusBadge>
                </div>
              </div>
            </div>
            <dl className="sp-stock-figures">
              <div>
                <dt>System On-Hand (at submission)</dt>
                <dd>{selected.system_on_hand_at_request}</dd>
              </div>
              <div>
                <dt>Requested Delta</dt>
                <dd className={selected.adjustment_type === "INCREASE" ? "sp-qty-pos" : "sp-qty-out"}>
                  {selected.quantity_delta}
                </dd>
              </div>
              <div className="is-lead">
                <dt>Expected Resulting On-Hand</dt>
                <dd>{selected.expected_on_hand_after}</dd>
              </div>
            </dl>
            <dl className="sp-doc-details">
              <div>
                <dt>Reason</dt>
                <dd>{formatReasonCode(selected.reason_code)}</dd>
              </div>
              <div>
                <dt>Requested By</dt>
                <dd>{selected.requested_by.full_name} ({selected.requested_by.email})</dd>
              </div>
              {selected.notes && (
                <div className="is-wide">
                  <dt>Request Notes</dt>
                  <dd>{selected.notes}</dd>
                </div>
              )}
              <div>
                <dt>Product</dt>
                <dd>{selected.product.sku} — {selected.product.name}</dd>
              </div>
              <div>
                <dt>Warehouse</dt>
                <dd>{selected.warehouse.code} — {selected.warehouse.name}</dd>
              </div>
              <div className="is-wide">
                <dt>Reviewed By</dt>
                <dd>
                  {selected.reviewed_by
                    ? `${selected.reviewed_by.full_name} (${selected.reviewed_by.email})`
                    : "Pending"}
                </dd>
              </div>
              {selected.decision_notes && (
                <div className="is-wide">
                  <dt>Decision Notes</dt>
                  <dd>{selected.decision_notes}</dd>
                </div>
              )}
              {selected.ledger_entry_id && (
                <div className="is-wide">
                  <dt>Stock Ledger Entry ID</dt>
                  <dd className="sp-mono-code">{selected.ledger_entry_id}</dd>
                </div>
              )}
            </dl>
          </div>
        )}
      </Dialog>

      {/* Approve Confirm */}
      <ConfirmDialog
        open={approveTarget !== null}
        title="Approve stock adjustment?"
        description={
          approveTarget
            ? `Approve ${approveTarget.request_number} (${approveTarget.adjustment_type === "INCREASE" ? "+" : "-"}${approveTarget.quantity} ${approveTarget.product.sku}) at ${approveTarget.warehouse.code}? This will create an immutable stock ledger entry.`
            : ""
        }
        confirmLabel="Approve & Post"
        onConfirm={handleApproveConfirm}
        onClose={() => setApproveTarget(null)}
      />

      {/* Reject Dialog */}
      <Dialog
        open={rejectTarget !== null}
        onClose={() => setRejectTarget(null)}
        title="Reject Adjustment Request"
        description={rejectTarget?.request_number}
      >
        <form onSubmit={handleRejectSubmit} className="sp-form-stack">
          {rejectError && <Alert variant="danger">{rejectError}</Alert>}
          <FormField label="Rejection Reason" required>
            <Textarea
              rows={3}
              placeholder="Explain why this adjustment request is rejected..."
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
            />
          </FormField>
          <div className="sp-form-actions">
            <Button type="button" variant="secondary" onClick={() => setRejectTarget(null)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" isLoading={decisionBusy}>
              Reject Request
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Cancel Confirm */}
      <ConfirmDialog
        open={cancelTarget !== null}
        title="Cancel adjustment request?"
        description={`Cancel pending request ${cancelTarget?.request_number ?? ""}? No stock ledger movement will be created.`}
        confirmLabel="Cancel request"
        variant="danger"
        onConfirm={handleCancelConfirm}
        onClose={() => setCancelTarget(null)}
      />
    </div>
  );
}
