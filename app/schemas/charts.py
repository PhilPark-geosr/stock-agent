"""Read-only watchlist chart transport schemas (FR-CHART-01/02)."""

from typing import Literal

from app.schemas import MarketDataSnapshot

ChartPeriod = Literal["1mo", "3mo", "6mo", "1y", "5y"]
ChartInterval = Literal["1d", "1wk", "1mo"]


class ChartRead(MarketDataSnapshot):
    period: ChartPeriod
    interval: ChartInterval
    source: Literal["yfinance"] = "yfinance"
    delayed: bool = True
