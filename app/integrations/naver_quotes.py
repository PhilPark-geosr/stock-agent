"""Personal, unofficial reads of Npay's public KRX quotes; no login or keys.

The public website's response is not a supported external API contract.
Never use its generic closingPrice/currentPrice as an after-hours regular close.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
import math
import re
import threading
import time

import httpx
from app.domain.analysis_time import CalendarUnavailable
from app.domain.quotes import QuoteError, QuotePrice


class NaverQuoteProvider:
    def __init__(self, calendar, *, client=None):
        self.calendar = calendar
        self._client = client or httpx.Client(timeout=5, follow_redirects=False)
        self._lock = threading.Lock()
        self._blocked_until = self._allowed_at = 0.0
        self._terminal = False
        self.refresh_floor_seconds = 30

    def _get(self, url, now, **kwargs):
        try:
            response = self._client.get(url, **kwargs)
            if response.status_code in (401, 403):
                raise QuoteError("provider_access", terminal=True)
            if response.status_code == 429:
                raw = response.headers.get("Retry-After", "900")
                try:
                    seconds = int(raw)
                except ValueError:
                    try:
                        seconds = math.ceil((parsedate_to_datetime(raw) - now).total_seconds())
                    except (ValueError, TypeError, OverflowError):
                        seconds = 900
                raise QuoteError("provider_limit", retry_after=max(900, seconds))
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict):
                raise QuoteError("invalid_response")
            return body
        except (httpx.HTTPError, ValueError):
            raise QuoteError("provider_unavailable") from None

    def fetch(self, symbol, now, expected_day, session, active):
        if not re.fullmatch(r"[0-9]{6}\.(KS|KQ)", symbol):
            raise QuoteError("unsupported_market", terminal=True)
        with self._lock:
            if self._terminal:
                raise QuoteError("provider_access", terminal=True)
            if time.monotonic() < self._blocked_until:
                raise QuoteError("provider_limit", retry_after=math.ceil(self._blocked_until - time.monotonic()))
            if time.monotonic() < self._allowed_at:
                raise QuoteError("provider_pacing", retry_after=5)
            self._allowed_at = time.monotonic() + 5
            try:
                return self._fetch(symbol, now, expected_day, active)
            except QuoteError as exc:
                if exc.terminal:
                    self._terminal = True
                if exc.reason == "provider_limit":
                    self._blocked_until = time.monotonic() + exc.retry_after
                raise

    def _fetch(self, symbol, now, expected_day, active):
        code = symbol[:6]
        body = self._get("https://polling.finance.naver.com/api/realtime/domestic/v2/stock", now,
            params={"itemCodes": code, "exchangeTypes": "KRX"})
        rows = body.get("datas")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise QuoteError("invalid_response")
        row = rows[0]
        if (row.get("itemCode") != code or row.get("symbolCode") != code
            or row.get("marketCode") != ("KOSPI" if symbol.endswith(".KS") else "KOSDAQ")
            or row.get("nationCode") != "KOR" or row.get("currencyCode") != "KRW"
            or not isinstance(row.get("krx"), dict)):
            raise QuoteError("market_metadata_unknown")
        interval = body.get("pollingInterval")
        if not isinstance(interval, (int, float)) or isinstance(interval, bool) or not math.isfinite(interval) or not 0 < interval <= 86400000:
            raise QuoteError("invalid_response")
        self.refresh_floor_seconds = max(30, math.ceil(interval / 1000))
        krx = row["krx"]
        if active and krx.get("marketSessionType") == "regularMarket":
            try:
                stamp = datetime.fromisoformat(krx["localTradedAt"])
                actual = self.calendar.session("XKRX", stamp.date())
                if (stamp.utcoffset() != timedelta(hours=9) or stamp.date() > expected_day
                    or actual is None or not actual.opens_at <= stamp <= min(now, actual.closes_at)):
                    raise ValueError("not a regular quote")
                return self._price(symbol, krx["currentPrice"], "quote", stamp.date(), stamp)
            except (ValueError, TypeError, KeyError, CalendarUnavailable):
                raise QuoteError("invalid_response") from None
        # Outside the regular session, use explicitly regular closes with dates.
        # The unqualified closingPrice includes after-market prices on this feed.
        daily = self._get(f"https://stock.naver.com/api/stockSecurity/items/v2/domestic/{code}/daily-prices/paged",
            now, params={"size": 10, "index": 0})
        rows = daily.get("items")
        if not isinstance(rows, list):
            raise QuoteError("invalid_response")
        prices = []
        for row in rows:
            try:
                day = date.fromisoformat(row["tradingDateKst"])
                actual = self.calendar.session("XKRX", day)
                if day > expected_day or actual is None or now <= actual.closes_at:
                    continue
                prices.append(self._price(symbol, row["regularMarketClosingPrice"], "daily_close", day))
            except (ValueError, TypeError, KeyError, CalendarUnavailable):
                continue
        if not prices:
            raise QuoteError("no_regular_price")
        return max(prices, key=lambda p: p.session_date)

    @staticmethod
    def _price(symbol, raw, kind, day, stamp=None):
        try:
            price = Decimal(str(raw))
            if not price.is_finite() or price <= 0:
                raise ValueError("invalid price")
        except InvalidOperation:
            raise ValueError("invalid price") from None
        return QuotePrice(symbol=symbol, price=price, source="네이버페이 증권 (비공식 연동)",
            kind=kind, price_time=stamp, session_date=day, adjustment="provider_unspecified")
