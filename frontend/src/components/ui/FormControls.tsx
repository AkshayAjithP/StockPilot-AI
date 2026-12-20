import {
  useId,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { Eye, EyeOff } from "lucide-react";

export interface FormFieldProps {
  label: string;
  htmlFor?: string;
  required?: boolean;
  optional?: boolean;
  hint?: string;
  error?: string;
  children: ReactNode;
}

export function FormField({
  label,
  htmlFor,
  required = false,
  optional = false,
  hint,
  error,
  children,
}: FormFieldProps) {
  return (
    <div className="sp-field">
      <div className="sp-label-row">
        <label htmlFor={htmlFor} className="sp-label">
          {label}
          {required && (
            <span className="sp-field-required" aria-hidden="true">
              *
            </span>
          )}
        </label>
        {optional && !required && <span className="sp-field-optional">Optional</span>}
      </div>
      {children}
      {hint && !error && <span className="sp-field-hint">{hint}</span>}
      {error && (
        <span className="sp-field-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  hasError?: boolean;
  inputSize?: "sm" | "md";
}

export function Input({
  hasError = false,
  inputSize,
  className = "",
  ...props
}: InputProps) {
  const classes = [
    "sp-input",
    inputSize ? `sp-input-${inputSize}` : "",
    hasError ? "sp-input-error" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return <input className={classes} aria-invalid={hasError || undefined} {...props} />;
}

export interface PasswordInputProps
  extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  hasError?: boolean;
}

export function PasswordInput({
  hasError = false,
  className = "",
  ...props
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="sp-input-wrap">
      <input
        type={visible ? "text" : "password"}
        className={[
          "sp-input",
          "sp-input-has-end",
          hasError ? "sp-input-error" : "",
          className,
        ]
          .filter(Boolean)
          .join(" ")}
        aria-invalid={hasError || undefined}
        {...props}
      />
      <button
        type="button"
        className="sp-input-end-btn"
        onClick={() => setVisible((prev) => !prev)}
        aria-label={visible ? "Hide password" : "Show password"}
      >
        {visible ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  );
}

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  hasError?: boolean;
}

export function Textarea({ hasError = false, className = "", ...props }: TextareaProps) {
  return (
    <textarea
      className={["sp-input", "sp-textarea", hasError ? "sp-input-error" : "", className]
        .filter(Boolean)
        .join(" ")}
      aria-invalid={hasError || undefined}
      {...props}
    />
  );
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  hasError?: boolean;
  selectSize?: "sm" | "md";
}

export function Select({
  hasError = false,
  selectSize,
  className = "",
  children,
  ...props
}: SelectProps) {
  return (
    <select
      className={[
        "sp-input",
        "sp-select",
        selectSize ? `sp-input-${selectSize}` : "",
        hasError ? "sp-input-error" : "",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      aria-invalid={hasError || undefined}
      {...props}
    >
      {children}
    </select>
  );
}

export interface CheckboxCardProps {
  id?: string;
  label: string;
  description?: string;
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}

export function CheckboxCard({
  id,
  label,
  description,
  checked,
  disabled = false,
  onChange,
}: CheckboxCardProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  return (
    <label
      htmlFor={inputId}
      className={[
        "sp-check-card",
        checked ? "is-selected" : "",
        disabled ? "is-disabled" : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <input
        id={inputId}
        type="checkbox"
        className="sp-check-control"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span className="sp-check-body">
        <span className="sp-check-title">{label}</span>
        {description && <span className="sp-check-desc">{description}</span>}
      </span>
    </label>
  );
}

export interface RadioOption {
  value: string;
  label: string;
  description?: string;
  disabled?: boolean;
}

export interface RadioGroupProps {
  name: string;
  value: string;
  options: RadioOption[];
  onChange: (value: string) => void;
}

export function RadioGroup({ name, value, options, onChange }: RadioGroupProps) {
  return (
    <div className="sp-check-grid" role="radiogroup">
      {options.map((opt) => {
        const checked = value === opt.value;
        return (
          <label
            key={opt.value}
            className={[
              "sp-check-card",
              checked ? "is-selected" : "",
              opt.disabled ? "is-disabled" : "",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            <input
              type="radio"
              name={name}
              value={opt.value}
              checked={checked}
              disabled={opt.disabled}
              onChange={() => onChange(opt.value)}
              className="sp-check-control"
            />
            <span className="sp-check-body">
              <span className="sp-check-title">{opt.label}</span>
              {opt.description && <span className="sp-check-desc">{opt.description}</span>}
            </span>
          </label>
        );
      })}
    </div>
  );
}
