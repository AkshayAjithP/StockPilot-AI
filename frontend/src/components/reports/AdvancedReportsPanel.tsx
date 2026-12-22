import { useState } from "react";
import { CalendarClock, Download, Pause, Play, RefreshCw, Trash2 } from "lucide-react";
import { apiRequest, ApiError } from "../../api/client";
import { Alert, Button, Card, DataTable, Input, Select, StatusBadge } from "../ui";

const EXPORT_OPTIONS = [
  { id: "inventory-balances", label: "Stock Balances" },
  { id: "valuation", label: "Inventory Valuation" },
  { id: "stock-ledger", label: "Stock Ledger" },
  { id: "purchase-orders", label: "Purchase Orders" },
  { id: "sales-orders", label: "Sales Orders" },
  { id: "stock-transfers", label: "Stock Transfers" },
  { id: "purchase-returns", label: "Purchase Returns" },
  { id: "sales-returns", label: "Sales Returns" },
  { id: "suppliers", label: "Suppliers" },
  { id: "customers", label: "Customers" },
  { id: "low-stock", label: "Low Stock" },
  { id: "expiry-alerts", label: "Expiry Alerts" },
];

interface ScheduleItem {
  id: string;
  name: string;
  report_type: string;
  frequency: string;
  timezone: string;
  is_active: boolean;
  last_run_at: string | null;
}

interface FxConversionResult {
  original_amount: string;
  original_currency: string;
  converted_amount: string;
  target_currency: string;
  rate: string;
  effective_date: string;
  source: string;
}

