from datetime import datetime, timedelta, timezone
from decimal import Decimal
import httpx
import pytest
from app.domain.quotes import QuoteError, QuotePrice
from app.integrations.analysis_calendar import AnalysisSessionCalendar
from app.integrations.kis_quotes import KISQuoteProvider
from app.services.quotes import QuoteService, get_quote_service
from app.main import app


def instant(value="2026-11-27T01:00:00+00:00"):
    return datetime.fromisoformat(value)


class Feed:
    def __init__(self):
        self.calls = 0
        self.error = None
        self.value = QuotePrice(symbol="005930.KS", price=Decimal("73000"), kind="minute_bar",
            price_time=instant(), session_date=instant().date())

    def fetch(self, *args):
        self.calls += 1
        if self.error:
            raise self.error
        return self.value


@pytest.fixture
def service():
    feed = Feed()
    clock = [instant()]
    return QuoteService(feed, AnalysisSessionCalendar(), clock=lambda: clock[0]), feed, clock


def test_cache_refresh_and_old_price_are_independent(service):
    svc, feed, clock = service
    first = svc.get('owner', '005930.KS')
    assert first.next_refresh_at == clock[0] + timedelta(seconds=30)
    assert first.manual_after == clock[0] + timedelta(seconds=10)
    svc.get('owner', '005930.KS')
    assert feed.calls == 1
    clock[0] += timedelta(seconds=120)
    assert svc.get('owner', '005930.KS').freshness == 'recent'
    clock[0] += timedelta(seconds=1)
    view = svc.get('owner', '005930.KS')
    assert view.freshness == 'old'
    assert not view.reconfirm_delayed


def test_failure_retains_price_and_honors_backoff(service):
    svc, feed, clock = service
    original = svc.get('owner', '005930.KS').observation
    feed.error = QuoteError('provider_limit', retry_after=180)
    clock[0] += timedelta(seconds=30)
    failed = svc.get('owner', '005930.KS')
    assert failed.observation == original
    assert failed.refresh_state == 'failure'
    assert failed.next_refresh_at == clock[0] + timedelta(seconds=180)
    clock[0] = instant() + timedelta(seconds=90)
    assert not svc.get('owner', '005930.KS').reconfirm_delayed
    clock[0] += timedelta(seconds=1)
    assert svc.get('owner', '005930.KS').reconfirm_delayed
    assert feed.calls == 2


def test_weekend_daily_price_and_monday_previous_session(service):
    svc, feed, clock = service
    feed.value = feed.value.model_copy(update={'kind': 'daily_close', 'price_time': None})
    clock[0] = instant('2026-11-29T03:00:00+00:00')
    view = svc.get('owner', '005930.KS')
    assert view.freshness == 'last_regular'
    assert not view.reconfirm_delayed
    assert view.next_refresh_at == instant('2026-11-30T00:00:00+00:00')
    clock[0] = view.next_refresh_at
    assert svc.get('owner', '005930.KS').freshness == 'previous_session'


def test_closing_auction_and_bounded_grace(service):
    svc, feed, clock = service
    clock[0] = instant('2026-11-27T06:21:00+00:00')
    assert svc.get('owner', '005930.KS').freshness == 'auction'
    for now, expected in [('06:31:00', '06:31:30'), ('06:36:00', '06:41:00')]:
        clock[0] = instant(f'2026-11-27T{now}+00:00')
        assert svc.get('owner', '005930.KS').next_refresh_at == instant(f'2026-11-27T{expected}+00:00')
    clock[0] = instant('2026-11-27T07:00:00+00:00')
    assert svc.get('owner', '005930.KS').next_refresh_at == instant('2026-11-30T00:00:00+00:00')


def test_regression_is_rejected_and_accounts_do_not_share_cache(service):
    svc, feed, clock = service
    svc.get('first', '005930.KS')
    feed.value = feed.value.model_copy(update={'price_time': instant() - timedelta(minutes=1)})
    clock[0] += timedelta(seconds=10)
    assert svc.get('first', '005930.KS').reason == 'older_response'
    assert svc.get('second', '005930.KS').reason is None


def test_disabled_and_calendar_out_of_range_do_not_call_provider(service):
    svc, feed, clock = service
    clock[0] = instant('2027-01-04T01:00:00+00:00')
    assert svc.get('owner', '005930.KS').reason == 'calendar_unknown'
    assert feed.calls == 0
    clock[0] = instant()
    svc.provider = None
    assert svc.get('owner', '005930.KS').reason == 'not_configured'


def test_quote_api_has_no_ai_side_effect_and_checks_owner(client, service, current_account, agent, market_data):
    svc, feed, clock = service
    svc.owner_id = current_account.id
    app.dependency_overrides[get_quote_service] = lambda: svc
    response = client.get('/stocks/005930.KS/quote')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.json()['observation']['price'] == '73000'
    assert agent.calls == market_data.calls == []
    assert client.get('/stocks/MSFT/quote').status_code == 403
    svc.owner_id = 'another-account'
    assert client.get('/stocks/005930.KS/quote').status_code == 403
    assert feed.calls == 1


