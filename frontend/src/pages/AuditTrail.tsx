import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { AuditEvent } from "../types";

export function AuditTrail() {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  useEffect(() => {
    api
      .audit({ limit: 300 })
      .then((res) => setEvents(res.audit_events))
      .catch((e) => setError(String(e.message ?? e)));
  }, []);

  const visible = useMemo(() => {
    if (!query.trim()) return events;
    const q = query.trim().toLowerCase();
    return events.filter(
      (e) =>
        e.action.toLowerCase().includes(q) ||
        (e.transaction_id ?? "").toLowerCase().includes(q) ||
        (e.investigation_id ?? "").toLowerCase().includes(q),
    );
  }, [events, query]);

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Audit trail</h1>
          <p className="page-sub">Every significant operation, recorded — nobody can act silently</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="filters">
        <input
          className="btn"
          style={{ minWidth: 260, textAlign: "left", fontFamily: "var(--mono)", fontSize: 12.5 }}
          placeholder="filter by action, transaction or investigation…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Time (UTC)</th>
                <th>Action</th>
                <th>Actor</th>
                <th>Transaction</th>
                <th>Investigation</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((e) => (
                <tr key={e.audit_id}>
                  <td className="mono faint" style={{ whiteSpace: "nowrap" }}>
                    {new Date(e.timestamp).toISOString().replace("T", " ").slice(0, 19)}
                  </td>
                  <td className="mono">{e.action}</td>
                  <td className="muted">{e.actor}</td>
                  <td className="mono">{e.transaction_id ?? "—"}</td>
                  <td className="mono">{e.investigation_id ?? "—"}</td>
                  <td className="muted" style={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {JSON.stringify(e.detail ?? {}).slice(0, 90)}
                  </td>
                </tr>
              ))}
              {!visible.length && (
                <tr>
                  <td colSpan={6} className="empty">
                    No audit events match.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}
