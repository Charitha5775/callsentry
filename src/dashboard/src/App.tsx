import { useState } from "react";
import { Layout } from "./components/Layout";
import { AgentPerformance } from "./pages/AgentPerformance";
import { CallAuditExplorer } from "./pages/CallAuditExplorer";
import { ComplianceViolations } from "./pages/ComplianceViolations";
import { ExecutiveOverview } from "./pages/ExecutiveOverview";
import { LiveCallMonitoring } from "./pages/LiveCallMonitoring";
import { PolicyRegistry } from "./pages/PolicyRegistry";
import { RiskAnalytics } from "./pages/RiskAnalytics";
import { SystemHealth } from "./pages/SystemHealth";
import type { PageId } from "./types";

export function App() {
  const [page, setPage] = useState<PageId>("overview");
  const [selectedCallId, setSelectedCallId] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [lastUpdated, setLastUpdated] = useState(
    new Date().toLocaleTimeString()
  );

  const handleRefresh = () => {
    setRefreshKey((k) => k + 1);
    setLastUpdated(new Date().toLocaleTimeString());
  };

  const inspectCall = (callId: string) => {
    setSelectedCallId(callId);
    setPage("audit");
  };

  return (
    <Layout
      activePage={page}
      onNavigate={setPage}
      onRefresh={handleRefresh}
      lastUpdated={lastUpdated}
    >
      {page === "overview" && (
        <ExecutiveOverview
          refreshKey={refreshKey}
          onSelectCallProfile={() => setPage("live")}
        />
      )}
      {page === "live" && (
        <LiveCallMonitoring
          refreshKey={refreshKey}
          onInspectCall={inspectCall}
        />
      )}
      {page === "violations" && (
        <ComplianceViolations
          refreshKey={refreshKey}
          onInspectCall={inspectCall}
        />
      )}
      {page === "audit" && (
        <CallAuditExplorer
          selectedCallId={selectedCallId}
          onSelectCallId={setSelectedCallId}
          refreshKey={refreshKey}
        />
      )}
      {page === "agents" && <AgentPerformance refreshKey={refreshKey} />}
      {page === "policies" && <PolicyRegistry refreshKey={refreshKey} />}
      {page === "risk" && <RiskAnalytics refreshKey={refreshKey} />}
      {page === "health" && <SystemHealth refreshKey={refreshKey} />}
    </Layout>
  );
}

export default App;
