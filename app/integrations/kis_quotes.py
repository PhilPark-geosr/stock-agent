"""Read-only KIS KRX prices. No order endpoints or credential logging."""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
import re
import threading
import time
from zoneinfo import ZoneInfo
import httpx
from app.domain.analysis_time import CalendarUnavailable
from app.domain.quotes import QuoteError, QuotePrice

KST = ZoneInfo("Asia/Seoul")
BASE = "https://openapi.koreainvestment.com:9443"


class KISQuoteProvider:
    def __init__(self, app_key, app_secret, calendar, *, client=None):
        self._key, self._secret, self.calendar = app_key, app_secret, calendar
        self._client = client or httpx.Client(base_url=BASE, timeout=8, follow_redirects=False)
        self._token, self._expires, self._last_request = None, 0.0, 0.0
        self._blocked_until, self._terminal = 0.0, False
        self._lock = threading.Lock()

    def _request(self, method, path, *, now, **kwargs):
        # Local pacing, not a statement of the account's licensed rate limit.
        delay = 1 - (time.monotonic() - self._last_request)
        if delay > 0:
            time.sleep(delay)
        self._last_request = time.monotonic()
        try:
            response = self._client.request(method, path, **kwargs)
            if response.status_code in (401, 403):
                raise QuoteError("provider_auth", terminal=True)
            if response.status_code == 429:
                raw = response.headers.get("Retry-After", "60")
                try:
                    seconds = int(raw)
                except ValueError:
                    try:
                        seconds = int((parsedate_to_datetime(raw) - now).total_seconds())
                    except (ValueError, TypeError):
                        seconds = 60
                raise QuoteError("provider_limit", retry_after=max(60, seconds))
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, dict):
                raise QuoteError("invalid_response")
            if method == "GET" and "rt_cd" not in body:
                raise QuoteError("invalid_response")
            if str(body.get("rt_cd", "0")) != "0":
                code = body.get("msg_cd")
                if code == "EGW00201":
                    raise QuoteError("provider_limit")
                if code in {"EGW00121", "EGW00123", "EGW00124"}:
                    raise QuoteError("provider_auth", terminal=True)
                raise QuoteError("provider_rejected")
            return body
        except (httpx.HTTPError, ValueError):
            raise QuoteError("provider_unavailable") from None

    def _get(self, path, tr_id, params, now):
        if not self._token or time.monotonic() >= self._expires:
            body = self._request("POST", "/oauth2/tokenP", now=now, json={
                "grant_type": "client_credentials", "appkey": self._key, "appsecret": self._secret})
            token = body.get("access_token")
            try:
                expires = int(body.get("expires_in", 0))
            except (ValueError, TypeError):
                expires = 0
            if not isinstance(token, str) or not token or expires <= 60:
                raise QuoteError("provider_auth", terminal=True)
            self._token, self._expires = token, time.monotonic() + min(expires - 60, 86400)
        return self._request("GET", path, now=now, params=params, headers={
            "authorization": f"Bearer {self._token}", "appkey": self._key,
            "appsecret": self._secret, "tr_id": tr_id, "custtype": "P"})

    def fetch(self, symbol, now, expected_day, session, active):
        if not re.fullmatch(r"[0-9]{6}\.(KS|KQ)", symbol):
            raise QuoteError("unsupported_market", terminal=True)
        with self._lock:
            if self._terminal:
                raise QuoteError("provider_auth", terminal=True)
            if time.monotonic() < self._blocked_until:
                raise QuoteError("provider_limit", retry_after=int(self._blocked_until - time.monotonic()) + 1)
            try:
                return self._fetch(symbol, now, expected_day, session, active)
            except QuoteError as exc:
                if exc.reason == "provider_auth":
                    self._terminal = True
                if exc.reason == "provider_limit":
                    self._blocked_until = time.monotonic() + exc.retry_after
                raise

    def _fetch(self, symbol, now, expected_day, session, active):
        common = {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": symbol[:6]}
        if active:
            body = self._get("/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice", "FHKST03010200", {
                **common, "FID_INPUT_HOUR_1": min(now, session.closes_at).astimezone(KST).strftime("%H%M%S"),
                "FID_PW_DATA_INCU_YN": "N", "FID_ETC_CLS_CODE": ""}, now)
            rows = body.get("output2")
            if not isinstance(rows, list):
                raise QuoteError("invalid_response")
            prices = []
            for row in rows:
                try:
                    stamp = datetime.strptime(str(row["stck_bsop_date"]) + str(row["stck_cntg_hour"]), "%Y%m%d%H%M%S").replace(tzinfo=KST)
                    if stamp.date() != expected_day or not session.opens_at <= stamp <= min(now, session.closes_at):
                        continue
                    prices.append(QuotePrice(symbol=symbol, price=_price(row["stck_prpr"]), kind="minute_bar", price_time=stamp, session_date=expected_day))
                except (KeyError, ValueError, TypeError):
                    continue
            if not prices:
                raise QuoteError("no_regular_price")
            return max(prices, key=lambda x: x.price_time)
        body = self._get("/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", "FHKST03010100", {
            **common, "FID_INPUT_DATE_1": (expected_day - timedelta(days=14)).strftime("%Y%m%d"),
            "FID_INPUT_DATE_2": expected_day.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "1"}, now)
        rows = body.get("output2")
        if not isinstance(rows, list):
            raise QuoteError("invalid_response")
        prices = []
        for row in rows:
            try:
                day = datetime.strptime(str(row["stck_bsop_date"]), "%Y%m%d").date()
                actual = self.calendar.session("XKRX", day)
                if day > expected_day or actual is None or now <= actual.closes_at:
                    continue
                prices.append(QuotePrice(symbol=symbol, price=_price(row["stck_clpr"]), kind="daily_close", session_date=day))
            except (KeyError, ValueError, TypeError, CalendarUnavailable):
                continue
        if not prices:
            raise QuoteError("no_regular_price")
        return max(prices, key=lambda x: x.session_date)


def _price(value):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result <= 0:
            raise ValueError("invalid price")
        return result
    except InvalidOperation:
        raise ValueError("invalid price") from None
