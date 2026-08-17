const PALETTE: Record<string, string> = {
  SUCCESS: "green",
  RESOLVED: "green",
  PASSED: "green",
  CONSISTENT: "green",
  DELIVERED: "green",
  COMPLETED: "green",
  SUCCEEDED: "green",
  APPROVED: "green",
  FAILED: "red",
  REMEDIATION_FAILED: "red",
  VERIFICATION_FAILED: "red",
  DENIED: "red",
  ERROR: "red",
  INCONSISTENT: "red",
  AWAITING_APPROVAL: "amber",
  HUMAN_APPROVAL_REQUIRED: "amber",
  PENDING: "amber",
  WARN: "amber",
  RUNNING: "blue",
  INVESTIGATING: "blue",
  OPEN: "blue",
  REMEDIATING: "blue",
  PENDING_INVESTIGATION: "blue",
  IN_PROGRESS: "blue",
  CAPTURED: "purple",
  INFO: "blue",
  RELEASED: "purple",
};

export function chipClass(status: string): string {
  const tone = PALETTE[status] ?? "gray";
  return `chip ${tone}`;
}

export function StatusChip({ status }: { status: string }) {
  return <span className={chipClass(status)}>{status.replace(/_/g, " ")}</span>;
}
