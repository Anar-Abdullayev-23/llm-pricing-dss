from datetime import date

import pandas as pd
from sqlalchemy import create_engine, func, select

from pricing_dss.config import CATEGORY_MARGINS, margin_for
from pricing_dss.models import Base

EXPECTED_COUNTS = {
    "products": 52,
    "sales_history": 676,
    "competitor_prices": 2028,
    "costs": 52,
}


def test_products_one_row_per_product(products: pd.DataFrame):
    assert len(products) == EXPECTED_COUNTS["products"]
    assert products["product_id"].is_unique
    assert not products.isna().any().any()


def test_products_categories_are_all_known(products: pd.DataFrame):
    assert set(products["category"]) <= set(CATEGORY_MARGINS)


def test_sales_history_row_count_and_uniqueness(sales: pd.DataFrame):
    assert len(sales) == EXPECTED_COUNTS["sales_history"]
    assert not sales.duplicated(["product_id", "period"]).any()
    assert not sales.isna().any().any()


def test_dates_parsed_day_first(sales: pd.DataFrame):
    # Source is DD-MM-YYYY. A month-first parse would yield days other than 1.
    assert all(p.day == 1 for p in sales["period"])
    assert sales["period"].min() == date(2017, 1, 1)
    assert sales["period"].max() == date(2018, 8, 1)


def test_competitor_prices_are_unpivoted(competitors: pd.DataFrame):
    assert len(competitors) == EXPECTED_COUNTS["competitor_prices"]
    assert set(competitors["competitor"]) == {"comp_1", "comp_2", "comp_3"}


def test_exactly_three_competitors_per_product_month(competitors: pd.DataFrame):
    per_month = competitors.groupby(["product_id", "period"]).size()
    assert (per_month == 3).all()


def test_competitor_values_are_plausible(competitors: pd.DataFrame):
    assert (competitors["price"] > 0).all()
    assert competitors["score"].between(0, 5).all()


def test_costs_one_row_per_product_no_nulls(costs: pd.DataFrame):
    assert len(costs) == EXPECTED_COUNTS["costs"]
    assert costs["product_id"].is_unique
    assert costs["unit_cost"].notna().all()
    assert (costs["unit_cost"] > 0).all()


def test_costs_are_labelled_as_a_proxy(costs: pd.DataFrame):
    # The badge in the UI depends on this label; losing it would hide the assumption.
    assert (costs["cost_source"] == "proxy_v1").all()
    assert costs["period"].isna().all()


def test_cost_proxy_matches_the_documented_formula(raw: pd.DataFrame, costs: pd.DataFrame):
    product_id = costs["product_id"].iloc[0]
    rows = raw[raw["product_id"] == product_id]
    category = rows["product_category_name"].iloc[0]
    expected = round(rows["unit_price"].median() * (1 - margin_for(category)), 2)
    actual = costs.loc[costs["product_id"] == product_id, "unit_cost"].iloc[0]
    assert actual == expected


def test_cost_is_below_median_selling_price(raw: pd.DataFrame, costs: pd.DataFrame):
    # Guards the whole proxy: a cost above selling price would imply every product is
    # loss-making and would trip the cost floor on every cost-plus result.
    medians = raw.groupby("product_id")["unit_price"].median().rename("median_price")
    merged = costs.set_index("product_id").join(medians)
    assert (merged["unit_cost"] < merged["median_price"]).all()


def test_freight_is_recorded_but_not_in_the_cost(raw: pd.DataFrame, costs: pd.DataFrame):
    # Freight is customer-paid, so it is kept for reference and excluded from unit_cost.
    assert (costs["freight_component"] > 0).all()
    medians = raw.groupby("product_id")["unit_price"].median().rename("median_price")
    merged = costs.set_index("product_id").join(medians)
    implied = merged["unit_cost"] / merged["median_price"]
    assert ((implied - (1 - merged["assumed_margin"])).abs() < 0.01).all()


def test_loading_twice_gives_identical_counts(
    tmp_path,
    products: pd.DataFrame,
    sales: pd.DataFrame,
    competitors: pd.DataFrame,
    costs: pd.DataFrame,
):
    engine = create_engine(f"sqlite:///{tmp_path / 'idempotency.db'}")
    frames = {
        "products": products,
        "sales_history": sales,
        "competitor_prices": competitors,
        "costs": costs,
    }

    runs = []
    for _ in range(2):
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        for name, frame in frames.items():
            frame.to_sql(name, con=engine, if_exists="append", index=False)
        with engine.connect() as conn:
            runs.append(
                {
                    name: conn.execute(
                        select(func.count()).select_from(Base.metadata.tables[name])
                    ).scalar()
                    for name in frames
                }
            )

    assert runs[0] == runs[1]
    assert runs[0] == EXPECTED_COUNTS
