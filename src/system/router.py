from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from src import config
from src.database import get_db
from src.system.health import is_healthy
from src.system.version_manager import version_manager

router = APIRouter()


@router.get("/version")
async def get_version():
    """Get application version information."""
    return {
        **version_manager.get_version_info(),
        "managed_by_docker": config.IN_DOCKER,
    }


@router.get("/health")
def get_health(db: Session = Depends(get_db)):
    """Public: says only whether the app can work, never why not."""
    if is_healthy(db):
        return JSONResponse({"status": "ok"})
    return JSONResponse({"status": "error"}, status_code=503)
