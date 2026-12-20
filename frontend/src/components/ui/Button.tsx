import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Spinner } from "./Spinner";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  fullWidth?: boolean;
  isLoading?: boolean;
  children: ReactNode;
}

export function Button({
  variant = "primary",
  size = "md",
  fullWidth = false,
  isLoading = false,
  disabled,
  className = "",
  children,
  ...props
}: ButtonProps) {
  const classes = [
    "sp-btn",
    `sp-btn-${variant}`,
    size !== "md" ? `sp-btn-${size}` : "",
    fullWidth ? "sp-btn-full" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button className={classes} disabled={disabled || isLoading} {...props}>
      {isLoading && <Spinner size={size === "sm" ? 14 : 16} />}
      {children}
    </button>
  );
}

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "ghost";
  size?: "sm" | "md";
  label: string;
  children: ReactNode;
}

export function IconButton({
  variant = "default",
  size = "md",
  label,
  className = "",
  children,
  ...props
}: IconButtonProps) {
  const classes = [
    "sp-icon-button",
    variant === "ghost" ? "sp-icon-button-ghost" : "",
    size === "sm" ? "sp-icon-button-sm" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button type="button" aria-label={label} title={label} className={classes} {...props}>
      {children}
    </button>
  );
}
