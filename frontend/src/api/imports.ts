import { apiRequest } from "./client";

export type ImportEntity = "products" | "categories" | "suppliers" | "customers";

export interface ImportPreviewRow {
  row_number: number;
  valid: boolean;
  errors: string[];
  data: Record<string, string>;
}

export interface ImportPreviewResult {
  entity: ImportEntity;
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  rows: ImportPreviewRow[];
}

export interface ImportCommitResult {
  entity: ImportEntity;
  total_rows: number;
  created_count: number;
  failed_count: number;
  results: Array<{
    row_number: number;
    status: "created" | "failed";
    errors: string[];
  }>;
}

export function previewCsvImport(
  entity: ImportEntity,
  csvContent: string,
  companyId?: string
): Promise<ImportPreviewResult> {
  return apiRequest<ImportPreviewResult>(`/api/v1/imports/${entity}/preview`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ csv_content: csvContent, company_id: companyId || null }),
  });
}

export function commitCsvImport(
  entity: ImportEntity,
  csvContent: string,
  companyId?: string
): Promise<ImportCommitResult> {
  return apiRequest<ImportCommitResult>(`/api/v1/imports/${entity}/commit`, {
    method: "POST",
    includeCsrf: true,
    body: JSON.stringify({ csv_content: csvContent, company_id: companyId || null }),
  });
}

export function getImportTemplateUrl(entity: ImportEntity): string {
  return `/api/v1/imports/${entity}/template`;
}
