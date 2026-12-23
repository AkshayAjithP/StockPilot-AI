import { useCallback, useEffect, useState } from "react";
import { MapPin, RefreshCw } from "lucide-react";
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

interface ZoneItem {
  id: string;
  warehouse_id: string;
  code: string;
  name: string;
  is_active: boolean;
}

interface BinItem {
  id: string;
  warehouse_id: string;
  zone_id: string | null;
  code: string;
  name: string;
  bin_type: string;
  max_capacity: string | null;
  is_active: boolean;
}

interface BinStockItem {
  id: string;
  warehouse_id: string;
  bin_id: string;
  product_id: string;
  quantity: string;
}

export function LocationsPage() {
  const { selectedCompanyId, selectedWarehouseId } = useWarehouseContext();
  const [tab, setTab] = useState<"zones" | "bins" | "stock">("bins");
  const [zones, setZones] = useState<ZoneItem[]>([]);
  const [bins, setBins] = useState<BinItem[]>([]);
  const [stock, setStock] = useState<BinStockItem[]>([]);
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
      const [z, b, s] = await Promise.all([
        apiRequest<ZoneItem[]>(`/api/v1/locations/zones${q ? `?${q}` : ""}`),
        apiRequest<BinItem[]>(`/api/v1/locations/bins${q ? `?${q}` : ""}`),
        apiRequest<BinStockItem[]>(`/api/v1/locations/stock${q ? `?${q}` : ""}`),
      ]);
      setZones(Array.isArray(z) ? z : []);
      setBins(Array.isArray(b) ? b : []);
      setStock(Array.isArray(s) ? s : []);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load warehouse zones and bins.");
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
        title="Zones & Bins"
        subtitle="Physical warehouse zones, bins, and bin-level stock visibility."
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
        onChange={(id) => setTab(id as "zones" | "bins" | "stock")}
        items={[
          { id: "bins", label: `Bins (${bins.length})` },
          { id: "zones", label: `Zones (${zones.length})` },
          { id: "stock", label: `Bin Stock (${stock.length})` },
        ]}
      />

      {tab === "bins" ? (
        <Card padding="none" className="sp-list-panel">
          {loading && bins.length === 0 ? (
            <TableSkeleton />
          ) : bins.length === 0 ? (
            <EmptyState
              icon={<MapPin size={22} />}
              title="No bins configured"
              description="Define physical bin locations within your warehouse zones."
            />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-fact-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Code</th>
                    <th role="columnheader">Name</th>
                    <th role="columnheader">Type</th>
                    <th role="columnheader" className="sp-num-cell">Max Capacity</th>
                    <th role="columnheader">Status</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {bins.map((b) => (
                    <tr role="row" key={b.id}>
                      <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{b.code}</strong></td>
                      <td role="cell" data-label="Name">{b.name}</td>
                      <td role="cell" data-label="Type">{b.bin_type}</td>
                      <td role="cell" className="sp-num-cell" data-label="Max Capacity">{b.max_capacity ?? "—"}</td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={b.is_active ? "success" : "neutral"}>
                          {b.is_active ? "Active" : "Inactive"}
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

      {tab === "zones" ? (
        <Card padding="none" className="sp-list-panel">
          {loading && zones.length === 0 ? (
            <TableSkeleton />
          ) : zones.length === 0 ? (
            <EmptyState
              icon={<MapPin size={22} />}
              title="No zones configured"
              description="Create logical warehouse zones to group your bins."
            />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-fact-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Code</th>
                    <th role="columnheader">Name</th>
                    <th role="columnheader">Status</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {zones.map((z) => (
                    <tr role="row" key={z.id}>
                      <td role="cell" className="sp-rec-lead"><strong className="sp-mono-code">{z.code}</strong></td>
                      <td role="cell" className="is-wide" data-label="Name">{z.name}</td>
                      <td role="cell" className="sp-rec-mark">
                        <StatusBadge variant={z.is_active ? "success" : "neutral"}>
                          {z.is_active ? "Active" : "Inactive"}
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

      {tab === "stock" ? (
        <Card padding="none" className="sp-list-panel">
          {loading && stock.length === 0 ? (
            <TableSkeleton />
          ) : stock.length === 0 ? (
            <EmptyState
              icon={<MapPin size={22} />}
              title="No bin stock allocations"
              description="Assign inventory quantities to bins to track physical stock locations."
            />
          ) : (
            <div className="sp-table-wrap">
              <table className="sp-table sp-ruled-list sp-record-table sp-fact-table" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader">Bin ID</th>
                    <th role="columnheader">Product ID</th>
                    <th role="columnheader" className="sp-num-cell">Quantity</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {stock.map((s) => (
                    <tr role="row" key={s.id}>
                      <td role="cell" className="sp-mono-code" data-label="Bin ID">{s.bin_id.slice(0, 8)}…</td>
                      <td role="cell" className="sp-mono-code" data-label="Product ID">{s.product_id.slice(0, 8)}…</td>
                      <td role="cell" className="sp-num-cell sp-doc-qty" data-label="Quantity">{s.quantity}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      ) : null}
    </div>
  );
}
