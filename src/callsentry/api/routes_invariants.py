"""Live executable invariant verification routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.api.deps import get_db_session, require_read
from callsentry.invariants.verifier import verify_all_invariants
from callsentry.security.auth import Principal

router = APIRouter(prefix="/api/v1/invariants", tags=["invariants"])


@router.get("/verify")
async def verify_invariants_endpoint(
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    results = await verify_all_invariants(session)
    all_passed = all(r.passed for r in results)
    return {
        "all_passed": all_passed,
        "total_invariants": len(results),
        "passed_count": sum(1 for r in results if r.passed),
        "results": [
            {
                "invariant_id": r.invariant_id,
                "name": r.name,
                "passed": r.passed,
                "violation_count": r.violation_count,
                "details": r.details,
            }
            for r in results
        ],
    }
