import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ClipboardList, Plus, RefreshCw } from "lucide-react";
import { ApiError } from "../../api/client";
import {
  cancelCycleCount,
  completeCycleCount,
  createCycleCount,
  getCycleCountDetail,
  listCycleCounts,
  reconcileCycleCount,
  recordCycleCountEntry,
  startCycleCount,
  submitCycleCount,
  type CycleCountDetail,
  type PaginatedCycleCounts,
} from "../../api/cycleCounts";
import {
  Alert,
  Button,
  Card,
  DataTable,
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
import type { Product } from "../../types/products";
import type { Warehouse } from "../../types/warehouses";

interface CycleCountingTabProps {
  warehouses: Warehouse[];
  products: Product[];
  onInventoryChanged: () => void;
}

const STATUS_VARIANTS: Record<string, "primary" | "neutral" | "success" | "danger" | "warning"> = {
  DRAFT: "neutral",
  IN_PROGRESS: "primary",
  PENDING_REVIEW: "warning",
  COMPLETED: "success",
  CANCELLED: "danger",
};

export function CycleCountingTab({
  warehouses,
  products,
  onInventoryChanged,
}: CycleCountingTabProps) {
  const { user } = useAuth();
  const role = user?.role ?? "";
  const isManager =
    role === "superadmin" || role === "company_admin" || role === "warehouse_manager";

  const [data, setData] = useState<PaginatedCycleCounts | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState("all");
  const [warehouseFilter, setWarehouseFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  // Create session dialog
  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [whId, setWhId] = useState("");
  const [scopeType, setScopeType] = useState<"FULL_WAREHOUSE" | "SELECTED_PRODUCTS">("FULL_WAREHOUSE");
  const [selectedProdIds, setSelectedProdIds] = useState<string[]>([]);
  const [blindCount, setBlindCount] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  // Active detail session
  const [activeDetail, setActiveDetail] = useState<CycleCountDetail | null>(null);
  const [entryDrafts, setEntryDrafts] = useState<Record<string, string>>({});
  const [busyAction, setBusyAction] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const loadSessions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listCycleCounts({
        status: statusFilter,
        warehouse_id: warehouseFilter,
        search: search.trim() || undefined,
        page,
        page_size: 20,
      });
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load cycle count sessions.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, warehouseFilter, search, page]);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  async function openSession(sessionId: string) {
    setDetailError(null);
    try {
      const detail = await getCycleCountDetail(sessionId);
      setActiveDetail(detail);
      const drafts: Record<string, string> = {};
      detail.lines.forEach((ln) => {
        drafts[ln.id] = ln.counted_qty ?? "";
      });
      setEntryDrafts(drafts);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to open session.");
    }
  }

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreateError(null);
    if (!whId || name.trim().length < 2) {
      setCreateError("Warehouse and a session name are required.");
      return;
    }
    if (scopeType === "SELECTED_PRODUCTS" && selectedProdIds.length === 0) {
      setCreateError("Select at least one product for a selected-product count.");
      return;
    }
    setCreating(true);
    try {
      const created = await createCycleCount({
        warehouse_id: whId,
        name: name.trim(),
        description: description.trim() || undefined,
        scope_type: scopeType,
        product_ids: scopeType === "SELECTED_PRODUCTS" ? selectedProdIds : [],
        blind_count: blindCount,
      });
      setCreateOpen(false);
      setName("");
      setDescription("");
      setSelectedProdIds([]);
      setFeedback(`Cycle count session ${created.session_number} created.`);
      await loadSessions();
      await openSession(created.id);
    } catch (err: unknown) {
      setCreateError(err instanceof ApiError ? err.message : "Failed to create cycle count session.");
    } finally {
      setCreating(false);
    }
  }

  async function runSessionAction(fn: () => Promise<CycleCountDetail>, okMsg: string) {
    setBusyAction(true);
    setDetailError(null);
    try {
      const updated = await fn();
      setActiveDetail(updated);
      setFeedback(okMsg);
      await loadSessions();
    } catch (err: unknown) {
      setDetailError(err instanceof ApiError ? err.message : "Action failed.");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleSaveLine(lineId: string) {
    if (!activeDetail) return;
    const raw = entryDrafts[lineId];
    if (raw === undefined || raw.trim() === "") {
      setDetailError("Enter a counted quantity before saving.");
      return;
    }
    await runSessionAction(
      () => recordCycleCountEntry(activeDetail.id, lineId, { counted_qty: raw.trim() }),
      "Count entry saved."
    );
  }

  async function handleReconcile() {
    if (!activeDetail) return;
    setBusyAction(true);
    setDetailError(null);
    try {
      const res = await reconcileCycleCount(activeDetail.id);
      setActiveDetail(res.session);
      setFeedback(
        `Submitted ${res.created_requests_count} discrepancy request(s) to G-07 Approval Queue (${res.skipped_zero_variance_count} zero-variance skipped).`
      );
      await loadSessions();
      onInventoryChanged();
    } catch (err: unknown) {
      setDetailError(err instanceof ApiError ? err.message : "Reconciliation failed.");
    } finally {
      setBusyAction(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-base font-semibold text-slate-900">Inventory Cycle Counting</h3>
            <p className="text-xs text-slate-500">
              Compare physical counts against authoritative snapshots. Variances reconcile exclusively through G-07 Adjustment Approvals.
            </p>
          </div>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" onClick={loadSessions} disabled={loading}>
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
              Refresh
            </Button>
            {isManager && (
              <Button size="sm" onClick={() => setCreateOpen(true)}>
                <Plus size={14} aria-hidden="true" />
                New Count Session
              </Button>
            )}
          </div>
        </div>

        {feedback && <Alert variant="success">{feedback}</Alert>}
        {error && <Alert variant="danger">{error}</Alert>}

        <FilterBar>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <FormField label="Search">
              <Input
                placeholder="Session # or name..."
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
                <option value="DRAFT">Draft</option>
                <option value="IN_PROGRESS">In Progress</option>
                <option value="PENDING_REVIEW">Pending Review</option>
                <option value="COMPLETED">Completed</option>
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
          <TableSkeleton rows={5} columns={6} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={<ClipboardList size={22} />}
            title="No cycle count sessions found"
            description="Create a cycle count session to verify physical inventory against system records."
          />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>Session #</th>
                  <th>Name</th>
                  <th>Warehouse</th>
                  <th>Progress</th>
                  <th>Discrepancies</th>
                  <th>Status</th>
                  <th className="text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="font-mono text-xs">{item.session_number}</td>
                    <td>{item.name}</td>
                    <td>{item.warehouse.code}</td>
                    <td className="text-xs">
                      {item.counted_lines} / {item.total_lines}
                    </td>
                    <td className="text-xs">
                      {item.discrepancy_lines} ({item.unresolved_lines} unresolved)
                    </td>
                    <td>
                      <StatusBadge variant={STATUS_VARIANTS[item.status] ?? "neutral"}>
                        {item.status.replace("_", " ")}
                      </StatusBadge>
                    </td>
                    <td className="text-right">
                      <Button variant="ghost" size="sm" onClick={() => openSession(item.id)}>
                        Open
                      </Button>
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

      {/* Create Session Dialog */}
      <Dialog
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="New Cycle Count Session"
        description="Define the warehouse and scope. No stock changes occur during counting."
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          {createError && <Alert variant="danger">{createError}</Alert>}
          <FormField label="Session Name" required>
            <Input
              placeholder="e.g. Q4 Main Warehouse Count"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </FormField>
          <FormField label="Warehouse" required>
            <Select value={whId} onChange={(e) => setWhId(e.target.value)}>
              <option value="">Select warehouse...</option>
              {warehouses.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.code} — {w.name}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="Scope" required>
            <Select
              value={scopeType}
              onChange={(e) => setScopeType(e.target.value as "FULL_WAREHOUSE" | "SELECTED_PRODUCTS")}
            >
              <option value="FULL_WAREHOUSE">Full Warehouse (all active products)</option>
              <option value="SELECTED_PRODUCTS">Selected Products</option>
            </Select>
          </FormField>
          {scopeType === "SELECTED_PRODUCTS" && (
            <FormField label="Products" required>
              <select
                multiple
                className="w-full rounded border p-2 text-sm"
                style={{ minHeight: "100px" }}
                value={selectedProdIds}
                onChange={(e) =>
                  setSelectedProdIds(Array.from(e.target.selectedOptions, (o) => o.value))
                }
              >
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.sku} — {p.name}
                  </option>
                ))}
              </select>
            </FormField>
          )}
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={blindCount}
              onChange={(e) => setBlindCount(e.target.checked)}
            />
            Blind count (hide system quantity from staff while counting)
          </label>
          <FormField label="Description">
            <Textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </FormField>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" isLoading={creating}>
              Create Session
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Session Detail / Counting / Review Dialog */}
      <Dialog
        open={activeDetail !== null}
        onClose={() => setActiveDetail(null)}
        title={activeDetail ? `${activeDetail.session_number} — ${activeDetail.name}` : ""}
        description={activeDetail ? `${activeDetail.warehouse.code} · Status: ${activeDetail.status}` : undefined}
        size="lg"
      >
        {activeDetail && (
          <div className="space-y-4">
            {detailError && <Alert variant="danger">{detailError}</Alert>}

            <div className="flex flex-wrap gap-2">
              {isManager && activeDetail.status === "DRAFT" && (
                <Button
                  size="sm"
                  isLoading={busyAction}
                  onClick={() =>
                    runSessionAction(
                      () => startCycleCount(activeDetail.id),
                      "Counting started and system snapshot captured."
                    )
                  }
                >
                  Start Counting &amp; Snapshot
                </Button>
              )}
              {activeDetail.status === "IN_PROGRESS" && (
                <Button
                  size="sm"
                  isLoading={busyAction}
                  onClick={() =>
                    runSessionAction(
                      () => submitCycleCount(activeDetail.id),
                      "Counts submitted for review."
                    )
                  }
                >
                  Submit for Review
                </Button>
              )}
              {isManager && activeDetail.status === "PENDING_REVIEW" && (
                <>
                  <Button size="sm" variant="secondary" isLoading={busyAction} onClick={handleReconcile}>
                    Send Variances to G-07
                  </Button>
                  <Button
                    size="sm"
                    isLoading={busyAction}
                    onClick={() =>
                      runSessionAction(
                        () => completeCycleCount(activeDetail.id),
                        "Cycle count session completed."
                      )
                    }
                  >
                    Complete Session
                  </Button>
                </>
              )}
              {isManager && activeDetail.status !== "COMPLETED" && activeDetail.status !== "CANCELLED" && (
                <Button
                  size="sm"
                  variant="danger"
                  isLoading={busyAction}
                  onClick={() =>
                    runSessionAction(
                      () => cancelCycleCount(activeDetail.id, "Cancelled by reviewer"),
                      "Cycle count session cancelled."
                    )
                  }
                >
                  Cancel Session
                </Button>
              )}
            </div>

            <DataTable>
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Snapshot</th>
                  <th>Counted</th>
                  <th>Variance</th>
                  <th>G-07 Request</th>
                </tr>
              </thead>
              <tbody>
                {activeDetail.lines.map((ln) => (
                  <tr key={ln.id}>
                    <td>
                      <div className="font-medium text-sm">{ln.product.name}</div>
                      <div className="text-xs text-slate-500">{ln.product.sku} · {ln.uom}</div>
                    </td>
                    <td className="font-mono text-xs">
                      {ln.system_on_hand_snapshot ?? (activeDetail.blind_count && activeDetail.status === "IN_PROGRESS" ? "Hidden" : "—")}
                    </td>
                    <td>
                      {activeDetail.status === "IN_PROGRESS" ? (
                        <div className="flex items-center gap-1">
                          <Input
                            type="number"
                            step="0.0001"
                            min="0"
                            style={{ width: "96px" }}
                            value={entryDrafts[ln.id] ?? ""}
                            onChange={(e) =>
                              setEntryDrafts((prev) => ({ ...prev, [ln.id]: e.target.value }))
                            }
                          />
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busyAction}
                            onClick={() => handleSaveLine(ln.id)}
                          >
                            Save
                          </Button>
                        </div>
                      ) : (
                        <span className="font-mono text-xs">{ln.counted_qty ?? "—"}</span>
                      )}
                    </td>
                    <td className="font-mono text-xs">
                      {ln.variance_qty ?? (activeDetail.blind_count && activeDetail.status === "IN_PROGRESS" ? "Hidden" : "—")}
                    </td>
                    <td className="text-xs">
                      {ln.adjustment_request_number ? (
                        <div>
                          <div className="font-mono">{ln.adjustment_request_number}</div>
                          <StatusBadge
                            variant={
                              ln.adjustment_request_status === "APPROVED"
                                ? "success"
                                : ln.adjustment_request_status === "REJECTED"
                                ? "danger"
                                : "warning"
                            }
                          >
                            {ln.adjustment_request_status}
                          </StatusBadge>
                        </div>
                      ) : (
                        "—"
                      )}
                    </td>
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
