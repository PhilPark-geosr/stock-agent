from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.domain.paper_trading import Assets, InvestmentPractice, Outcome, Portfolio, Purchase, Quote, Sale
from app.integrations.paper_prices import FreshPriceReader, KisFeed, market_open
from app.application.paper_trading import PaperTrading, PaperConflict
from app.domain.paper_records import PracticeRecord, PaperRequestRecord
from app.domain.models import UserAccountRecord, WatchlistSubscription
from app.domain.catalog import SecurityRecord
from app.domain.auth import UserAccount, LoginIdentity
from app.core.database import Base, get_db
from app.api.deps import get_current_account
from app.api.paper_trading import get_paper_service
from app.main import create_app

NOW = datetime(2026, 11, 16, 3, 0, tzinfo=timezone.utc)
SYMBOL = '005930.KS'


class Prices:
    def __init__(self): self.price, self.age, self.fail, self.halted = D(50000), 0, False, False
    def read(self, symbol):
        if self.fail: raise RuntimeError('unavailable')
        return Quote(self.price, NOW - timedelta(seconds=self.age), 'TEST', self.halted)


@pytest.fixture
def prices(): return Prices()


def reader(prices): return FreshPriceReader(prices, clock=lambda: NOW)


def test_full_accounting_and_restore(prices):
    practice = InvestmentPractice(D(2000000), clock=lambda: NOW)
    buy, sell = Purchase(reader(prices)), Sale(reader(prices))
    assert not buy.buy(practice, SYMBOL, 10, 'first').error
    prices.price = D(60000)
    assert not buy.buy(practice, SYMBOL, 10).error
    prices.price = D(70000)
    assert not sell.sell(practice, SYMBOL, 5).error
    view = practice.asset_view()
    assert (view.cash, view.holdings[0].quantity, view.holdings[0].cost_basis, view.realized_pnl) == (D(1250000), 15, D(825000), D(75000))
    valuation = Portfolio(reader(prices)).get_view(practice.assets)
    assert D(valuation['total_assets']) == D(2300000)
    assert D(valuation['unrealized_pnl']) == D(225000)
    assert InvestmentPractice.restore(practice.to_state()).asset_view() == view
    assert practice.to_state()['initial_cash'] == '2000000'
    assert len(practice.to_state()['executions']) == 3


@pytest.mark.parametrize('failure', ['cash', 'quantity', 'price', 'stale', 'ended'])
def test_failures_do_not_change_assets_or_success_history(prices, failure):
    p = InvestmentPractice(D(50000), clock=lambda: NOW)
    if failure == 'price': prices.fail = True
    if failure == 'stale': prices.age = 61
    if failure == 'ended': p.finish(Portfolio(reader(prices)).get_view(p.assets))
    before = p.to_state()
    result = Sale(reader(prices)).sell(p, SYMBOL, 1) if failure == 'quantity' else Purchase(reader(prices)).buy(p, SYMBOL, 2)
    assert result.error
    assert p.to_state() == before


@pytest.mark.parametrize('age,valid', [(0, True), (60, True), (61, False), (-1, False)])
def test_freshness_uses_price_time(prices, age, valid):
    prices.age = age
    assert (reader(prices).get_price(SYMBOL).error is None) is valid


def test_partial_all_empty_and_full_sale(prices):
    class Partial:
        def get_price(self, symbol):
            return reader(prices).get_price(symbol) if symbol == SYMBOL else Outcome(error='price_unavailable')
    p = InvestmentPractice(D(1000000), clock=lambda: NOW)
    p.buy(SYMBOL, 2, prices.read(SYMBOL))
    p.buy('000660.KS', 2, prices.read(SYMBOL))
    partial = Portfolio(Partial()).get_view(p.assets)
    assert not partial['totals_available']
    assert all(partial[k] is None for k in ['total_assets', 'holdings_value', 'unrealized_pnl'])
    assert partial['positions'][0]['market_value'] and partial['positions'][1]['failure']
    prices.fail = True
    assert all(x['failure'] for x in Portfolio(reader(prices)).get_view(p.assets)['positions'])
    empty = Portfolio(reader(prices)).get_view(Assets(D(7)))
    assert empty['totals_available'] and empty['total_assets'] == '7'
    prices.fail = False
    for symbol in [SYMBOL, '000660.KS']: p.sell(symbol, 2, prices.read(symbol))
    assert not p.asset_view().holdings


