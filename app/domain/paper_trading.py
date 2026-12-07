"""Pilot domain. UC-PT-01..06; policies recorded in paper_trading_pilot_design.md."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable, Generic, Protocol, TypeVar
from uuid import uuid4

T = TypeVar('T')


@dataclass(frozen=True)
class Outcome(Generic[T]):
    value: T | None = None
    error: str | None = None

    def __post_init__(self):
        if (self.value is None) == (self.error is None):
            raise ValueError('Outcome must contain exactly one value or error')


@dataclass(frozen=True)
class Quote:
    price: Decimal
    price_as_of: datetime
    source: str
    halted: bool | None = False


class PriceReader(Protocol):
    def get_price(self, symbol: str) -> Outcome[Quote]: ...


@dataclass(frozen=True)
class HoldingView:
    symbol: str
    quantity: int
    cost_basis: Decimal


@dataclass(frozen=True)
class AssetView:
    cash: Decimal
    holdings: tuple[HoldingView, ...]
    realized_pnl: Decimal


@dataclass(frozen=True)
class PurchaseResult:
    symbol: str
    quantity: int
    execution_price: Decimal
    executed_at: datetime
    reason: str | None
    price_source: str
    price_as_of: datetime
    price_halted: bool | None


@dataclass(frozen=True)
class SaleResult:
    symbol: str
    quantity: int
    execution_price: Decimal
    executed_at: datetime
    reason: str | None
    price_source: str
    price_as_of: datetime
    price_halted: bool | None


def money(raw) -> Decimal:
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError):
        raise ValueError('invalid_amount') from None
    if not value.is_finite() or value <= 0:
        raise ValueError('invalid_amount')
    return value


class Assets:
    def __init__(self, cash: Decimal, holdings=(), realized_pnl=Decimal(0)):
        self._cash = cash
        self._holdings = {h.symbol: h for h in holdings}
        self._realized_pnl = realized_pnl

    def get_view(self) -> AssetView:
        return AssetView(self._cash, tuple(self._holdings.values()), self._realized_pnl)

    def apply_buy(self, symbol, quantity, quote) -> Outcome:
        if type(quantity) is not int or quantity <= 0:
            return Outcome(error='invalid_quantity')
        amount = quote.price * quantity
        if amount > self._cash:
            return Outcome(error='insufficient_cash')
        old = self._holdings.get(symbol, HoldingView(symbol, 0, Decimal(0)))
        self._holdings[symbol] = HoldingView(symbol, old.quantity + quantity, old.cost_basis + amount)
        self._cash -= amount
        return Outcome(value=True)

    def apply_sell(self, symbol, quantity, quote) -> Outcome:
        if type(quantity) is not int or quantity <= 0:
            return Outcome(error='invalid_quantity')
        old = self._holdings.get(symbol)
        if old is None or quantity > old.quantity:
            return Outcome(error='insufficient_quantity')
        cost = old.cost_basis if quantity == old.quantity else old.cost_basis * quantity / old.quantity
        proceeds = quote.price * quantity
        if quantity == old.quantity:
            del self._holdings[symbol]
        else:
            self._holdings[symbol] = HoldingView(symbol, old.quantity - quantity, old.cost_basis - cost)
        self._cash += proceeds
        self._realized_pnl += proceeds - cost
        return Outcome(value=True)


class InvestmentPractice:
    def __init__(self, initial_cash: Decimal, *, practice_id=None, clock=None):
        if not initial_cash.is_finite() or initial_cash <= 0 or initial_cash != initial_cash.to_integral_value():
            raise ValueError('invalid_initial_cash')
        self.id = practice_id or str(uuid4())
        self._initial_cash = initial_cash
        self._status = 'active'
        self._assets = Assets(initial_cash)
        self._executions = []
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._started_at = self._clock().isoformat()
        self._ended_at = None
        self._final_view = None

    def buy(self, symbol, quantity, quote, reason=None):
        return self._execute('buy', symbol, quantity, quote, reason)

    def sell(self, symbol, quantity, quote, reason=None):
        return self._execute('sell', symbol, quantity, quote, reason)

    def _execute(self, side, symbol, quantity, quote, reason):
        if self._status != 'active':
            return Outcome(error='practice_ended')
        result = (self._assets.apply_buy if side == 'buy' else self._assets.apply_sell)(symbol, quantity, quote)
        if result.error:
            return result
        cls = PurchaseResult if side == 'buy' else SaleResult
        result = cls(symbol, quantity, quote.price, self._clock(), reason,
                     quote.source, quote.price_as_of, quote.halted)
        self._executions.append({'side': side, **encode(asdict(result))})
        return Outcome(value=result)

    def asset_view(self):
        return self._assets.get_view()

    @property
    def assets(self):
        """Authorized collaborators may receive Assets; no mutable holding list escapes."""
        return self._assets

    def finish(self, view):
        if self._status != 'active':
            return Outcome(error='practice_ended')
        if not view['totals_available']:
            return Outcome(error='valuation_unavailable')
        self._status, self._ended_at, self._final_view = 'ended', self._clock().isoformat(), view
        return Outcome(value=True)

    def to_state(self):
        return {'id': self.id, 'initial_cash': str(self._initial_cash), 'status': self._status,
                'assets': encode(asdict(self._assets.get_view())), 'executions': list(self._executions),
                'started_at': self._started_at, 'ended_at': self._ended_at, 'final_view': self._final_view}

    @classmethod
    def restore(cls, state, clock=None):
        practice = cls(Decimal(state['initial_cash']), practice_id=state['id'], clock=clock)
        assets = state['assets']
        practice._assets = Assets(Decimal(assets['cash']),
            [HoldingView(h['symbol'], h['quantity'], Decimal(h['cost_basis'])) for h in assets['holdings']],
            Decimal(assets['realized_pnl']))
        practice._status = state['status']
        practice._executions = list(state['executions'])
        practice._started_at, practice._ended_at = state['started_at'], state['ended_at']
        practice._final_view = state['final_view']
        return practice


class Purchase:
    def __init__(self, price_reader: PriceReader):
        self._price_reader = price_reader

    def buy(self, practice, symbol, quantity, reason=None):
        quote = self._price_reader.get_price(symbol)
        return Outcome(error=quote.error) if quote.error else practice.buy(symbol, quantity, quote.value, reason)


class Sale:
    def __init__(self, price_reader: PriceReader):
        self._price_reader = price_reader

    def sell(self, practice, symbol, quantity, reason=None):
        quote = self._price_reader.get_price(symbol)
        return Outcome(error=quote.error) if quote.error else practice.sell(symbol, quantity, quote.value, reason)


class Portfolio:
    def __init__(self, price_reader: PriceReader):
        self._price_reader = price_reader

    def get_view(self, assets: Assets):
        assets = assets.get_view()
        positions = []
        for h in assets.holdings:
            quote = self._price_reader.get_price(h.symbol)
            q = quote.value
            positions.append({'symbol': h.symbol, 'quantity': h.quantity, 'cost_basis': str(h.cost_basis),
                'price': str(q.price) if q else None, 'price_as_of': q.price_as_of.isoformat() if q else None,
                'market_value': str(q.price * h.quantity) if q else None,
                'unrealized_pnl': str(q.price * h.quantity - h.cost_basis) if q else None,
                'failure': quote.error})
        available = all(p['failure'] is None for p in positions)
        value = sum((Decimal(p['market_value']) for p in positions), Decimal(0)) if available else None
        cost = sum((h.cost_basis for h in assets.holdings), Decimal(0))
        return {'cash': str(assets.cash), 'realized_pnl': str(assets.realized_pnl), 'positions': positions,
            'totals_available': available, 'holdings_value': str(value) if available else None,
            'total_assets': str(assets.cash + value) if available else None,
            'unrealized_pnl': str(value - cost) if available else None}


def encode(value):
    if isinstance(value, Decimal): return str(value)
    if isinstance(value, datetime): return value.isoformat()
    if isinstance(value, dict): return {k: encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [encode(v) for v in value]
    return value
