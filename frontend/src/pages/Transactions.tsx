import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { StatusChip } from "../components/StatusChip";
import { Toast } from "../components/Toast";
import type { Settlement, Transaction as Tx, TransactionDetail } from "../types";

export function Transactions() {
  const [items, setItems] = useState<Tx[]>([]);
  const [settlements, setSettlements] = useState<Record<string, Settlement>>({});
  const [ledgers, setLedgers] = useState<Record<string, string>>({});
  const [detail, setDetail] = useState<TransactionDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ kind: "ok" | "err"; message: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    api
      .transactions()
      .then((res) => setItems(res.transactions))
      .catch((e) => setError(String(e.message ?? e)));
  }, []);

  useEffect(() => {
    items.forEach((t) => {
      api.transaction(t.transaction_id).then((d) => {
        setSettlements((prev) => ({ ...prev, [t.transaction_id]: d.settlement! }));
        setLedgers((prev) => ({ ...prev, [t.transaction_id]: d.ledger_entry?.status ?? "—" }));
      });
    });
  }, [items]);

  const openDetail = (txId: string) => {
    api.transaction(txId).then(setDetail).catch((e) => setError(String(e.message ?? e)));
  };

  const investigate = async (txId: string) => {
    setBusyId(txId);
    setToast(null);
    try {
      const res = await api.publishEvent({
        event_type: "payment.settlement_failed",
        transaction_id: txId,
        source: "web-ui",
      });
      if (res.status === "duplicate") {
        setToast({ kind: "err", message: `${txId}: an investigation for this incident is already running.` });
      } else {
        setToast({ kind: "ok", message: `${txId}: investigation ${res.investigation_id} started.` });
      }
    } catch (e) {
      setToast({ kind: "err", message: String((e as Error).message ?? e) });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Transactions</h1>
          <p className="page-sub">Simulated payment stack — payment, ledger, settlement, webhook</p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {toast && <Toast kind={toast.kind} message={toast.message} onClose={() => setToast(null)} />}

      <div className="card" style={{ marginBottom: 18 }}>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Transaction</th>
                <th>Amount</th>
                <th>Payment</th>
                <th>Ledger</th>
                <th>Settlement</th>
                <th>Webhook</th>
                <th>Retries</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map((t) => {
                const s = settlements[t.transaction_id];
                return (
                  <tr key={t.transaction_id} className="clickable" onClick={() => openDetail(t.transaction_id)}>
                    <td className="mono">{t.transaction_id}</td>
                    <td className="mono">
                      {t.amount.toFixed(2)} {t.currency}
                    </td>
                    <td>
                      <StatusChip status={t.payment_status} />
                    </td>
                    <td>{ledgers[t.transaction_id] && <StatusChip status={ledgers[t.transaction_id]} />}</td>
                    <td>{s && <StatusChip status={s.status} />}</td>
                    <td>{s && <StatusChip status={s.status === "SUCCESS" ? "DELIVERED" : "PENDING"} />}</td>
                    <td className="mono">{s?.retry_count ?? "—"}</td>
                    <td>
                      <button
                        className="btn sm primary"
                        disabled={busyId === t.transaction_id || s?.status === "SUCCESS"}
                        onClick={(e) => {
                          e.stopPropagation();
                          investigate(t.transaction_id);
                        }}
                      >
                        {busyId === t.transaction_id ? <span className="spinner" /> : "▸"} Investigate
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {detail && (
        <div className="card">
          <div className="card-title">
            <span>
              <span className="mono">{detail.transaction.transaction_id}</span> — full state
            </span>
            <button className="btn sm" onClick={() => setDetail(null)}>
              close
            </button>
          </div>
          <div className="grid grid-2">
            <div>
              <div className="kv" style={{ marginBottom: 14 }}>
                <dt>Amount</dt>
                <dd>
                  {detail.transaction.amount.toFixed(2)} {detail.transaction.currency}
                </dd>
                <dt>Payment status</dt>
                <dd>{detail.transaction.payment_status}</dd>
                <dt>Ledger</dt>
                <dd>{detail.ledger_entry?.status} ({detail.ledger_entry?.captured_amount} {detail.ledger_entry?.currency})</dd>
                <dt>Settlement</dt>
                <dd>{detail.settlement?.status} — {detail.settlement?.failure_reason ?? "ok"}</dd>
                <dt>Retryable</dt>
                <dd>{String(detail.settlement?.retryable)}</dd>
                <dt>Idempotency key</dt>
                <dd>{detail.settlement?.idempotency_key ?? "available"}</dd>
              </div>
            </div>
            <div>
              <div className="card-title" style={{ marginTop: 0 }}>Logs</div>
              {detail.logs.map((l) => (
                <div className="log-line" key={l.log_id}>
                  <span className={`lvl ${l.level}`}>{l.level}</span>
                  <span className="faint">{l.source}</span>
                  <span className="muted">{l.message}</span>
                </div>
              ))}
              {!detail.logs.length && <div className="empty">No logs</div>}
            </div>
          </div>
          {detail.incidents.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <div className="card-title">Incidents</div>
              {detail.incidents.map((inc) => (
                <div className="evidence-row" key={inc.incident_id}>
                  <div className="evidence-step">!</div>
                  <div>
                    <div className="evidence-tool">{inc.incident_id} · {inc.event_type}</div>
                    <div className="evidence-summary">
                      <StatusChip status={inc.status} />{" "}
                      {inc.investigation_id && (
                        <Link to={`/investigations/${inc.investigation_id}`}>view investigation →</Link>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </>
  );
}
