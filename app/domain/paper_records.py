"""Persistence records per practice aggregate and idempotent request receipt."""
from sqlalchemy import ForeignKey, Index, Integer, JSON, String, text
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class PracticeRecord(Base):
    __tablename__ = 'paper_practices'
    __table_args__ = (Index('uq_paper_active_owner', 'owner_id', unique=True,
        sqlite_where=text("status = 'active'"), postgresql_where=text("status = 'active'")),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey('user_accounts.id'), index=True)
    status: Mapped[str] = mapped_column(String(12))
    version: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(JSON)


class PaperRequestRecord(Base):
    __tablename__ = 'paper_requests'
    owner_id: Mapped[str] = mapped_column(ForeignKey('user_accounts.id'), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
