import { useCallback, useEffect, useState } from "react";
import { MapPin, RefreshCw } from "lucide-react";
import { apiRequest, ApiError } from "../api/client";
import {
  Alert,
  Button,
  Card,
  DataTable,
  EmptyState,
  PageHeader,
  StatusBadge,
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
    <div className="space-y-6">
      <PageHeader
        title="Zones & Bins"
        subtitle="Physical warehouse zones, bins, and bin-level stock visibility."
        actions={
          <Button variant="secondary" size="sm" onClick={loadAll} disabled={loading}>
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Refresh
          </Button>
        }
      />

      {error ? <Alert variant="danger">{error}</Alert> : null}

      <Tabs
        activeId={tab}
        onChange={(id) => setTab(id as "zones" | "bins" | "stock")}
        items={[
          { id: "bins", label: `Bins (${bins.length})` },
          { id: "zones", label: `Zones (${zones.length})` },
          { id: "stock", label: `Bin Stock (${stock.length})` },
        ]}
      />

      {tab === "bins" ? (
        <Card>
          {bins.length === 0 ? (
            <EmptyState
              icon={<MapPin size={22} />}
              title="No bins configured"
              description="Define physical bin locations within your warehouse zones."
            />
          ) : (
            <DataTable>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Type</th>
                  <th>Max Capacity</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {bins.map((b) => (
                  <tr key={b.id}>
                    <td className="font-mono text-xs font-medium">{b.code}</td>
                    <td className="text-sm">{b.name}</td>
                    <td className="text-xs">{b.bin_type}</td>
                    <td className="font-mono text-xs">{b.max_capacity ?? "—"}</td>
                    <td>
                      <StatusBadge variant={b.is_active ? "success" : "neutral"}>
                        {b.is_active ? "Active" : "Inactive"}
                      </StatusBadge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
        </Card>
      ) : null}

      {tab === "zones" ? (
        <Card>
          {zones.length === 0 ? (
            <EmptyState
              icon={<MapPin size={22} />}
              title="No zones configured"
              description="Create logical warehouse zones to group your bins."
            />
          ) : (
            <DataTable>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {zones.map((z) => (
                  <tr key={z.id}>
                    <td className="font-mono text-xs font-medium">{z.code}</td>
                    <td className="text-sm">{z.name}</td>
                    <td>
                      <StatusBadge variant={z.is_active ? "success" : "neutral"}>
                        {z.is_active ? "Active" : "Inactive"}
                      </StatusBadge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
        </Card>
      ) : null}

      {tab === "stock" ? (
        <Card>
          {stock.length === 0 ? (
            <EmptyState
              icon={<MapPin size={22} />}
              title="No bin stock allocations"
              description="Assign inventory quantities to bins to track physical stock locations."
            />
          ) : (
            <DataTable>
              <thead>
                <tr>
                  <th>Bin ID</th>
                  <th>Product ID</th>
                  <th>Quantity</th>
                </tr>
              </thead>
              <tbody>
                {stock.map((s) => (
                  <tr key={s.id}>
                    <td className="font-mono text-xs">{s.bin_id.slice(0, 8)}…</td>
                    <td className="font-mono text-xs">{s.product_id.slice(0, 8)}…</td>
                    <td className="font-mono text-xs font-medium">{s.quantity}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
        </Card>
      ) : null}
    </div>
  );
}
