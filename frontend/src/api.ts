import type {
  AuditEvent,
  DashboardSummary,
  Health,
  Investigation,
  InvestigationDetail,
  PublishResult,
  Transaction,
  TransactionDetail,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${BASE}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new Error(
      `Cannot reach the TRACE backend at ${BASE} — is uvicorn running on port 8080?`,
    );
  }
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body && body.detail) detail = body.detail;
    } catch {
      detail = `The TRACE backend returned ${resp.status} — check that uvicorn is running on port 8080`;
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

const qs = (params: Record<string, string | number | undefined>) =>
  new URLSearchParams(
    Object.fromEntries(
      Object.entries(params).filter(([, v]) => v !== undefined) as [string, string][],
    ),
  ).toString();

export const api = {
  health: () => request<Health>("/health"),

  publishEvent: (body: { event_type: string; transaction_id: string; source?: string }) =>
    request<PublishResult>("/events", { method: "POST", body: JSON.stringify(body) }),

  investigations: (opts?: { status?: string; limit?: number }) =>
    request<{ investigations: Investigation[] }>(`/investigations?${qs(opts ?? {})}`),

  investigation: (id: string) => request<InvestigationDetail>(`/investigations/${id}`),

  transactions: () => request<{ transactions: Transaction[] }>("/transactions"),

  transaction: (id: string) => request<TransactionDetail>(`/transactions/${id}`),

  audit: (opts?: { limit?: number; investigation_id?: string; transaction_id?: string }) =>
    request<{ audit_events: AuditEvent[] }>(`/audit?${qs(opts ?? {})}`),

  dashboard: () => request<DashboardSummary>("/dashboard/summary"),

  approve: (incidentId: string, note: string) =>
    request<{ status: string; final_status: string }>(`/approvals/${incidentId}/approve`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
};
