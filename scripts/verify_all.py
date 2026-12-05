"""End-to-end live verification script against a running CallSentry instance."""

import os
import sys
import time
import urllib.request
import json

BASE_URL = os.environ.get("CALLSENTRY_URL", "http://127.0.0.1:8000")
FRONTEND_URL = os.environ.get("CALLSENTRY_UI_URL", "http://127.0.0.1:3000")
API_KEY = os.environ.get("CALLSENTRY_API_KEY", "cs_dev_admin_key_change_me")


def get_json(url: str, auth: bool = True) -> dict:
    req = urllib.request.Request(url)
    if auth:
        req.add_header("X-API-Key", API_KEY)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    start = time.perf_counter()
    # Wait up to 60s for backend health
    for _ in range(30):
        try:
            h = get_json(f"{BASE_URL}/health", auth=False)
            if h.get("status") == "healthy":
                break
        except Exception:
            pass
        time.sleep(2)
    else:
        print("Backend failed to become healthy")
        return 1

    overview = get_json(f"{BASE_URL}/api/v1/analytics/overview")
    calls = get_json(f"{BASE_URL}/api/v1/calls")
    violations = get_json(f"{BASE_URL}/api/v1/violations")
    policies = get_json(f"{BASE_URL}/api/v1/policies")
    agents = get_json(f"{BASE_URL}/api/v1/analytics/agents")
    invariants = get_json(f"{BASE_URL}/api/v1/invariants/verify")
    sys_health = get_json(f"{BASE_URL}/api/v1/health")

    # Verify frontend serves HTML
    with urllib.request.urlopen(FRONTEND_URL, timeout=10) as ui_resp:
        html = ui_resp.read().decode("utf-8", errors="ignore")
        assert "<title>CallSentry" in html

    assert overview["calls_monitored"] >= 7
    assert overview["synthetic_demo_calls"] >= 7
    assert policies["total"] >= 12
    assert invariants["all_passed"] is True
    assert invariants["passed_count"] == 10

    elapsed = round(time.perf_counter() - start, 2)
    print(
        json.dumps(
            {
                "verification_status": "PASS",
                "verification_elapsed_s": elapsed,
                "calls_monitored": overview["calls_monitored"],
                "events_processed": overview["events_processed"],
                "violations_detected": overview["violations_detected"],
                "policies_loaded": policies["total"],
                "agents_tracked": len(agents["items"]),
                "invariants_passed": f"{invariants['passed_count']}/{invariants['total_invariants']}",
                "database": sys_health["database"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
