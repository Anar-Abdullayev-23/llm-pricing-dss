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
    assert app.metric, "no price was rendered"

    app.selectbox[0].set_value(app.selectbox[0].options[-1]).run()
    assert not app.exception
    assert app.metric
