import {
  Activity,
  AlertOctagon,
  BarChart3,
  Cpu,
  FileSearch,
  LayoutDashboard,
  RefreshCw,
  ShieldAlert,
  Sliders,
  Users,
} from "lucide-react";
import type { ReactNode } from "react";
import type { PageId } from "../types";

const NAV_ITEMS: Array<{ id: PageId; label: string; icon: ReactNode }> = [
  { id: "overview", label: "Executive Overview", icon: <LayoutDashboard size={16} /> },
  { id: "live", label: "Live Call Monitoring", icon: <Activity size={16} /> },
  { id: "violations", label: "Compliance Violations", icon: <ShieldAlert size={16} /> },
  { id: "audit", label: "Call Audit Explorer", icon: <FileSearch size={16} /> },
  { id: "agents", label: "Agent Performance", icon: <Users size={16} /> },
  { id: "policies", label: "Policy Registry", icon: <Sliders size={16} /> },
  { id: "risk", label: "Risk Analytics", icon: <BarChart3 size={16} /> },
  { id: "health", label: "System Health", icon: <Cpu size={16} /> },
];

export function Layout({
  activePage,
  onNavigate,
  onRefresh,
  lastUpdated,
  children,
}: {
  activePage: PageId;
  onNavigate: (page: PageId) => void;
  onRefresh: () => void;
  lastUpdated: string;
  children: ReactNode;
}) {
  const current = NAV_ITEMS.find((n) => n.id === activePage);
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">CS</div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 15, letterSpacing: "-0.01em" }}>
              CallSentry
            </div>
            <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
              AI Voice Safety & Invariants
            </div>
          </div>
        </div>
        <nav className="nav-list">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              className={`nav-item ${activePage === item.id ? "active" : ""}`}
              onClick={() => onNavigate(item.id)}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
        <div
          style={{
            marginTop: 16,
            padding: "10px 12px",
            borderTop: "1px solid var(--border-subtle)",
            fontSize: 11,
            color: "var(--text-muted)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6, color: "#6ee7b7" }}>
            <AlertOctagon size={13} />
            <span>Deterministic Guard Active</span>
          </div>
          <div className="mono" style={{ marginTop: 4 }}>
            Sync: {lastUpdated}
          </div>
        </div>
      </aside>
      <div className="main-area">
        <header className="topbar">
          <div>
            <h1 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
              {current?.label || "CallSentry"}
            </h1>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button className="btn" onClick={onRefresh}>
              <RefreshCw size={14} /> Refresh
            </button>
          </div>
        </header>
        <main className="content">{children}</main>
      </div>
    </div>
  );
}
