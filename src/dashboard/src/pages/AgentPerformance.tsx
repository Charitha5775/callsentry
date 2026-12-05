import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { AgentPerformanceItem } from "../types";
import { ErrorBanner, LoadingState } from "../components/States";

export function AgentPerformance({ refreshKey }: { refreshKey: number }) {
  const [agents, setAgents] = useState<AgentPerformanceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getAgents();
      setAgents(res.items);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load agent performance");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  if (loading && agents.length === 0) return <LoadingState />;

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}
      <div className="card">
        <h2 className="card-title">Agent-Level Compliance & Risk Leaderboard</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Agent ID</th>
                <th>Policy Profile</th>
                <th>Total Calls</th>
                <th>Compliant</th>
                <th>Critical Calls</th>
                <th>Violations</th>
                <th>Compliance Rate</th>
                <th>Avg Risk Score</th>
              </tr>
            </thead>
            <tbody>
              {agents.map((a) => (
                <tr key={`${a.agent_id}-${a.policy_profile}`}>
                  <td className="mono">{a.agent_id}</td>
                  <td className="mono">{a.policy_profile}</td>
                  <td className="mono">{a.total_calls}</td>
                  <td className="mono">{a.compliant_calls}</td>
                  <td className="mono" style={{ color: a.critical_calls > 0 ? "var(--crimson)" : "inherit" }}>
                    {a.critical_calls}
                  </td>
                  <td className="mono">{a.total_violations}</td>
                  <td style={{ minWidth: 160 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 4 }}>
                      <span className="mono">{a.compliance_rate}%</span>
                    </div>
                    <div className="bar-track">
                      <div
                        className="bar-fill"
                        style={{
                          width: `${a.compliance_rate}%`,
                          background: a.compliance_rate >= 80 ? "var(--emerald)" : a.compliance_rate >= 50 ? "var(--amber)" : "var(--crimson)",
                        }}
                      />
                    </div>
                  </td>
                  <td className="mono">{a.avg_risk_score} / 100</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
