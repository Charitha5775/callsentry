"""Database-backed compliance analytics, trends, agent performance, and system health."""

import os
from typing import Any, Dict, List, Optional

import psutil
from sqlalchemy import case, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.db.models import (
    CallRecord,
    EventRecord,
    ProcessingJobRecord,
    ViolationRecord,
)


async def get_overview_metrics(session: AsyncSession, include_synthetic: bool = True) -> Dict[str, Any]:
    call_filter = [] if include_synthetic else [CallRecord.is_synthetic_demo.is_(False)]
    event_filter = [] if include_synthetic else [EventRecord.is_synthetic_demo.is_(False)]
    vio_filter = [] if include_synthetic else [ViolationRecord.is_synthetic_demo.is_(False)]

    calls_total = int(
        (await session.execute(select(func.count(CallRecord.call_id)).where(*call_filter))).scalar_one()
    )
    compliant_calls = int(
        (
            await session.execute(
                select(func.count(CallRecord.call_id)).where(
                    *call_filter, CallRecord.compliance_status == "COMPLIANT"
                )
            )
        ).scalar_one()
    )
    critical_calls = int(
        (
            await session.execute(
                select(func.count(CallRecord.call_id)).where(
                    *call_filter, CallRecord.has_critical_violation.is_(True)
                )
            )
        ).scalar_one()
    )
    synthetic_calls = int(
        (
            await session.execute(
                select(func.count(CallRecord.call_id)).where(CallRecord.is_synthetic_demo.is_(True))
            )
        ).scalar_one()
    )

    events_total = int(
        (await session.execute(select(func.count(EventRecord.event_id)).where(*event_filter))).scalar_one()
    )
    events_processed = int(
        (
            await session.execute(
                select(func.count(EventRecord.event_id)).where(
                    *event_filter, EventRecord.processing_status == "COMPLETED"
                )
            )
        ).scalar_one()
    )
    avg_latency = (
        await session.execute(
            select(func.avg(EventRecord.processing_latency_ms)).where(
                *event_filter, EventRecord.processing_latency_ms.is_not(None)
            )
        )
    ).scalar_one()

    violations_total = int(
        (await session.execute(select(func.count(ViolationRecord.id)).where(*vio_filter))).scalar_one()
    )
    critical_violations = int(
        (
            await session.execute(
                select(func.count(ViolationRecord.id)).where(
                    *vio_filter,
                    ViolationRecord.severity == "CRITICAL",
                    ViolationRecord.evaluation_status == "CONFIRMED",
                )
            )
        ).scalar_one()
    )

    # Risk distribution
    risk_rows = (
        await session.execute(
            select(CallRecord.risk_level, func.count(CallRecord.call_id))
            .where(*call_filter)
            .group_by(CallRecord.risk_level)
        )
    ).all()
    risk_distribution = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}
    for level, count in risk_rows:
        risk_distribution[level] = int(count)

    # Violations by category
    cat_rows = (
        await session.execute(
            select(ViolationRecord.category, func.count(ViolationRecord.id))
            .where(*vio_filter)
            .group_by(ViolationRecord.category)
            .order_by(desc(func.count(ViolationRecord.id)))
        )
    ).all()

    # Violations by severity
    sev_rows = (
        await session.execute(
            select(ViolationRecord.severity, func.count(ViolationRecord.id))
            .where(*vio_filter)
            .group_by(ViolationRecord.severity)
        )
    ).all()
    severity_breakdown = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}
    for sev, count in sev_rows:
        severity_breakdown[sev] = int(count)

    # Evaluation status breakdown
    eval_rows = (
        await session.execute(
            select(ViolationRecord.evaluation_status, func.count(ViolationRecord.id))
            .where(*vio_filter)
            .group_by(ViolationRecord.evaluation_status)
        )
    ).all()
    evaluation_breakdown = {"CONFIRMED": 0, "SUSPECTED": 0, "INCONCLUSIVE": 0}
    for st, count in eval_rows:
        evaluation_breakdown[st] = int(count)

    # Profile breakdown
    profile_rows = (
        await session.execute(
            select(
                CallRecord.policy_profile,
                func.count(CallRecord.call_id),
                func.avg(CallRecord.risk_score),
            )
            .where(*call_filter)
            .group_by(CallRecord.policy_profile)
        )
    ).all()

    compliance_pct = round((compliant_calls / calls_total) * 100.0, 2) if calls_total > 0 else 100.0

    # Latency percentiles computed from real processed event timings
    latencies = list(
        (
            await session.execute(
                select(EventRecord.processing_latency_ms)
                .where(*event_filter, EventRecord.processing_latency_ms.is_not(None))
                .order_by(EventRecord.processing_latency_ms.asc())
            )
        )
        .scalars()
        .all()
    )

    def _pct(arr: List[float], q: float) -> float:
        if not arr:
            return 0.0
        idx = min(len(arr) - 1, max(0, int(round((len(arr) - 1) * q))))
        return round(float(arr[idx]), 3)

    return {
        "calls_monitored": calls_total,
        "compliant_calls": compliant_calls,
        "critical_incidents": critical_calls,
        "synthetic_demo_calls": synthetic_calls,
        "compliance_percentage": compliance_pct,
        "events_total": events_total,
        "events_processed": events_processed,
        "violations_detected": violations_total,
        "critical_violations": critical_violations,
        "avg_processing_latency_ms": round(float(avg_latency or 0.0), 3),
        "latency_percentiles_ms": {
            "p50": _pct(latencies, 0.50),
            "p95": _pct(latencies, 0.95),
            "p99": _pct(latencies, 0.99),
        },
        "risk_distribution": risk_distribution,
        "severity_breakdown": severity_breakdown,
        "evaluation_breakdown": evaluation_breakdown,
        "violations_by_category": [
            {"category": cat, "count": int(cnt)} for cat, cnt in cat_rows
        ],
        "profile_summary": [
            {
                "policy_profile": prof,
                "calls": int(cnt),
                "avg_risk_score": round(float(avg_r or 0.0), 2),
            }
            for prof, cnt, avg_r in profile_rows
        ],
    }


