import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { OverviewMetrics, TrendBucket } from "../types";
import { ErrorBanner, LoadingState } from "../components/States";

export function RiskAnalytics({ refreshKey }: { refreshKey: number }) {
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [trends, setTrends] = useState<TrendBucket[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [o, t] = await Promise.all([api.getOverview(true), api.getTrends()]);
      setOverview(o);
      setTrends(t.items);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load risk analytics");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  if (loading && !overview) return <LoadingState />;

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}

      <div className="card" style={{ marginBottom: 16 }}>
        <h2 className="card-title">Documented Risk Aggregation Formula (v1.0)</h2>
        <div style={{ fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.6 }}>
          <div>
            <strong>Formula:</strong>{" "}
            <span className="mono">
              effective_i = risk_score_i * status_multiplier (CONFIRMED=1.0, SUSPECTED=0.6, INCONCLUSIVE=0.2)
            </span>
            ;{" "}
            <span className="mono">
              call_risk = min(100.0, max(effective) + 0.25 * sum(remaining effective))
            </span>
          </div>
          <div style={{ marginTop: 6, color: "#fcd34d" }}>
            <strong>Calibration Notice:</strong> Numeric scores (0–100) represent a deterministic
            operational triage index derived from policy severity weights, not a statistically
            calibrated probability of regulatory loss.
          </div>
        </div>
      </div>

      {overview && (
        <div className="grid-2">
          <div className="card">
            <h2 className="card-title">Findings by Evaluation Status</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {(["CONFIRMED", "SUSPECTED", "INCONCLUSIVE"] as const).map((st) => (
                <div
                  key={st}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    padding: "8px 12px",
                    background: "var(--bg-elevated)",
                    borderRadius: 6,
                  }}
                >
                  <span className="mono">{st}</span>
                  <span className="mono">{overview.evaluation_breakdown[st] || 0}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="card">
            <h2 className="card-title">Severity Breakdown</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {(["CRITICAL", "HIGH", "MEDIUM", "LOW"] as const).map((sev) => (
                <div
                  key={sev}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    padding: "8px 12px",
                    background: "var(--bg-elevated)",
                    borderRadius: 6,
                  }}
                >
                  <span className="mono">{sev}</span>
                  <span className="mono">{overview.severity_breakdown[sev] || 0}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <h2 className="card-title">Violation Trends (Hourly Buckets)</h2>
        {trends.length === 0 ? (
          <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
            No violation trend buckets recorded yet.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Time Bucket</th>
                  <th>Total</th>
                  <th>Critical</th>
                  <th>High</th>
                  <th>Medium</th>
                  <th>Low</th>
                  <th>Avg Risk</th>
                </tr>
              </thead>
              <tbody>
                {trends.map((b) => (
                  <tr key={b.bucket}>
                    <td className="mono">{b.bucket}</td>
                    <td className="mono">{b.total}</td>
                    <td className="mono" style={{ color: "var(--crimson)" }}>{b.critical}</td>
                    <td className="mono" style={{ color: "var(--orange)" }}>{b.high}</td>
                    <td className="mono" style={{ color: "var(--amber)" }}>{b.medium}</td>
                    <td className="mono">{b.low}</td>
                    <td className="mono">{b.avg_risk_score}</td>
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
