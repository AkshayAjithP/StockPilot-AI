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
  Alert,
  Button,
  Card,
  DataTable,
  Dialog,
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
      <div className="space-y-6">
        <PageHeader
          title="Audit Logs"
          subtitle="Immutable security and operational activity log."
        />
        <Card>
          <EmptyState
            icon={<ShieldAlert className="h-6 w-6" />}
            title="Access restricted"
            description="Warehouse Staff accounts do not have permission to view audit logs."
          />
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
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
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </Button>
        }
      />

      {error && <Alert variant="danger">{error}</Alert>}

      <Card>
        <div className="space-y-4">
          <FilterBar>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <FormField label="Search">
                <Input
                  placeholder="Actor, action, entity..."
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value);
                    setPage(1);
                  }}
                />
              </FormField>
              <FormField label="Action">
                <Input
                  placeholder="e.g. auth.login.succeeded"
                  value={action}
                  onChange={(e) => {
                    setAction(e.target.value);
                    setPage(1);
                  }}
                />
              </FormField>
              <FormField label="Entity Type">
                <Select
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
              <FormField label="Outcome">
                <Select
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
                <FormField label="Company">
                  <Select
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

              <FormField label="Warehouse">
                <Select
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

              <FormField label="Start Date">
                <Input
                  type="date"
                  value={startDate}
                  onChange={(e) => {
                    setStartDate(e.target.value);
                    setPage(1);
                  }}
                />
              </FormField>

              <FormField label="End Date">
                <Input
                  type="date"
                  value={endDate}
                  onChange={(e) => {
                    setEndDate(e.target.value);
                    setPage(1);
                  }}
                />
              </FormField>
            </div>

            <div className="mt-3 flex justify-end">
              <Button variant="ghost" size="sm" onClick={handleClearFilters}>
                Clear Filters
              </Button>
            </div>
          </FilterBar>

          {loading ? (
            <TableSkeleton rows={6} columns={6} />
          ) : !data || data.items.length === 0 ? (
            <EmptyState
              icon={<ScrollText className="h-6 w-6" />}
              title="No audit events found"
              description="Try adjusting your filters or wait for new activity to be recorded."
            />
          ) : (
            <>
              <DataTable>
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Actor</th>
                    <th>Action</th>
                    <th>Entity</th>
                    <th>Outcome</th>
                    <th className="text-right">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id}>
                      <td className="whitespace-nowrap text-xs text-slate-600">
                        {formatDateTime(item.occurred_at)}
                      </td>
                      <td>
                        <div className="text-sm font-medium text-slate-900">
                          {item.actor_email_snapshot ?? "System"}
                        </div>
                        {item.actor_role_snapshot && (
                          <div className="text-xs text-slate-500">
                            {item.actor_role_snapshot}
                          </div>
                        )}
                      </td>
                      <td className="font-mono text-xs text-slate-800">{item.action}</td>
                      <td>
                        <div className="text-sm text-slate-800">
                          {item.entity_label ?? item.entity_type}
                        </div>
                        <div className="text-xs text-slate-500">{item.entity_type}</div>
                      </td>
                      <td>
                        <StatusBadge
                          variant={item.outcome === "SUCCESS" ? "success" : "danger"}
                        >
                          {item.outcome}
                        </StatusBadge>
                      </td>
                      <td className="text-right">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSelectedEvent(item)}
                        >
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
        </div>
      </Card>

      <Dialog
        open={selectedEvent !== null}
        onClose={() => setSelectedEvent(null)}
        title="Audit Event Details"
        description={selectedEvent ? selectedEvent.event_id : undefined}
        size="lg"
      >
        {selectedEvent && (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <div className="text-xs font-medium text-slate-500">Action</div>
                <div className="font-mono text-slate-900">{selectedEvent.action}</div>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Outcome</div>
                <StatusBadge
                  variant={selectedEvent.outcome === "SUCCESS" ? "success" : "danger"}
                >
                  {selectedEvent.outcome}
                </StatusBadge>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Occurred At</div>
                <div className="text-slate-900">
                  {formatDateTime(selectedEvent.occurred_at)}
                </div>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Source</div>
                <div className="text-slate-900">{selectedEvent.source}</div>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Actor</div>
                <div className="text-slate-900">
                  {selectedEvent.actor_email_snapshot ?? "System"}
                  {selectedEvent.actor_role_snapshot
                    ? ` (${selectedEvent.actor_role_snapshot})`
                    : ""}
                </div>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Company</div>
                <div className="text-slate-900">
                  {selectedEvent.company_name_snapshot ??
                    selectedEvent.company_id ??
                    "Platform"}
                </div>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Entity</div>
                <div className="text-slate-900">
                  {selectedEvent.entity_type}
                  {selectedEvent.entity_label ? ` — ${selectedEvent.entity_label}` : ""}
                </div>
              </div>
              <div>
                <div className="text-xs font-medium text-slate-500">Correlation ID</div>
                <div className="font-mono text-xs text-slate-900">
                  {selectedEvent.request_id ?? "—"}
                </div>
              </div>
            </div>

            {Object.keys(selectedEvent.changes_json || {}).length > 0 && (
              <div>
                <div className="mb-1 text-xs font-medium text-slate-500">Changes</div>
                <pre className="max-h-48 overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-100">
                  {JSON.stringify(selectedEvent.changes_json, null, 2)}
                </pre>
              </div>
            )}

            {Object.keys(selectedEvent.metadata_json || {}).length > 0 && (
              <div>
                <div className="mb-1 text-xs font-medium text-slate-500">Metadata</div>
                <pre className="max-h-48 overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-100">
                  {JSON.stringify(selectedEvent.metadata_json, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </Dialog>
    </div>
  );
}
