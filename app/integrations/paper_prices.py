"""Read-only quote sources and quote acceptance for the paper trading pilot."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import os
import threading
import time
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

import httpx
from app.domain.paper_trading import Outcome, Quote

KST = ZoneInfo('Asia/Seoul')


def market_open(now):
    import exchange_calendars as xcals
    import pandas as pd
    try:
        calendar = xcals.get_calendar('XKRX')
        return bool(calendar.is_open_on_minute(pd.Timestamp(now).floor('min'), ignore_breaks=False))
    except (ValueError, KeyError):
        return False


class MarketQuoteSource(Protocol):
    def read(self, symbol: str) -> Quote: ...


class YahooQuoteSource:
    def read(self, symbol: str) -> Quote:
        import yfinance as yf

        meta = yf.Ticker(symbol).get_history_metadata()
        timestamp = meta.get('regularMarketTime')
        if meta.get('currency') != 'KRW' or type(timestamp) is not int:
            raise ValueError('KRW quote with exchange timestamp is unavailable')
        price = meta.get('regularMarketPrice')
        if price is None:
            raise ValueError('Regular market price is unavailable')
        return Quote(Decimal(str(price)), datetime.fromtimestamp(timestamp, timezone.utc),
                     'Yahoo Finance', halted=None)


@dataclass(frozen=True)
class QuotePolicy:
    max_age: timedelta = timedelta(seconds=60)
    require_today_regular_session: bool = False
    allow_unknown_halt: bool = False

    def has_valid_price(self, quote: Quote, now: datetime) -> bool:
        return (quote.price.is_finite() and quote.price > 0
                and quote.price_as_of.utcoffset() is not None
                and quote.price_as_of <= now)

    def reject(self, quote: Quote, now: datetime) -> str | None:
        if not self.has_valid_price(quote, now):
            return 'invalid_price'
        if quote.halted is True:
            return 'trading_halted'
        if quote.halted is None and not self.allow_unknown_halt:
            return 'trading_status_unknown'
        if now - quote.price_as_of > self.max_age:
            return 'stale_price'
        if self.require_today_regular_session:
            if quote.price_as_of.astimezone(KST).date() != now.astimezone(KST).date():
                return 'stale_price'
            if not market_open(quote.price_as_of):
                return 'outside_regular_session'
        return None


class FreshPriceReader:
    def __init__(self, source: MarketQuoteSource, policy: QuotePolicy = QuotePolicy(),
                 clock: Callable[[], datetime] | None = None):
        self.source = source
        self.policy = policy
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._references: dict[str, Quote] = {}
        self._lock = threading.Lock()

    def get_price(self, symbol: str) -> Outcome[Quote]:
        result, _ = self.inspect_price(symbol)
        return result

    def inspect_price(self, symbol: str) -> tuple[Outcome[Quote], Quote | None]:
        try:
            quote = self.source.read(symbol)
        except Exception:
            with self._lock:
                reference = self._references.get(symbol)
            if reference is not None and not self.policy.has_valid_price(reference, self.clock()):
                reference = None
            return Outcome(error='price_unavailable'), reference

        now = self.clock()
        error = self.policy.reject(quote, now)
        if self.policy.has_valid_price(quote, now):
            with self._lock:
                old = self._references.get(symbol)
                if old is None or old.price_as_of <= quote.price_as_of:
                    self._references[symbol] = quote
            reference = quote
        else:
            reference = None
        if error is not None:
            return Outcome(error=error), reference
        return Outcome(value=quote), None


class KisFeed:
    def __init__(self):
        self._quotes, self._leases = {}, {}
        self._condition = threading.Condition()
        self._thread = None
        self._stop = threading.Event()

    def read(self, symbol):
        if not symbol.endswith(('.KS', '.KQ')) or not symbol.split('.')[0].isdigit():
            raise ValueError('invalid KRX symbol')
        if not os.getenv('KIS_APP_KEY') or not os.getenv('KIS_APP_SECRET'):
            raise RuntimeError('KIS credentials not configured')
        code = symbol.split('.')[0]
        with self._condition:
            self._leases[code] = time.monotonic() + 30
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(target=lambda: asyncio.run(self._run()), daemon=True)
                self._thread.start()
            deadline = time.monotonic() + 5
            while code not in self._quotes and time.monotonic() < deadline:
                self._condition.wait(timeout=max(0, deadline - time.monotonic()))
            if code not in self._quotes: raise RuntimeError('no tick')
            return self._quotes[code]

    def peek(self, symbol):
        with self._condition:
            return self._quotes.get(symbol.split('.')[0])

    def close(self):
        self._stop.set()
        if self._thread: self._thread.join(timeout=3)

    def ingest(self, message):
        parts = message.split('|', 3)
        if len(parts) != 4 or parts[0] != '0' or parts[1] != 'H0STCNT0': return
        # Official H0STCNT0 wire layout: symbol 0, trade time 1, price 2,
        # business date 33, session code 34, trading halt 35 (47 columns per tick).
        fields = parts[3].split('^')
        for i in range(0, len(fields), 47):
            tick = fields[i:i+47]
            if len(tick) != 47: continue
            try:
                timestamp = datetime.strptime(tick[33] + tick[1], '%Y%m%d%H%M%S').replace(tzinfo=KST)
                quote = Quote(Decimal(tick[2]), timestamp, 'KIS KRX', tick[35] == 'Y')
            except (ValueError, InvalidOperation): continue
            with self._condition:
                self._quotes[tick[0]] = quote
                self._condition.notify_all()

    async def _run(self):
        from websockets.asyncio.client import connect
        while not self._stop.is_set():
            with self._condition:
                if not any(v > time.monotonic() for v in self._leases.values()): return
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    reply = await client.post('https://openapi.koreainvestment.com:9443/oauth2/Approval',
                        json={'grant_type': 'client_credentials', 'appkey': os.environ['KIS_APP_KEY'],
                              'secretkey': os.environ['KIS_APP_SECRET']})
                    reply.raise_for_status()
                    approval = reply.json()['approval_key']
                async with connect('ws://ops.koreainvestment.com:21000', open_timeout=5) as ws:
                    subscribed = set()
                    while not self._stop.is_set():
                        with self._condition:
                            wanted = {k for k, expiry in self._leases.items() if expiry > time.monotonic()}
                        for code in wanted ^ subscribed:
                            await ws.send(json.dumps({'header': {'approval_key': approval, 'custtype': 'P',
                                'tr_type': '1' if code in wanted else '0', 'content-type': 'utf-8'},
                                'body': {'input': {'tr_id': 'H0STCNT0', 'tr_key': code}}}))
                        subscribed = wanted
                        if not wanted: return
                        try:
                            message = await asyncio.wait_for(ws.recv(), timeout=1)
                        except asyncio.TimeoutError: continue
                        if message.startswith('{'):
                            if json.loads(message).get('header', {}).get('tr_id') == 'PINGPONG':
                                await ws.send(message)
                        else: self.ingest(message)
            except Exception:
                # No key, token, provider body or account information in logs.
                await asyncio.sleep(1)


@dataclass(frozen=True)
class PaperPrices:
    mode: str
    reader: FreshPriceReader
    close: Callable[[], None] | None = None


def build_paper_prices(mode: str) -> PaperPrices:
    if mode == 'kis_realtime':
        source = KisFeed()
        return PaperPrices(mode, FreshPriceReader(source), source.close)
    if mode == 'yahoo_delayed':
        policy = QuotePolicy(max_age=timedelta(minutes=30),
                             require_today_regular_session=True, allow_unknown_halt=True)
        return PaperPrices(mode, FreshPriceReader(YahooQuoteSource(), policy))
    raise ValueError(f'Unsupported PAPER_PRICE_MODE: {mode!r}')
