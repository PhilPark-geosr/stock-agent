"""Price observations are independent of immutable analysis inputs."""
from datetime import date
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class QuotePrice(BaseModel):
    model_config = ConfigDict(frozen=True)
    symbol: str
    price: Decimal = Field(gt=0, allow_inf_nan=False)
    currency: str = "KRW"
    source: str = "한국투자증권"
    venue: str = "KRX"
    kind: Literal["quote", "minute_bar", "daily_close"]
    price_time: AwareDatetime | None = None
    session_date: date
    adjustment: str = "provider_original"
    finality: Literal["unknown"] = "unknown"


class QuoteView(BaseModel):
    symbol: str
    observation: QuotePrice | None = None
    refresh_state: Literal["success", "failure", "unavailable"]
    reason: str | None = None
    market_state: str
    freshness: str = "unknown"
    reconfirm_delayed: bool = False
    confirmed_at: AwareDatetime | None = None
    evaluated_at: AwareDatetime
    next_refresh_at: AwareDatetime | None = None
    manual_after: AwareDatetime | None = None
    session_open: AwareDatetime | None = None
    session_close: AwareDatetime | None = None
    refresh_seconds: int = 30
    reconfirm_seconds: int = 90
    old_price_seconds: int = 120
    provider: str = "kis"
    source_delay_seconds: int | None = None
    manual_seconds: int = 10


@dataclass(frozen=True)
class QuotePolicy:
    provider: str = "kis"
    refresh_seconds: int = 30
    manual_seconds: int = 10
    reconfirm_seconds: int = 90
    old_price_seconds: int = 120
    source_delay_seconds: int | None = None

    def fields(self):
        return dict(vars(self))


NAVER_POLICY = QuotePolicy("naver", 30, 30, 90, 120)


class QuoteError(Exception):
    def __init__(self, reason: str, *, retry_after: int = 60, terminal: bool = False):
        super().__init__(reason)
        self.reason, self.retry_after, self.terminal = reason, retry_after, terminal
