"""Authenticated watchlist chart queries, independent from paid AI analysis."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_beta_access
from app.application.charts import ChartService
from app.core.container import build_chart_service
from app.core.database import get_db
from app.domain.auth import UserAccount
from app.interfaces.market_data import MarketDataError
from app.schemas.charts import ChartInterval, ChartPeriod, ChartRead

router = APIRouter()


def get_chart_service(db: Session = Depends(get_db)) -> ChartService:
    return build_chart_service(db)


@router.get("/stocks/{symbol}/chart", response_model=ChartRead)
def get_watchlist_chart(
    symbol: str,
    period: ChartPeriod = "3mo",
    interval: ChartInterval = "1d",
    account: UserAccount = Depends(require_beta_access),
    service: ChartService = Depends(get_chart_service),
) -> ChartRead:
    try:
        return service.history(account.id, symbol, period=period, interval=interval)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except MarketDataError as exc:
        raise HTTPException(502, "차트 시세를 불러오지 못했습니다. 잠시 후 다시 시도하세요.") from exc
