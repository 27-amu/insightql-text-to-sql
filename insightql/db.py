"""Read-only query execution."""
from __future__ import annotations

from decimal import Decimal

import pandas as pd
import psycopg


class QueryError(RuntimeError):
    pass


def run_query(database_url: str, sql: str, timeout_s: int = 15) -> pd.DataFrame:
    """Run one SELECT inside a READ ONLY transaction with a statement timeout."""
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

    df = pd.DataFrame(rows, columns=cols)
    for c in df.columns:  # NUMERIC comes back as Decimal; convert for charts and JSON
        if df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].astype(float)
    return df


def table_names(database_url: str) -> set[str]:
    with psycopg.connect(database_url, connect_timeout=10) as conn:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        ).fetchall()
    return {r[0] for r in rows}
