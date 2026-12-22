import { useState, type ChangeEvent } from "react";
import { Download, FileUp, Upload } from "lucide-react";
import { ApiError } from "../api/client";
import {
  commitCsvImport,
  getImportTemplateUrl,
  previewCsvImport,
  type ImportCommitResult,
  type ImportEntity,
  type ImportPreviewResult,
} from "../api/imports";
import { Alert, Button, Card, DataTable, PageHeader, Select, StatusBadge } from "../components/ui";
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
      <div className="space-y-4">
        <PageHeader title="CSV Bulk Import" subtitle="Import master data from CSV files." />
        <Alert variant="warning">Only Super Admin and Company Admin can import master data.</Alert>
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
    <div className="space-y-6">
      <PageHeader
        title="CSV Bulk Import"
        subtitle="Download a template, validate your CSV, preview row-level errors, and import valid records."
        actions={
          <a
            href={getImportTemplateUrl(entity)}
            download={`${entity}_import_template.csv`}
            className="inline-flex items-center gap-1.5 text-sm font-medium px-3 py-1.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50"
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

      <Card className="space-y-4">
        <div className="flex flex-wrap items-end gap-4">
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
            <span>Entity</span>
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
            <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
              <span>Target Company</span>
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

          <label className="inline-flex items-center gap-2 px-3 py-2 text-xs font-medium border border-dashed border-slate-300 rounded-md cursor-pointer hover:bg-slate-50">
            <FileUp size={15} />
            <span>{fileName || "Choose CSV file…"}</span>
            <input type="file" accept=".csv,text/csv" className="sr-only" onChange={handleFileChange} />
          </label>

          <Button variant="secondary" onClick={handlePreview} disabled={busy || !csvText}>
            Validate &amp; Preview
          </Button>

          {preview && preview.valid_count > 0 ? (
            <Button onClick={handleCommit} disabled={busy}>
              <Upload size={14} />
              <span>Import {preview.valid_count} valid row(s)</span>
            </Button>
          ) : null}
        </div>
      </Card>

      {preview ? (
        <Card>
          <div className="flex items-center gap-4 mb-3 text-sm">
            <span>Total: <strong>{preview.total_rows}</strong></span>
            <StatusBadge variant="success">{preview.valid_count} valid</StatusBadge>
            {preview.invalid_count > 0 ? (
              <StatusBadge variant="danger">{preview.invalid_count} invalid</StatusBadge>
            ) : null}
          </div>
          <DataTable>
            <thead>
              <tr>
                <th>Row</th>
                <th>Status</th>
                <th>Key / Name</th>
                <th>Errors</th>
              </tr>
            </thead>
            <tbody>
              {preview.rows.map((r) => (
                <tr key={r.row_number}>
                  <td className="font-mono text-xs">{r.row_number}</td>
                  <td>
                    <StatusBadge variant={r.valid ? "success" : "danger"}>
                      {r.valid ? "Valid" : "Invalid"}
                    </StatusBadge>
                  </td>
                  <td className="text-xs">
                    {r.data.sku || r.data.code || "—"} · {r.data.name || "—"}
                  </td>
                  <td className="text-xs text-red-600">{r.errors.join(" ")}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </Card>
      ) : null}
    </div>
  );
}
