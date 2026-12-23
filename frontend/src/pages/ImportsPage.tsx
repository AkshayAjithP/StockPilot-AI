import { useState, type ChangeEvent } from "react";
import { Download, FileUp, ShieldAlert, Upload } from "lucide-react";
import { ApiError } from "../api/client";
import {
  commitCsvImport,
  getImportTemplateUrl,
  previewCsvImport,
  type ImportCommitResult,
  type ImportEntity,
  type ImportPreviewResult,
} from "../api/imports";
import { Alert, Button, Card, EmptyState, PageHeader, Select, StatusBadge } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useWarehouseContext } from "../context/WarehouseContext";

export function ImportsPage() {
  const { user } = useAuth();
  const { companies, selectedCompanyId } = useWarehouseContext();
  const isSuperAdmin = user?.role === "superadmin";
  const canImport = isSuperAdmin || user?.role === "company_admin";

  const [entity, setEntity] = useState<ImportEntity>("products");
  const [companyId, setCompanyId] = useState(selectedCompanyId || "");
  const [csvText, setCsvText] = useState("");
  const [fileName, setFileName] = useState("");
  const [preview, setPreview] = useState<ImportPreviewResult | null>(null);
  const [result, setResult] = useState<ImportCommitResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!canImport) {
    return (
      <div className="sp-inventory-stack">
        <PageHeader title="CSV Bulk Import" subtitle="Import master data from CSV files." />
        <section className="sp-card-surface" role="alert">
          <EmptyState
            icon={<ShieldAlert size={22} />}
            title="Only Super Admin and Company Admin can import master data."
          />
        </section>
      </div>
    );
  }

  async function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    const text = await file.text();
    setCsvText(text);
    setPreview(null);
    setResult(null);
    setError(null);
  }

  async function handlePreview() {
    if (!csvText.trim()) {
      setError("Please upload a CSV file first.");
      return;
    }
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await previewCsvImport(entity, csvText, isSuperAdmin ? companyId : undefined);
      setPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to validate CSV file.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCommit() {
    setBusy(true);
    setError(null);
    try {
      const res = await commitCsvImport(entity, csvText, isSuperAdmin ? companyId : undefined);
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to import CSV rows.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sp-inventory-stack">
      <PageHeader
        title="CSV Bulk Import"
        subtitle="Download a template, validate your CSV, preview row-level errors, and import valid records."
        actions={
          <a
            href={getImportTemplateUrl(entity)}
            download={`${entity}_import_template.csv`}
            className="sp-btn sp-btn-secondary"
          >
            <Download size={14} /> Download {entity} template
          </a>
        }
      />

      {error ? <Alert variant="danger">{error}</Alert> : null}
      {result ? (
        <Alert variant={result.failed_count > 0 ? "warning" : "success"}>
          Import complete: <strong>{result.created_count}</strong> created,{" "}
          <strong>{result.failed_count}</strong> failed out of {result.total_rows} row(s).
        </Alert>
      ) : null}

      <Card padding="none" className="sp-list-panel">
        <ol className="sp-steps">
          <li>
            <h3 className="sp-form-section-title">Choose the data</h3>
            <label className="sp-field">
              <span className="sp-label">Entity</span>
              <Select
                aria-label="Import entity"
                value={entity}
                onChange={(e) => {
                  setEntity(e.target.value as ImportEntity);
                  setPreview(null);
                  setResult(null);
                }}
              >
                <option value="products">Products</option>
                <option value="categories">Categories</option>
                <option value="suppliers">Suppliers</option>
                <option value="customers">Customers</option>
              </Select>
            </label>
            {isSuperAdmin ? (
              <label className="sp-field">
                <span className="sp-label">Target Company</span>
                <Select
                  aria-label="Target company"
                  value={companyId}
                  onChange={(e) => setCompanyId(e.target.value)}
                >
                  <option value="">Select company…</option>
                  {companies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.code} · {c.name}
                    </option>
                  ))}
                </Select>
              </label>
            ) : null}
          </li>
          <li>
            <h3 className="sp-form-section-title">Choose the file</h3>
            <label className="sp-btn sp-btn-secondary sp-file-pick">
              <FileUp size={15} />
              <span>{fileName || "Choose CSV file…"}</span>
              <input type="file" accept=".csv,text/csv" className="sr-only" onChange={handleFileChange} />
            </label>
          </li>
          <li>
            <h3 className="sp-form-section-title">Check the rows</h3>
            <Button variant="secondary" onClick={handlePreview} disabled={busy || !csvText}>
              Validate &amp; Preview
            </Button>
          </li>
          <li>
            <h3 className="sp-form-section-title">Import</h3>
            {preview && preview.valid_count > 0 ? (
              <Button onClick={handleCommit} disabled={busy}>
                <Upload size={14} />
                <span>Import {preview.valid_count} valid row(s)</span>
              </Button>
            ) : null}
          </li>
        </ol>
      </Card>

      {preview ? (
        <Card padding="none" className="sp-list-panel">
          <div className="sp-list-summary">
            <span>Total: <strong>{preview.total_rows}</strong></span>
            <StatusBadge variant="success">{preview.valid_count} valid</StatusBadge>
            {preview.invalid_count > 0 ? (
              <StatusBadge variant="danger">{preview.invalid_count} invalid</StatusBadge>
            ) : null}
          </div>
          <div className="sp-table-wrap">
            <table className="sp-table sp-ruled-list sp-record-table sp-import-table" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader">Row</th>
                  <th role="columnheader">Status</th>
                  <th role="columnheader">Key / Name</th>
                  <th role="columnheader">Errors</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {preview.rows.map((r) => (
                  <tr role="row" key={r.row_number} className={r.valid ? undefined : "is-invalid"}>
                    <td role="cell" className="sp-import-row" data-label="Row">{r.row_number}</td>
                    <td role="cell" className="sp-rec-mark">
                      <StatusBadge variant={r.valid ? "success" : "danger"}>
                        {r.valid ? "Valid" : "Invalid"}
                      </StatusBadge>
                    </td>
                    <td role="cell" className="sp-rec-lead">
                      <span className="sp-mono-code">{r.data.sku || r.data.code || "—"}</span> · <strong>{r.data.name || "—"}</strong>
                    </td>
                    <td role="cell" className="sp-import-errors" data-label="Errors">{r.errors.join(" ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
