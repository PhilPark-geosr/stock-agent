from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
import yfinance

from app.domain.paper_trading import InvestmentPractice, Purchase
from app.integrations.paper_prices import FreshPriceReader, QuotePolicy, YahooQuoteSource, build_paper_prices

NOW = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)
SYMBOL = '005930.KS'
DELAYED = QuotePolicy(timedelta(minutes=30), require_today_regular_session=True,
                      allow_unknown_halt=True)


@pytest.fixture
def metadata(monkeypatch):
    metadata = {'currency': 'KRW', 'regularMarketPrice': 70000,
                'regularMarketTime': int((NOW - timedelta(minutes=20)).timestamp())}
    monkeypatch.setattr(yfinance, 'Ticker', lambda symbol: SimpleNamespace(
        get_history_metadata=lambda: dict(metadata)))
    return metadata


@pytest.mark.parametrize(('age_seconds', 'error'), [
    (1800, None), (1801, 'stale_price'), (-1, 'invalid_price'),
])
def test_yahoo_quote_age_uses_exchange_timestamp(metadata, age_seconds, error):
    metadata['regularMarketTime'] = int((NOW - timedelta(seconds=age_seconds)).timestamp())
    result, reference = FreshPriceReader(YahooQuoteSource(), DELAYED, lambda: NOW).inspect_price(SYMBOL)
    assert result.error == error
    if error is None:
        assert result.value.price_as_of == NOW - timedelta(seconds=age_seconds)
        assert result.value.halted is None and reference is None
    elif error == 'stale_price':
        assert reference.price_as_of == NOW - timedelta(seconds=age_seconds)
    else:
        assert reference is None


@pytest.mark.parametrize(('field', 'value', 'error'), [
    ('currency', 'USD', 'price_unavailable'),
    ('regularMarketTime', None, 'price_unavailable'),
    ('regularMarketPrice', None, 'price_unavailable'),
    ('regularMarketPrice', 'NaN', 'invalid_price'),
    ('regularMarketPrice', 0, 'invalid_price'),
])
def test_bad_upstream_values_never_change_assets(metadata, field, value, error):
    metadata[field] = value
    practice = InvestmentPractice(Decimal(1000000), clock=lambda: NOW)
    before = practice.to_state()
    result = Purchase(FreshPriceReader(YahooQuoteSource(), DELAYED, lambda: NOW)).buy(practice, SYMBOL, 1)
    assert result.error == error
    assert practice.to_state() == before


def test_trading_session_and_halt_policy(metadata):
    from dataclasses import replace

    quote = YahooQuoteSource().read(SYMBOL)
    assert DELAYED.reject(replace(quote, halted=True), NOW) == 'trading_halted'
    assert QuotePolicy().reject(quote, NOW) == 'trading_status_unknown'
    opening = NOW.replace(hour=0)
    assert DELAYED.reject(replace(quote, price_as_of=opening - timedelta(minutes=1)), opening) == 'outside_regular_session'
    midnight = NOW.replace(hour=15)
    assert DELAYED.reject(replace(quote, price_as_of=midnight - timedelta(minutes=1)), midnight) == 'stale_price'


def test_execution_provenance_and_legacy_restore(metadata):
    practice = InvestmentPractice(Decimal(1000000), clock=lambda: NOW)
    result = Purchase(FreshPriceReader(YahooQuoteSource(), DELAYED, lambda: NOW)).buy(practice, SYMBOL, 1)
    assert result.value.price_source == 'Yahoo Finance'
    assert result.value.price_as_of < result.value.executed_at
    assert result.value.price_halted is None
    state = practice.to_state()
    entry = state['executions'][0]
    assert InvestmentPractice.restore(state).to_state()['executions'] == [entry]
    for key in ('price_source', 'price_as_of', 'price_halted'):
        del entry[key]
    assert InvestmentPractice.restore(state).to_state()['executions'] == [entry]


def test_mode_builds_provider_and_policy_together():
    kis = build_paper_prices('kis_realtime')
    yahoo = build_paper_prices('yahoo_delayed')
    assert kis.reader.policy.max_age == timedelta(seconds=60) and kis.close
    assert yahoo.reader.policy == DELAYED and yahoo.close is None
    assert isinstance(yahoo.reader.source, YahooQuoteSource)
    with pytest.raises(ValueError, match='PAPER_PRICE_MODE'):
        build_paper_prices('wrong')