def provider_with(body, monkeypatch):
    monkeypatch.setattr('app.integrations.kis_quotes.time.sleep', lambda _: None)
    requests = []
    def handle(request):
        requests.append(request)
        if request.url.path == '/oauth2/tokenP':
            return httpx.Response(200, json={'access_token': 'private-test-token', 'expires_in': 86400})
        return body if isinstance(body, httpx.Response) else httpx.Response(200, json=body)
    calendar = AnalysisSessionCalendar()
    provider = KISQuoteProvider('private-key', 'private-secret', calendar,
        client=httpx.Client(base_url='https://test.invalid', transport=httpx.MockTransport(handle)))
    return provider, requests, calendar.session('XKRX', instant().date())


def test_kis_uses_price_and_date_from_same_regular_minute_row(monkeypatch):
    rows = [{'stck_bsop_date': day, 'stck_cntg_hour': hour, 'stck_prpr': price} for day, hour, price in [
        ('20261127', '100000', '73000'), ('20261127', '095900', '72000'),
        ('20261127', '100100', '99000'), ('20261126', '100000', '88000'),
        ('20261127', '085900', '77000'), ('20261127', '100000', 'NaN')]]
    provider, requests, session = provider_with({'rt_cd': '0', 'output2': rows}, monkeypatch)
    value = provider.fetch('005930.KS', instant(), instant().date(), session, True)
    assert value.price == 73000 and value.price_time == instant()
    provider.fetch('005930.KS', instant(), instant().date(), session, True)
    assert sum(r.url.path == '/oauth2/tokenP' for r in requests) == 1
    assert requests[-1].url.params['FID_COND_MRKT_DIV_CODE'] == 'J'


def test_daily_price_is_not_promoted_to_final_or_tick(monkeypatch):
    provider, requests, session = provider_with({'rt_cd': '0', 'output2': [
        {'stck_bsop_date': '20261127', 'stck_clpr': '73000'},
        {'stck_bsop_date': '20261130', 'stck_clpr': '75000'}]}, monkeypatch)
    value = provider.fetch('005930.KS', instant('2026-11-29T01:00:00+00:00'), instant().date(), session, False)
    assert value.kind == 'daily_close' and value.price_time is None and value.finality == 'unknown'
    assert requests[-1].url.params['FID_ORG_ADJ_PRC'] == '1'


def test_provider_limit_applies_across_symbols(monkeypatch):
    provider, requests, session = provider_with(httpx.Response(429, headers={'Retry-After': '240'}), monkeypatch)
    for symbol in ('005930.KS', '000660.KS'):
        with pytest.raises(QuoteError) as error:
            provider.fetch(symbol, instant(), instant().date(), session, True)
        assert error.value.reason == 'provider_limit' and error.value.retry_after >= 239
    assert len(requests) == 2


@pytest.mark.parametrize('body', [{'output2': []}, {'rt_cd': '0', 'output2': None}, {'rt_cd': '0', 'output2': []}])
def test_unusable_payload_is_not_valid_reconfirmation(monkeypatch, body):
    provider, requests, session = provider_with(body, monkeypatch)
    with pytest.raises(QuoteError):
        provider.fetch('005930.KS', instant(), instant().date(), session, True)


def test_concurrent_requests_are_single_flight(service):
    from concurrent.futures import ThreadPoolExecutor
    svc, feed, _ = service
    with ThreadPoolExecutor(max_workers=5) as pool:
        values = list(pool.map(lambda _: svc.get('owner', '005930.KS'), range(5)))
    assert feed.calls == 1
    assert all(v.observation.price == 73000 for v in values)


def test_auth_error_is_terminal_without_exposing_provider_payload(monkeypatch):
    provider, requests, session = provider_with(httpx.Response(403, text='private-secret'), monkeypatch)
    for _ in range(2):
        with pytest.raises(QuoteError) as error:
            provider.fetch('005930.KS', instant(), instant().date(), session, True)
        assert str(error.value) == 'provider_auth' and error.value.terminal
    assert len(requests) == 2


def test_quote_api_requires_auth_and_active_subscription(client, service, current_account, db_session):
    from app.api.deps import get_current_account
    from app.domain.models import WatchlistSubscription
    from sqlalchemy import select
    svc, feed, _ = service
    app.dependency_overrides[get_quote_service] = lambda: svc
    row = db_session.scalar(select(WatchlistSubscription).where(WatchlistSubscription.owner_id == current_account.id))
    row.ended_at = instant()
    db_session.commit()
    assert client.get('/stocks/005930.KS/quote').status_code == 403
    del app.dependency_overrides[get_current_account]
    assert client.get('/stocks/005930.KS/quote').status_code == 401
    assert feed.calls == 0


def test_unconfigured_cli_outputs_no_secret_and_never_calls_provider(monkeypatch, capsys):
    from app import quote_check
    service = QuoteService(None, AnalysisSessionCalendar(), clock=instant)
    monkeypatch.setattr(quote_check, 'load_environment', lambda: None)
    monkeypatch.setattr(quote_check, 'get_quote_service', lambda: service)
    monkeypatch.setattr('sys.argv', ['quote_check', '005930.KS'])
    assert quote_check.main() == 1
    assert 'not_configured' in capsys.readouterr().out


def test_first_failure_does_not_claim_90_seconds_have_elapsed(service):
    svc, feed, _ = service
    feed.error = QuoteError('provider_unavailable')
    view = svc.get('owner', '005930.KS')
    assert view.observation is None and not view.reconfirm_delayed
