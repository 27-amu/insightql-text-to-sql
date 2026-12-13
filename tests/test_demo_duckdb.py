"""The hosted demo path: DuckDB file, read-only, PostgreSQL SQL transpiled. No server needed."""
from dataclasses import replace

import pytest

from db.seed import load_duckdb
from insightql.config import get_settings
from insightql.db import QueryError, run_query
from insightql.engine import InsightEngine
from insightql.retriever import KnowledgeRetriever
from tests.conftest import ScriptedProvider


@pytest.fixture(scope="module")
def duck_url(tmp_path_factory):
    path = tmp_path_factory.mktemp("duck") / "demo.duckdb"
    load_duckdb(str(path), n_customers=300, n_orders=3000)
    return f"duckdb://{path}"


def test_postgres_syntax_runs_on_duckdb(duck_url):
    df = run_query(duck_url, """
        SELECT date_trunc('month', order_date)::date AS month,
               COUNT(*) FILTER (WHERE status = 'returned') AS returned
        FROM orders WHERE order_date >= CURRENT_DATE - INTERVAL '3 months' GROUP BY 1 ORDER BY 1""")
    assert list(df.columns) == ["month", "returned"] and len(df) >= 3


def test_demo_database_is_read_only(duck_url):
    with pytest.raises(QueryError):
        run_query(duck_url, "DELETE FROM orders")


def test_engine_end_to_end_on_duckdb(duck_url):
    sql = """```sql
    SELECT p.category, ROUND(SUM(oi.quantity * oi.unit_price * (1 - oi.discount)), 2) AS revenue
    FROM order_items oi JOIN orders o ON o.order_id = oi.order_id JOIN products p ON p.product_id = oi.product_id
    WHERE o.status IN ('delivered', 'shipped') GROUP BY p.category ORDER BY revenue DESC
    ```"""
    provider = ScriptedProvider([sql, "Electronics leads."])
    s = replace(get_settings(), database_url=duck_url)
    res = InsightEngine(s, provider, KnowledgeRetriever(provider, s.knowledge_dir)).ask("revenue by category")
    assert res.ok and len(res.data) == 4 and res.chart["type"] == "bar"
