import { useEffect, useState } from "react";
import { CheckCircle2, ShieldCheck, XCircle } from "lucide-react";
import { api } from "../api/client";
import type {
  InvariantVerificationResponse,
  OverviewMetrics,
  SystemHealthResponse,
} from "../types";
import { ErrorBanner, LoadingState } from "../components/States";

export function SystemHealth({ refreshKey }: { refreshKey: number }) {
  const [health, setHealth] = useState<SystemHealthResponse | null>(null);
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [invariants, setInvariants] = useState<InvariantVerificationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const [h, o, inv] = await Promise.all([
        api.getSystemHealth(),
        api.getOverview(true),
        api.verifyInvariants(),
      ]);
      setHealth(h);
      setOverview(o);
      setInvariants(inv);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load system health");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  if (loading && !health) return <LoadingState />;

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}

      {health && (
        <div className="grid-kpis">
          <div className="card">
            <div className="kpi-label">System & Database</div>
            <div className="kpi-value" style={{ color: "var(--emerald)", fontSize: 22 }}>
              {health.status.toUpperCase()}
            </div>
            <div className="kpi-sub mono">DB: {health.database}</div>
          </div>
          <div className="card">
            <div className="kpi-label">Worker Pool</div>
            <div className="kpi-value" style={{ fontSize: 22 }}>
              {health.workers.active_workers} active
            </div>
            <div className="kpi-sub mono">
              In-flight: {health.workers.in_flight_jobs} · PID {health.process_metrics.pid}
            </div>
          </div>
          <div className="card">
            <div className="kpi-label">Processing Latency</div>
            <div className="kpi-value" style={{ fontSize: 22 }}>
              {health.avg_processing_latency_ms} ms
            </div>
            <div className="kpi-sub mono">
              P95: {overview?.latency_percentiles_ms.p95 ?? 0}ms · P99:{" "}
              {overview?.latency_percentiles_ms.p99 ?? 0}ms
            </div>
          </div>
          <div className="card">
            <div className="kpi-label">Process Footprint</div>
            <div className="kpi-value" style={{ fontSize: 22 }}>
              {health.process_metrics.memory_rss_mb} MB
            </div>
            <div className="kpi-sub mono">
              CPU: {health.process_metrics.cpu_percent}%
            </div>
          </div>
        </div>
      )}

      {health && (
        <div className="card" style={{ marginBottom: 16 }}>
          <h2 className="card-title">Durable Processing Queue Depth</h2>
          <div className="grid-kpis" style={{ marginBottom: 0 }}>
            {(["PENDING", "PROCESSING", "COMPLETED", "FAILED", "DEAD_LETTER"] as const).map(
              (st) => (
                <div
                  key={st}
                  style={{
                    padding: 12,
                    borderRadius: 8,
                    background: "var(--bg-elevated)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <div className="kpi-label">{st}</div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 22,
                      fontWeight: 700,
                      marginTop: 4,
                      color:
                        st === "DEAD_LETTER" && (health.queue[st] || 0) > 0
                          ? "var(--crimson)"
                          : "var(--text-primary)",
                    }}
                  >
                    {health.queue[st] || 0}
                  </div>
                </div>
              )
            )}
          </div>
        </div>
      )}

      {invariants && (
        <div className="card">
          <div className="card-title">
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldCheck size={18} color="#10b981" />
              Executable Invariant Verification ({invariants.passed_count}/
              {invariants.total_invariants} Passing)
            </span>
            <button className="btn btn-primary" onClick={load}>
              Re-verify All Invariants
            </button>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Invariant</th>
                  <th>Status</th>
                  <th>Evidence / Telemetry</th>
                </tr>
              </thead>
              <tbody>
                {invariants.results.map((inv) => (
                  <tr key={inv.invariant_id}>
                    <td className="mono">{inv.invariant_id}</td>
                    <td>{inv.name}</td>
                    <td>
                      {inv.passed ? (
                        <span className="badge badge-compliant">
                          <CheckCircle2 size={12} /> PASS
                        </span>
                      ) : (
                        <span className="badge badge-critical">
                          <XCircle size={12} /> FAIL ({inv.violation_count})
                        </span>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                      {inv.details}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
