import type { ReactNode } from "react";
import { Skeleton } from "./DataDisplay";

export interface StatCardProps {
  label: string;
  value: string | number;
  subtext?: string;
  icon?: ReactNode;
  tone?: "default" | "primary" | "success" | "warning" | "danger";
  isLoading?: boolean;
  className?: string;
}

export function StatCard({
  label,
  value,
  subtext,
  icon,
  tone = "default",
  isLoading = false,
  className = "",
}: StatCardProps) {
  const classes = [
    "sp-stat-card",
    tone !== "default" ? `sp-stat-card-${tone}` : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      <div className="sp-stat-card-top">
        <span className="sp-stat-card-label">{label}</span>
        {icon && (
          <span className="sp-stat-card-icon" aria-hidden="true">
            {icon}
          </span>
        )}
      </div>
      {isLoading ? (
        <div className="sp-stat-card-skeleton">
          <Skeleton height="28px" width="55%" />
          {subtext !== undefined && <Skeleton height="12px" width="75%" />}
        </div>
      ) : (
        <>
          <div className="sp-stat-card-value">{value}</div>
          {subtext && <div className="sp-stat-card-subtext">{subtext}</div>}
        </>
      )}
    </div>
  );
}
