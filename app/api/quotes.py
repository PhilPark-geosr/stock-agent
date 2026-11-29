"""Authenticated personal quote reads. No AI analysis, order or notification calls."""
import re
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.deps import require_beta_access
from app.core.database import get_db
from app.domain.auth import UserAccount
from app.domain.models import WatchlistSubscription
from app.domain.quotes import QuoteView
from app.services.quotes import QuoteService, get_quote_service

router = APIRouter()


@router.get("/stocks/{symbol}/quote", response_model=QuoteView)
def current_quote(symbol: str, response: Response,
    account: UserAccount = Depends(require_beta_access), db: Session = Depends(get_db),
    service: QuoteService = Depends(get_quote_service)):
    response.headers["Cache-Control"] = "no-store"
    symbol = symbol.strip().upper()
    subscription = db.scalar(select(WatchlistSubscription).where(
        WatchlistSubscription.owner_id == account.id, WatchlistSubscription.symbol == symbol,
        WatchlistSubscription.ended_at.is_(None)))
    if subscription is None:
        raise HTTPException(403, "현재 관심종목만 조회할 수 있습니다.")
    if service.owner_id and account.id != service.owner_id:
        raise HTTPException(403, "현재가 조회는 설정된 개인 사용자만 이용할 수 있습니다.")
    if not re.fullmatch(r"[0-9]{6}\.(KS|KQ)", symbol):
        raise HTTPException(422, "현재가 조회는 국내 KRX 종목부터 지원합니다.")
    return service.get((account.id, subscription.id, symbol), symbol)