def seed(db):
    for owner in ['a', 'b']:
        db.add(UserAccountRecord(id=owner, login_provider='TEST', provider_subject_id=owner))
    for symbol, country in [(SYMBOL, 'KR'), ('000660.KS', 'KR'), ('AAPL', 'US')]:
        db.add(SecurityRecord(id=symbol, country=country, source='TEST', source_identity=symbol,
            symbol=symbol, name=symbol, exchange='KRX' if country == 'KR' else 'NASDAQ', kind='common',
            status='active', listed_on=NOW.date(), aliases=[], source_date=NOW.date(), version=1))
    db.flush()
    for owner in ['a', 'b']:
        for symbol in [SYMBOL, 'AAPL']:
            db.add(WatchlistSubscription(owner_id=owner, symbol=symbol, security_id=symbol))
    db.commit()


@pytest.fixture
def environment(monkeypatch):
    monkeypatch.setenv('PAPER_TRADING_ENABLED', 'true')
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    with sessions() as db: seed(db)
    prices = Prices()
    app = create_app()
    def database():
        with sessions() as db: yield db
    def account(request: Request):
        owner = request.headers.get('x-test-owner')
        if owner not in ['a', 'b']: raise HTTPException(401)
        request.state.auth_via_cookie = False
        return UserAccount(owner, LoginIdentity('TEST', owner), request.headers.get('x-test-beta', 'true') == 'true')
    def service(db=__import__('fastapi').Depends(get_db)):
        return PaperTrading(db, reader(prices), lambda _: True, lambda: NOW)
    app.dependency_overrides.update({get_db: database, get_current_account: account, get_paper_service: service})
    with TestClient(app, raise_server_exceptions=True) as client:
        yield client, sessions, prices
    engine.dispose()


def start(client, owner='a', **kw):
    return client.post('/paper/practices', headers={'x-test-owner': owner}, json={'initial_cash': '2000000', 'request_id': str(uuid4()), **kw})


def trade(client, pid, owner='a', **kw):
    return client.post(f'/paper/practices/{pid}/executions', headers={'x-test-owner': owner}, json={
        'request_id': str(uuid4()), 'side': 'buy', 'symbol': SYMBOL, 'quantity': 10, **kw})


def test_api_authority_eligibility_and_duplicate(environment):
    c, sessions, prices = environment
    assert c.get('/paper/practices').status_code == 401
    assert c.get('/paper/practices', headers={'x-test-owner': 'a', 'x-test-beta': 'false'}).status_code == 403
    pid = start(c).json()['practice_id']
    assert trade(c, pid, owner='b').status_code == 404
    assert trade(c, pid, symbol='AAPL').json()['error'] == 'ineligible_symbol'
    rid = str(uuid4())
    first = trade(c, pid, request_id=rid).json()
    assert first['ok'] and trade(c, pid, request_id=rid).json() == first
    assert trade(c, pid, request_id=rid, quantity=11).status_code == 409
    assert c.get('/paper/requests/'+rid, headers={'x-test-owner': 'b'}).json()['error'] == 'result_unknown'
    with sessions() as db:
        row = db.scalar(select(WatchlistSubscription).where(WatchlistSubscription.owner_id == 'a', WatchlistSubscription.symbol == SYMBOL))
        row.ended_at = NOW; db.commit()
    assert trade(c, pid).json()['error'] == 'ineligible_symbol'
    assert trade(c, pid, side='sell', quantity=2).json()['ok']
    detail = c.get('/paper/practices/'+pid, headers={'x-test-owner': 'a'}).json()
    assert detail['view']['positions'][0]['quantity'] == 8 and len(detail['executions']) == 2


def test_end_atomic_and_fixed(environment):
    c, sessions, prices = environment
    pid = start(c).json()['practice_id']; trade(c, pid)
    prices.fail = True
    assert start(c, previous_id=pid).json()['error'] == 'valuation_unavailable'
    assert len(c.get('/paper/practices', headers={'x-test-owner':'a'}).json()) == 1
    prices.fail = False
    assert start(c, previous_id=pid).json()['ok']
    path = '/paper/practices/'+pid
    first = c.get(path, headers={'x-test-owner':'a'}).json()
    prices.price = D(999999)
    assert c.get(path, headers={'x-test-owner':'a'}).json()['view'] == first['view']
    assert trade(c, pid).json()['error'] == 'practice_ended'


