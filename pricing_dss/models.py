"""SQLAlchemy tables. Kept dialect-neutral so SQLite now and PostgreSQL later."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"

    product_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str] = mapped_column(String(64))
    weight_g: Mapped[float]
    volume_cm3: Mapped[float]
    photos_qty: Mapped[int]
    latest_score: Mapped[float]


class SalesHistory(Base):
    __tablename__ = "sales_history"
    __table_args__ = (UniqueConstraint("product_id", "period", name="uq_sales_product_period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[str] = mapped_column(String(64), ForeignKey("products.product_id"))
    period: Mapped[date] = mapped_column(Date)
    unit_price: Mapped[float]
    qty: Mapped[int]
    total_price: Mapped[float]
    freight_price: Mapped[float]
    customers: Mapped[int]
    lag_price: Mapped[float]
    # Count of public holidays in that month, not a boolean.
    holiday: Mapped[int]


class CompetitorPrice(Base):
    __tablename__ = "competitor_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[str] = mapped_column(String(64), ForeignKey("products.product_id"))
    period: Mapped[date] = mapped_column(Date)
    competitor: Mapped[str] = mapped_column(String(16))
    price: Mapped[float]
    score: Mapped[float]
    freight: Mapped[float]


class Cost(Base):
    __tablename__ = "costs"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[str] = mapped_column(String(64), ForeignKey("products.product_id"))
    # Null means "the current default for this product" rather than a dated figure.
    period: Mapped[date | None] = mapped_column(Date, nullable=True)
    unit_cost: Mapped[float]
    cost_source: Mapped[str] = mapped_column(String(32))
    assumed_margin: Mapped[float]
    # Recorded for reference only; customer-paid, so excluded from unit_cost.
    freight_component: Mapped[float]
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class LlmRun(Base):
    """Append-only log. Latency, token cost and groundedness pass-rate come from here."""

    __tablename__ = "llm_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[str] = mapped_column(String(64))
    # timezone=True so the swap to PostgreSQL keeps the offset instead of silently
    # reinterpreting these as local time.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    model_id: Mapped[str] = mapped_column(String(64))
    prompt_tokens: Mapped[int]
    completion_tokens: Mapped[int]
    latency_ms: Mapped[int]
    groundedness_passed: Mapped[bool]
    retry_count: Mapped[int]
    raw_json: Mapped[str] = mapped_column(Text)
