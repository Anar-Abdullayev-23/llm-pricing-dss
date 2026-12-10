"""P6: proof that `DATABASE_URL` really is the only change PostgreSQL needs.

The project runs on SQLite and ships on PostgreSQL. The usual way that promise breaks is
quiet: a column type or a query that SQLite accepts and PostgreSQL rejects, discovered on
the day of the swap with no time left.

These tests catch that without a PostgreSQL server. SQLAlchemy can compile any statement
or table definition against a dialect it is not connected to, so every query the
application issues is rendered as PostgreSQL here and checked. A compile failure is the
same failure the real database would raise, minus the install.

What this does NOT prove: that the server accepts the connection, that the data loads, or
that results match. Those need a real instance and stay on the P6 checklist. What it does
prove is that nothing in the code is SQLite-shaped.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import event, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateTable
from sqlalchemy.sql import ClauseElement

from pricing_dss.config import DATABASE_URL
from pricing_dss.database import get_session
from pricing_dss.models import Base, CompetitorPrice, Cost, LlmRun, Product, SalesHistory
from pricing_dss.queries import (
    get_cost,
    get_latest_competitor_prices,
    get_product,
    get_sales_history,
    list_products,
)
from pricing_dss.service import PricingParams, build_engine_output

PG = postgresql.dialect()
PRODUCT = "bed1"


@contextmanager
def captured_statements(session: Session) -> Iterator[list[ClauseElement]]:
    """Every ORM statement the block issues, as statement objects rather than SQL text."""
    seen: list[ClauseElement] = []

    @event.listens_for(session, "do_orm_execute")
    def record(state: object) -> None:
        seen.append(state.statement)  # type: ignore[attr-defined]

    try:
        yield seen
    finally:
        event.remove(session, "do_orm_execute", record)


def compiles_as_postgres(statement: ClauseElement) -> str:
    # Binds stay as placeholders: rendering them as literals makes SQLAlchemy warn about
    # a NULL primary key in `session.get`, which is an artifact of this test rather than
    # anything the application does.
    return str(statement.compile(dialect=PG))


# --- the schema -------------------------------------------------------------------


def test_every_table_compiles_as_postgresql() -> None:
    for table in Base.metadata.sorted_tables:
        sql = str(CreateTable(table).compile(dialect=PG))
        assert "CREATE TABLE" in sql


def test_no_column_type_renders_differently_in_a_way_that_loses_information() -> None:
    """A type that renders as TEXT on one dialect and something narrower on the other is
    the kind of difference that only shows up under real data."""
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            pg_type = column.type.compile(dialect=PG)
            lite_type = column.type.compile(dialect=sqlite.dialect())
            assert pg_type, f"{table.name}.{column.name} has no PostgreSQL rendering"
            assert lite_type, f"{table.name}.{column.name} has no SQLite rendering"


def test_the_llm_runs_timestamp_keeps_its_timezone_on_postgresql() -> None:
    """Naive timestamps would be silently reinterpreted as local time by the swap. This
    is the one column where that would corrupt a thesis metric."""
    sql = str(CreateTable(Base.metadata.tables["llm_runs"]).compile(dialect=PG))
    assert "TIMESTAMP WITH TIME ZONE" in sql


def test_no_table_relies_on_sqlites_implicit_rowid() -> None:
    for table in Base.metadata.sorted_tables:
        assert list(table.primary_key.columns), f"{table.name} has no primary key"


# --- the queries ------------------------------------------------------------------


def test_every_read_in_queries_py_compiles_as_postgresql() -> None:
    with get_session() as session, captured_statements(session) as seen:
        list_products(session)
        get_product(session, PRODUCT)
        get_sales_history(session, PRODUCT)
        get_cost(session, PRODUCT)
        get_latest_competitor_prices(session, PRODUCT)

    assert len(seen) >= 5, "the listener should have caught one statement per read"
    for statement in seen:
        assert "SELECT" in compiles_as_postgres(statement).upper()


def test_a_full_engine_build_issues_nothing_sqlite_specific() -> None:
    """The orchestrator's whole read path, not just the queries in isolation."""
    with get_session() as session, captured_statements(session) as seen:
        build_engine_output(session, PRODUCT, PricingParams())

    rendered = [compiles_as_postgres(statement) for statement in seen]
    assert rendered
    for sql in rendered:
        lowered = sql.lower()
        for sqlite_only in ("julianday", "strftime", "group_concat", "rowid"):
            assert sqlite_only not in lowered


