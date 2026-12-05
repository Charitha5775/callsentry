import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { OverviewMetrics } from "../types";
import { ErrorBanner, LoadingState, SyntheticDemoBanner } from "../components/States";

export function ExecutiveOverview({
  refreshKey,
  onSelectCallProfile,
}: {
  refreshKey: number;
  onSelectCallProfile?: (profile: string) => void;
}) {
  const [data, setData] = useState<OverviewMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.getOverview(true));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load overview metrics");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  if (loading && !data) return <LoadingState />;
  if (error && !data) return <ErrorBanner error={error} onRetry={load} />;
  if (!data) return null;

  const maxCat = Math.max(1, ...data.violations_by_category.map((c) => c.count));
  const totalRiskCalls = Math.max(
    1,
    Object.values(data.risk_distribution).reduce((a, b) => a + b, 0)
  );

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}
      <SyntheticDemoBanner count={data.synthetic_demo_calls} />

      <div className="grid-kpis">
        <div className="card">
          <div className="kpi-label">Calls Monitored</div>
          <div className="kpi-value">{data.calls_monitored}</div>
          <div className="kpi-sub">{data.compliant_calls} compliant calls</div>
        </div>
        <div className="card">
          <div className="kpi-label">Events Processed</div>
          <div className="kpi-value">
            {data.events_processed}
            <span style={{ fontSize: 15, color: "var(--text-muted)" }}>
              /{data.events_total}
            </span>
          </div>
          <div className="kpi-sub mono">
            P50 {data.latency_percentiles_ms.p50}ms · P95 {data.latency_percentiles_ms.p95}ms
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Violations Detected</div>
          <div className="kpi-value" style={{ color: "var(--amber)" }}>
            {data.violations_detected}
          </div>
          <div className="kpi-sub">
            Confirmed: {data.evaluation_breakdown.CONFIRMED || 0} · Suspected:{" "}
            {data.evaluation_breakdown.SUSPECTED || 0}
          </div>
        </div>
        <div className="card">
          <div className="kpi-label">Critical Incidents</div>
          <div className="kpi-value" style={{ color: "var(--crimson)" }}>
            {data.critical_incidents}
          </div>
          <div className="kpi-sub">{data.critical_violations} critical findings</div>
        </div>
        <div className="card">
          <div className="kpi-label">Compliance Rate</div>
          <div
            className="kpi-value"
            style={{
              color:
                data.compliance_percentage >= 80 ? "var(--emerald)" : "var(--amber)",
            }}
          >
            {data.compliance_percentage}%
          </div>
          <div className="kpi-sub">Based on persisted call records</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <h2 className="card-title">Risk Level Distribution</h2>
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {(["CRITICAL", "HIGH", "MEDIUM", "LOW"] as const).map((level) => {
              const count = data.risk_distribution[level] || 0;
              const pct = Math.round((count / totalRiskCalls) * 100);
              const color =
                level === "CRITICAL"
                  ? "var(--crimson)"
                  : level === "HIGH"
                  ? "var(--orange)"
                  : level === "MEDIUM"
                  ? "var(--amber)"
                  : "var(--emerald)";
              return (
                <div key={level}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      fontSize: 12.5,
                      marginBottom: 4,
                    }}
                  >
                    <span className="mono">{level}</span>
                    <span className="mono">
                      {count} ({pct}%)
                    </span>
                  </div>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{ width: `${pct}%`, background: color }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="card">
          <h2 className="card-title">Violations by Policy Category</h2>
          {data.violations_by_category.length === 0 ? (
            <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
              No violations recorded.
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {data.violations_by_category.map((item) => (
                <div key={item.category}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      fontSize: 12,
                      marginBottom: 4,
                    }}
                  >
                    <span className="mono">{item.category}</span>
                    <span className="mono">{item.count}</span>
                  </div>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{
                        width: `${Math.round((item.count / maxCat) * 100)}%`,
                        background: "var(--accent)",
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="card">
        <h2 className="card-title">Policy Profile Summary</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Policy Profile</th>
                <th>Calls Monitored</th>
                <th>Mean Heuristic Risk Score</th>
              </tr>
            </thead>
            <tbody>
              {data.profile_summary.map((row) => (
                <tr
                  key={row.policy_profile}
                  style={{ cursor: onSelectCallProfile ? "pointer" : "default" }}
                  onClick={() => onSelectCallProfile?.(row.policy_profile)}
                >
                  <td className="mono">{row.policy_profile}</td>
                  <td className="mono">{row.calls}</td>
                  <td className="mono">{row.avg_risk_score} / 100</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
