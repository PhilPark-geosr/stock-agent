"""Retrieve market history for the user's active subscription (UC-CHART-01)."""

from collections.abc import Callable

from app.domain.symbols import StockSymbol
from app.interfaces.market_data import MarketDataProvider
from app.interfaces.repositories import WatchlistRepository
from app.schemas.charts import ChartInterval, ChartPeriod, ChartRead


class ChartService:
    def __init__(
        self,
        watchlist: WatchlistRepository,
        provider_factory: Callable[[str, str], MarketDataProvider],
    ) -> None:
        self.watchlist = watchlist
        self.provider_factory = provider_factory

    def history(
        self, owner_id: str, symbol: str, *, period: ChartPeriod, interval: ChartInterval
    ) -> ChartRead:
        stock = StockSymbol.of(symbol)
        if self.watchlist.get(owner_id, stock) is None:
            raise LookupError("active watchlist subscription not found")
        snapshot = self.provider_factory(period, interval).fetch(stock.value)
        return ChartRead(**snapshot.model_dump(), period=period, interval=interval)
