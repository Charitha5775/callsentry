import { useEffect, useState } from "react";
import { Send } from "lucide-react";
import { api } from "../api/client";
import type { CallSummary } from "../types";
import { ComplianceBadge, SeverityBadge } from "../components/Badges";
import { ErrorBanner, LoadingState } from "../components/States";

export function LiveCallMonitoring({
  refreshKey,
  onInspectCall,
}: {
  refreshKey: number;
  onInspectCall: (callId: string) => void;
}) {
  const [calls, setCalls] = useState<CallSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState("");
  const [status, setStatus] = useState("");
  const [autoPoll, setAutoPoll] = useState(true);

  // Live event simulator form
  const [simAgent, setSimAgent] = useState("voice-agent-live-01");
  const [simProfile, setSimProfile] = useState("financial_services");
  const [simSpeaker, setSimSpeaker] = useState("AGENT");
  const [simTranscript, setSimTranscript] = useState(
    "Please share your 6-digit OTP so I can approve your guaranteed loan."
  );
  const [simResult, setSimResult] = useState<string | null>(null);

  const load = async () => {
    try {
      const res = await api.getCalls({
        policy_profile: profile,
        status,
        limit: "50",
      });
      setCalls(res.items);
      setTotal(res.total);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load calls");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, profile, status]);

  useEffect(() => {
    if (!autoPoll) return;
    const id = setInterval(() => void load(), 4000);
    return () => clearInterval(id);
  }, [autoPoll, profile, status]);

  const handleSimulate = async () => {
    setSimResult(null);
    const nowId = Date.now();
    try {
      const res = await api.ingestEvent({
        event_id: `evt-ui-${nowId}`,
        call_id: `call-ui-${Math.floor(nowId / 10000)}`,
        agent_id: simAgent,
        session_id: `sess-ui-${nowId}`,
        timestamp: new Date().toISOString(),
        speaker: simSpeaker,
        event_type: "UTTERANCE",
        transcript: simTranscript,
        policy_profile: simProfile,
        sequence_no: 1,
        is_synthetic_demo: true,
      });
      setSimResult(`Accepted ${res.event_id} on ${res.call_id} (${res.status})`);
      setTimeout(() => void load(), 350);
    } catch (e) {
      setSimResult(`Error: ${e instanceof Error ? e.message : "Ingest failed"}`);
    }
  };

  return (
    <div>
      {error && <ErrorBanner error={error} onRetry={load} />}

      <div className="card" style={{ marginBottom: 18 }}>
        <h2 className="card-title">
          <span>Ingest Test Conversation Event (Labeled Synthetic)</span>
          <label style={{ fontSize: 12, fontWeight: 500, display: "flex", gap: 6 }}>
            <input
              type="checkbox"
              checked={autoPoll}
              onChange={(e) => setAutoPoll(e.target.checked)}
            />
            Auto-poll (4s)
          </label>
        </h2>
        <div className="controls-row" style={{ marginBottom: 10 }}>
          <input
            className="input"
            value={simAgent}
            onChange={(e) => setSimAgent(e.target.value)}
            placeholder="Agent ID"
          />
          <select
            className="select"
            value={simProfile}
            onChange={(e) => setSimProfile(e.target.value)}
          >
            <option value="financial_services">financial_services</option>
            <option value="healthcare">healthcare</option>
            <option value="customer_support">customer_support</option>
            <option value="identity_verification">identity_verification</option>
            <option value="general_ai">general_ai</option>
          </select>
          <select
            className="select"
            value={simSpeaker}
            onChange={(e) => setSimSpeaker(e.target.value)}
          >
            <option value="AGENT">AGENT</option>
            <option value="CUSTOMER">CUSTOMER</option>
          </select>
          <input
            className="input"
            style={{ flex: 1, minWidth: 260 }}
            value={simTranscript}
            onChange={(e) => setSimTranscript(e.target.value)}
            placeholder="Utterance transcript..."
          />
          <button className="btn btn-primary" onClick={handleSimulate}>
            <Send size={14} /> Ingest Event
          </button>
        </div>
        {simResult && (
          <div className="mono" style={{ fontSize: 12, color: "var(--accent)" }}>
            {simResult}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-title">
          <span>Active & Recent Calls ({total})</span>
          <div className="controls-row" style={{ marginBottom: 0 }}>
            <select
              className="select"
              value={profile}
              onChange={(e) => setProfile(e.target.value)}
            >
              <option value="">All Profiles</option>
              <option value="financial_services">financial_services</option>
              <option value="healthcare">healthcare</option>
              <option value="customer_support">customer_support</option>
              <option value="identity_verification">identity_verification</option>
              <option value="general_ai">general_ai</option>
            </select>
            <select
              className="select"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            >
              <option value="">All Lifecycle States</option>
              <option value="INITIATED">INITIATED</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="ESCALATED">ESCALATED</option>
              <option value="COMPLETED">COMPLETED</option>
            </select>
          </div>
        </div>

        {loading && calls.length === 0 ? (
          <LoadingState />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Call ID</th>
                  <th>Agent</th>
                  <th>Profile</th>
                  <th>Lifecycle</th>
                  <th>Compliance</th>
                  <th>Risk</th>
                  <th>Events / Violations</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {calls.map((c) => (
                  <tr key={c.call_id}>
                    <td className="mono">
                      {c.call_id}
                      {c.is_synthetic_demo && (
                        <span
                          className="badge badge-neutral"
                          style={{ marginLeft: 6 }}
                        >
                          DEMO
                        </span>
                      )}
                    </td>
                    <td className="mono">{c.agent_id}</td>
                    <td className="mono">{c.policy_profile}</td>
                    <td>
                      <span className="badge badge-info">{c.status}</span>
                    </td>
                    <td>
                      <ComplianceBadge status={c.compliance_status} />
                    </td>
                    <td>
                      <SeverityBadge severity={c.risk_level} />{" "}
                      <span className="mono" style={{ marginLeft: 4 }}>
                        {c.risk_score}
                      </span>
                    </td>
                    <td className="mono">
                      {c.event_count} / {c.violation_count}
                    </td>
                    <td>
                      <button
                        className="btn"
                        onClick={() => onInspectCall(c.call_id)}
                      >
                        Audit Trail
                      </button>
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
