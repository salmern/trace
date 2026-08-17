import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { StatusChip } from "../components/StatusChip";
import type { Investigation } from "../types";

const FILTERS = ["ALL", "RUNNING", "RESOLVED", "AWAITING_APPROVAL", "DENIED", "REMEDIATION_FAILED", "VERIFICATION_FAILED"];

export function Investigations() {
  const [items, setItems] = useState<Investigation[]>([]);
  const [filter, setFilter] = useState("ALL");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .investigations({ limit: 200 })
      .then((res) => !cancelled && setItems(res.investigations))
      .catch((e) => !cancelled && setError(String(e.message ?? e)));
    return () => {
      cancelled = true;
    };
  }, []);

  const visible = items.filter((i) => filter === "ALL" || i.status === filter || i.final_status === filter);

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Investigations</h1>
          <p className="page-sub">Every incident TRACE autonomously investigated</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="filters">
        {FILTERS.map((f) => (
          <button key={f} className={`filter-chip${filter === f ? " active" : ""}`} onClick={() => setFilter(f)}>
            {f.replace(/_/g, " ")}
          </button>
        ))}
      </div>

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Investigation</th>
                <th>Transaction</th>
                <th>Trigger</th>
                <th>Root cause</th>
                <th>Confidence</th>
                <th>Final status</th>
                <th>Started</th>
                <th>Duration</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((inv) => {
                const started = new Date(inv.started_at).getTime();
                const finished = inv.completed_at ? new Date(inv.completed_at).getTime() : Date.now();
                return (
                  <tr key={inv.investigation_id} className="clickable">
                    <td>
                      <Link to={`/investigations/${inv.investigation_id}`} className="mono">
                        {inv.investigation_id}
                      </Link>
                    </td>
                    <td className="mono">{inv.transaction_id}</td>
                    <td className="mono muted">{String(inv.trigger.event_type ?? "—")}</td>
                    <td>{inv.root_cause ?? "—"}</td>
                    <td className="mono">{inv.confidence ? `${(inv.confidence * 100).toFixed(0)}%` : "—"}</td>
                    <td>
                      <StatusChip status={inv.final_status ?? inv.status} />
                    </td>
                    <td className="mono muted">{new Date(inv.started_at).toLocaleTimeString()}</td>
                    <td className="mono muted">{(finished - started) / 1000 < 1 ? "<1s" : `${((finished - started) / 1000).toFixed(1)}s`}</td>
                  </tr>
                );
              })}
              {!visible.length && (
                <tr>
                  <td colSpan={8} className="empty">
                    No investigations match this filter.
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