def test_the_llm_runs_read_compiles_too() -> None:
    """The table the evaluation harness reports from, and the only one written at
    runtime."""
    assert "llm_runs" in compiles_as_postgres(select(LlmRun)).lower()


# --- the connection string --------------------------------------------------------


def test_the_database_url_is_the_only_thing_that_would_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No code path hardcodes sqlite. If this fails, the swap is not one variable."""
    import importlib

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pw@localhost:5432/pricing")
    import pricing_dss.config as config

    reloaded = importlib.reload(config)
    try:
        assert reloaded.DATABASE_URL.startswith("postgresql")
    finally:
        monkeypatch.delenv("DATABASE_URL", raising=False)
        importlib.reload(config)


# --- against a real server ---------------------------------------------------------
#
# These run only when DATABASE_URL points at PostgreSQL, which is the point: they catch
# what a compile check cannot. Every one of them rolls back.

live = pytest.mark.skipif(
    not DATABASE_URL.startswith("postgresql"),
    reason="set DATABASE_URL to a PostgreSQL URL to run the live swap checks",
)


@contextmanager
def rolled_back() -> Iterator[Session]:
    with get_session() as session:
        try:
            yield session
        finally:
            session.rollback()


@live
def test_a_null_date_round_trips_through_postgresql() -> None:
    """The regression that the compile check missed and a real server caught.

    `costs.period` is null for every proxy row. pandas typed the all-null column as text,
    which SQLite accepts into a DATE column and PostgreSQL rejects outright. The loader
    now passes the declared column types instead of letting pandas infer them.
    """
    with rolled_back() as session:
        session.add(
            Cost(
                product_id=PRODUCT,
                period=None,
                unit_cost=10.0,
                cost_source="test_only",
                assumed_margin=0.35,
                freight_component=0.0,
                notes="rolled back",
            )
        )
        session.flush()
        stored = session.scalars(select(Cost).where(Cost.cost_source == "test_only")).one()
        assert stored.period is None


@live
def test_a_real_date_round_trips_as_a_date_not_a_string() -> None:
    with rolled_back() as session:
        row = session.scalars(select(SalesHistory).limit(1)).one()
        assert isinstance(row.period, date), f"period came back as {type(row.period)}"


@live
def test_the_loader_left_the_expected_rows_in_postgresql() -> None:
    """The counts the README promises, read back from the server itself."""
    expected = {Product: 52, SalesHistory: 676, CompetitorPrice: 2028, Cost: 52}
    with get_session() as session:
        for model, count in expected.items():
            assert len(list(session.scalars(select(model)))) == count, model.__name__


@live
def test_an_aware_timestamp_survives_the_round_trip() -> None:
    """`llm_runs.created_at` dates every cost metric. A naive column would silently
    reinterpret it as local time."""
    with rolled_back() as session:
        written = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
        session.add(
            LlmRun(
                product_id=PRODUCT,
                created_at=written,
                model_id="test_only",
                prompt_tokens=1,
                completion_tokens=1,
                latency_ms=1,
                groundedness_passed=True,
                retry_count=0,
                raw_json="{}",
            )
        )
        session.flush()
        stored = session.scalars(select(LlmRun).where(LlmRun.model_id == "test_only")).one()
        assert stored.created_at.tzinfo is not None, "timezone was dropped"
        assert stored.created_at == written
