"""Static validation of LLM-generated SQL before it reaches the database.

This is the first of three safety layers:
  1. this guard (parse tree checks + forced LIMIT),
  2. a READ ONLY transaction with a statement timeout (db.py),
  3. a database role that only has SELECT grants (db/schema.sql).
"""
from __future__ import annotations

import re

import sqlglot
from sqlglot import exp

FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
    exp.Command, exp.Merge, exp.TruncateTable, exp.Grant,
)

BLOCKED_FUNCTION_PREFIXES = ("pg_", "lo_", "dblink")
BLOCKED_FUNCTIONS = {"current_setting", "set_config", "query_to_xml", "version"}


class UnsafeSQLError(ValueError):
    pass


def extract_sql(llm_output: str) -> str:
    """Pull the SQL out of a model reply (```sql fences, plain fences, or raw text)."""
    m = re.search(r"```(?:sql)?\s*(.*?)```", llm_output, re.S | re.I)
    sql = m.group(1) if m else llm_output
    return sql.strip().rstrip(";").strip()


def validate_sql(sql: str, allowed_tables: set[str], row_limit: int = 500) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQLError(f"SQL does not parse: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQLError("Exactly one SQL statement is allowed")
    tree = statements[0]

    if not isinstance(tree, exp.Query):
        raise UnsafeSQLError(f"Only SELECT queries are allowed, got {type(tree).__name__}")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQLError(f"Forbidden operation: {type(node).__name__}")
        if isinstance(node, exp.Select) and node.args.get("into"):
            raise UnsafeSQLError("SELECT INTO is not allowed")
        if isinstance(node, exp.Func):
            fname = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if fname.startswith(BLOCKED_FUNCTION_PREFIXES) or fname in BLOCKED_FUNCTIONS:
                raise UnsafeSQLError(f"Function not allowed: {fname}")
        if isinstance(node, exp.Table) and node.db and node.db.lower() != "public":
            raise UnsafeSQLError(f"Schema not allowed: {node.db}")

    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    used = {t.name.lower() for t in tree.find_all(exp.Table)} - cte_names
    unknown = used - {t.lower() for t in allowed_tables}
    if unknown:
        raise UnsafeSQLError(f"Unknown or disallowed tables: {', '.join(sorted(unknown))}")

    # Cap result size. Keep a smaller LIMIT the model wrote; replace a larger one.
    limit = tree.args.get("limit")
    current = None
    if limit is not None:
        lit = limit.expression if isinstance(limit, exp.Limit) else None
        if isinstance(lit, exp.Literal) and lit.is_int:
            current = int(lit.this)
    if current is None or current > row_limit:
        tree = tree.limit(row_limit, copy=False)
    return tree.sql(dialect="postgres", pretty=True)
