import type { ReactNode } from "react";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Button } from "./Button";

export interface FilterBarProps {
  searchValue?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  searchAriaLabel?: string;
  children?: ReactNode;
  rightSlot?: ReactNode;
}

export function FilterBar({
  searchValue,
  onSearchChange,
  searchPlaceholder = "Search...",
  searchAriaLabel = "Search",
  children,
  rightSlot,
}: FilterBarProps) {
  return (
    <div className="sp-toolbar">
      <div className="sp-toolbar-filters">
        {onSearchChange !== undefined && (
          <div className="sp-toolbar-search">
            <Search size={16} className="sp-toolbar-search-icon" aria-hidden="true" />
            <input
              type="search"
              className="sp-input"
              placeholder={searchPlaceholder}
              aria-label={searchAriaLabel}
              value={searchValue ?? ""}
              onChange={(e) => onSearchChange(e.target.value)}
            />
          </div>
        )}
        {children}
      </div>
      {rightSlot && <div>{rightSlot}</div>}
    </div>
  );
}

export interface DataTableProps {
  children: ReactNode;
}

export function DataTable({ children }: DataTableProps) {
  return (
    <div className="sp-table-wrap">
      <table className="sp-table">{children}</table>
    </div>
  );
}

export interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}

export function EmptyState({ icon, title, description, action }: EmptyStateProps) {
  return (
    <div className="sp-empty-state">
      {icon && (
        <div className="sp-empty-icon" aria-hidden="true">
          {icon}
        </div>
      )}
      <h3 className="sp-empty-title">{title}</h3>
      {description && <p className="sp-empty-desc">{description}</p>}
      {action && <div style={{ marginTop: "var(--space-2)" }}>{action}</div>}
    </div>
  );
}

export interface SkeletonProps {
  width?: string;
  height?: string;
}

export function Skeleton({ width = "100%", height = "14px" }: SkeletonProps) {
  return (
    <div
      className="sp-skeleton"
      style={{ width, height }}
      aria-hidden="true"
    />
  );
}

export function TableSkeleton({ rows = 4, columns = 5 }: { rows?: number; columns?: number }) {
  return (
    <div style={{ padding: "var(--space-4) var(--space-5)", display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
      {Array.from({ length: rows }).map((_, rIdx) => (
        <div
          key={rIdx}
          style={{
            display: "grid",
            gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
            gap: "var(--space-4)",
            alignItems: "center",
          }}
        >
          {Array.from({ length: columns }).map((__, cIdx) => (
            <Skeleton key={cIdx} height={cIdx === 0 ? "18px" : "14px"} width={cIdx === columns - 1 ? "70%" : "90%"} />
          ))}
        </div>
      ))}
    </div>
  );
}

export interface PaginationProps {
  page: number;
  pageSize: number;
  totalItems: number;
  onPageChange: (nextPage: number) => void;
  onPageSizeChange?: (nextPageSize: number) => void;
  pageSizeOptions?: number[];
}

export function Pagination({
  page,
  pageSize,
  totalItems,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = [10, 20, 50],
}: PaginationProps) {
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  if (totalItems === 0 || (!onPageSizeChange && totalItems <= pageSize)) {
    return null;
  }
  const start = (page - 1) * pageSize + 1;
  const end = Math.min(totalItems, page * pageSize);

  return (
    <div className="sp-pagination">
      <div className="flex items-center gap-3 flex-wrap">
        <span>
          Showing <strong>{start}</strong>–<strong>{end}</strong> of{" "}
          <strong>{totalItems}</strong>
        </span>
        {onPageSizeChange ? (
          <label className="flex items-center gap-1.5 text-xs text-slate-600">
            <span>Rows</span>
            <select
              aria-label="Rows per page"
              className="sp-select sp-select-sm"
              value={pageSize}
              onChange={(e) => onPageSizeChange(Number(e.target.value))}
            >
              {pageSizeOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
        ) : null}
      </div>
      <div className="sp-pagination-controls">
        <Button
          variant="secondary"
          size="sm"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          <ChevronLeft size={14} />
          <span>Previous</span>
        </Button>
        <span>
          Page {page} of {totalPages}
        </span>
        <Button
          variant="secondary"
          size="sm"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
        >
          <span>Next</span>
          <ChevronRight size={14} />
        </Button>
      </div>
    </div>
  );
}
