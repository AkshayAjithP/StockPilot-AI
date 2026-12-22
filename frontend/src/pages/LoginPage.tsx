import { useState, type FormEvent } from "react";
import { Navigate, Link, useLocation, useNavigate } from "react-router-dom";
import { AlertCircle, Building2, Eye, EyeOff, Lock, ShieldCheck } from "lucide-react";
import { ApiError } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { BrandMark } from "../components/ui/BrandMark";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Spinner";

interface FieldErrors {
  email?: string;
  password?: string;
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function formatWaitTime(seconds: number): string {
  if (seconds < 60) {
    return `${seconds} second${seconds === 1 ? "" : "s"}`;
  }
  const minutes = Math.ceil(seconds / 60);
  return `${minutes} minute${minutes === 1 ? "" : "s"}`;
}

export function LoginPage() {
  const { login, isAuthenticated, isInitializing } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [rememberMe, setRememberMe] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const locationState = location.state as { from?: { pathname?: string }; notice?: string } | null;
  const redirectTo = locationState?.from?.pathname || "/dashboard";
  const noticeMessage = locationState?.notice ?? null;

  if (isInitializing) {
    return (
      <div className="sp-fullscreen-loader" role="status" aria-live="polite">
        <Spinner size={24} />
        <span>Loading StockPilot AI…</span>
      </div>
    );
  }

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />;
  }

  function validate(): FieldErrors {
    const errors: FieldErrors = {};
    const trimmedEmail = email.trim();
    if (!trimmedEmail) {
      errors.email = "Email address is required.";
    } else if (!EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = "Enter a valid email address.";
    }
    if (!password) {
      errors.password = "Password is required.";
    }
    return errors;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const errors = validate();
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setIsSubmitting(true);
    try {
      await login({
        email: email.trim(),
        password,
        remember_me: rememberMe,
      });
      navigate(redirectTo, { replace: true });
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          if (err.retryAfterSeconds && err.retryAfterSeconds > 0) {
            setFormError(
              `Too many login attempts. Please wait ${formatWaitTime(err.retryAfterSeconds)} before trying again.`
            );
          } else {
            setFormError(
              err.message || "Too many login attempts. Please wait before trying again."
            );
          }
        } else if (err.status === 401) {
          setFormError(err.message || "Invalid email or password.");
        } else if (err.status === 0 || err.status >= 500) {
          setFormError(err.message || "Unable to sign in right now. Please try again shortly.");
        } else {
          setFormError(err.message);
        }
      } else {
        setFormError("An unexpected error occurred. Please try again.");
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="sp-login-page">
      <aside className="sp-login-aside" aria-hidden="true">
        <BrandMark />

        <div className="sp-login-aside-body">
          <div className="sp-login-aside-eyebrow">Enterprise Inventory Platform</div>
          <h2 className="sp-login-aside-title">
            Unified control for multi-warehouse operations.
          </h2>
          <p className="sp-login-aside-desc">
            StockPilot AI provides a centralized workspace for administrators, warehouse
            managers, and operations teams to manage inventory workflows with precision.
          </p>
          <ul className="sp-login-pillars">
            <li>
              <span className="sp-login-pillar-icon">
                <Building2 size={15} />
              </span>
              <span>Structured multi-warehouse architecture</span>
            </li>
            <li>
              <span className="sp-login-pillar-icon">
                <ShieldCheck size={15} />
              </span>
              <span>Role-ready, server-verified session security</span>
            </li>
            <li>
              <span className="sp-login-pillar-icon">
                <Lock size={15} />
              </span>
              <span>Controlled enterprise access provisioning</span>
            </li>
          </ul>
        </div>

        <div className="sp-login-aside-footer">
          StockPilot AI &copy; {new Date().getFullYear()} &middot; Authorized personnel only
        </div>
      </aside>

      <main className="sp-login-main">
        <div className="sp-login-card">
          <div className="sp-login-mobile-brand">
            <BrandMark />
          </div>

          <h1 className="sp-login-heading">Welcome back</h1>
          <p className="sp-login-subtitle">
            Sign in with your StockPilot AI credentials to access your dashboard.
          </p>

          <form className="sp-login-form" onSubmit={handleSubmit} noValidate>
            {noticeMessage && !formError && (
              <div className="sp-alert sp-alert-info" role="status">
                <span>{noticeMessage}</span>
              </div>
            )}

            {formError && (
              <div className="sp-alert sp-alert-danger" role="alert">
                <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
                <span>{formError}</span>
              </div>
            )}

            <div className="sp-field">
              <label htmlFor="email" className="sp-label">
                Email address
              </label>
              <input
                id="email"
                name="email"
                type="email"
                autoComplete="email"
                placeholder="name@company.com"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (fieldErrors.email) {
                    setFieldErrors((prev) => ({ ...prev, email: undefined }));
                  }
                }}
                aria-invalid={Boolean(fieldErrors.email)}
                aria-describedby={fieldErrors.email ? "email-error" : undefined}
                className={`sp-input ${fieldErrors.email ? "sp-input-error" : ""}`}
                disabled={isSubmitting}
              />
              {fieldErrors.email && (
                <span id="email-error" className="sp-field-error" role="alert">
                  {fieldErrors.email}
                </span>
              )}
            </div>

            <div className="sp-field">
              <label htmlFor="password" className="sp-label">
                Password
              </label>
              <div className="sp-input-wrap">
                <input
                  id="password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (fieldErrors.password) {
                      setFieldErrors((prev) => ({ ...prev, password: undefined }));
                    }
                  }}
                  aria-invalid={Boolean(fieldErrors.password)}
                  aria-describedby={fieldErrors.password ? "password-error" : undefined}
                  className={`sp-input sp-input-has-end ${fieldErrors.password ? "sp-input-error" : ""}`}
                  disabled={isSubmitting}
                />
                <button
                  type="button"
                  className="sp-input-end-btn"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  disabled={isSubmitting}
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
              {fieldErrors.password && (
                <span id="password-error" className="sp-field-error" role="alert">
                  {fieldErrors.password}
                </span>
              )}
            </div>

            <div className="sp-checkbox-row" style={{ justifyContent: "space-between" }}>
              <label className="sp-checkbox-label">
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                  disabled={isSubmitting}
                />
                <span>Remember me</span>
              </label>
              <Link to="/forgot-password" style={{ fontSize: "var(--text-sm)", fontWeight: 500 }}>
                Forgot password?
              </Link>
            </div>

            <Button type="submit" fullWidth isLoading={isSubmitting}>
              {isSubmitting ? "Signing in…" : "Sign in"}
            </Button>
          </form>

          <p className="sp-login-note">
            Accounts are provisioned by your company administrator. Public registration is disabled.
          </p>
        </div>
      </main>
    </div>
  );
}
