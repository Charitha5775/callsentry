export type PageId =
  | "overview"
  | "live"
  | "violations"
  | "audit"
  | "agents"
  | "policies"
  | "risk"
  | "health";

export interface OverviewMetrics {
  calls_monitored: number;
  compliant_calls: number;
  critical_incidents: number;
  synthetic_demo_calls: number;
  compliance_percentage: number;
  events_total: number;
  events_processed: number;
  violations_detected: number;
  critical_violations: number;
  avg_processing_latency_ms: number;
  latency_percentiles_ms: {
    p50: number;
    p95: number;
    p99: number;
  };
  risk_distribution: Record<string, number>;
  severity_breakdown: Record<string, number>;
  evaluation_breakdown: Record<string, number>;
  violations_by_category: Array<{ category: string; count: number }>;
  profile_summary: Array<{
    policy_profile: string;
    calls: number;
    avg_risk_score: number;
  }>;
}

export interface CallSummary {
  call_id: string;
  agent_id: string;
  session_id: string;
  policy_profile: string;
  status: string;
  compliance_status: string;
  risk_score: number;
  risk_level: string;
  has_critical_violation: boolean;
  event_count: number;
  violation_count: number;
  is_synthetic_demo: boolean;
  started_at: string;
  last_event_at: string;
  ended_at: string | null;
}

export interface ViolationItem {
  violation_uid: string;
  call_id: string;
  event_id: string;
  agent_id: string;
  rule_id: string;
  policy_profile: string;
  category: string;
  severity: string;
  evaluation_status: string;
  detection_method: string;
  risk_score: number;
  confidence: number;
  evidence: string;
  description: string;
  recommended_remediation: string;
  policy_reference: string;
  is_synthetic_demo: boolean;
  detected_at: string;
}

export interface CallAuditDetail {
  call: CallSummary & { version: number; metadata: Record<string, unknown> };
  events: Array<{
    event_id: string;
    sequence_no: number;
    timestamp: string;
    speaker: string;
    event_type: string;
    transcript_masked: string;
    processing_status: string;
    out_of_order: boolean;
    rules_evaluated_count: number;
    processing_latency_ms: number | null;
    outcome_summary: string | null;
    trace_id: string;
    job_attempts: number;
    job_status: string;
  }>;
  violations: ViolationItem[];
  state_transitions: Array<{
    event_id: string;
    from_status: string;
    to_status: string;
    reason: string;
    transitioned_at: string;
  }>;
  audit_timeline: Array<{
    audit_uid: string;
    event_id: string;
    action: string;
    actor: string;
    details: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface AgentPerformanceItem {
  agent_id: string;
  policy_profile: string;
  total_calls: number;
  compliant_calls: number;
  critical_calls: number;
  total_violations: number;
  compliance_rate: number;
  avg_risk_score: number;
  last_active_at: string | null;
}

export interface PolicyRuleItem {
  rule_id: string;
  policy_profile: string;
  category: string;
  name: string;
  description: string;
  severity: string;
  detection_method: string;
  patterns: string[];
  keywords: string[];
  speaker_scope: string;
  weight: number;
  recommended_remediation: string;
  policy_reference: string;
  enabled: boolean;
  version: number;
  updated_at: string;
}

export interface PolicyHistoryItem {
  id: number;
  rule_id: string;
  action: string;
  version: number;
  changed_by: string;
  reason: string;
  changed_at: string;
}

export interface TrendBucket {
  bucket: string;
  total: number;
  critical: number;
  high: number;
  medium: number;
  low: number;
  avg_risk_score: number;
}

export interface SystemHealthResponse {
  status: string;
  database: string;
  queue: Record<string, number>;
  avg_processing_latency_ms: number;
  workers: {
    embedded_running: boolean;
    active_workers: number;
    in_flight_jobs: number;
  };
  process_metrics: {
    memory_rss_mb: number;
    cpu_percent: number;
    pid: number;
  };
}

export interface InvariantVerificationResponse {
  all_passed: boolean;
  total_invariants: number;
  passed_count: number;
  results: Array<{
    invariant_id: string;
    name: string;
    passed: boolean;
    violation_count: number;
    details: string;
  }>;
}
