import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Barcode, Boxes, RefreshCw } from "lucide-react";
import { apiRequest, ApiError } from "../api/client";
import {
  Alert,
  Button,
  Card,
  EmptyState,
  PageHeader,
  StatusBadge,
  TableSkeleton,
  Tabs,
} from "../components/ui";
import { useWarehouseContext } from "../context/WarehouseContext";

interface BatchItem {
  id: string;
  warehouse_id: string;
  product_id: string;
  batch_number: string;
  manufacturing_date: string | null;
  expiry_date: string | null;
  quantity_on_hand: string;
  status: string;
}

interface SerialItem {
  id: string;
  warehouse_id: string;
  product_id: string;
  batch_id: string | null;
  serial_number: string;
  status: string;
}

interface ExpiryAlertsResponse {
  days: number;
  expired: BatchItem[];
  expiring_soon: BatchItem[];
}

export function TrackingPage() {
  const { selectedCompanyId, selectedWarehouseId } = useWarehouseContext();
  const [tab, setTab] = useState<"batches" | "serials" | "expiry">("batches");
  const [batches, setBatches] = useState<BatchItem[]>([]);
  const [serials, setSerials] = useState<SerialItem[]>([]);
  const [alerts, setAlerts] = useState<ExpiryAlertsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const sp = new URLSearchParams();
      if (selectedCompanyId) sp.set("company_id", selectedCompanyId);
      if (selectedWarehouseId) sp.set("warehouse_id", selectedWarehouseId);
      const q = sp.toString();
      const [b, s, a] = await Promise.all([
        apiRequest<BatchItem[]>(`/api/v1/tracking/batches${q ? `?${q}` : ""}`),
        apiRequest<SerialItem[]>(`/api/v1/tracking/serials${q ? `?${q}` : ""}`),
        apiRequest<ExpiryAlertsResponse>(`/api/v1/tracking/batches/expiry-alerts?days=30${q ? `&${q}` : ""}`),
      ]);
      setBatches(Array.isArray(b) ? b : []);
      setSerials(Array.isArray(s) ? s : []);
      setAlerts(a);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load batch and serial tracking data.");
    } finally {
      setLoading(false);
    }
  }, [selectedCompanyId, selectedWarehouseId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="Batch, Serial & Expiry"
        subtitle="Lot traceability, unique serial tracking, FEFO visibility, and expired / near-expiry alerts."
        actions={
          <Button variant="secondary" onClick={loadAll} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Refresh
          </Button>
        }
      />

      {error ? <Alert variant="danger">{error}</Alert> : null}

      <Tabs
        className="sp-tabs-joined"
        activeId={tab}
        onChange={(id) => setTab(id as "batches" | "serials" | "expiry")}
        items={[
          { id: "batches", label: `Batches (${batches.length})` },
          { id: "serials", label: `Serials (${serials.length})` },
          {
            id: "expiry",
            label: `Expiry Alerts (${(alerts?.expired.length ?? 0) + (alerts?.expiring_soon.length ?? 0)})`,
          },
        ]}
      />

      {tab === "batches" ? (
        <Card padding="none" className="sp-list-panel">
          {loading && batches.length === 0 ? (
            <TableSkeleton />
          ) : batches.length === 0 ? (
            <EmptyState
              icon={<Boxes size={22} />}
              title="No batches tracked"
              description="Optional batch/lot tracking records will appear here once created or received."
            />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-fact-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Batch #</th>
                    <th role="columnheader">Mfg Date</th>
                    <th role="columnheader">Expiry Date</th>
                    <th role="columnheader" className="sp-num-cell">Qty On Hand</th>
                    <th role="columnheader">Status</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {batches.map((b) => (
                    <tr role="row" key={b.id}>
                      <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{b.batch_number}</strong></td>
                      <td role="cell" className="sp-doc-date" data-label="Mfg Date">{b.manufacturing_date ?? "—"}</td>
                      <td role="cell" className="sp-doc-date" data-label="Expiry Date">{b.expiry_date ?? "—"}</td>
                      <td role="cell" className="sp-num-cell sp-doc-qty" data-label="Qty On Hand">{b.quantity_on_hand}</td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={b.status === "ACTIVE" ? "success" : b.status === "EXPIRED" ? "danger" : "warning"}>
                          {b.status}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}

      {tab === "serials" ? (
        <Card padding="none" className="sp-list-panel">
          {loading && serials.length === 0 ? (
            <TableSkeleton />
          ) : serials.length === 0 ? (
            <EmptyState
              icon={<Barcode size={22} />}
              title="No serial numbers registered"
              description="Unique serialized units will appear here."
            />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-fact-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Serial #</th>
                    <th role="columnheader">Status</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {serials.map((s) => (
                    <tr role="row" key={s.id}>
                      <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{s.serial_number}</strong></td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={s.status === "AVAILABLE" ? "success" : "neutral"}>
                          {s.status}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}

      {tab === "expiry" ? (
        <Card padding="none" className="sp-list-panel">
          {loading && !alerts ? (
            <TableSkeleton />
          ) : !alerts || (alerts.expired.length === 0 && alerts.expiring_soon.length === 0) ? (
            <EmptyState
              icon={<AlertTriangle size={22} />}
              title="No expiry alerts"
              description="No batches are expired or expiring within the next 30 days."
            />
          ) : (
            <div className="sp-list-note sp-inventory-stack">
              {alerts.expired.length > 0 ? (
                <Alert variant="danger">
                  <strong>{alerts.expired.length}</strong> batch(es) have already expired and are excluded from FEFO allocation.
                </Alert>
              ) : null}
              {alerts.expiring_soon.length > 0 ? (
                <Alert variant="warning">
                  <strong>{alerts.expiring_soon.length}</strong> batch(es) expire within {alerts.days} days.
                </Alert>
              ) : null}
            </div>
          )}
        </Card>
      ) : null}
    </div>
  );
}
