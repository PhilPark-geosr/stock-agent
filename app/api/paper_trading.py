"""Pilot-only authenticated API. Normal deployments stay disabled by default."""
import os
from dataclasses import asdict
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy.orm import Session

from app.api.deps import require_beta_access, require_beta_mutation
from app.core.database import get_db
from app.application.paper_trading import PaperTrading, PaperConflict, PaperNotFound
from app.domain.paper_trading import encode
from app.integrations.paper_prices import market_open


def enabled(response: Response):
    response.headers['Cache-Control'] = 'no-store'
    if os.getenv('PAPER_TRADING_ENABLED', 'false').lower() != 'true':
        raise HTTPException(503, detail={'code': 'pilot_disabled'})


router = APIRouter(prefix='/paper', dependencies=[Depends(enabled)])


def get_paper_service(request: Request, db: Session = Depends(get_db)):
    return PaperTrading(db, request.app.state.paper_prices.reader, market_open)


class StartRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    initial_cash: str = Field(min_length=1, max_length=24, pattern=r'^[1-9][0-9]*$')
    previous_id: UUID | None = None


class TradeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    side: Literal['buy', 'sell']
    symbol: str = Field(min_length=1, max_length=24, pattern=r'^[A-Z0-9.]+$')
    quantity: StrictInt = Field(gt=0, le=2_147_483_647)
    reason: str | None = Field(default=None, max_length=2000)


def invoke(call):
    try: return call()
    except PaperNotFound: raise HTTPException(404, detail={'code': 'practice_not_found'}) from None
    except PaperConflict as exc: raise HTTPException(409, detail={'code': str(exc)}) from None
    except ValueError: raise HTTPException(422, detail={'code': 'invalid_input'}) from None


@router.get('/practices')
def practices(account=Depends(require_beta_access), service=Depends(get_paper_service)):
    return service.list_practices(account.id)


@router.post('/practices')
def start(payload: StartRequest, account=Depends(require_beta_mutation), service=Depends(get_paper_service)):
    return invoke(lambda: service.start(account.id, str(payload.request_id), payload.initial_cash,
        str(payload.previous_id) if payload.previous_id else None))


@router.get('/practices/{practice_id}')
def detail(practice_id: UUID, response: Response, account=Depends(require_beta_access), service=Depends(get_paper_service)):
    response.headers['Cache-Control'] = 'no-store'
    return invoke(lambda: service.detail(account.id, str(practice_id)))


@router.post('/practices/{practice_id}/executions')
def trade(practice_id: UUID, payload: TradeRequest, account=Depends(require_beta_mutation), service=Depends(get_paper_service)):
    return invoke(lambda: service.trade(account.id, str(practice_id), str(payload.request_id), payload.side,
        payload.symbol, payload.quantity, payload.reason))


@router.get('/candidates')
def candidates(account=Depends(require_beta_access), service=Depends(get_paper_service)):
    return service.candidates(account.id)


@router.get('/quotes/{symbol}')
def quote(symbol: str, request: Request, account=Depends(require_beta_access), service=Depends(get_paper_service)):
    allowed = {r['symbol'] for r in service.candidates(account.id) if r['buyable']}
    for p in service.list_practices(account.id):
        if p['status'] == 'active':
            row = service._record(account.id, p['id'])
            allowed.update(h['symbol'] for h in row.data['assets']['holdings'])
    if symbol not in allowed: raise HTTPException(404, detail={'code': 'ineligible_symbol'})
    result, reference = service.reader.inspect_price(symbol)
    value = result.value
    return {'ok': result.error is None, 'error': result.error,
        'mode': request.app.state.paper_prices.mode, 'quote': encode(asdict(value)) if value else None,
        'reference': encode(asdict(reference)) if reference else None}


@router.get('/requests/{request_id}')
def receipt(request_id: UUID, account=Depends(require_beta_access), service=Depends(get_paper_service)):
    return service.request_result(account.id, str(request_id))
