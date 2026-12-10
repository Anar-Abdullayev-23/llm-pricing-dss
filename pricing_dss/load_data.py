"""CSV -> database ETL.

Run with: uv run python -m pricing_dss.load_data

Idempotent by construction: the schema is dropped and recreated on every run, so two runs
produce identical row counts. See data/ASSUMPTIONS.md for the cost proxy this builds.
"""

from typing import Any

import pandas as pd
from sqlalchemy import Column

from pricing_dss.config import RAW_CSV, margin_for
from pricing_dss.database import engine, reset_schema
from pricing_dss.models import Base

COMPETITOR_SLOTS = (1, 2, 3)


def read_raw() -> pd.DataFrame:
    df = pd.read_csv(RAW_CSV)
    # Source dates are DD-MM-YYYY; a default parse silently reads months as days.
    df["period"] = pd.to_datetime(df["month_year"], dayfirst=True).dt.date
    return df


def build_products(df: pd.DataFrame) -> pd.DataFrame:
    latest = df.sort_values("period").groupby("product_id", as_index=False).last()
    return pd.DataFrame(
        {
            "product_id": latest["product_id"],
            "category": latest["product_category_name"],
            "weight_g": latest["product_weight_g"],
            "volume_cm3": latest["volume"],
            "photos_qty": latest["product_photos_qty"],
            "latest_score": latest["product_score"],
        }
    )


def build_sales_history(df: pd.DataFrame) -> pd.DataFrame:
    return df[
        [
            "product_id",
            "period",
            "unit_price",
            "qty",
            "total_price",
            "freight_price",
            "customers",
            "lag_price",
            "holiday",
        ]
    ].copy()


def build_competitor_prices(df: pd.DataFrame) -> pd.DataFrame:
    """Unpivot comp_1/2/3 from wide columns to one row per competitor per period."""
    frames = [
        pd.DataFrame(
            {
                "product_id": df["product_id"],
                "period": df["period"],
                "competitor": f"comp_{n}",
                "price": df[f"comp_{n}"],
                "score": df[f"ps{n}"],
                "freight": df[f"fp{n}"],
            }
        )
        for n in COMPETITOR_SLOTS
    ]
    return pd.concat(frames, ignore_index=True)


def build_costs(df: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    """Derive a unit cost the dataset does not contain. ASSUMPTIONS.md #1.

    Freight is deliberately excluded: total_price equals qty * unit_price exactly, so
    freight is billed to the customer rather than absorbed by the seller. It is still
    recorded per product for reference, but it does not enter the cost.
    """
    agg = (
        df.groupby("product_id")
        .agg(median_price=("unit_price", "median"), median_freight=("freight_price", "median"))
        .reset_index()
        .merge(products[["product_id", "category"]], on="product_id")
    )
    agg["assumed_margin"] = agg["category"].map(margin_for)
    unit_cost = agg["median_price"] * (1 - agg["assumed_margin"])

    return pd.DataFrame(
        {
            "product_id": agg["product_id"],
            "period": None,
            "unit_cost": unit_cost.round(2),
            "cost_source": "proxy_v1",
            "assumed_margin": agg["assumed_margin"],
            "freight_component": agg["median_freight"].round(2),
            "notes": "median(unit_price) * (1 - assumed_margin); freight excluded (customer-paid)",
        }
    )


def columns_of(table: str) -> list[Column[Any]]:
    return list(Base.metadata.tables[table].columns)


def main() -> None:
    df = read_raw()

    products = build_products(df)
    sales = build_sales_history(df)
    competitors = build_competitor_prices(df)
    costs = build_costs(df, products)

    reset_schema()
    tables = (
        ("products", products),
        ("sales_history", sales),
        ("competitor_prices", competitors),
        ("costs", costs),
    )
    # One transaction for all four, so a failure leaves no half-loaded database behind.
    with engine.begin() as connection:
        for table, frame in tables:
            frame.to_sql(
                table,
                con=connection,
                if_exists="append",
                index=False,
                # The declared column types, rather than what pandas infers from the
                # values. An all-null column infers as text, which SQLite accepts into a
                # DATE column and PostgreSQL rejects - `costs.period` did exactly that.
                dtype={column.name: column.type for column in columns_of(table)},
            )
            print(f"{table:20} {len(frame):>6} rows")

    print(f"\nLoaded from {RAW_CSV.name}. Unit costs are derived proxies (cost_source=proxy_v1).")


if __name__ == "__main__":
    main()
