"""Integration tests against the seeded PostgreSQL database (skipped if it is not running)."""
from dataclasses import replace

import pytest

from insightql.config import get_settings
from insightql.db import QueryError, run_query
from insightql.engine import InsightEngine
from insightql.retriever import KnowledgeRetriever
from tests.conftest import ScriptedProvider


def make_engine(database_url, replies):
    s = replace(get_settings(), database_url=database_url)
    provider = ScriptedProvider(replies)
    return InsightEngine(s, provider, KnowledgeRetriever(provider, s.knowledge_dir)), provider


def test_reader_role_cannot_write(database_url):
    with pytest.raises(QueryError):
        run_query(database_url, "DELETE FROM returns")


def test_retrieval_finds_relevant_context(database_url):
    _, provider = make_engine(database_url, [])
    retriever = KnowledgeRetriever(provider, get_settings().knowledge_dir)
    ctx = retriever.retrieve("what is the return rate and refund for returned orders", k_tables=2)
    assert "returns" in ctx.tables
    assert any("return rate" in g for g in ctx.glossary)


def test_end_to_end_with_self_correction(database_url):
    bad = "```sql\nSELECT category, SUM(revenue) FROM products GROUP BY category\n```"  # no such column
    good = """```sql
    SELECT p.category, ROUND(SUM(oi.quantity * oi.unit_price * (1 - oi.discount)), 2) AS revenue
    FROM order_items oi JOIN orders o ON o.order_id = oi.order_id
    JOIN products p ON p.product_id = oi.product_id
    WHERE o.status IN ('delivered', 'shipped') GROUP BY p.category ORDER BY revenue DESC
    ```"""
    engine, provider = make_engine(database_url, [bad, good, "Electronics leads revenue."])
    res = engine.ask("What is revenue by category?")

    assert res.ok and res.attempts == 2
    assert "revenue" in provider.calls[1][-1]["content"]  # the DB error was fed back to the model
    assert list(res.data.columns) == ["category", "revenue"] and len(res.data) == 4
    assert res.chart["type"] == "bar"
    assert res.summary == "Electronics leads revenue."
    body = res.to_dict()
    assert body["row_count"] == 4 and body["rows"][0][0] == "Electronics"


def test_unsafe_sql_is_never_executed(database_url):
    engine, _ = make_engine(database_url, ["DROP TABLE orders"] * 3)
    res = engine.ask("delete everything")
    assert not res.ok and "Only SELECT" in res.error and res.attempts == 3
    assert run_query(database_url, "SELECT COUNT(*) AS n FROM orders")["n"][0] > 0
