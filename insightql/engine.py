"""The question -> SQL -> answer pipeline.

1. Retrieve relevant tables, metric definitions and examples (RAG).
2. Ask the LLM for one PostgreSQL SELECT.
3. Validate it (sql_guard) and run it read-only.
4. On a validation or database error, send the error back to the LLM and retry.
5. Choose a chart and, optionally, write a short plain-English insight.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field

import pandas as pd

from insightql.charts import suggest_chart
from insightql.config import Settings
from insightql.db import QueryError, run_query
from insightql.llm import Provider
from insightql.retriever import Context, KnowledgeRetriever
from insightql.sql_guard import UnsafeSQLError, extract_sql, validate_sql

SQL_SYSTEM = """You are a senior analytics engineer writing PostgreSQL for a business user.
Rules:
- Return exactly one SELECT statement in a ```sql code block and nothing else.
- Use only the tables and columns described in the context. Never invent columns.
- Follow the business definitions exactly (e.g. which order statuses count as revenue).
- Give every computed column a short snake_case alias. Round money and percentages to 2 decimals.
- Use date_trunc('month', ...)::date for monthly grouping and ORDER BY time for trends."""

SUMMARY_SYSTEM = """You explain query results to a business user in 2-3 short sentences.
State the key numbers and the most notable pattern. Do not mention SQL. Do not invent numbers."""


@dataclass
class QueryResult:
    question: str
    sql: str | None = None
    data: pd.DataFrame | None = None
    chart: dict = field(default_factory=dict)
    summary: str | None = None
    error: str | None = None
    attempts: int = 0
    tables_used: list[str] = field(default_factory=list)
    timings_ms: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error is None

    def to_dict(self, max_rows: int = 500) -> dict:
        d = asdict(self)
        d.pop("data")
        if self.data is not None:
            split = json.loads(self.data.head(max_rows).to_json(orient="split", index=False, date_format="iso"))
            d["columns"], d["rows"], d["row_count"] = split["columns"], split["data"], len(self.data)
        return d


def build_sql_prompt(question: str, ctx: Context) -> str:
    return (
        "Tables:\n" + "\n\n".join(ctx.table_docs)
        + f"\n\nJoin keys: {ctx.relationships}"
        + "\n\nBusiness definitions:\n" + "\n".join(f"- {g}" for g in ctx.glossary)
        + "\n\nVerified examples:\n" + "\n\n".join(ctx.examples)
        + f"\n\nQuestion: {question}"
    )


class InsightEngine:
    def __init__(self, settings: Settings, provider: Provider, retriever: KnowledgeRetriever):
        self.s = settings
        self.provider = provider
        self.retriever = retriever
        self.allowed_tables = set(retriever.table_names)

    def ask(self, question: str, summarize: bool | None = None) -> QueryResult:
        res = QueryResult(question=question)
        t0 = time.perf_counter()
        ctx = self.retriever.retrieve(question, self.s.k_tables, self.s.k_glossary, self.s.k_examples)
        res.tables_used = ctx.tables
        res.timings_ms["retrieval"] = _ms(t0)

        messages = [{"role": "user", "content": build_sql_prompt(question, ctx)}]
        t1 = time.perf_counter()
        for attempt in range(1, self.s.max_attempts + 1):
            res.attempts = attempt
            reply = self.provider.chat(SQL_SYSTEM, messages)
            try:
                sql = validate_sql(extract_sql(reply), self.allowed_tables, self.s.row_limit)
                res.sql = sql
                res.data = run_query(self.s.database_url, sql)
                res.error = None
                break
            except (UnsafeSQLError, QueryError) as e:
                res.error = str(e)
                # Self-correction: show the model its own query and the exact error.
                messages += [
                    {"role": "assistant", "content": reply},
                    {"role": "user", "content": f"That query failed with: {e}\n"
                                                "Fix it and return only the corrected SQL in a ```sql block."},
                ]
        res.timings_ms["sql"] = _ms(t1)
        if not res.ok:
            res.timings_ms["total"] = _ms(t0)
            return res

        res.chart = suggest_chart(res.data)
        if self.s.summarize if summarize is None else summarize:
            t2 = time.perf_counter()
            table = res.data.head(25).to_csv(index=False) if len(res.data) else "(no rows)"
            res.summary = self.provider.chat(
                SUMMARY_SYSTEM,
                [{"role": "user", "content": f"Question: {question}\n\nResult ({len(res.data)} rows):\n{table}"}],
            ).strip()
            res.timings_ms["summary"] = _ms(t2)
        res.timings_ms["total"] = _ms(t0)
        return res


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)
