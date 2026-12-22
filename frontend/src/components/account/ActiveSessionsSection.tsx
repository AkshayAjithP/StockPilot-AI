import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  Laptop,
  LogOut,
  MonitorSmartphone,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  Tablet,
} from "lucide-react";
import {
  listActiveSessionsRequest,
  revokeOtherSessionsRequest,
  revokeSessionRequest,
} from "../../api/auth";
import { ApiError } from "../../api/client";
import { useAuth } from "../../context/AuthContext";
import type { ActiveSession } from "../../types/auth";
import { Button, ConfirmDialog, EmptyState, Skeleton, StatusBadge } from "../ui";

function formatTimestamp(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

function DeviceIcon({ platform }: { platform: string }) {
  const lower = platform.toLowerCase();
  if (lower.includes("ios") || lower.includes("android")) {
    return <Smartphone size={18} aria-hidden="true" />;
  }
  if (lower.includes("ipad")) {
    return <Tablet size={18} aria-hidden="true" />;
  }
  return <Laptop size={18} aria-hidden="true" />;
}

export function ActiveSessionsSection() {
  const { clearSession } = useAuth();
  const navigate = useNavigate();

  const [sessions, setSessions] = useState<ActiveSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [busySessionId, setBusySessionId] = useState<string | null>(null);
  const [isRevokingOthers, setIsRevokingOthers] = useState(false);

  const [sessionToRevoke, setSessionToRevoke] = useState<ActiveSession | null>(null);
  const [showRevokeOthersConfirm, setShowRevokeOthersConfirm] = useState(false);

  const otherSessionsCount = sessions.filter((s) => !s.is_current).length;

  const loadSessions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listActiveSessionsRequest();
      setSessions(Array.isArray(res?.sessions) ? res.sessions : []);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Unable to load active sessions. Please try again.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  async function handleConfirmRevokeOne() {
    if (!sessionToRevoke) return;
    const target = sessionToRevoke;
    setSessionToRevoke(null);
    setBusySessionId(target.id);
    setError(null);
    setFeedback(null);
    try {
      const res = await revokeSessionRequest(target.id);
      if (res.revoked_current) {
        clearSession();
        navigate("/login", {
          replace: true,
          state: { notice: "Your current session was revoked. Please sign in again." },
        });
        return;
      }
      setFeedback(res.message);
      setSessions((prev) => prev.filter((s) => s.id !== target.id));
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to revoke session.");
    } finally {
      setBusySessionId(null);
    }
  }

  async function handleConfirmRevokeOthers() {
    setShowRevokeOthersConfirm(false);
    setIsRevokingOthers(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await revokeOtherSessionsRequest();
      setFeedback(res.message);
      setSessions((prev) => prev.filter((s) => s.is_current));
    } catch (err: unknown) {
      setError(err instanceof ApiError ? err.message : "Failed to revoke other sessions.");
    } finally {
      setIsRevokingOthers(false);
    }
  }

  return (
    <section className="sp-card" aria-labelledby="active-sessions-heading">
      <div className="sp-settings-card-header" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: "1rem" }}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: "0.75rem" }}>
          <div className="sp-settings-icon" aria-hidden="true">
            <MonitorSmartphone size={18} />
          </div>
          <div>
            <h2 id="active-sessions-heading" className="sp-settings-card-title">
              Active Sessions
            </h2>
            <p className="sp-settings-card-desc">
              Review devices signed in to your account and revoke access immediately if anything looks unfamiliar.
            </p>
          </div>
        </div>

        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
          <Button
            variant="secondary"
            size="sm"
            onClick={loadSessions}
            disabled={loading || isRevokingOthers}
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
            Refresh
          </Button>
          {otherSessionsCount > 0 && (
            <Button
              variant="danger"
              size="sm"
              onClick={() => setShowRevokeOthersConfirm(true)}
              isLoading={isRevokingOthers}
            >
              <LogOut size={14} aria-hidden="true" />
              Revoke all other sessions ({otherSessionsCount})
            </Button>
          )}
        </div>
      </div>

      <div style={{ marginTop: "1rem", display: "flex", flexDirection: "column", gap: "0.75rem" }}>
        {feedback && (
          <div className="sp-alert sp-alert-success" role="status">
            <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <span>{feedback}</span>
          </div>
        )}

        {error && (
          <div className="sp-alert sp-alert-danger" role="alert">
            <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} aria-hidden="true" />
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", width: "100%", gap: "0.75rem" }}>
              <span>{error}</span>
              <Button variant="secondary" size="sm" onClick={loadSessions}>
                Retry
              </Button>
            </div>
          </div>
        )}

        {loading ? (
          <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }} aria-busy="true" aria-label="Loading active sessions">
            <Skeleton height="72px" />
            <Skeleton height="72px" />
          </div>
        ) : sessions.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck size={22} />}
            title="No active sessions found"
            description="No active sessions are currently associated with your account."
          />
        ) : (
          <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            {sessions.map((session) => {
              const isBusy = busySessionId === session.id;
              return (
                <li
                  key={session.id}
                  style={{
                    border: "1px solid var(--sp-border, #e2e8f0)",
                    borderRadius: "0.625rem",
                    padding: "0.875rem 1rem",
                    display: "flex",
                    alignItems: "flex-start",
                    justifyContent: "space-between",
                    gap: "1rem",
                    flexWrap: "wrap",
                  }}
                >
                  <div style={{ display: "flex", gap: "0.75rem", alignItems: "flex-start", minWidth: 0 }}>
                    <div
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: "0.5rem",
                        background: "var(--sp-surface-muted, #f1f5f9)",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        flexShrink: 0,
                      }}
                    >
                      <DeviceIcon platform={session.platform} />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
                        <strong style={{ fontSize: "0.9375rem" }}>
                          {session.device_description}
                        </strong>
                        {session.is_current && (
                          <StatusBadge variant="success">Current session</StatusBadge>
                        )}
                      </div>
                      <div style={{ fontSize: "0.8125rem", color: "var(--sp-text-muted, #64748b)", marginTop: "0.25rem" }}>
                        {session.browser} · {session.platform}
                        {session.ip_address ? ` · IP ${session.ip_address}` : ""}
                      </div>
                      <div style={{ fontSize: "0.75rem", color: "var(--sp-text-muted, #64748b)", marginTop: "0.25rem" }}>
                        Signed in: {formatTimestamp(session.created_at)} · Last active: {formatTimestamp(session.last_activity_at)} · Expires: {formatTimestamp(session.expires_at)}
                      </div>
                    </div>
                  </div>

                  <div style={{ flexShrink: 0 }}>
                    <Button
                      variant={session.is_current ? "secondary" : "danger"}
                      size="sm"
                      isLoading={isBusy}
                      disabled={isRevokingOthers}
                      onClick={() => setSessionToRevoke(session)}
                    >
                      {session.is_current ? "Sign out this session" : "Revoke"}
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <ConfirmDialog
        open={sessionToRevoke !== null}
        title={sessionToRevoke?.is_current ? "Sign out of current session?" : "Revoke session?"}
        description={
          sessionToRevoke?.is_current
            ? "This will immediately revoke your current session and redirect you to the sign-in page."
            : `This will immediately sign out "${sessionToRevoke?.device_description ?? "this device"}". It will need to sign in again to access StockPilot AI.`
        }
        confirmLabel={sessionToRevoke?.is_current ? "Sign out" : "Revoke session"}
        variant="danger"
        onConfirm={handleConfirmRevokeOne}
        onClose={() => setSessionToRevoke(null)}
      />

      <ConfirmDialog
        open={showRevokeOthersConfirm}
        title="Revoke all other sessions?"
        description={`This will immediately sign out ${otherSessionsCount} other active session${otherSessionsCount === 1 ? "" : "s"}. Your current session will remain active.`}
        confirmLabel={`Revoke ${otherSessionsCount} session${otherSessionsCount === 1 ? "" : "s"}`}
        variant="danger"
        onConfirm={handleConfirmRevokeOthers}
        onClose={() => setShowRevokeOthersConfirm(false)}
      />
    </section>
  );
}