export function AdvancedReportsPanel() {
  const [exportType, setExportType] = useState("inventory-balances");
  const [schedules, setSchedules] = useState<ScheduleItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [newName, setNewName] = useState("");
  const [newFreq, setNewFreq] = useState("DAILY");
  const [newTz, setNewTz] = useState("UTC");

  // Historical FX converter state
  const [fxAmount, setFxAmount] = useState("100");
  const [fxFrom, setFxFrom] = useState("USD");
  const [fxTo, setFxTo] = useState("INR");
  const [fxDate, setFxDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [fxResult, setFxResult] = useState<FxConversionResult | null>(null);

  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function loadSchedules() {
    setErr(null);
    try {
      const res = await apiRequest<ScheduleItem[]>("/api/v1/reports/schedules");
      setSchedules(Array.isArray(res) ? res : []);
      setLoaded(true);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to load report schedules.");
    }
  }

  async function handleCreateSchedule() {
    if (!newName.trim()) return;
    setErr(null);
    setMsg(null);
    try {
      await apiRequest("/api/v1/reports/schedules", {
        method: "POST",
        includeCsrf: true,
        body: JSON.stringify({
          name: newName.trim(),
          report_type: exportType,
          frequency: newFreq,
          timezone: newTz || "UTC",
        }),
      });
      setNewName("");
      setMsg("Schedule created.");
      await loadSchedules();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to create schedule.");
    }
  }

  async function handleToggleActive(s: ScheduleItem) {
    setErr(null);
    try {
      await apiRequest(`/api/v1/reports/schedules/${s.id}`, {
        method: "PATCH",
        includeCsrf: true,
        body: JSON.stringify({ is_active: !s.is_active }),
      });
      await loadSchedules();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to update schedule.");
    }
  }

  async function handleDelete(id: string) {
    setErr(null);
    try {
      await apiRequest(`/api/v1/reports/schedules/${id}`, {
        method: "DELETE",
        includeCsrf: true,
      });
      setMsg("Schedule deleted.");
      await loadSchedules();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to delete schedule.");
    }
  }

  async function handleRunNow(id: string) {
    setErr(null);
    setMsg(null);
    try {
      const run = await apiRequest<{ status: string; row_count: number | null }>(
        `/api/v1/reports/schedules/${id}/run`,
        { method: "POST", includeCsrf: true }
      );
      setMsg(`Report run ${run.status} (${run.row_count ?? 0} rows).`);
      await loadSchedules();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "Failed to execute schedule.");
    }
  }

  async function handleConvertFx() {
    setErr(null);
    setFxResult(null);
    try {
      const sp = new URLSearchParams({
        amount: fxAmount,
        from_currency: fxFrom.trim().toUpperCase(),
        to_currency: fxTo.trim().toUpperCase(),
        as_of_date: fxDate,
      });
      const res = await apiRequest<FxConversionResult>(`/api/v1/reports/fx-convert?${sp.toString()}`);
      setFxResult(res);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "No historical FX rate found.");
    }
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Excel (.xlsx) Exports, Schedules &amp; FX</h3>
          <p className="text-xs text-slate-500">
            Download formatted Excel workbooks, manage scheduled report runs, or convert historical values using auditable FX rates.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select aria-label="XLSX report type" value={exportType} onChange={(e) => setExportType(e.target.value)}>
            {EXPORT_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>{o.label}</option>
            ))}
          </Select>
          <a
            href={`/api/v1/reports/export/${exportType}.xlsx`}
            download={`${exportType}.xlsx`}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-2 rounded-md border border-slate-300 bg-white hover:bg-slate-50"
          >
            <Download size={14} /> Export XLSX
          </a>
        </div>
      </div>

      {err ? <Alert variant="danger">{err}</Alert> : null}
      {msg ? <Alert variant="success">{msg}</Alert> : null}

      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-100">
        <Input
          placeholder="New schedule name..."
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
        />
        <Select value={newFreq} onChange={(e) => setNewFreq(e.target.value)}>
          <option value="DAILY">Daily</option>
          <option value="WEEKLY">Weekly</option>
          <option value="MONTHLY">Monthly</option>
        </Select>
        <Input
          aria-label="Schedule timezone"
          value={newTz}
          onChange={(e) => setNewTz(e.target.value)}
          placeholder="UTC"
          style={{ width: 130 }}
        />
        <Button size="sm" onClick={handleCreateSchedule} disabled={!newName.trim()}>
          <CalendarClock size={14} /> Add Schedule
        </Button>
        <Button size="sm" variant="secondary" onClick={loadSchedules}>
          <RefreshCw size={14} /> {loaded ? "Refresh" : "Load Schedules"}
        </Button>
      </div>

      {schedules.length > 0 ? (
        <DataTable>
          <thead>
            <tr>
              <th>Name</th>
              <th>Report</th>
              <th>Frequency</th>
              <th>Timezone</th>
              <th>Status</th>
              <th style={{ textAlign: "right" }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {schedules.map((s) => (
              <tr key={s.id}>
                <td className="text-sm font-medium">{s.name}</td>
                <td className="text-xs">{s.report_type}</td>
                <td className="text-xs">{s.frequency}</td>
                <td className="text-xs font-mono">{s.timezone}</td>
                <td><StatusBadge variant={s.is_active ? "success" : "neutral"}>{s.is_active ? "Active" : "Paused"}</StatusBadge></td>
                <td style={{ textAlign: "right" }}>
                  <div className="inline-flex items-center gap-1.5">
                    <Button size="sm" variant="secondary" onClick={() => handleRunNow(s.id)}>
                      <Play size={12} /> Run
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => handleToggleActive(s)}>
                      <Pause size={12} /> {s.is_active ? "Pause" : "Resume"}
                    </Button>
                    <Button size="sm" variant="secondary" onClick={() => handleDelete(s.id)} aria-label={`Delete ${s.name}`}>
                      <Trash2 size={12} />
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      ) : null}

      <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-slate-100">
        <span className="text-xs font-semibold text-slate-700 mr-1">Historical FX:</span>
        <Input value={fxAmount} onChange={(e) => setFxAmount(e.target.value)} style={{ width: 90 }} aria-label="FX amount" />
        <Input value={fxFrom} onChange={(e) => setFxFrom(e.target.value)} style={{ width: 70 }} aria-label="From currency" />
        <span className="text-xs text-slate-400">→</span>
        <Input value={fxTo} onChange={(e) => setFxTo(e.target.value)} style={{ width: 70 }} aria-label="To currency" />
        <Input type="date" value={fxDate} onChange={(e) => setFxDate(e.target.value)} style={{ width: 145 }} aria-label="As of date" />
        <Button size="sm" variant="secondary" onClick={handleConvertFx}>Convert</Button>
        {fxResult ? (
          <span className="text-xs font-mono text-slate-800 ml-2">
            {fxResult.target_currency} {fxResult.converted_amount} (rate {fxResult.rate}, {fxResult.effective_date}, {fxResult.source})
          </span>
        ) : null}
      </div>
    </Card>
  );
}
