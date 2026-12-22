from collections.abc import Iterator
from datetime import date, datetime
from functools import lru_cache
from uuid import UUID

from sqlalchemy import JSON, DateTime, ForeignKey, Index, LargeBinary, create_engine, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship

from .config import get_settings


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True), dict: JSON, list[str]: JSON}


class Order(Base):
    """A customer message and the order read from it."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    # received -> needs_review | approved -> exported; or rejected; or failed
    status: Mapped[str] = mapped_column(default="received", index=True)
    visitor: Mapped[UUID] = mapped_column(index=True)  # whose browser sent it; only it can see it
    sender: Mapped[str]
    body: Mapped[str] = mapped_column(default="")
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    has_pdf: Mapped[bool] = mapped_column(default=False)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)

    source: Mapped[str] = mapped_column(default="")  # the message as text, PDF included
    customer_code: Mapped[str | None]
    po_number: Mapped[str | None]
    delivery_date: Mapped[date | None]
    flags: Mapped[list[str]] = mapped_column(default=list)
    doubts: Mapped[list[str]] = mapped_column(default=list)
    approved_by: Mapped[str | None]  # "auto" or "person"
    erp_number: Mapped[str | None]
    error: Mapped[str | None]

    lines: Mapped[list["OrderLine"]] = relationship(
        order_by="OrderLine.position", cascade="all, delete-orphan"
    )
    corrections: Mapped[list["Correction"]] = relationship(order_by="Correction.id")
    extractions: Mapped[list["ExtractionRun"]] = relationship(order_by="ExtractionRun.id")


class OrderLine(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    position: Mapped[int]
    source_text: Mapped[str] = mapped_column(default="")
    sku: Mapped[str | None]
    quantity: Mapped[float | None]
    unit: Mapped[str | None]
    match_score: Mapped[float | None]
    flags: Mapped[list[str]] = mapped_column(default=list)


class Correction(Base):
    """What a person changed: the raw material for better matching and new test orders."""

    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    field: Mapped[str]
    before: Mapped[str | None]
    after: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    model: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    neurons: Mapped[float]
    seconds: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AIUsage(Base):
    """What each day (UTC) has used of the free AI allowance."""

    __tablename__ = "ai_usage"

    day: Mapped[date] = mapped_column(primary_key=True)
    neurons: Mapped[float]


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_pending", "run_after", postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]  # "extract" or "export"
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    status: Mapped[str] = mapped_column(default="pending")  # running, done, failed
    attempts: Mapped[int] = mapped_column(default=0)
    run_after: Mapped[datetime] = mapped_column(server_default=func.now())
    started_at: Mapped[datetime | None]
    error: Mapped[str | None]


class ErpOrder(Base):
    """The mock ERP's own table. Nothing else in the app reads it."""

    __tablename__ = "erp_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    payload: Mapped[dict]


@lru_cache
def get_engine():
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
