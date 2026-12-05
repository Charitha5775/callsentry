import { AlertTriangle, RefreshCw } from "lucide-react";

export function LoadingState({ label = "Loading live telemetry..." }: { label?: string }) {
  return <div className="card loading-box">{label}</div>;
}

export function ErrorBanner({
  error,
  onRetry,
}: {
  error: string;
  onRetry?: () => void;
}) {
  return (
    <div className="error-box">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <AlertTriangle size={16} />
        <span>{error}</span>
      </div>
      {onRetry && (
        <button className="btn" onClick={onRetry}>
          <RefreshCw size={14} /> Retry
        </button>
      )}
    </div>
  );
}

export function SyntheticDemoBanner({ count }: { count: number }) {
  if (!count) return null;
  return (
    <div className="demo-banner">
      <div>
        <strong>Synthetic Demo Data Active:</strong> {count} clearly labeled synthetic
        evaluation call(s) (<span className="mono">is_synthetic_demo=true</span>) are loaded
        for compliance verification. Live ingested production calls appear alongside them.
      </div>
    </div>
  );
}
