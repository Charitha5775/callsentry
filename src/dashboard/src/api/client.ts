import type {
  AgentPerformanceItem,
  CallAuditDetail,
  CallSummary,
  InvariantVerificationResponse,
  OverviewMetrics,
  PolicyHistoryItem,
  PolicyRuleItem,
  SystemHealthResponse,
  TrendBucket,
  ViolationItem,
} from "../types";

const DEFAULT_API_KEY =
  import.meta.env.VITE_CALLSENTRY_API_KEY || "cs_dev_admin_key_change_me";

let activeApiKey = DEFAULT_API_KEY;

export function setApiKey(key: string) {
  activeApiKey = key;
}

export function getApiKey(): string {
  return activeApiKey;
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers || {});
  headers.set("Content-Type", "application/json");
  if (activeApiKey) {
    headers.set("X-API-Key", activeApiKey);
  }
  const resp = await fetch(path, { ...options, headers });
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      msg = body?.error?.detail
        ? typeof body.error.detail === "string"
          ? body.error.detail
          : JSON.stringify(body.error.detail)
        : body?.detail || msg;
    } catch {
      // ignore non-json error body
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getOverview: (includeSynthetic = true) =>
    apiFetch<OverviewMetrics>(
      `/api/v1/analytics/overview?include_synthetic=${includeSynthetic}`
    ),
  getTrends: () =>
    apiFetch<{ items: TrendBucket[] }>("/api/v1/analytics/trends"),
  getAgents: () =>
    apiFetch<{ items: AgentPerformanceItem[] }>("/api/v1/analytics/agents"),
  getCalls: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "")
    ).toString();
    return apiFetch<{ total: number; items: CallSummary[] }>(
      `/api/v1/calls${qs ? `?${qs}` : ""}`
    );
  },
  getCallAudit: (callId: string) =>
    apiFetch<CallAuditDetail>(`/api/v1/calls/${encodeURIComponent(callId)}/audit`),
  getViolations: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== "")
    ).toString();
    return apiFetch<{ total: number; items: ViolationItem[] }>(
      `/api/v1/violations${qs ? `?${qs}` : ""}`
    );
  },
  getPolicies: (profile = "") =>
    apiFetch<{ total: number; items: PolicyRuleItem[] }>(
      `/api/v1/policies${profile ? `?policy_profile=${encodeURIComponent(profile)}` : ""}`
    ),
  createPolicy: (payload: Record<string, unknown>) =>
    apiFetch<{ rule_id: string; version: number }>("/api/v1/policies", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePolicy: (ruleId: string, payload: Record<string, unknown>) =>
    apiFetch<{ rule_id: string; version: number }>(
      `/api/v1/policies/${encodeURIComponent(ruleId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    ),
  getPolicyHistory: () =>
    apiFetch<{ total: number; items: PolicyHistoryItem[] }>(
      "/api/v1/policies/history"
    ),
  getSystemHealth: () => apiFetch<SystemHealthResponse>("/api/v1/health"),
  verifyInvariants: () =>
    apiFetch<InvariantVerificationResponse>("/api/v1/invariants/verify"),
  ingestEvent: (payload: Record<string, unknown>) =>
    apiFetch<{ status: string; event_id: string; call_id: string }>(
      "/api/v1/events",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  reprocessEvent: (eventId: string) =>
    apiFetch<{ status: string; reprocess_count: number }>(
      `/api/v1/events/${encodeURIComponent(eventId)}/reprocess`,
      { method: "POST" }
    ),
};