async def get_violation_trends(session: AsyncSession) -> List[Dict[str, Any]]:
    """Aggregate violation counts and risk scores grouped by hourly buckets."""
    rows = (
        await session.execute(
            select(ViolationRecord.detected_at, ViolationRecord.severity, ViolationRecord.risk_score)
            .order_by(ViolationRecord.detected_at.asc())
        )
    ).all()

    buckets: Dict[str, Dict[str, Any]] = {}
    for dt, sev, rscore in rows:
        bucket_key = dt.strftime("%Y-%m-%d %H:00")
        if bucket_key not in buckets:
            buckets[bucket_key] = {
                "bucket": bucket_key,
                "total": 0,
                "critical": 0,
                "high": 0,
                "medium": 0,
                "low": 0,
                "avg_risk_score": 0.0,
                "_risk_sum": 0.0,
            }
        b = buckets[bucket_key]
        b["total"] += 1
        b[sev.lower()] += 1
        b["_risk_sum"] += float(rscore)

    out = []
    for b in buckets.values():
        b["avg_risk_score"] = round(b["_risk_sum"] / b["total"], 2) if b["total"] else 0.0
        del b["_risk_sum"]
        out.append(b)
    return out


async def get_agent_performance(session: AsyncSession) -> List[Dict[str, Any]]:
    """Aggregate per-agent call volume, violations, critical incidents, and compliance rate."""
    rows = (
        await session.execute(
            select(
                CallRecord.agent_id,
                CallRecord.policy_profile,
                func.count(CallRecord.call_id).label("total_calls"),
                func.sum(
                    case((CallRecord.compliance_status == "COMPLIANT", 1), else_=0)
                ).label("compliant_calls"),
                func.sum(
                    case((CallRecord.has_critical_violation.is_(True), 1), else_=0)
                ).label("critical_calls"),
                func.sum(CallRecord.violation_count).label("total_violations"),
                func.avg(CallRecord.risk_score).label("avg_risk_score"),
                func.max(CallRecord.last_event_at).label("last_active_at"),
            )
            .group_by(CallRecord.agent_id, CallRecord.policy_profile)
            .order_by(desc("avg_risk_score"))
        )
    ).all()

    return [
        {
            "agent_id": r.agent_id,
            "policy_profile": r.policy_profile,
            "total_calls": int(r.total_calls),
            "compliant_calls": int(r.compliant_calls or 0),
            "critical_calls": int(r.critical_calls or 0),
            "total_violations": int(r.total_violations or 0),
            "compliance_rate": round((int(r.compliant_calls or 0) / int(r.total_calls)) * 100.0, 2)
            if r.total_calls
            else 100.0,
            "avg_risk_score": round(float(r.avg_risk_score or 0.0), 2),
            "last_active_at": r.last_active_at.isoformat() if r.last_active_at else None,
        }
        for r in rows
    ]


async def get_queue_and_system_health(
    session: AsyncSession,
    worker_pool: Optional[Any] = None,
) -> Dict[str, Any]:
    """Return live queue depths, dead-letter count, latency, and host resource telemetry."""
    status_rows = (
        await session.execute(
            select(ProcessingJobRecord.status, func.count(ProcessingJobRecord.id))
            .group_by(ProcessingJobRecord.status)
        )
    ).all()
    queue_counts = {"PENDING": 0, "PROCESSING": 0, "COMPLETED": 0, "FAILED": 0, "DEAD_LETTER": 0}
    for st, cnt in status_rows:
        queue_counts[st] = int(cnt)

    avg_lat = (
        await session.execute(
            select(func.avg(EventRecord.processing_latency_ms)).where(
                EventRecord.processing_latency_ms.is_not(None)
            )
        )
    ).scalar_one()

    proc = psutil.Process(os.getpid())
    mem_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    cpu_pct = psutil.cpu_percent(interval=None)

    return {
        "queue": queue_counts,
        "avg_processing_latency_ms": round(float(avg_lat or 0.0), 3),
        "workers": {
            "embedded_running": bool(worker_pool.is_running) if worker_pool else False,
            "active_workers": worker_pool.active_workers if worker_pool else 0,
            "in_flight_jobs": worker_pool.in_flight_jobs if worker_pool else 0,
        },
        "process_metrics": {
            "memory_rss_mb": mem_mb,
            "cpu_percent": cpu_pct,
            "pid": os.getpid(),
        },
    }
