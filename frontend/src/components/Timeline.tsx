import type { TimelineEntry } from "../types";

const ERROR_CODES = new Set([
  "REMEDIATION_FAILED",
  "VERIFICATION_FAILED",
  "EVENT_DUPLICATE",
  "INCIDENT_FAILED",
  "RUN_FAILED",
  "TOOL_ERROR",
]);

const RUNNING_CODES = new Set([
  "INVESTIGATION_STARTED",
  "TRANSACTION_RETRIEVED",
  "LEDGER_CHECKED",
  "SETTLEMENT_CHECKED",
  "WEBHOOK_CHECKED",
  "LOGS_ANALYZED",
  "EVIDENCE_CORRELATED",
  "ROOT_CAUSE_IDENTIFIED",
  "SAFETY_POLICY_EVALUATED",
  "REMEDIATION_STARTED",
  "VERIFICATION_STARTED",
]);

function detailText(detail: Record<string, unknown>): string {
  if (!detail || Object.keys(detail).length === 0) return "";
  const parts: string[] = [];
  for (const [k, v] of Object.entries(detail)) {
    if (k === "checks" && Array.isArray(v)) {
      const failed = (v as { name: string; passed: boolean }[]).filter((c) => !c.passed);
      if (failed.length) parts.push(`blocked by: ${failed.map((c) => c.name).join(", ")}`);
      continue;
    }
    if (k === "reasons" && Array.isArray(v)) {
      parts.push((v as string[]).join("; "));
      continue;
    }
    if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") {
      if (k === "message" || k === "root_cause" || k === "error") parts.push(String(v));
    }
  }
  return parts.join(" · ");
}

export function Timeline({ entries, running }: { entries: TimelineEntry[]; running: boolean }) {
  if (!entries.length) {
    return <div className="empty">No timeline events yet — an investigation is about to start…</div>;
  }
  // The last entry is "in progress" while the workflow is still running.
  const items = entries.map((e, i) => {
    const isLast = i === entries.length - 1 && running;
    const cls = ERROR_CODES.has(e.code) ? "error" : isLast ? "active" : RUNNING_CODES.has(e.code) ? "done" : "done";
    return (
      <li key={`${e.timestamp}-${e.code}`} className={cls}>
        <span className="node" />
        <div className="tl-time">{new Date(e.timestamp).toLocaleTimeString()}</div>
        <div className="tl-title">{e.message || e.code.replace(/_/g, " ")}</div>
        {detailText(e.detail) && <div className="tl-detail">{detailText(e.detail)}</div>}
      </li>
    );
  });
  return <ul className="timeline">{items}</ul>;
}
