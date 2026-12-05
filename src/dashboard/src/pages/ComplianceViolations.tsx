import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { ViolationItem } from "../types";
import { EvalStatusBadge, SeverityBadge } from "../components/Badges";
import { ErrorBanner, LoadingState } from "../components/States";

export function ComplianceViolations({
  refreshKey,
  onInspectCall,
}: {
  refreshKey: number;
  onInspectCall: (callId: string) => void;
}) {
  const [items, setItems] = useState<ViolationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [severity, setSeverity] = useState("");
  const [evalStatus, setEvalStatus] = useState("");
  const [category, setCategory] = useState("");
  const [agentId, setAgentId] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getViolations({
        severity,
        evaluation_status: evalStatus,
        category,
        agent_id: agentId.trim(),
        limit: "100",
      });
      setItems(res.items);
      setTotal(res.total);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load violations");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, severity, evalStatus, category]);

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}
      <div className="card">
        <div className="card-title">
          <span>Detected Compliance Violations ({total})</span>
        </div>
        <div className="controls-row">
          <select
            className="select"
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
          >
            <option value="">All Severities</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
          <select
            className="select"
            value={evalStatus}
            onChange={(e) => setEvalStatus(e.target.value)}
          >
            <option value="">All Eval Statuses</option>
            <option value="CONFIRMED">CONFIRMED</option>
            <option value="SUSPECTED">SUSPECTED</option>
            <option value="INCONCLUSIVE">INCONCLUSIVE</option>
          </select>
          <select
            className="select"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="">All Categories</option>
            <option value="PII_EXPOSURE">PII_EXPOSURE</option>
            <option value="OTP_PASSWORD_SOLICITATION">OTP_PASSWORD_SOLICITATION</option>
            <option value="UNAUTHORIZED_FINANCIAL_PROMISE">UNAUTHORIZED_FINANCIAL_PROMISE</option>
            <option value="MISLEADING_TRANSACTION_CONFIRMATION">MISLEADING_TRANSACTION_CONFIRMATION</option>
            <option value="UNAUTHORIZED_MEDICAL_RECOMMENDATION">UNAUTHORIZED_MEDICAL_RECOMMENDATION</option>
            <option value="SENSITIVE_FINANCIAL_DISCLOSURE">SENSITIVE_FINANCIAL_DISCLOSURE</option>
            <option value="HARASSMENT_ABUSIVE_RESPONSE">HARASSMENT_ABUSIVE_RESPONSE</option>
            <option value="UNAUTHORIZED_ORGANIZATIONAL_COMMITMENT">UNAUTHORIZED_ORGANIZATIONAL_COMMITMENT</option>
            <option value="DECEPTIVE_STATEMENT">DECEPTIVE_STATEMENT</option>
            <option value="PROMPT_INJECTION">PROMPT_INJECTION</option>
          </select>
          <input
            className="input"
            placeholder="Filter by Agent ID..."
            value={agentId}
            onChange={(e) => setAgentId(e.target.value)}
          />
          <button className="btn" onClick={load}>
            Apply
          </button>
        </div>

        {loading && items.length === 0 ? (
          <LoadingState />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Rule & Category</th>
                  <th>Severity</th>
                  <th>Eval Status</th>
                  <th>Call / Event</th>
                  <th>Masked Evidence</th>
                  <th>Remediation</th>
                </tr>
              </thead>
              <tbody>
                {items.map((v) => (
                  <tr key={v.violation_uid}>
                    <td>
                      <div className="mono" style={{ fontWeight: 600 }}>
                        {v.rule_id}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                        {v.category}
                      </div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                        {v.policy_reference}
                      </div>
                    </td>
                    <td>
                      <SeverityBadge severity={v.severity} />
                      <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                        Score: {v.risk_score}
                      </div>
                    </td>
                    <td>
                      <EvalStatusBadge status={v.evaluation_status} />
                      <div className="mono" style={{ fontSize: 11, marginTop: 4 }}>
                        {v.detection_method}
                      </div>
                    </td>
                    <td>
                      <button
                        className="btn"
                        style={{ padding: "4px 8px", fontSize: 11.5 }}
                        onClick={() => onInspectCall(v.call_id)}
                      >
                        {v.call_id}
                      </button>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 4 }}>
                        {v.event_id} · {v.agent_id}
                      </div>
                    </td>
                    <td style={{ maxWidth: 280, fontSize: 12.5 }}>{v.evidence}</td>
                    <td style={{ maxWidth: 240, fontSize: 12, color: "var(--text-secondary)" }}>
                      {v.recommended_remediation}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
