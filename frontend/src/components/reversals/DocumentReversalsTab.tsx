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
  CardHeader,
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
    <div className="sp-inventory-stack">
      <Card padding="none" className="sp-list-panel">
        <CardHeader
          title="GRN & GI Reversal History"
          description="Full immutable compensating reversals for posted Goods Receipts and Goods Issues. Original documents remain unchanged."
          action={
            <Button variant="secondary" size="sm" onClick={loadReversals} disabled={loading}>
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
              Refresh
            </Button>
          }
        />

        {error && (
          <div className="sp-list-note">
            <Alert variant="danger">{error}</Alert>
          </div>
        )}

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
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Reversal #</th>
                    <th role="columnheader">Original Document</th>
                    <th role="columnheader">Parent Order</th>
                    <th role="columnheader">Warehouse</th>
                    <th role="columnheader">Reversed By</th>
                    <th role="columnheader">Details</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {data.items.map((item) => (
                    <tr role="row" key={item.id}>
                      <td role="cell" className="sp-rec-lead sp-rec-long"><strong className="sp-mono-code">{item.reversal_number}</strong></td>
                      <td role="cell" data-label="Original Document">
                        <div className="sp-doc-facts">
                          <span className="sp-mono-code">{item.original_document_number}</span>
                          <StatusBadge variant={item.document_type === "GOODS_RECEIPT" ? "warning" : "primary"}>
                            {item.document_type === "GOODS_RECEIPT" ? "GRN" : "GI"}
                          </StatusBadge>
                        </div>
                      </td>
                      <td role="cell" className="sp-mono-code" data-label="Parent Order">{item.parent_order_number}</td>
                      <td role="cell" className="sp-mono-code" data-label="Warehouse">{item.warehouse.code}</td>
                      <td role="cell" data-label="Reversed By">
                        <div>{item.reversed_by.full_name}</div>
                        <div className="sp-doc-meta">{new Date(item.reversed_at).toLocaleString()}</div>
                      </td>
                      <td role="cell" className="sp-doc-actions sp-rec-mark">
                        <Button variant="ghost" size="sm" onClick={() => setSelected(item)}>
                          View
                        </Button>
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
        title="Document Reversal Details"
        description={selected?.reversal_number}
        size="xl"
      >
        {selected && (
          <div className="sp-doc">
            <dl className="sp-doc-details">
              <div>
                <dt>Original Document</dt>
                <dd className="sp-mono-code">{selected.original_document_number}</dd>
              </div>
              <div>
                <dt>Parent Order</dt>
                <dd className="sp-mono-code">{selected.parent_order_number}</dd>
              </div>
              <div>
                <dt>Warehouse</dt>
                <dd>{selected.warehouse.code} — {selected.warehouse.name}</dd>
              </div>
              <div>
                <dt>Reversed By</dt>
                <dd>{selected.reversed_by.full_name} ({selected.reversed_by.email})</dd>
              </div>
              <div className="is-wide">
                <dt>Reason</dt>
                <dd>{selected.reason}</dd>
              </div>
            </dl>

            {selected.line_summary_json.length > 0 && (
              <section>
                <h4 className="sp-doc-heading">Compensating Ledger Lines</h4>
                <pre className="sp-doc-raw">
                  {JSON.stringify(selected.line_summary_json, null, 2)}
                </pre>
              </section>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
