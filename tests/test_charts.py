from datetime import datetime, timezone

import pytest

from app.api.charts import get_chart_service
from app.api.deps import get_current_account
from app.application.charts import ChartService
from app.domain.auth import LoginIdentity, UserAccount
from app.domain.symbols import StockSymbol
from app.interfaces.market_data import MarketDataError
from app.repositories import WatchlistRepository
from app.schemas import MarketDataSnapshot, OHLCVRecord


@pytest.fixture
def chart_provider(client, db_session):
    class Provider:
        calls = []
        options = []
        error = None

        def fetch(self, symbol):
            self.calls.append(symbol)
            if self.error:
                raise self.error
            return MarketDataSnapshot(
                symbol=symbol,
                data_time=datetime(2026, 10, 23, tzinfo=timezone.utc),
                records=[OHLCVRecord(
                    time=datetime(2026, 10, 23, tzinfo=timezone.utc),
                    open=70000, high=72000, low=69000, close=71000, volume=12345,
                )],
            )

    provider = Provider()

    def factory(period, interval):
        provider.options.append((period, interval))
        return provider

    service = ChartService(WatchlistRepository(db_session), factory)
    client.app.dependency_overrides[get_chart_service] = lambda: service
    return provider


def test_chart_returns_selected_history_without_analysis_or_notifications(client, chart_provider, agent, market_data):
    response = client.get("/stocks/005930.KS/chart?period=1y&interval=1wk")
    assert response.status_code == 200
    result = response.json()
    assert result["symbol"] == "005930.KS"
    assert (result["period"], result["interval"]) == ("1y", "1wk")
    assert result["source"] == "yfinance"
    assert result["delayed"] is True
    assert result["records"][0]["close"] == 71000
    assert result["records"][0]["volume"] == 12345
    assert result["data_time"] == "2026-10-23T00:00:00Z"
    assert chart_provider.options == [("1y", "1wk")]
    assert agent.calls == market_data.calls == []


def test_chart_defaults_and_symbol_normalization(client, chart_provider, db_session, current_account):
    WatchlistRepository(db_session).add(current_account.id, StockSymbol.of("AAPL"),
        security_id="test-AAPL", security_name="Apple")
    response = client.get("/stocks/aapl/chart")
    assert response.status_code == 200
    assert response.json()["symbol"] == "AAPL"
    assert chart_provider.options == [("3mo", "1d")]


def test_unsubscribed_or_removed_symbol_never_fetches_market_history(client, chart_provider):
    assert client.get("/stocks/AAPL/chart").status_code == 404
    assert client.delete("/watchlist/005930.KS").status_code == 204
    assert client.get("/stocks/005930.KS/chart").status_code == 404
    assert chart_provider.calls == chart_provider.options == []


def test_another_accounts_subscription_does_not_grant_chart_access(client, chart_provider):
    client.app.dependency_overrides[get_current_account] = lambda: UserAccount(
        "other-account", LoginIdentity("kakao", "other"), has_beta_access=True
    )
    assert client.get("/stocks/005930.KS/chart").status_code == 404
    assert chart_provider.calls == []


def test_chart_requires_login_and_beta_access(client, chart_provider, current_account):
    client.app.dependency_overrides[get_current_account] = lambda: UserAccount(
        current_account.id, current_account.login_identity, has_beta_access=False
    )
    assert client.get("/stocks/005930.KS/chart").status_code == 403
    del client.app.dependency_overrides[get_current_account]
    assert client.get("/stocks/005930.KS/chart").status_code == 401
    assert chart_provider.calls == []


@pytest.mark.parametrize("query", ["period=max", "interval=1m", "period=../bad", "interval=bad"])
def test_unsupported_history_options_are_rejected_before_fetch(client, chart_provider, query):
    assert client.get(f"/stocks/005930.KS/chart?{query}").status_code == 422
    assert chart_provider.calls == []


def test_provider_failure_is_a_retryable_chart_error_without_internal_details(client, chart_provider):
    chart_provider.error = MarketDataError("private upstream diagnostics")
    response = client.get("/stocks/005930.KS/chart")
    assert response.status_code == 502
    assert "private upstream" not in response.text


def test_composition_keeps_full_selected_history(monkeypatch, db_session, current_account):
    """The chart must not silently inherit analysis's 60-candle truncation."""
    import app.core.container as container

    options = []

    class Provider:
        def __init__(self, **kwargs):
            options.append(kwargs)

        def fetch(self, symbol):
            return MarketDataSnapshot(symbol=symbol, data_time=datetime.now(timezone.utc))

    monkeypatch.setattr(container, "YFinanceMarketDataProvider", Provider)
    container.build_chart_service(db_session).history(
        current_account.id, "005930.KS", period="5y", interval="1d"
    )
    assert options == [{"period": "5y", "interval": "1d", "max_records": 1400, "preserve_timezone": True}]


def test_chart_preserves_provider_exchange_date_while_analysis_stays_utc(client, monkeypatch):
    """KR midnight must stay on its trading day without symbol/timezone guesses."""
    import pandas as pd
    import yfinance

    from app.integrations.yfinance_market_data_provider import YFinanceMarketDataProvider

    history = pd.DataFrame(
        {"Open": [70000], "High": [72000], "Low": [69000], "Close": [71000], "Volume": [12345]},
        index=pd.DatetimeIndex(["2026-10-23T00:00:00+09:00"]),
    )

    class Ticker:
        def history(self, **kwargs):
            return history

    monkeypatch.setattr(yfinance, "Ticker", lambda symbol: Ticker())
    response = client.get("/stocks/005930.KS/chart")
    assert response.status_code == 200
    chart = response.json()
    assert chart["records"][0]["time"] == "2026-10-23T00:00:00+09:00"
    assert chart["data_time"] == "2026-10-23T00:00:00+09:00"
    default_snapshot = YFinanceMarketDataProvider().fetch("005930.KS")
    assert default_snapshot.records[0].time.isoformat() == "2026-10-22T15:00:00+00:00"
    assert default_snapshot.data_time.isoformat() == "2026-10-22T15:00:00+00:00"
