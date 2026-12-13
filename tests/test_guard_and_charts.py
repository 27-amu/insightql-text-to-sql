import datetime as dt

import pandas as pd
import pytest

from insightql.charts import suggest_chart
from insightql.sql_guard import UnsafeSQLError, extract_sql, validate_sql

TABLES = {"orders", "customers", "order_items", "products", "returns"}


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "DROP TABLE customers",
    "UPDATE orders SET status = 'x'",
    "SELECT * FROM orders; DROP TABLE orders",
    "SELECT * INTO copy_of_orders FROM orders",
    "SELECT * FROM pg_user",
    "SELECT * FROM information_schema.tables",
    "SELECT pg_sleep(60) FROM orders",
    "SELECT pg_read_file('/etc/passwd')",
    "COPY orders TO '/tmp/out.csv'",
])
def test_guard_blocks_unsafe_sql(sql):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql, TABLES)


def test_guard_adds_and_caps_limit():
    assert "LIMIT 500" in validate_sql("SELECT * FROM orders", TABLES, 500)
    assert "LIMIT 10" in validate_sql("SELECT * FROM orders LIMIT 10", TABLES, 500)
    assert "LIMIT 500" in validate_sql("SELECT * FROM orders LIMIT 100000", TABLES, 500)


def test_guard_allows_ctes_and_postgres_syntax():
    sql = """WITH m AS (SELECT date_trunc('month', order_date)::date AS month, COUNT(*) AS n FROM orders GROUP BY 1)
             SELECT month, n, COUNT(*) FILTER (WHERE n > 10) OVER () FROM m"""
    assert "WITH m AS" in validate_sql(sql, TABLES)


def test_extract_sql_from_markdown():
    assert extract_sql("Here you go:\n```sql\nSELECT 1 FROM orders;\n```\nThanks") == "SELECT 1 FROM orders"
    assert extract_sql("SELECT 2 FROM orders;") == "SELECT 2 FROM orders"


def test_chart_selection():
    trend = pd.DataFrame({"month": [dt.date(2025, 1, 1), dt.date(2025, 2, 1)], "revenue": [10.0, 12.0]})
    assert suggest_chart(trend)["type"] == "line"
    bars = pd.DataFrame({"category": ["Books", "Home"], "revenue": [5.0, 9.0]})
    assert suggest_chart(bars) == {"type": "bar", "x": "category", "y": "revenue", "color": None}
    single = pd.DataFrame({"aov": [123.4]})
    assert suggest_chart(single)["type"] == "metric"
