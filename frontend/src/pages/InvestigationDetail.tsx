import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { StatusChip } from "../components/StatusChip";
import { Timeline } from "../components/Timeline";
import type { InvestigationDetail as Detail } from "../types";

const RUNNING = new Set(["RUNNING", "INVESTIGATING", "REMEDIATING"]);

export function InvestigationDetail() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);

  const load = () => {
    if (!id) return;
    api
      .investigation(id)
      .then(setData)
      .catch((e) => setError(String(e.message ?? e)));
  };

  useEffect(() => {
    load();
    const running = () => data && RUNNING.has(data.investigation.status);
    const t = setInterval(() => {
      if (running()) load();
    }, 2000);
    return () => clearInterval(t);
  }, [id]);

  const approve = async () => {
    if (!data?.incident) return;
    setApproving(true);
    try {
      await api.approve(data.incident.incident_id, "Approved from dashboard");
      load();
    } catch (e) {
      setError(String((e as Error).message ?? e));
    } finally {
      setApproving(false);
    }
  };

  if (error && !data) return <div className="error-banner">{error}</div>;
  if (!data) return <div className="empty">Loading investigation…</div>;

  const { investigation: inv, incident, actions, transaction, audit } = data;
  const isRunning = RUNNING.has(inv.status);
  const awaitingApproval = incident?.status === "AWAITING_APPROVAL";
  const policyChecks = (inv.policy_decision ? [] : []) as { name: string; passed: boolean; detail: string }[];
  // find SAFETY_POLICY_EVALUATED timeline entry with checks
  const policyEntry = [...inv.timeline].reverse().find((t) => t.code === "SAFETY_POLICY_EVALUATED");
  const checks = (policyEntry?.detail?.checks as { name: string; passed: boolean; detail: string }[] | undefined) ?? policyChecks;

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">
            <span className="mono">{inv.investigation_id}</span>
          </h1>
          <p className="page-sub">
            Transaction <Link to={`/transactions/${inv.transaction_id}`} className="mono">{inv.transaction_id}</Link>
            {" · "}Incident <span className="mono">{inv.incident_id}</span>
            {" · "}Trigger <span className="mono">{String(inv.trigger.event_type ?? "—")}</span>
          </p>
        </div>
        <div className="badge-row">
          {isRunning && (
            <span className="badge-row">
              <span className="spinner" /> <span className="muted">investigating…</span>
            </span>
          )}
          <StatusChip status={inv.final_status ?? inv.status} />
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {awaitingApproval && (
        <div className="card" style={{ borderColor: "rgba(251,191,36,0.4)", marginBottom: 18 }}>
          <div className="card-title">
            <span>Human approval required</span>
            <span className="chip amber">AWAITING_APPROVAL</span>
          </div>
          <p style={{ marginTop: 0 }}>
            TRACE determined the root cause but the safety policy does not permit autonomous remediation for this
            incident. A human operator may review the evidence and approve the retry.
          </p>
          <button className="btn primary" onClick={approve} disabled={approving}>
            {approving ? <span className="spinner" /> : "✓"} Approve & execute settlement retry
          </button>
        </div>
      )}

      <div className="grid grid-2">
        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div className="card">
            <div className="card-title">
              <span>Investigation timeline</span>
              <span className="muted" style={{ textTransform: "none", letterSpacing: 0 }}>
                {inv.timeline.length} events
              </span>
            </div>
            <Timeline entries={inv.timeline} running={isRunning} />
          </div>

          <div className="card">
            <div className="card-title">Evidence (gathered by tools)</div>
            {inv.evidence.map((e) => (
              <div className="evidence-row" key={`${e.step}-${e.tool}`}>
                <div className="evidence-step">{e.step.replace("step-", "")}</div>
                <div>
                  <div className="evidence-tool">{e.tool}</div>
                  <div className="evidence-summary">{e.summary}</div>
                </div>
              </div>
            ))}
            {!inv.evidence.length && <div className="empty">No evidence recorded</div>}
          </div>

          {inv.report && (
            <div className="card">
              <div className="card-title">Investigation report</div>
              <pre className="report">{inv.report}</pre>
            </div>
          )}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div className="card">
            <div className="card-title">Root cause</div>
            <div className="kv">
              <dt>Root cause</dt>
              <dd>{inv.root_cause ?? "—"}</dd>
              <dt>Code</dt>
              <dd>{inv.root_cause_code ?? "—"}</dd>
              <dt>Confidence</dt>
              <dd>
                {inv.confidence ? `${(inv.confidence * 100).toFixed(0)}%` : "—"}
                <div className="confidence-bar">
                  <div className="confidence-fill" style={{ width: `${(inv.confidence ?? 0) * 100}%` }} />
                </div>
              </dd>
            </div>
            {inv.reasoning && <p className="muted" style={{ fontSize: 12.5, marginBottom: 0 }}>{inv.reasoning}</p>}
            {inv.supporting_evidence?.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <div className="card-title" style={{ marginBottom: 8 }}>Supporting evidence</div>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--muted)" }}>
                  {inv.supporting_evidence.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>Safety policy</span>
              <StatusChip status={inv.policy_decision ?? "PENDING"} />
            </div>
            {checks.length > 0 ? (
              <table>
                <tbody>
                  {checks.map((c) => (
                    <tr key={c.name}>
                      <td className="mono" style={{ paddingLeft: 0 }}>{c.name.replace(/_/g, " ")}</td>
                      <td style={{ textAlign: "right" }}>{c.passed ? "✓" : "✕"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="muted" style={{ fontSize: 13 }}>Policy evaluated at decision time (see audit trail).</div>
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>Remediation</span>
              {inv.executed_action && <StatusChip status={String(inv.executed_action.status ?? "PENDING")} />}
            </div>
            {inv.executed_action ? (
              <div className="kv">
                <dt>Action</dt>
                <dd>{String(inv.executed_action.action_type ?? "—")}</dd>
                <dt>Idempotency key</dt>
                <dd>{String(inv.executed_action.idempotency_key ?? "—")}</dd>
                <dt>Result</dt>
                <dd>{String((inv.executed_action.result as Record<string, unknown>)?.message ?? "—")}</dd>
              </div>
            ) : (
              <div className="muted" style={{ fontSize: 13 }}>
                {inv.policy_decision === "APPROVED" ? "No action executed." : "No action executed — policy did not approve autonomous remediation."}
              </div>
            )}
            {actions.length > 0 && (
              <div style={{ marginTop: 12 }}>
                {actions.map((a) => (
                  <div className="evidence-row" key={a.action_id} style={{ padding: "8px 0" }}>
                    <div className={`evidence-step`} style={{ color: a.status === "SUCCEEDED" ? "var(--success)" : a.status === "FAILED" ? "var(--danger)" : "var(--warn)" }}>
                      {a.status === "SUCCEEDED" ? "✓" : a.status === "FAILED" ? "✕" : "…"}
                    </div>
                    <div>
                      <div className="evidence-tool">{a.action_type} · {a.status}</div>
                      <div className="evidence-summary muted">
                        key: <span className="mono">{a.idempotency_key ?? "—"}</span>
                        {a.error ? ` · error: ${a.error}` : ""}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <div className="card-title">
              <span>Verification</span>
              {inv.verification && Object.keys(inv.verification).length > 0 && (
                <StatusChip status={inv.verification.consistent === true ? "PASSED" : inv.verification.consistent === false ? "FAILED" : "PENDING"} />
              )}
            </div>
            {inv.verification && Object.keys(inv.verification).length > 0 ? (
              <div className="kv">
                <dt>Settlement</dt>
                <dd>{String(inv.verification.settlement_status ?? "—")}</dd>
                <dt>Ledger</dt>
                <dd>{String(inv.verification.ledger_status ?? "—")}</dd>
                <dt>Consistent</dt>
                <dd>{String(inv.verification.consistent ?? "—")}</dd>
                <dt>Message</dt>
                <dd>{String(inv.verification.message ?? "—")}</dd>
              </div>
            ) : (
              <div className="muted" style={{ fontSize: 13 }}>Not yet verified.</div>
            )}
          </div>

          {transaction && (
            <div className="card">
              <div className="card-title">Transaction snapshot</div>
              <div className="kv">
                <dt>Amount</dt>
                <dd>
                  {transaction.amount.toFixed(2)} {transaction.currency}
                </dd>
                <dt>Payment</dt>
                <dd>{transaction.payment_status}</dd>
                <dt>Method</dt>
                <dd>{transaction.payment_method}</dd>
                <dt>Merchant</dt>
                <dd>{transaction.merchant_id}</dd>
              </div>
            </div>
          )}

          <div className="card">
            <div className="card-title">
              <span>Audit trail</span>
              <span className="muted" style={{ textTransform: "none", letterSpacing: 0 }}>{audit.length} entries</span>
            </div>
            <div className="table-wrap" style={{ maxHeight: 300, overflowY: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Action</th>
                    <th>Actor</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.map((a) => (
                    <tr key={a.audit_id}>
                      <td className="mono faint" style={{ whiteSpace: "nowrap" }}>{new Date(a.timestamp).toLocaleTimeString()}</td>
                      <td className="mono">{a.action}</td>
                      <td className="muted">{a.actor}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