def test_unlinked_watchlist_remains_visible_without_granting_buy_or_quote_access(environment):
    c, sessions, _ = environment
    with sessions() as db:
        db.add(WatchlistSubscription(owner_id='a', symbol='035420.KS'))
        db.add(WatchlistSubscription(owner_id='b', symbol='035720.KS'))
        db.commit()
    response = c.get('/paper/candidates', headers={'x-test-owner':'a'})
    rows = {r['symbol']:r for r in response.json()}
    assert rows[SYMBOL]['buyable'] is True
    assert rows['035420.KS']['buyable'] is False
    assert rows['035420.KS']['unavailable_reason'] == 'security_unverified'
    assert rows['AAPL']['unavailable_reason'] == 'unsupported_market'
    assert '035720.KS' not in rows
    assert c.get('/paper/quotes/035420.KS', headers={'x-test-owner':'a'}).status_code == 404
    pid = start(c).json()['practice_id']
    assert trade(c, pid, symbol='035420.KS').json()['error'] == 'ineligible_symbol'
    assert c.get('/paper/practices/'+pid, headers={'x-test-owner':'a'}).json()['executions'] == []


@pytest.mark.parametrize('quantity', [0, -1, 1.5, True, '2'])
def test_bad_quantities(environment, quantity):
    c, _, _ = environment
    assert trade(c, start(c).json()['practice_id'], quantity=quantity).status_code == 422


@pytest.mark.parametrize('cash', ['0', '-1', 'NaN', 'Infinity', '1.2'])
def test_bad_initial_cash(environment, cash):
    c, _, _ = environment
    assert start(c, initial_cash=cash).status_code == 422


def test_rollback_and_restore(environment, monkeypatch):
    c, sessions, prices = environment
    pid = start(c).json()['practice_id']
    with sessions() as db:
        service = PaperTrading(db, reader(prices), lambda _:True, lambda:NOW)
        before = service.detail('a', pid)
        def broken(): raise RuntimeError('disk failure')
        monkeypatch.setattr(db, 'commit', broken)
        with pytest.raises(RuntimeError): service.trade('a', pid, str(uuid4()), 'buy', SYMBOL, 1)
    with sessions() as db:
        assert PaperTrading(db, reader(prices), lambda _:True, lambda:NOW).detail('a', pid)['view'] == before['view']


def test_concurrent_sales_do_not_oversell(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'paper.db'), connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine); sessions = sessionmaker(engine)
    prices = Prices()
    with sessions() as db:
        seed(db); svc=PaperTrading(db, reader(prices), lambda _:True, lambda:NOW)
        pid=svc.start('a', str(uuid4()), '500000')['practice_id']
        svc.trade('a',pid,str(uuid4()),'buy',SYMBOL,10)
    barrier=threading.Barrier(2)
    class RacingReader:
        def get_price(self, symbol): barrier.wait(timeout=5); return reader(prices).get_price(symbol)
    def sell():
        with sessions() as db:
            try: return PaperTrading(db,RacingReader(),lambda _:True,lambda:NOW).trade('a',pid,str(uuid4()),'sell',SYMBOL,8)
            except PaperConflict: return {'ok':False}
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda _:sell(),range(2)))
    assert sum(r['ok'] for r in results)==1
    with sessions() as db:
        view=PaperTrading(db,reader(prices),lambda _:True,lambda:NOW).detail('a',pid)['view']
        assert view['positions'][0]['quantity']==2
    engine.dispose()


def test_kis_wire_uses_business_date_and_halt():
    feed=KisFeed(); fields=['0']*47
    fields[0],fields[1],fields[2],fields[33],fields[35]= '005930','120000','75000','20261116','N'
    feed.ingest('0|H0STCNT0|001|'+'^'.join(fields))
    q=feed.peek(SYMBOL)
    assert q.price==D(75000) and q.price_as_of==NOW and not q.halted
    fields[35]='Y'; feed.ingest('0|H0STCNT0|001|'+'^'.join(fields))
    assert feed.peek(SYMBOL).halted
    assert not market_open(datetime(2026,11,15,3,tzinfo=timezone.utc))
