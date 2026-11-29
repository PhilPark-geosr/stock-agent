"""Bounded quote cache and policies, with no analysis or notification dependency."""
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import os
import threading
from zoneinfo import ZoneInfo
from app.domain.analysis_time import CalendarUnavailable
from app.domain.quotes import QuoteError, QuotePrice, QuoteView, QuotePolicy, NAVER_POLICY
from app.integrations.analysis_calendar import AnalysisSessionCalendar
from app.integrations.kis_quotes import KISQuoteProvider
from app.integrations.naver_quotes import NaverQuoteProvider

KST = ZoneInfo("Asia/Seoul")


@dataclass
class Entry:
    observation: QuotePrice | None = None
    confirmed_at: datetime | None = None
    allowed_at: datetime | None = None
    failures: int = 0
    error: str | None = None
    terminal: bool = False


class QuoteService:
    def __init__(self, provider, calendar, *, owner_id="", clock=None, policy=None, unavailable_reason="not_configured"):
        self.provider, self.calendar, self.owner_id = provider, calendar, owner_id
        self.policy = policy or QuotePolicy()
        self.unavailable_reason = unavailable_reason
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._entries, self._lock = OrderedDict(), threading.Lock()

    def context(self, now):
        today = now.astimezone(KST).date()
        current = self.calendar.session("XKRX", today)
        if current and now >= current.opens_at:
            expected, session = today, current
        else:
            expected, session = None, None
            for days in range(1, 32):
                day = today - timedelta(days=days)
                candidate = self.calendar.session("XKRX", day)
                if candidate:
                    expected, session = day, candidate
                    break
        if session is None:
            raise CalendarUnavailable("calendar_unavailable")
        if current and current.opens_at <= now <= current.closes_at:
            state = "auction" if now >= current.closes_at - timedelta(minutes=10) else "continuous"
        else:
            state = "before" if current and now < current.opens_at else "after" if current else "holiday"
        next_open = None
        for days in range(32):
            try:
                upcoming = self.calendar.session("XKRX", today + timedelta(days=days))
            except CalendarUnavailable:
                break
            if upcoming and upcoming.opens_at > now:
                next_open = upcoming.opens_at
                break
        return state, expected, session, next_open

    def get(self, key, symbol):
        with self._lock:
            now = self.clock()
            try:
                state, expected, session, next_open = self.context(now)
            except (CalendarUnavailable, ValueError, KeyError):
                return QuoteView(symbol=symbol, refresh_state="unavailable", reason="calendar_unknown", market_state="unknown", evaluated_at=now, **self.policy.fields())
            if self.provider is None:
                return QuoteView(symbol=symbol, refresh_state="unavailable", reason=self.unavailable_reason, market_state=state, evaluated_at=now, **self.policy.fields())
            entry = self._entries.setdefault(key, Entry())
            self._entries.move_to_end(key)
            while len(self._entries) > 256:
                self._entries.popitem(last=False)
            if not entry.terminal and (entry.allowed_at is None or now >= entry.allowed_at):
                try:
                    price = self.provider.fetch(symbol, now, expected, session, state in {"continuous", "auction"})
                    if price.symbol != symbol or price.session_date > expected:
                        raise QuoteError("invalid_response")
                    if entry.observation and _order(price) < _order(entry.observation):
                        raise QuoteError("older_response")
                    entry.observation, entry.confirmed_at = price, self.clock()
                    entry.error, entry.failures = None, 0
                    entry.allowed_at = entry.confirmed_at + timedelta(seconds=max(self.policy.manual_seconds, getattr(self.provider, "refresh_floor_seconds", 0)))
                except QuoteError as exc:
                    entry.failures += 1
                    entry.error, entry.terminal = exc.reason, exc.terminal
                    backoff = (60, 120, 300)[min(entry.failures - 1, 2)]
                    entry.allowed_at = self.clock() + timedelta(seconds=max(exc.retry_after, backoff, getattr(self.provider, "refresh_floor_seconds", 0)))
            now = self.clock()
            try:
                state, expected, session, next_open = self.context(now)
            except (CalendarUnavailable, ValueError, KeyError):
                state, next_open = "unknown", None
            price, freshness = entry.observation, "unknown"
            if state != "unknown" and price:
                if price.session_date < expected:
                    freshness = "previous_session"
                elif price.kind in {"quote", "minute_bar"} and price.price_time:
                    if state == "continuous":
                        freshness = "old" if (now - price.price_time).total_seconds() > self.policy.old_price_seconds else "recent"
                    else:
                        freshness = "auction" if state == "auction" else "closing_pending"
                elif price.kind == "daily_close":
                    freshness = "last_regular" if state not in {"continuous", "auction"} else "unknown"
            active = state in {"continuous", "auction"}
            fields = self.policy.fields()
            for name in ("refresh_seconds", "manual_seconds"):
                fields[name] = max(fields[name], getattr(self.provider, "refresh_floor_seconds", 0))
            fields["reconfirm_seconds"] = max(fields["reconfirm_seconds"], fields["refresh_seconds"] * 3)
            delayed = bool(active and entry.confirmed_at is not None and (now - entry.confirmed_at).total_seconds() > fields["reconfirm_seconds"])
            if active:
                next_refresh = now + timedelta(seconds=fields["refresh_seconds"])
            elif state == "after" and freshness != "last_regular" and now < session.closes_at + timedelta(minutes=30):
                next_refresh = min(now + timedelta(seconds=self.policy.refresh_seconds if now < session.closes_at + timedelta(minutes=5) else 300), session.closes_at + timedelta(minutes=30))
            else:
                next_refresh = next_open
            if entry.allowed_at and next_refresh:
                next_refresh = max(next_refresh, entry.allowed_at)
            if entry.terminal or state == "unknown":
                next_refresh = None
            return QuoteView(symbol=symbol, observation=price,
                refresh_state="failure" if entry.error else "success", reason=entry.error,
                market_state=state, freshness=freshness, reconfirm_delayed=delayed,
                confirmed_at=entry.confirmed_at, evaluated_at=now, next_refresh_at=next_refresh,
                manual_after=entry.allowed_at, session_open=session.opens_at, session_close=session.closes_at, **fields)


def _order(price):
    return (price.session_date, 1 if price.kind == "daily_close" else 0, price.price_time or datetime.min.replace(tzinfo=timezone.utc))


@lru_cache(maxsize=1)
def get_quote_service():
    calendar = AnalysisSessionCalendar()
    selection = os.getenv("QUOTE_PROVIDER", "naver").strip().lower()
    if selection == "naver":
        owner = os.getenv("QUOTE_OWNER_ACCOUNT_ID", "").strip() or os.getenv("ADMIN_ACCOUNT_ID", "").strip()
        return QuoteService(NaverQuoteProvider(calendar) if owner else None, calendar,
            owner_id=owner, policy=NAVER_POLICY, unavailable_reason="owner_not_configured")
    if selection != "kis":
        return QuoteService(None, calendar, unavailable_reason="provider_not_supported")
    key, secret = os.getenv("KIS_APP_KEY", "").strip(), os.getenv("KIS_APP_SECRET", "").strip()
    owner = os.getenv("KIS_QUOTE_OWNER_ACCOUNT_ID", "").strip()
    enabled = os.getenv("KIS_QUOTES_ENABLED", "false").lower() == "true"
    provider = KISQuoteProvider(key, secret, calendar) if enabled and key and secret and owner else None
    return QuoteService(provider, calendar, owner_id=owner)
