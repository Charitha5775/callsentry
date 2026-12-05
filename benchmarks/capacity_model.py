"""
Analytical Capacity & Scaling Model for CallSentry (THEORETICAL ESTIMATES ONLY).

Clearly separates mathematical capacity calculations for 100,000 daily calls (1x)
and 1,000,000 daily calls (10x) from empirical benchmark measurements.
"""

from dataclasses import asdict, dataclass


@dataclass
class CapacityProjection:
    scenario: str
    daily_calls: int
    avg_events_per_call: int
    daily_events: int
    avg_calls_per_sec: float
    avg_events_per_sec: float
    peak_multiplier: float
    peak_calls_per_sec: float
    peak_events_per_sec: float
    avg_bytes_per_event_row: int
    daily_storage_mb: float
    annual_storage_gb: float
    estimated_workers_needed_at_measured_eps: int


def compute_capacity_model(
    daily_calls: int = 100_000,
    avg_events_per_call: int = 12,
    peak_multiplier: float = 4.0,
    avg_bytes_per_event_row: int = 1400,
    measured_worker_events_per_sec: float = 250.0,
    scenario: str = "1x Official Target (100k calls/day)",
) -> CapacityProjection:
    daily_events = daily_calls * avg_events_per_call
    avg_cps = daily_calls / 86400.0
    avg_eps = daily_events / 86400.0
    peak_cps = avg_cps * peak_multiplier
    peak_eps = avg_eps * peak_multiplier
    daily_storage_mb = (daily_events * avg_bytes_per_event_row) / (1024 * 1024)
    annual_storage_gb = (daily_storage_mb * 365) / 1024.0
    # Add 2x headroom factor on top of peak_eps
    workers_needed = max(1, int((peak_eps * 2.0) / max(1.0, measured_worker_events_per_sec)) + 1)

    return CapacityProjection(
        scenario=scenario,
        daily_calls=daily_calls,
        avg_events_per_call=avg_events_per_call,
        daily_events=daily_events,
        avg_calls_per_sec=round(avg_cps, 3),
        avg_events_per_sec=round(avg_eps, 3),
        peak_multiplier=peak_multiplier,
        peak_calls_per_sec=round(peak_cps, 3),
        peak_events_per_sec=round(peak_eps, 3),
        avg_bytes_per_event_row=avg_bytes_per_event_row,
        daily_storage_mb=round(daily_storage_mb, 2),
        annual_storage_gb=round(annual_storage_gb, 2),
        estimated_workers_needed_at_measured_eps=workers_needed,
    )


if __name__ == "__main__":
    import json

    one_x = compute_capacity_model()
    ten_x = compute_capacity_model(
        daily_calls=1_000_000,
        scenario="10x Stress Projection (1M calls/day)",
    )
    print(json.dumps({"theoretical_1x": asdict(one_x), "theoretical_10x": asdict(ten_x)}, indent=2))
