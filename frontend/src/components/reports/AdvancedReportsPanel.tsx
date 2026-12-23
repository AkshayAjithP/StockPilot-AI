import { useState } from "react";
import { CalendarClock, Download, Pause, Play, RefreshCw, Trash2 } from "lucide-react";
import { apiRequest, ApiError } from "../../api/client";
import { Alert, Button, Card, CardHeader, Input, Select, StatusBadge } from "../ui";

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
    <Card padding="none" className="sp-list-panel">
      <CardHeader
        title="Excel (.xlsx) Exports, Schedules & FX"
        description="Download formatted Excel workbooks, manage scheduled report runs, or convert historical values using auditable FX rates."
        action={
          <div className="sp-report-tools">
            <Select aria-label="XLSX report type" value={exportType} onChange={(e) => setExportType(e.target.value)}>
              {EXPORT_OPTIONS.map((o) => (
                <option key={o.id} value={o.id}>{o.label}</option>
              ))}
            </Select>
            <a
              href={`/api/v1/reports/export/${exportType}.xlsx`}
              download={`${exportType}.xlsx`}
              className="sp-btn sp-btn-secondary"
            >
              <Download size={14} /> Export XLSX
            </a>
          </div>
        }
      />

      {err || msg ? (
        <div className="sp-list-note sp-inventory-stack">
          {err ? <Alert variant="danger">{err}</Alert> : null}
          {msg ? <Alert variant="success">{msg}</Alert> : null}
        </div>
      ) : null}

      <div className="sp-report-tools sp-report-row">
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
          className="is-short"
        />
        <Button onClick={handleCreateSchedule} disabled={!newName.trim()}>
          <CalendarClock size={14} /> Add Schedule
        </Button>
        <Button variant="secondary" onClick={loadSchedules}>
          <RefreshCw size={14} /> {loaded ? "Refresh" : "Load Schedules"}
        </Button>
      </div>

      {schedules.length > 0 ? (
        <div className="sp-table-wrap">
          <table className="sp-table sp-ruled-list sp-record-table sp-report-table" role="table">
            <thead role="rowgroup">
              <tr role="row">
                <th role="columnheader">Name</th>
                <th role="columnheader">Report</th>
                <th role="columnheader">Frequency</th>
                <th role="columnheader">Timezone</th>
                <th role="columnheader">Status</th>
                <th role="columnheader">Actions</th>
              </tr>
            </thead>
            <tbody role="rowgroup">
              {schedules.map((s) => (
                <tr role="row" key={s.id}>
                  <td role="cell" className="sp-rec-lead"><strong>{s.name}</strong></td>
                  <td role="cell" data-label="Report">{s.report_type}</td>
                  <td role="cell" data-label="Frequency">{s.frequency}</td>
                  <td role="cell" data-label="Timezone">{s.timezone}</td>
                  <td role="cell" className="sp-rec-mark"><StatusBadge variant={s.is_active ? "success" : "neutral"}>{s.is_active ? "Active" : "Paused"}</StatusBadge></td>
                  <td role="cell" className="sp-doc-actions">
                    <div>
                      <Button size="sm" variant="ghost" onClick={() => handleRunNow(s.id)}>
                        <Play size={12} /> Run
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => handleToggleActive(s)}>
                        <Pause size={12} /> {s.is_active ? "Pause" : "Resume"}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => handleDelete(s.id)} aria-label={`Delete ${s.name}`}>
                        <Trash2 size={12} />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <div className="sp-report-tools sp-report-row">
        <span className="sp-label">Historical FX:</span>
        <Input value={fxAmount} onChange={(e) => setFxAmount(e.target.value)} className="is-short" aria-label="FX amount" />
        <Input value={fxFrom} onChange={(e) => setFxFrom(e.target.value)} className="is-code" aria-label="From currency" />
        <span className="sp-doc-meta">→</span>
        <Input value={fxTo} onChange={(e) => setFxTo(e.target.value)} className="is-code" aria-label="To currency" />
        <Input type="date" value={fxDate} onChange={(e) => setFxDate(e.target.value)} className="is-date" aria-label="As of date" />
        <Button variant="secondary" onClick={handleConvertFx}>Convert</Button>
        {fxResult ? (
          <span className="sp-report-result">
            {fxResult.target_currency} {fxResult.converted_amount} (rate {fxResult.rate}, {fxResult.effective_date}, {fxResult.source})
          </span>
        ) : null}
      </div>
    </Card>
  );
}
