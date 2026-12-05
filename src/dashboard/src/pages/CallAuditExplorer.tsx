import { useEffect, useState } from "react";
import { RotateCcw, Search } from "lucide-react";
import { api } from "../api/client";
import type { CallAuditDetail, CallSummary } from "../types";
import { ComplianceBadge, EvalStatusBadge, SeverityBadge } from "../components/Badges";
import { ErrorBanner, LoadingState } from "../components/States";

export function CallAuditExplorer({
  selectedCallId,
  onSelectCallId,
  refreshKey,
}: {
  selectedCallId: string;
  onSelectCallId: (id: string) => void;
  refreshKey: number;
}) {
  const [recentCalls, setRecentCalls] = useState<CallSummary[]>([]);
  const [queryId, setQueryId] = useState(selectedCallId);
  const [detail, setDetail] = useState<CallAuditDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reprocessMsg, setReprocessMsg] = useState<string | null>(null);

  useEffect(() => {
    api.getCalls({ limit: "25" }).then((res) => {
      setRecentCalls(res.items);
      if (!selectedCallId && res.items.length > 0) {
        const firstId = res.items[0].call_id;
        setQueryId(firstId);
        onSelectCallId(firstId);
      }
    }).catch(() => {});
  }, [refreshKey]);

  const loadDetail = async (id: string) => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      setDetail(await api.getCallAudit(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to fetch call audit");
      setDetail(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (selectedCallId) {
      setQueryId(selectedCallId);
      void loadDetail(selectedCallId);
    }
  }, [selectedCallId, refreshKey]);

  const handleReprocess = async (eventId: string) => {
    setReprocessMsg(null);
    try {
      const res = await api.reprocessEvent(eventId);
      setReprocessMsg(
        `Queued idempotent reprocess for ${eventId} (count=${res.reprocess_count})`
      );
      setTimeout(() => void loadDetail(selectedCallId), 350);
    } catch (e) {
      setReprocessMsg(e instanceof Error ? e.message : "Reprocess failed");
    }
  };

  return (
    <div>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="controls-row" style={{ marginBottom: 0 }}>
          <select
            className="select"
            value={selectedCallId}
            onChange={(e) => onSelectCallId(e.target.value)}
          >
            <option value="">Select recent call...</option>
            {recentCalls.map((c) => (
              <option key={c.call_id} value={c.call_id}>
                {c.call_id} ({c.compliance_status})
              </option>
            ))}
          </select>
          <input
            className="input"
            style={{ flex: 1, minWidth: 220 }}
            value={queryId}
            onChange={(e) => setQueryId(e.target.value)}
            placeholder="Enter exact call_id..."
          />
          <button
            className="btn btn-primary"
            onClick={() => onSelectCallId(queryId.trim())}
          >
            <Search size={14} /> Inspect Call
          </button>
        </div>
        {reprocessMsg && (
          <div className="mono" style={{ fontSize: 12, color: "var(--accent)", marginTop: 10 }}>
            {reprocessMsg}
          </div>
        )}
      </div>

      {error && <ErrorBanner error={error} onRetry={() => loadDetail(selectedCallId)} />}
      {loading && <LoadingState />}

      {detail && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="card">
            <h2 className="card-title">
              <span className="mono">{detail.call.call_id}</span>
              <div style={{ display: "flex", gap: 8 }}>
                <ComplianceBadge status={detail.call.compliance_status} />
                <SeverityBadge severity={detail.call.risk_level} />
              </div>
            </h2>
            <div className="grid-kpis" style={{ marginBottom: 0 }}>
              <div>
                <div className="kpi-label">Agent / Profile</div>
                <div className="mono" style={{ marginTop: 4 }}>
                  {detail.call.agent_id}
                </div>
                <div className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  {detail.call.policy_profile}
                </div>
              </div>
              <div>
                <div className="kpi-label">Lifecycle State</div>
                <div className="mono" style={{ marginTop: 4 }}>
                  {detail.call.status} (v{detail.call.version})
                </div>
              </div>
              <div>
                <div className="kpi-label">Risk Score</div>
                <div className="mono" style={{ marginTop: 4, fontSize: 20 }}>
                  {detail.call.risk_score} / 100
                </div>
              </div>
              <div>
                <div className="kpi-label">Events / Violations</div>
                <div className="mono" style={{ marginTop: 4, fontSize: 20 }}>
                  {detail.call.event_count} / {detail.call.violation_count}
                </div>
              </div>
            </div>
          </div>

          <div className="card">
            <h2 className="card-title">Events & Masked Transcripts</h2>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Seq</th>
                    <th>Event ID & Type</th>
                    <th>Speaker</th>
                    <th>Masked Transcript</th>
                    <th>Outcome & Latency</th>
                    <th>Reprocess</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.events.map((ev) => (
                    <tr key={ev.event_id}>
                      <td className="mono">
                        #{ev.sequence_no}
                        {ev.out_of_order && (
                          <div className="badge badge-medium" style={{ marginTop: 4 }}>
                            OUT_OF_ORDER
                          </div>
                        )}
                      </td>
                      <td>
                        <div className="mono">{ev.event_id}</div>
                        <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                          {ev.event_type} · {ev.processing_status}
                        </div>
                      </td>
                      <td className="mono">{ev.speaker}</td>
                      <td style={{ maxWidth: 340, fontSize: 12.5 }}>{ev.transcript_masked}</td>
                      <td style={{ maxWidth: 260, fontSize: 12 }}>
                        <div>{ev.outcome_summary || "-"}</div>
                        <div className="mono" style={{ color: "var(--text-muted)", marginTop: 3 }}>
                          {ev.processing_latency_ms ?? 0}ms · attempts={ev.job_attempts}
                        </div>
                      </td>
                      <td>
                        <button
                          className="btn"
                          style={{ padding: "4px 8px", fontSize: 11.5 }}
                          onClick={() => handleReprocess(ev.event_id)}
                        >
                          <RotateCcw size={12} /> Reprocess
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <h2 className="card-title">Violation Findings ({detail.violations.length})</h2>
              {detail.violations.length === 0 ? (
                <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
                  No compliance violations detected on this call.
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {detail.violations.map((v) => (
                    <div
                      key={v.violation_uid}
                      style={{
                        padding: 12,
                        borderRadius: 8,
                        background: "var(--bg-elevated)",
                        border: "1px solid var(--border-subtle)",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                        <span className="mono" style={{ fontWeight: 600 }}>
                          {v.rule_id} · {v.category}
                        </span>
                        <div style={{ display: "flex", gap: 6 }}>
                          <SeverityBadge severity={v.severity} />
                          <EvalStatusBadge status={v.evaluation_status} />
                        </div>
                      </div>
                      <div style={{ fontSize: 12.5, marginTop: 6 }}>{v.evidence}</div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 4 }}>
                        Source event: {v.event_id} · Ref: {v.policy_reference}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="card">
              <h2 className="card-title">FSM State Transitions & Audit Log</h2>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {detail.state_transitions.map((t, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: 10,
                      borderRadius: 7,
                      background: "var(--bg-elevated)",
                      fontSize: 12,
                    }}
                  >
                    <div className="mono">
                      {t.from_status} → <strong>{t.to_status}</strong>
                    </div>
                    <div style={{ color: "var(--text-secondary)", marginTop: 2 }}>
                      {t.reason}
                    </div>
                  </div>
                ))}
                {detail.audit_timeline.map((a) => (
                  <div
                    key={a.audit_uid}
                    style={{
                      padding: 8,
                      borderBottom: "1px solid var(--border-subtle)",
                      fontSize: 12,
                    }}
                  >
                    <span className="mono" style={{ color: "var(--accent)" }}>
                      {a.action}
                    </span>{" "}
                    · event <span className="mono">{a.event_id}</span> · by{" "}
                    <span className="mono">{a.actor}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
