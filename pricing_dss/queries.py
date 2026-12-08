"""Plain read functions. No business logic here - that belongs in pricing.py."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from pricing_dss.models import CompetitorPrice, Cost, Product, SalesHistory


def list_products(session: Session) -> list[Product]:
    return list(session.scalars(select(Product).order_by(Product.product_id)))


def get_product(session: Session, product_id: str) -> Product | None:
    return session.get(Product, product_id)


def get_sales_history(session: Session, product_id: str) -> list[SalesHistory]:
    return list(
        session.scalars(
            select(SalesHistory)
            .where(SalesHistory.product_id == product_id)
            .order_by(SalesHistory.period)
        )
    )


def get_cost(session: Session, product_id: str) -> Cost | None:
    return session.scalars(select(Cost).where(Cost.product_id == product_id)).first()


def get_latest_competitor_prices(session: Session, product_id: str) -> list[CompetitorPrice]:
    """Competitor rows for the most recent period this product has."""
    latest_period = session.scalar(
        select(CompetitorPrice.period)
        .where(CompetitorPrice.product_id == product_id)
        .order_by(CompetitorPrice.period.desc())
        .limit(1)
    )
    if latest_period is None:
        return []
    return list(
        session.scalars(
            select(CompetitorPrice)
            .where(
                CompetitorPrice.product_id == product_id,
                CompetitorPrice.period == latest_period,
            )
            .order_by(CompetitorPrice.competitor)
        )
    )
