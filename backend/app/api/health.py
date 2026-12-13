from fastapi import APIRouter, Response

from app.core.database import check_database_health

router = APIRouter(tags=["health"])


@router.get("/api/health")
async def health(response: Response):
    db_ok = await check_database_health()
    response.headers["Cache-Control"] = "no-store"
    if not db_ok:
        response.status_code = 503
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "intellideploy-api",
        "database": "ok" if db_ok else "unavailable",
    }
