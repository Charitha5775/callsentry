export function SeverityBadge({ severity }: { severity: string }) {
  const s = severity.toUpperCase();
  const cls =
    s === "CRITICAL"
      ? "badge-critical"
      : s === "HIGH"
      ? "badge-high"
      : s === "MEDIUM"
      ? "badge-medium"
      : "badge-low";
  return <span className={`badge ${cls}`}>{s}</span>;
}

export function ComplianceBadge({ status }: { status: string }) {
  const s = status.toUpperCase();
  const cls =
    s === "CRITICAL_BREACH"
      ? "badge-critical"
      : s === "NON_COMPLIANT"
      ? "badge-high"
      : s === "WARNING"
      ? "badge-medium"
      : "badge-compliant";
  return <span className={`badge ${cls}`}>{s}</span>;
}

export function EvalStatusBadge({ status }: { status: string }) {
  const s = status.toUpperCase();
  const cls =
    s === "CONFIRMED"
      ? "badge-critical"
      : s === "SUSPECTED"
      ? "badge-medium"
      : "badge-neutral";
  return <span className={`badge ${cls}`}>{s}</span>;
}
