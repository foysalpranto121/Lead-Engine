from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require
from app.db.models import User
from app.db.session import get_db
from app.services import insights

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("/overview")
async def overview(user: User = Depends(require("insights.read")), db: AsyncSession = Depends(get_db)):
    """The Command Center: KPIs, stages, a 30-day trend, sources, types and recent activity."""
    return await insights.overview(db, user)
