from fastapi import APIRouter

from app.core.database import check_database_health

router = APIRouter(tags=["health"])


@router.get("/api/health")
async def health():
    db_ok = await check_database_health()
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "intellideploy-api",
        "database": "ok" if db_ok else "unavailable",
    }
