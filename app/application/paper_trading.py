"""Authenticated aggregate transactions. UC-PT-01..06 / pilot stages 1..8."""
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.domain.models import WatchlistSubscription
from app.domain.catalog import SecurityRecord
from app.domain.paper_records import PaperRequestRecord, PracticeRecord
from app.domain.paper_trading import InvestmentPractice, Outcome, Portfolio, Purchase, Sale, encode, money


class PaperConflict(Exception): pass
class PaperNotFound(Exception): pass


class PaperTrading:
    def __init__(self, db, reader, market_open, clock=None):
        self.db, self.reader, self.market_open = db, reader, market_open
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _record(self, owner, practice_id):
        row = self.db.scalar(select(PracticeRecord).where(PracticeRecord.owner_id == owner,
            PracticeRecord.id == practice_id).execution_options(populate_existing=True))
        if row is None: raise PaperNotFound()
        return row

    def _save(self, row, practice):
        state = practice.to_state()
        result = self.db.execute(update(PracticeRecord).where(PracticeRecord.id == row.id,
            PracticeRecord.version == row.version).values(data=state, status=state['status'], version=row.version + 1)
            .execution_options(synchronize_session=False))
        if result.rowcount != 1: raise PaperConflict('state_changed')

    def _request(self, owner, request_id, payload, action):
        digest = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        try:
            old = self.db.get(PaperRequestRecord, (owner, request_id))
            if old:
                if old.fingerprint != digest: raise PaperConflict('request_conflict')
                return old.result
            result = action()
            self.db.add(PaperRequestRecord(owner_id=owner, request_id=request_id, fingerprint=digest, result=result))
            self.db.commit()
            return result
        except (IntegrityError, OperationalError) as exc:
            self.db.rollback()
            old = self.db.get(PaperRequestRecord, (owner, request_id))
            if old and old.fingerprint == digest: return old.result
            raise PaperConflict('state_changed') from exc
        except Exception:
            self.db.rollback()
            raise

    def start(self, owner, request_id, amount, previous_id=None):
        def action():
            cash = money(amount)
            if cash != cash.to_integral_value(): raise ValueError('invalid_initial_cash')
            current = self.db.scalar(select(PracticeRecord).where(PracticeRecord.owner_id == owner,
                PracticeRecord.status == 'active'))
            if current:
                if previous_id != current.id: return {'ok': False, 'error': 'active_practice_exists'}
                old = InvestmentPractice.restore(current.data, self.clock)
                view = Portfolio(self.reader).get_view(old.assets)
                result = old.finish(view)
                if result.error: return {'ok': False, 'error': result.error}
                self._save(current, old)
                self.db.flush()
            elif previous_id is not None:
                return {'ok': False, 'error': 'state_changed'}
            practice = InvestmentPractice(cash, clock=self.clock)
            self.db.add(PracticeRecord(id=practice.id, owner_id=owner, status='active', version=0,
                data=practice.to_state()))
            return {'ok': True, 'practice_id': practice.id}
        return self._request(owner, request_id, {'action': 'start', 'cash': amount, 'previous': previous_id}, action)

    def trade(self, owner, practice_id, request_id, side, symbol, quantity, reason=None):
        def action():
            row = self._record(owner, practice_id)
            practice = InvestmentPractice.restore(row.data, self.clock)
            if row.status != 'active': return {'ok': False, 'error': 'practice_ended'}
            if not self.market_open(self.clock()): return {'ok': False, 'error': 'market_closed'}
            if side == 'buy':
                eligible = self.db.scalar(select(WatchlistSubscription).join(SecurityRecord,
                    WatchlistSubscription.security_id == SecurityRecord.id).where(
                    WatchlistSubscription.owner_id == owner, WatchlistSubscription.ended_at.is_(None),
                    WatchlistSubscription.symbol == symbol, SecurityRecord.symbol == symbol,
                    SecurityRecord.country == 'KR', SecurityRecord.status == 'active',
                    SecurityRecord.kind.in_(['common', 'preferred'])).with_for_update())
                if eligible is None: return {'ok': False, 'error': 'ineligible_symbol'}
                # Force a write conflict if a concurrent deletion changed this subscription.
                check = self.db.execute(update(WatchlistSubscription).where(
                    WatchlistSubscription.id == eligible.id, WatchlistSubscription.ended_at.is_(None))
                    .values(symbol=symbol).execution_options(synchronize_session=False))
                if check.rowcount != 1: raise PaperConflict('state_changed')
            operation = Purchase(self.reader) if side == 'buy' else Sale(self.reader)
            result = (operation.buy if side == 'buy' else operation.sell)(practice, symbol, quantity, reason)
            if result.error: return {'ok': False, 'error': result.error}
            self._save(row, practice)
            return {'ok': True, 'side': side, 'execution': encode(asdict(result.value)), 'practice_id': practice_id}
        payload = {'practice': practice_id, 'side': side, 'symbol': symbol, 'quantity': quantity, 'reason': reason}
        return self._request(owner, request_id, payload, action)

    def list_practices(self, owner):
        rows = self.db.scalars(select(PracticeRecord).where(PracticeRecord.owner_id == owner))
        return [{'id': r.id, 'status': r.status, 'initial_cash': r.data['initial_cash'],
            'started_at': r.data['started_at'], 'ended_at': r.data['ended_at']} for r in rows]

    def detail(self, owner, practice_id):
        row = self._record(owner, practice_id)
        version = row.version
        practice = InvestmentPractice.restore(row.data, self.clock)
        view = row.data['final_view'] if row.status == 'ended' else Portfolio(self.reader).get_view(practice.assets)
        # Do not combine a newer asset state with prices for an earlier snapshot.
        actual = self.db.scalar(select(PracticeRecord.version).where(PracticeRecord.id == row.id))
        if actual != version: raise PaperConflict('state_changed')
        return {'id': row.id, 'status': row.status, 'version': version, 'initial_cash': row.data['initial_cash'],
            'started_at': row.data['started_at'], 'ended_at': row.data['ended_at'],
            'view': view, 'executions': row.data['executions'], 'received_at': self.clock().isoformat()}

    def candidates(self, owner):
        # Existing unlinked subscriptions must remain visible with an explanation.
        # Displaying one is not permission to buy or read an unsupported quote.
        rows = self.db.execute(select(WatchlistSubscription, SecurityRecord).outerjoin(SecurityRecord,
            WatchlistSubscription.security_id == SecurityRecord.id).where(WatchlistSubscription.owner_id == owner,
            WatchlistSubscription.ended_at.is_(None)).order_by(WatchlistSubscription.symbol))
        result = []
        for subscription, security in rows:
            if security is None:
                reason = 'security_unverified'
            elif security.symbol != subscription.symbol:
                reason = 'security_changed'
            elif security.country != 'KR':
                reason = 'unsupported_market'
            elif security.status != 'active' or security.kind not in ('common', 'preferred'):
                reason = 'security_inactive'
            else:
                reason = None
            name = (security.name if security and security.symbol == subscription.symbol else
                subscription.security_name or subscription.symbol)
            result.append({'symbol': subscription.symbol, 'name': name,
                'buyable': reason is None, 'unavailable_reason': reason})
        return result

    def request_result(self, owner, request_id):
        receipt = self.db.get(PaperRequestRecord, (owner, request_id))
        return receipt.result if receipt else {'ok': False, 'error': 'result_unknown'}
