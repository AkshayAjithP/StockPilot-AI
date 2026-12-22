import { useCallback, useEffect, useState } from "react";
import { RefreshCw, RotateCcw } from "lucide-react";
import { ApiError } from "../../api/client";
import {
  listDocumentReversals,
  type DocumentReversalItem,
  type PaginatedDocumentReversals,
} from "../../api/reversals";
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
} from "../ui";
import type { Warehouse } from "../../types/warehouses";

interface DocumentReversalsTabProps {
  warehouses: Warehouse[];
}

export function DocumentReversalsTab({ warehouses }: DocumentReversalsTabProps) {
  const [data, setData] = useState<PaginatedDocumentReversals | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [docType, setDocType] = useState("all");
  const [warehouseId, setWarehouseId] = useState("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<DocumentReversalItem | null>(null);

  const loadReversals = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listDocumentReversals({
        document_type: docType,
        warehouse_id: warehouseId,
        search: search.trim() || undefined,
        page,
        page_size: 20,
      });
      setData(res);
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Unable to load document reversals.");
    } finally {
      setLoading(false);
    }
  }, [docType, warehouseId, search, page]);

  useEffect(() => {
    loadReversals();
  }, [loadReversals]);

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <h3 className="text-base font-semibold text-slate-900">GRN &amp; GI Reversal History</h3>
            <p className="text-xs text-slate-500">
              Full immutable compensating reversals for posted Goods Receipts and Goods Issues. Original documents remain unchanged.
            </p>
          </div>
          <Button variant="secondary" size="sm" onClick={loadReversals} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Refresh
          </Button>
        </div>

        {error && <Alert variant="danger">{error}</Alert>}

        <FilterBar>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <FormField label="Search">
              <Input
                placeholder="Reversal #, GRN/GI #, PO/SO #..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </FormField>
            <FormField label="Document Type">
              <Select
                value={docType}
                onChange={(e) => {
                  setDocType(e.target.value);
                  setPage(1);
                }}
              >
                <option value="all">All documents</option>
                <option value="GOODS_RECEIPT">Goods Receipt (GRN)</option>
                <option value="GOODS_ISSUE">Goods Issue (GI)</option>
              </Select>
            </FormField>
            <FormField label="Warehouse">
              <Select
                value={warehouseId}
                onChange={(e) => {
                  setWarehouseId(e.target.value);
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
            icon={<RotateCcw size={22} />}
            title="No reversals recorded"
            description="Reversed Goods Receipts and Goods Issues will appear here with compensating ledger references."
          />
        ) : (
          <>
            <DataTable>
              <thead>
                <tr>
                  <th>Reversal #</th>
                  <th>Original Document</th>
                  <th>Parent Order</th>
                  <th>Warehouse</th>
                  <th>Reversed By</th>
                  <th className="text-right">Details</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="font-mono text-xs">{item.reversal_number}</td>
                    <td>
                      <div className="font-mono text-xs">{item.original_document_number}</div>
                      <StatusBadge variant={item.document_type === "GOODS_RECEIPT" ? "warning" : "primary"}>
                        {item.document_type === "GOODS_RECEIPT" ? "GRN" : "GI"}
                      </StatusBadge>
                    </td>
                    <td className="font-mono text-xs">{item.parent_order_number}</td>
                    <td>{item.warehouse.code}</td>
                    <td>
                      <div className="text-sm">{item.reversed_by.full_name}</div>
                      <div className="text-xs text-slate-500">{new Date(item.reversed_at).toLocaleString()}</div>
                    </td>
                    <td className="text-right">
                      <Button variant="ghost" size="sm" onClick={() => setSelected(item)}>
                        View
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

      <Dialog
        open={selected !== null}
        onClose={() => setSelected(null)}
        title="Document Reversal Details"
        description={selected?.reversal_number}
        size="lg"
      >
        {selected && (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <div className="text-xs text-slate-500">Original Document</div>
                <div className="font-mono">{selected.original_document_number}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Parent Order</div>
                <div className="font-mono">{selected.parent_order_number}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Warehouse</div>
                <div>{selected.warehouse.code} — {selected.warehouse.name}</div>
              </div>
              <div>
                <div className="text-xs text-slate-500">Reversed By</div>
                <div>{selected.reversed_by.full_name} ({selected.reversed_by.email})</div>
              </div>
              <div className="sm:col-span-2">
                <div className="text-xs text-slate-500">Reason</div>
                <div>{selected.reason}</div>
              </div>
            </div>

            {selected.line_summary_json.length > 0 && (
              <div>
                <div className="mb-1 text-xs font-medium text-slate-500">Compensating Ledger Lines</div>
                <pre className="max-h-56 overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-100">
                  {JSON.stringify(selected.line_summary_json, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
