// Types mirroring the backend domain models (JSON serialization).

export interface TimelineEntry {
  timestamp: string;
  code: string;
  message: string;
  detail: Record<string, unknown>;
}

export interface EvidenceItem {
  step: string;
  tool: string;
  transaction_id: string;
  summary: string;
  data: Record<string, unknown>;
  captured_at: string;
}

export interface Investigation {
  investigation_id: string;
  incident_id: string;
  transaction_id: string;
  status: string;
  trigger: Record<string, unknown>;
  started_at: string;
  completed_at: string | null;
  timeline: TimelineEntry[];
  evidence: EvidenceItem[];
  root_cause: string | null;
  root_cause_code: string | null;
  confidence: number | null;
  reasoning: string | null;
  supporting_evidence: string[];
  recommended_action: string;
  policy_decision: string | null;
  executed_action: Record<string, unknown> | null;
  verification: Record<string, unknown>;
  final_status: string | null;
  report: string | null;
  error: string | null;
}

export interface Incident {
  incident_id: string;
  event_id: string;
  event_type: string;
  transaction_id: string;
  status: string;
  failure_reason: string | null;
  investigation_id: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface AuditEvent {
  audit_id: string;
  timestamp: string;
  actor: string;
  action: string;
  resource_type: string;
  resource_id: string;
  investigation_id: string | null;
  transaction_id: string | null;
  run_id: string | null;
  detail: Record<string, unknown>;
}

export interface Transaction {
  transaction_id: string;
  amount: number;
  currency: string;
  payment_status: string;
  payment_method: string;
  merchant_id: string;
  description: string;
  created_at: string;
  updated_at: string;
}

export interface Settlement {
  transaction_id: string;
  status: string;
  failure_reason: string | null;
  retry_count: number;
  retryable: boolean;
  idempotency_key: string | null;
  provider: string;
  last_attempt_at: string | null;
  last_error: string | null;
}

export interface LedgerEntry {
  transaction_id: string;
  status: string;
  captured_amount: number;
  currency: string;
  updated_at: string;
}

export interface WebhookEvent {
  transaction_id: string;
  event_name: string;
  status: string;
  attempts: number;
  last_delivered_at: string | null;
  last_error: string | null;
}

export interface PaymentLog {
  log_id: string;
  transaction_id: string;
  timestamp: string;
  level: string;
  source: string;
  message: string;
}

export interface Action {
  action_id: string;
  investigation_id: string;
  transaction_id: string;
  action_type: string;
  status: string;
  idempotency_key: string | null;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  created_at: string;
  completed_at: string | null;
  error: string | null;
}

export interface InvestigationDetail {
  investigation: Investigation;
  incident: Incident | null;
  actions: Action[];
  audit: AuditEvent[];
  transaction: Transaction | null;
}

export interface TransactionDetail {
  transaction: Transaction;
  ledger_entry: LedgerEntry | null;
  settlement: Settlement | null;
  webhook_events: WebhookEvent[];
  logs: PaymentLog[];
  incidents: Incident[];
}

export interface DashboardSummary {
  active_incidents: number;
  resolved_incidents: number;
  failed_incidents: number;
  denied_incidents: number;
  awaiting_approval: number;
  avg_resolution_seconds: number | null;
  autonomous_actions: number;
  human_approvals_required: number;
  events_processed: number;
  recent_investigations: Investigation[];
  runtime: { model_mode: string; storage: string; event_bus: string; gemini_model: string };
}

export interface Health {
  status: string;
  service: string;
  version: string;
  model_mode: string;
  gemini_model: string;
  storage: string;
  event_bus: string;
  timestamp: string;
}

export interface PublishResult {
  status: string;
  investigation_id?: string;
  incident_id?: string;
  message?: string;
}
