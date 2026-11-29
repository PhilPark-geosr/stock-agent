from datetime import datetime, timedelta
import httpx
import pytest
from app.domain.quotes import NAVER_POLICY, QuoteError
from app.integrations.analysis_calendar import AnalysisSessionCalendar
from app.integrations.naver_quotes import NaverQuoteProvider
from app.services.quotes import QuoteService, get_quote_service


def instant(value="2026-11-27T10:00:00+09:00"):
    return datetime.fromisoformat(value)


@pytest.fixture
def feed(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr('app.integrations.naver_quotes.time.monotonic', lambda: clock[0])
    data = {"pollingInterval": 70000, "datas": [{"itemCode": "005930", "symbolCode": "005930",
        "marketCode": "KOSPI", "nationCode": "KOR", "currencyCode": "KRW",
        "krx": {"currentPrice": "179500", "localTradedAt": "2026-11-27T09:59:30+09:00",
            "marketState": "OPEN", "marketSessionType": "regularMarket"},
        "nxt": {"currentPrice": "999999"}}]}
    daily = {"items": [{"tradingDateKst": "2026-11-27", "regularMarketClosingPrice": "179100", "closingPrice": "179500"}]}
    requests, replies = [], []
    def handle(request):
        requests.append(request)
        if replies:
            return replies.pop(0)
        return httpx.Response(200, json=data if 'polling' in request.url.host else daily)
    calendar = AnalysisSessionCalendar()
    provider = NaverQuoteProvider(calendar, client=httpx.Client(transport=httpx.MockTransport(handle)))
    return provider, data, daily, requests, replies, clock


def fetch(feed, now=None):
    provider = feed[0]
    now = now or instant()
    service = QuoteService(provider, provider.calendar, policy=NAVER_POLICY, clock=lambda: now)
    return service.get('owner', '005930.KS')


def test_regular_quote_uses_same_krx_price_and_time_without_login(feed):
    result = fetch(feed)
    assert result.observation.price == 179500
    assert result.observation.kind == 'quote'
    assert result.observation.price_time == instant('2026-11-27T09:59:30+09:00')
    assert result.observation.adjustment == 'provider_unspecified'
    assert result.refresh_seconds == result.manual_seconds == 70
    assert result.reconfirm_seconds == 210
    assert result.next_refresh_at == instant() + timedelta(seconds=70)
    request = feed[3][0]
    assert request.url.params['exchangeTypes'] == 'KRX'
    assert 'authorization' not in request.headers and 'cookie' not in request.headers
    assert len(feed[3]) == 1


def test_weekend_uses_explicit_regular_close_not_aftermarket_or_nxt(feed):
    result = fetch(feed, instant('2026-11-29T12:00:00+09:00'))
    assert result.observation.price == 179100
    assert result.observation.kind == 'daily_close' and result.observation.price_time is None
    assert result.observation.finality == 'unknown'
    assert result.freshness == 'last_regular'
    assert len(feed[3]) == 2


def test_missing_regular_close_never_falls_back_to_generic_close(feed):
    del feed[2]['items'][0]['regularMarketClosingPrice']
    result = fetch(feed, instant('2026-11-29T12:00:00+09:00'))
    assert result.observation is None and result.reason == 'no_regular_price'


def test_new_session_does_not_promote_partial_daily_to_close(feed):
    feed[1]['datas'][0]['krx']['marketSessionType'] = 'preMarket'
    feed[2]['items'].append({'tradingDateKst': '2026-11-26', 'regularMarketClosingPrice': '171300'})
    result = fetch(feed)
    assert result.observation.price == 171300
    assert result.freshness == 'previous_session'


@pytest.mark.parametrize('stamp', ['2026-11-27T10:00:01+09:00', '2026-11-27T08:59:59+09:00',
    '2026-11-27T16:00:00+09:00', '2026-11-27T09:59:30', '2026-11-27T09:59:30+00:00', 'broken'])
def test_ambiguous_future_or_outside_session_time_is_rejected(feed, stamp):
    feed[1]['datas'][0]['krx']['localTradedAt'] = stamp
    assert fetch(feed).reason == 'invalid_response'


@pytest.mark.parametrize('field,value', [('marketCode', 'KOSDAQ'), ('currencyCode', 'USD'),
    ('symbolCode', '000660'), ('itemCode', '000660'), ('nationCode', 'USA'), ('krx', None)])
def test_wrong_identity_or_market_is_not_reconfirmed(feed, field, value):
    feed[1]['datas'][0][field] = value
    result = fetch(feed)
    assert result.reason == 'market_metadata_unknown' and result.confirmed_at is None


@pytest.mark.parametrize('value', ['NaN', 'Infinity', '-1', '0', None, True])
def test_invalid_prices_are_rejected(feed, value):
    feed[1]['datas'][0]['krx']['currentPrice'] = value
    assert fetch(feed).reason == 'invalid_response'


@pytest.mark.parametrize('value', [None, -1, '70000', True, float('inf')])
def test_unknown_polling_policy_stops_price_use(feed, value):
    feed[1]['pollingInterval'] = value
    # JSON does not support infinity; test the parser in that one case.
    if value == float('inf'):
        feed[0]._get = lambda *a, **kw: feed[1]
    assert fetch(feed).reason == 'invalid_response'


@pytest.mark.parametrize('header', ['1800', 'Fri, 27 Nov 2026 01:30:00 GMT'])
def test_rate_limit_honors_retry_after_across_symbols(feed, header):
    feed[4].append(httpx.Response(429, headers={'Retry-After': header}))
    result = fetch(feed)
    assert result.reason == 'provider_limit'
    assert result.manual_after == instant() + timedelta(seconds=1800)
    with pytest.raises(QuoteError) as exc:
        feed[0].fetch('000660.KS', instant(), instant().date(), None, True)
    assert exc.value.retry_after == 1800
    assert len(feed[3]) == 1


def test_forbidden_stops_without_bypass_and_hides_provider_body(feed):
    feed[4].append(httpx.Response(403, text='private provider diagnostic'))
    result = fetch(feed)
    assert result.reason == 'provider_access' and result.next_refresh_at is None
    assert fetch(feed).reason == 'provider_access'
    assert len(feed[3]) == 1
    assert 'private' not in result.model_dump_json()


def test_failures_preserve_price_and_cooldown_cannot_be_bypassed(feed):
    provider, _, _, requests, replies, monotonic = feed
    now = [instant()]
    svc = QuoteService(provider, provider.calendar, policy=NAVER_POLICY, clock=lambda: now[0])
    original = svc.get('owner', '005930.KS')
    now[0] += timedelta(seconds=69)
    svc.get('owner', '005930.KS')
    assert len(requests) == 1
    now[0] += timedelta(seconds=1)
    monotonic[0] += 70
    replies.append(httpx.Response(503, text='upstream failure'))
    failed = svc.get('owner', '005930.KS')
    assert failed.observation == original.observation
    assert failed.confirmed_at == original.confirmed_at
    assert failed.refresh_state == 'failure'
    assert failed.manual_after == now[0] + timedelta(seconds=70)


def test_default_requires_app_owner_but_no_broker_credentials(monkeypatch):
    for name in ('QUOTE_PROVIDER', 'QUOTE_OWNER_ACCOUNT_ID', 'ADMIN_ACCOUNT_ID', 'KIS_APP_KEY', 'KIS_APP_SECRET'):
        monkeypatch.delenv(name, raising=False)
    get_quote_service.cache_clear()
    try:
        assert get_quote_service().provider is None
        monkeypatch.setenv('QUOTE_OWNER_ACCOUNT_ID', 'local-app-user')
        get_quote_service.cache_clear()
        svc = get_quote_service()
        assert isinstance(svc.provider, NaverQuoteProvider) and svc.owner_id == 'local-app-user'
        monkeypatch.setenv('QUOTE_PROVIDER', 'typo')
        get_quote_service.cache_clear()
        assert get_quote_service().provider is None
        assert get_quote_service().unavailable_reason == 'provider_not_supported'
    finally:
        get_quote_service.cache_clear()
