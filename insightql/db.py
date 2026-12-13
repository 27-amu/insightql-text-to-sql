"""Read-only query execution on PostgreSQL, or on DuckDB for the free hosted demo.

DATABASE_URL examples:
  postgresql://insightql_reader:...@host:5432/insightql   (production)
  duckdb:///tmp/insightql_demo.duckdb                       (demo, no server needed)

The LLM always writes PostgreSQL. For DuckDB the validated query is transpiled with
sqlglot, and the file is opened read-only.
"""
from __future__ import annotations

import threading
from decimal import Decimal

import pandas as pd
import sqlglot


class QueryError(RuntimeError):
    pass


def is_duckdb(database_url: str) -> bool:
    return database_url.startswith("duckdb://")


def _duckdb_path(database_url: str) -> str:
    return database_url.removeprefix("duckdb://")


def run_query(database_url: str, sql: str, timeout_s: int = 15) -> pd.DataFrame:
    df = _run_duckdb(database_url, sql, timeout_s) if is_duckdb(database_url) else _run_postgres(
        database_url, sql, timeout_s)
    for c in df.columns:  # NUMERIC comes back as Decimal; convert for charts and JSON
        if df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].astype(float)
    return df


def _run_postgres(database_url: str, sql: str, timeout_s: int) -> pd.DataFrame:
    """Run one SELECT inside a READ ONLY transaction with a statement timeout."""
    import psycopg

    try:
        with psycopg.connect(database_url, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(f"SET LOCAL statement_timeout = '{int(timeout_s)}s'")
                cur.execute(sql)
                cols = [d.name for d in cur.description]
                rows = cur.fetchall()
            conn.rollback()  # nothing to commit; never leave a transaction open
    except psycopg.Error as e:
        raise QueryError(str(e).strip().splitlines()[0]) from e
    return pd.DataFrame(rows, columns=cols)


def _run_duckdb(database_url: str, sql: str, timeout_s: int) -> pd.DataFrame:
    import duckdb

    try:
        duck_sql = sqlglot.transpile(sql, read="postgres", write="duckdb")[0]
    except sqlglot.errors.ParseError as e:
        raise QueryError(f"SQL does not parse: {e}") from e
    con = duckdb.connect(_duckdb_path(database_url), read_only=True)
    timer = threading.Timer(timeout_s, con.interrupt)  # DuckDB has no statement_timeout setting
    timer.start()
    try:
        return con.execute(duck_sql).df()
    except duckdb.Error as e:
        raise QueryError(str(e).strip().splitlines()[0]) from e
    finally:
        timer.cancel()
        con.close()
