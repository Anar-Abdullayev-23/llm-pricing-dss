"""One smoke test for the Streamlit layer.

Justified by a real failure: a DetachedInstanceError in app.py passed all 22 unit tests
and was caught only here. Scope is deliberately narrow - does the app run, and does it
survive switching product. Layout and chart internals stay in the README manual checklist.
"""

from pathlib import Path

import pytest

from pricing_dss.config import DATABASE_URL, PROJECT_ROOT

SQLITE_PREFIX = "sqlite:///"


def database_exists() -> bool:
    if not DATABASE_URL.startswith(SQLITE_PREFIX):
        return True
    return Path(DATABASE_URL.removeprefix(SQLITE_PREFIX)).exists()


@pytest.mark.skipif(
    not database_exists(),
    reason="no database; run: uv run python -m pricing_dss.load_data",
)
def test_app_runs_and_survives_switching_product():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert len(app.selectbox[0].options) > 1

    table = app.dataframe[0].value
    assert len(table) == 4, "expected one row per pricing method"
    assert (table["Price"] > 0).all()

    app.selectbox[0].set_value(app.selectbox[0].options[-1]).run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 4


@pytest.mark.skipif(
    not database_exists(),
    reason="no database; run: uv run python -m pricing_dss.load_data",
)
def test_requesting_a_recommendation_without_a_key_warns_and_keeps_the_engine_table():
    """The offline state the project ships in until ANTHROPIC_API_KEY is set.

    The point is that a missing key degrades to a warning, never an exception, and never
    costs the deterministic half of the app.
    """
    from streamlit.testing.v1 import AppTest

    from pricing_dss.config import ANTHROPIC_API_KEY

    if ANTHROPIC_API_KEY:
        pytest.skip("a key is configured; this covers the no-key path only")

    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    assert app.button[0].label.startswith("Ask the model")

    app.button[0].click().run()
    assert not app.exception, "a missing key must not raise"
    assert any("No API key" in w.value for w in app.warning)
    assert len(app.dataframe[0].value) == 4, "the engine table must survive"


@pytest.mark.skipif(
    not database_exists(),
    reason="no database; run: uv run python -m pricing_dss.load_data",
)
def test_overrides_change_the_recommended_prices():
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60).run()
    before = app.dataframe[0].value.set_index("Method")["Price"].to_dict()

    # Sidebar checkbox 0 is the unit-cost override.
    app.checkbox[0].set_value(True).run()
    app.number_input[0].set_value(500.0).run()
    assert not app.exception

    after = app.dataframe[0].value.set_index("Method")["Price"].to_dict()
    assert after["Cost-plus"] != before["Cost-plus"], "cost override had no effect"
    assert after["Competitor"] == before["Competitor"], "cost must not move competitor pricing"
