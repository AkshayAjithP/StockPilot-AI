import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ScrollText, ShieldAlert } from "lucide-react";
import {
  fetchAuditLogs,
  type AuditEventItem,
  type PaginatedAuditEvents,
} from "../api/auditLogs";
import { listCompaniesRequest } from "../api/companies";
import { listWarehousesRequest } from "../api/warehouses";
import {
  ActionText,
  Alert,
  Button,
  Card,
  DateTimeText,
  Dialog,
  EmailText,
  EmptyState,
  FilterBar,
  FormField,
  Input,
  PageHeader,
  Pagination,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../components/ui";
import { useAuth } from "../context/AuthContext";

const PAGE_SIZE = 25;

const ENTITY_TYPES = [
  "",
  "session",
  "user",
  "invitation",
  "password_reset",
  "company",
  "company_settings",
  "warehouse",
  "inventory",
  "product",
  "category",
  "supplier",
  "customer",
  "purchase_order",
  "sales_order",
  "stock_transfer",
];

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export function AuditLogsPage() {
  const { user } = useAuth();
  const isSuperAdmin = user?.role === "superadmin";
  const isStaff = user?.role === "warehouse_staff";

  const [data, setData] = useState<PaginatedAuditEvents | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [action, setAction] = useState("");
  const [entityType, setEntityType] = useState("");
  const [outcome, setOutcome] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [page, setPage] = useState(1);

  const [companies, setCompanies] = useState<{ id: string; name: string }[]>([]);
  const [warehouses, setWarehouses] = useState<{ id: string; name: string }[]>([]);
  const [selectedEvent, setSelectedEvent] = useState<AuditEventItem | null>(null);

  useEffect(() => {
    if (isStaff) return;
    if (isSuperAdmin) {
      listCompaniesRequest()
        .then((res) => setCompanies(res.map((c) => ({ id: c.id, name: c.name }))))
        .catch(() => setCompanies([]));
    }
    listWarehousesRequest()
      .then((res) => setWarehouses(res.map((w) => ({ id: w.id, name: w.name }))))
      .catch(() => setWarehouses([]));
  }, [isStaff, isSuperAdmin]);

  const loadEvents = useCallback(async () => {
    if (isStaff) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await fetchAuditLogs({
        search: search.trim() || undefined,
        action: action.trim() || undefined,
        entity_type: entityType || undefined,
        outcome: outcome || undefined,
        company_id: isSuperAdmin && companyId ? companyId : undefined,
        warehouse_id: warehouseId || undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        page,
        page_size: PAGE_SIZE,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [
    isStaff,
    isSuperAdmin,
    search,
    action,
    entityType,
    outcome,
    companyId,
    warehouseId,
    startDate,
    endDate,
    page,
  ]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  const handleClearFilters = () => {
    setSearch("");
    setAction("");
    setEntityType("");
    setOutcome("");
    setCompanyId("");
    setWarehouseId("");
    setStartDate("");
    setEndDate("");
    setPage(1);
  };

  if (isStaff) {
    return (
      <div className="sp-inventory-stack">
        <PageHeader
          title="Audit Logs"
          subtitle="Immutable security and operational activity log."
        />
        <Card padding="none">
          <EmptyState
            icon={<ShieldAlert size={22} />}
            title="Access restricted"
            description="Warehouse Staff accounts do not have permission to view audit logs."
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Audit Logs"
        subtitle={
          isSuperAdmin
            ? "Platform-wide immutable security and operational audit trail."
            : user?.role === "company_admin"
            ? "Company-scoped immutable activity and security trail."
            : "Warehouse-scoped immutable activity trail for your assigned warehouses."
        }
        actions={
          <Button variant="secondary" onClick={loadEvents} disabled={loading}>
            <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
            Refresh
          </Button>
        }
      />

      {error && <Alert variant="danger">{error}</Alert>}

      <Card padding="none" className="sp-list-panel">
        <FilterBar>
          <div className="grid grid-cols-1 gap-3">
            <FormField label="Search" htmlFor="audit-search">
              <Input
                id="audit-search"
                placeholder="Actor, action, entity..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
              />
            </FormField>
            <FormField label="Action" htmlFor="audit-action">
              <Input
                id="audit-action"
                placeholder="e.g. auth.login.succeeded"
                value={action}
                onChange={(e) => {
                  setAction(e.target.value);
                  setPage(1);
                }}
              />
            </FormField>
            <FormField label="Entity Type" htmlFor="audit-entity-type">
              <Select
                id="audit-entity-type"
                value={entityType}
                onChange={(e) => {
                  setEntityType(e.target.value);
                  setPage(1);
                }}
              >
                {ENTITY_TYPES.map((et) => (
                  <option key={et || "all"} value={et}>
                    {et || "All entities"}
                  </option>
                ))}
              </Select>
            </FormField>
            <FormField label="Outcome" htmlFor="audit-outcome">
              <Select
                id="audit-outcome"
                value={outcome}
                onChange={(e) => {
                  setOutcome(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All outcomes</option>
                <option value="SUCCESS">Success</option>
                <option value="FAILURE">Failure</option>
              </Select>
            </FormField>

            {isSuperAdmin && (
              <FormField label="Company" htmlFor="audit-company">
                <Select
                  id="audit-company"
                  value={companyId}
                  onChange={(e) => {
                    setCompanyId(e.target.value);
                    setPage(1);
                  }}
                >
                  <option value="">All companies</option>
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </FormField>
            )}

            <FormField label="Warehouse" htmlFor="audit-warehouse">
              <Select
                id="audit-warehouse"
                value={warehouseId}
                onChange={(e) => {
                  setWarehouseId(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">All warehouses</option>
                {warehouses.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}
                  </option>
                ))}
              </Select>
            </FormField>

            <FormField label="Start Date" htmlFor="audit-start-date">
              <Input
                id="audit-start-date"
                type="date"
                value={startDate}
                onChange={(e) => {
                  setStartDate(e.target.value);
                  setPage(1);
                }}
              />
            </FormField>

            <FormField label="End Date" htmlFor="audit-end-date">
              <Input
                id="audit-end-date"
                type="date"
                value={endDate}
                onChange={(e) => {
                  setEndDate(e.target.value);
                  setPage(1);
                }}
              />
            </FormField>
          </div>

          <div className="sp-report-reset">
            <Button variant="secondary" onClick={handleClearFilters}>
              Clear Filters
            </Button>
          </div>
        </FilterBar>

        {loading ? (
          <TableSkeleton rows={6} columns={6} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={<ScrollText size={22} />}
            title="No audit events found"
            description="Try adjusting your filters or wait for new activity to be recorded."
          />
        ) : (
          <>
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-audit-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Timestamp</th>
                    <th role="columnheader">Actor</th>
                    <th role="columnheader">Action</th>
                    <th role="columnheader">Entity</th>
                    <th role="columnheader">Outcome</th>
                    <th role="columnheader" className="text-right">Details</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {data.items.map((item) => (
                    <tr role="row" key={item.id}>
                      <td role="cell" className="sp-audit-time" data-label="Timestamp">
                        <DateTimeText text={formatDateTime(item.occurred_at)} />
                      </td>
                      <td role="cell" className="sp-audit-actor" data-label="Actor">
                        <strong>
                          <EmailText email={item.actor_email_snapshot ?? "System"} />
                        </strong>
                        {item.actor_role_snapshot && (
                          <div className="sp-doc-meta">
                            {item.actor_role_snapshot}
                          </div>
                        )}
                      </td>
                      <td role="cell" className="sp-rec-lead sp-audit-action">
                        <ActionText action={item.action} />
                      </td>
                      <td role="cell" className="sp-audit-entity" data-label="Entity">
                        <div>
                          {item.entity_label?.includes("@") ? (
                            <EmailText email={item.entity_label} />
                          ) : (
                            item.entity_label ?? item.entity_type
                          )}
                        </div>
                        <div className="sp-doc-meta">{item.entity_type}</div>
                      </td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge
                          variant={item.outcome === "SUCCESS" ? "success" : "danger"}
                        >
                          {item.outcome}
                        </StatusBadge>
                      </td>
                      <td role="cell" className="sp-doc-actions">
                        <div>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setSelectedEvent(item)}
                          >
                            View
                          </Button>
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
        open={selectedEvent !== null}
        onClose={() => setSelectedEvent(null)}
        title="Audit Event Details"
        description={selectedEvent ? selectedEvent.event_id : undefined}
        size="lg"
      >
        {selectedEvent && (
          <div className="sp-doc">
            <dl className="sp-doc-details">
              <div>
                <dt>Action</dt>
                <dd className="sp-mono-code">{selectedEvent.action}</dd>
              </div>
              <div>
                <dt>Outcome</dt>
                <dd>
                  <StatusBadge
                    variant={selectedEvent.outcome === "SUCCESS" ? "success" : "danger"}
                  >
                    {selectedEvent.outcome}
                  </StatusBadge>
                </dd>
              </div>
              <div>
                <dt>Occurred At</dt>
                <dd>
                  {formatDateTime(selectedEvent.occurred_at)}
                </dd>
              </div>
              <div>
                <dt>Source</dt>
                <dd>{selectedEvent.source}</dd>
              </div>
              <div>
                <dt>Actor</dt>
                <dd>
                  {selectedEvent.actor_email_snapshot ?? "System"}
                  {selectedEvent.actor_role_snapshot
                    ? ` (${selectedEvent.actor_role_snapshot})`
                    : ""}
                </dd>
              </div>
              <div>
                <dt>Company</dt>
                <dd>
                  {selectedEvent.company_name_snapshot ??
                    selectedEvent.company_id ??
                    "Platform"}
                </dd>
              </div>
              <div>
                <dt>Entity</dt>
                <dd>
                  {selectedEvent.entity_type}
                  {selectedEvent.entity_label ? ` — ${selectedEvent.entity_label}` : ""}
                </dd>
              </div>
              <div>
                <dt>Correlation ID</dt>
                <dd className="sp-mono-code">
                  {selectedEvent.request_id ?? "—"}
                </dd>
              </div>
            </dl>

            {Object.keys(selectedEvent.changes_json || {}).length > 0 && (
              <section>
                <h4 className="sp-doc-heading">Changes</h4>
                <pre className="sp-doc-raw">
                  {JSON.stringify(selectedEvent.changes_json, null, 2)}
                </pre>
              </section>
            )}

            {Object.keys(selectedEvent.metadata_json || {}).length > 0 && (
              <section>
                <h4 className="sp-doc-heading">Metadata</h4>
                <pre className="sp-doc-raw">
                  {JSON.stringify(selectedEvent.metadata_json, null, 2)}
                </pre>
              </section>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
