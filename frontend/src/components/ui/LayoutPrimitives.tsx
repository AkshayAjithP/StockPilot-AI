import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";

export interface PageHeaderProps {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}

export function PageHeader({ title, subtitle, actions }: PageHeaderProps) {
  return (
    <div className="sp-page-header-bar">
      <div>
        <h2 className="sp-page-title">{title}</h2>
        {subtitle && <p className="sp-page-subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="sp-page-header-actions">{actions}</div>}
    </div>
  );
}

export interface CardProps {
  padding?: "none" | "sm" | "md" | "lg";
  className?: string;
  children: ReactNode;
  ariaLabel?: string;
}

export function Card({
  padding = "md",
  className = "",
  children,
  ariaLabel,
}: CardProps) {
  const padClass = padding === "none" ? "" : `sp-card-pad-${padding}`;
  return (
    <section
      className={["sp-card-surface", padClass, className].filter(Boolean).join(" ")}
      aria-label={ariaLabel}
    >
      {children}
    </section>
  );
}

export interface CardHeaderProps {
  title: string;
  description?: string;
  action?: ReactNode;
}

export function CardHeader({ title, description, action }: CardHeaderProps) {
  return (
    <div className="sp-card-header">
      <div>
        <h3 className="sp-card-title">{title}</h3>
        {description && <p className="sp-card-desc">{description}</p>}
      </div>
      {action && <div>{action}</div>}
    </div>
  );
}

export interface AlertProps {
  variant?: "info" | "success" | "danger" | "warning";
  children: ReactNode;
  onDismiss?: () => void;
  role?: "alert" | "status";
}

export function Alert({
  variant = "info",
  children,
  onDismiss,
  role,
}: AlertProps) {
  const Icon =
    variant === "success"
      ? CheckCircle2
      : variant === "danger" || variant === "warning"
        ? AlertCircle
        : Info;

  return (
    <div
      className={`sp-alert sp-alert-${variant}`}
      role={role ?? (variant === "danger" || variant === "warning" ? "alert" : "status")}
    >
      <Icon size={16} style={{ flexShrink: 0, marginTop: "2px" }} aria-hidden="true" />
      <div style={{ flex: 1 }}>{children}</div>
      {onDismiss && (
        <button
          type="button"
          className="sp-alert-dismiss"
          onClick={onDismiss}
          aria-label="Dismiss notification"
        >
          <X size={14} />
        </button>
      )}
    </div>
  );
}

export interface StatusBadgeProps {
  variant?: "primary" | "neutral" | "success" | "danger" | "warning";
  dot?: boolean;
  children: ReactNode;
}

export function StatusBadge({
  variant = "neutral",
  dot = false,
  children,
}: StatusBadgeProps) {
  return (
    <span className={`sp-badge sp-badge-${variant}`}>
      {dot && <span className="sp-badge-dot" aria-hidden="true" />}
      {children}
    </span>
  );
}
