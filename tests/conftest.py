import pandas as pd
import pytest

from pricing_dss.load_data import (
    build_competitor_prices,
    build_costs,
    build_products,
    build_sales_history,
    read_raw,
)


@pytest.fixture(scope="session")
def raw() -> pd.DataFrame:
    return read_raw()


@pytest.fixture(scope="session")
def products(raw: pd.DataFrame) -> pd.DataFrame:
    return build_products(raw)


@pytest.fixture(scope="session")
def sales(raw: pd.DataFrame) -> pd.DataFrame:
    return build_sales_history(raw)


@pytest.fixture(scope="session")
def competitors(raw: pd.DataFrame) -> pd.DataFrame:
    return build_competitor_prices(raw)


@pytest.fixture(scope="session")
def costs(raw: pd.DataFrame, products: pd.DataFrame) -> pd.DataFrame:
    return build_costs(raw, products)
