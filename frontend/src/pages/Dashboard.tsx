import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { StatusChip } from "../components/StatusChip";
import { Toast } from "../components/Toast";
import type { DashboardSummary } from "../types";

function fmtDuration(seconds: number | null): string {
  if (seconds === null) return "—";
  if (seconds < 1) return "<1s";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  return `${(seconds / 60).toFixed(1)}m`;
}

export function Dashboard() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ kind: "ok" | "err"; message: string } | null>(null);
  const [triggering, setTriggering] = useState(false);

  const load = () => {
    api.dashboard().then(setData).catch((e) => setError(String(e.message ?? e)));
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  const triggerDemo = async () => {
    setTriggering(true);
    setToast(null);
    try {
      const res = await api.publishEvent({
        event_type: "payment.settlement_failed",
        transaction_id: "TX-847291",
        source: "web-ui",
      });
      if (res.status === "duplicate") {
        setToast({ kind: "err", message: "Event already processed for this transaction." });
      } else {
        setToast({
          kind: "ok",
          message: `Incident triggered — investigation ${res.investigation_id ?? ""} started.`,
        });
        setTimeout(load, 1500);
      }
    } catch (e) {
      setToast({ kind: "err", message: String((e as Error).message ?? e) });
    } finally {
      setTriggering(false);
    }
  };

  if (error && !data) {
    return <div className="error-banner">Failed to load dashboard: {error}</div>;
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Payment Operations Command</h1>
          <p className="page-sub">Autonomous incident investigation & remediation — live status</p>
        </div>
        <button className="btn primary" onClick={triggerDemo} disabled={triggering}>
          {triggering ? <span className="spinner" /> : "▸"} Trigger demo incident (TX-847291)
        </button>
      </div>

      {toast && <Toast kind={toast.kind} message={toast.message} onClose={() => setToast(null)} />}

      <div className="grid grid-stats" style={{ marginBottom: 22 }}>
        <div className="stat accent">
          <div className="stat-label">Active incidents</div>
          <div className="stat-value">{data?.active_incidents ?? "…"}</div>
        </div>
        <div className="stat success">
          <div className="stat-label">Resolved</div>
          <div className="stat-value">{data?.resolved_incidents ?? "…"}</div>
        </div>
        <div className="stat danger">
          <div className="stat-label">Failed</div>
          <div className="stat-value">{data?.failed_incidents ?? "…"}</div>
        </div>
        <div className="stat info">
          <div className="stat-label">Autonomous actions</div>
          <div className="stat-value">{data?.autonomous_actions ?? "…"}</div>
        </div>
        <div className="stat warn">
          <div className="stat-label">Awaiting approval</div>
          <div className="stat-value">{data?.awaiting_approval ?? "…"}</div>
        </div>
        <div className="stat">
          <div className="stat-label">Avg resolution</div>
          <div className="stat-value">
            {fmtDuration(data?.avg_resolution_seconds ?? null)}
            <small> / incident</small>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 22 }}>
        <div className="card-title">
          <span>Recent investigations</span>
          <Link to="/investigations" className="muted" style={{ textTransform: "none", letterSpacing: 0 }}>
            view all →
          </Link>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Investigation</th>
                <th>Transaction</th>
                <th>Root cause</th>
                <th>Policy</th>
                <th>Status</th>
                <th>Started</th>
              </tr>
            </thead>
            <tbody>
              {(data?.recent_investigations ?? []).map((inv) => (
                <tr key={inv.investigation_id} className="clickable" onClick={() => (window.location.href = `/investigations/${inv.investigation_id}`)}>
                  <td className="mono">{inv.investigation_id}</td>
                  <td className="mono">{inv.transaction_id}</td>
                  <td>{inv.root_cause ?? "—"}</td>
                  <td className="mono">{inv.policy_decision ?? "—"}</td>
                  <td>
                    <StatusChip status={inv.final_status ?? inv.status} />
                  </td>
                  <td className="mono muted">{new Date(inv.started_at).toLocaleTimeString()}</td>
                </tr>
              ))}
              {!data?.recent_investigations?.length && (
                <tr>
                  <td colSpan={6} className="empty">
                    No investigations yet — trigger the demo incident above.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-title">Runtime</div>
        <div className="kv">
          <dt>Agent framework</dt>
          <dd>Google ADK 2 (graph workflow)</dd>
          <dt>Model</dt>
          <dd>{data?.runtime.gemini_model ?? "…"}</dd>
          <dt>Model mode</dt>
          <dd>{data?.runtime.model_mode ?? "…"}</dd>
          <dt>State</dt>
          <dd>{data?.runtime.storage ?? "…"}</dd>
          <dt>Event bus</dt>
          <dd>{data?.runtime.event_bus ?? "…"}</dd>
        </div>
      </div>
    </>
  );
}
