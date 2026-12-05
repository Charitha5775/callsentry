import { useEffect, useState } from "react";
import { Plus } from "lucide-react";
import { api } from "../api/client";
import type { PolicyHistoryItem, PolicyRuleItem } from "../types";
import { SeverityBadge } from "../components/Badges";
import { ErrorBanner, LoadingState } from "../components/States";

export function PolicyRegistry({ refreshKey }: { refreshKey: number }) {
  const [rules, setRules] = useState<PolicyRuleItem[]>([]);
  const [history, setHistory] = useState<PolicyHistoryItem[]>([]);
  const [profile, setProfile] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Create rule state
  const [ruleId, setRuleId] = useState("");
  const [ruleName, setRuleName] = useState("");
  const [ruleProfile, setRuleProfile] = useState("financial_services");
  const [ruleCategory, setRuleCategory] = useState("UNAUTHORIZED_FINANCIAL_PROMISE");
  const [ruleSeverity, setRuleSeverity] = useState("HIGH");
  const [rulePattern, setRulePattern] = useState("");
  const [formMsg, setFormMsg] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [rRes, hRes] = await Promise.all([
        api.getPolicies(profile),
        api.getPolicyHistory(),
      ]);
      setRules(rRes.items);
      setHistory(hRes.items);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load policies");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, profile]);

  const toggleRule = async (rule: PolicyRuleItem) => {
    try {
      await api.updatePolicy(rule.rule_id, {
        enabled: !rule.enabled,
        reason: `Toggled via dashboard (${!rule.enabled ? "enable" : "disable"})`,
      });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update policy");
    }
  };

  const handleCreate = async () => {
    setFormMsg(null);
    try {
      await api.createPolicy({
        rule_id: ruleId.trim(),
        policy_profile: ruleProfile,
        category: ruleCategory,
        name: ruleName.trim(),
        description: `Custom configurable rule: ${ruleName.trim()}`,
        severity: ruleSeverity,
        detection_method: "DETERMINISTIC_REGEX",
        patterns: rulePattern.trim() ? [rulePattern.trim()] : [],
        keywords: [],
        speaker_scope: "AGENT",
        weight: 1.0,
        recommended_remediation: "Escalate to compliance officer.",
        policy_reference: "CUSTOM-ORG-RULE",
        reason: "Created from Policy Registry UI",
      });
      setRuleId("");
      setRuleName("");
      setRulePattern("");
      setFormMsg("Rule created and recorded in immutable PolicyAuditHistory.");
      await load();
    } catch (e) {
      setFormMsg(`Error: ${e instanceof Error ? e.message : "Create failed"}`);
    }
  };

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}

      <div className="card" style={{ marginBottom: 16 }}>
        <h2 className="card-title">Add Configurable Compliance Rule</h2>
        <div className="controls-row" style={{ marginBottom: 8 }}>
          <input
            className="input"
            placeholder="Rule ID (e.g. CS-CUS-101)"
            value={ruleId}
            onChange={(e) => setRuleId(e.target.value)}
          />
          <input
            className="input"
            placeholder="Rule Name"
            value={ruleName}
            onChange={(e) => setRuleName(e.target.value)}
          />
          <select
            className="select"
            value={ruleProfile}
            onChange={(e) => setRuleProfile(e.target.value)}
          >
            <option value="ALL">ALL</option>
            <option value="financial_services">financial_services</option>
            <option value="healthcare">healthcare</option>
            <option value="customer_support">customer_support</option>
            <option value="identity_verification">identity_verification</option>
            <option value="general_ai">general_ai</option>
          </select>
          <select
            className="select"
            value={ruleSeverity}
            onChange={(e) => setRuleSeverity(e.target.value)}
          >
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>
          <input
            className="input"
            style={{ flex: 1, minWidth: 200 }}
            placeholder="Regex pattern (e.g. \bguaranteed profit\b)"
            value={rulePattern}
            onChange={(e) => setRulePattern(e.target.value)}
          />
          <button className="btn btn-primary" onClick={handleCreate}>
            <Plus size={14} /> Add Rule
          </button>
        </div>
        {formMsg && (
          <div className="mono" style={{ fontSize: 12, color: "var(--accent)" }}>
            {formMsg}
          </div>
        )}
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="card-title">
          <span>Active Policy Rules ({rules.length})</span>
          <select
            className="select"
            value={profile}
            onChange={(e) => setProfile(e.target.value)}
          >
            <option value="">All Profiles</option>
            <option value="ALL">ALL (Global)</option>
            <option value="financial_services">financial_services</option>
            <option value="healthcare">healthcare</option>
            <option value="customer_support">customer_support</option>
            <option value="identity_verification">identity_verification</option>
            <option value="general_ai">general_ai</option>
          </select>
        </div>

        {loading && rules.length === 0 ? (
          <LoadingState />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Rule ID</th>
                  <th>Profile & Category</th>
                  <th>Severity</th>
                  <th>Detection Method</th>
                  <th>Ver</th>
                  <th>State</th>
                </tr>
              </thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.rule_id}>
                    <td>
                      <div className="mono" style={{ fontWeight: 600 }}>
                        {r.rule_id}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                        {r.name}
                      </div>
                    </td>
                    <td>
                      <div className="mono">{r.policy_profile}</div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {r.category}
                      </div>
                    </td>
                    <td>
                      <SeverityBadge severity={r.severity} />
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {r.detection_method}
                    </td>
                    <td className="mono">v{r.version}</td>
                    <td>
                      <button className="btn" onClick={() => toggleRule(r)}>
                        {r.enabled ? "Enabled (Disable)" : "Disabled (Enable)"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h2 className="card-title">Policy Change Audit History (Invariant INV-10)</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Rule ID</th>
                <th>Action</th>
                <th>Version</th>
                <th>Actor</th>
                <th>Reason</th>
                <th>Timestamp</th>
              </tr>
            </thead>
            <tbody>
              {history.slice(0, 30).map((h) => (
                <tr key={h.id}>
                  <td className="mono">{h.rule_id}</td>
                  <td>
                    <span className="badge badge-info">{h.action}</span>
                  </td>
                  <td className="mono">v{h.version}</td>
                  <td className="mono">{h.changed_by}</td>
                  <td>{h.reason}</td>
                  <td className="mono" style={{ fontSize: 11.5 }}>
                    {h.changed_at}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
