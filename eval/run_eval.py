"""Execution-accuracy evaluation for the text-to-SQL pipeline.

    python eval/run_eval.py              # uses LLM_PROVIDER / DATABASE_URL from the environment
    python eval/run_eval.py --no-rag     # ablation: same model, schema only, no retrieved definitions/examples

Writes eval/results.json and prints a summary you can quote, e.g. "execution accuracy 13/15".
"""
from __future__ import annotations

import argparse
import json
import numbers
import statistics
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from insightql.config import get_settings  # noqa: E402
from insightql.db import run_query  # noqa: E402
from insightql.engine import InsightEngine  # noqa: E402
from insightql.llm import get_provider  # noqa: E402
from insightql.retriever import KnowledgeRetriever  # noqa: E402


def _value(v):
    if isinstance(v, numbers.Number) and not isinstance(v, bool):
        return round(float(v), 2)
    return str(v)


def normalise(df, order_matters: bool):
    rows = [tuple(_value(v) for v in row) for row in df.itertuples(index=False)]
    return rows if order_matters else sorted(rows, key=repr)


def matches(generated, gold) -> bool:
    """Exact match, or same row count with every gold value present (allows extra columns
    such as a label next to a count, or different column order)."""
    if generated == gold:
        return True
    if len(generated) != len(gold):
        return False
    gen_values = {v for row in generated for v in row}
    return all(v in gen_values for row in gold for v in row)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-rag", action="store_true", help="disable glossary and example retrieval")
    args = ap.parse_args()

    s = get_settings()
    provider = get_provider(s)
    retriever = KnowledgeRetriever(provider, s.knowledge_dir, s.chroma_dir)
    engine = InsightEngine(s, provider, retriever)
    if args.no_rag:
        original = retriever.retrieve

        def schema_only(q, *a, **kw):
            ctx = original(q, k_tables=len(retriever.table_names), k_glossary=1, k_examples=1)
            ctx.glossary, ctx.examples = [], []
            return ctx

        retriever.retrieve = schema_only

    cases = yaml.safe_load((Path(__file__).parent / "questions.yaml").read_text())
    results = []
    for i, case in enumerate(cases, 1):
        gold = normalise(run_query(s.database_url, case["gold"]), case.get("order_matters", False))
        res = engine.ask(case["question"], summarize=False)
        correct = res.ok and matches(normalise(res.data, case.get("order_matters", False)), gold)
        results.append({"question": case["question"], "correct": correct, "attempts": res.attempts,
                        "latency_ms": res.timings_ms.get("total"), "sql": res.sql, "error": res.error})
        print(f"[{i:2d}/{len(cases)}] {'PASS' if correct else 'FAIL'}  {case['question']}")

    n = len(results)
    acc = sum(r["correct"] for r in results)
    summary = {
        "mode": "no-rag" if args.no_rag else "rag",
        "model": s.ollama_chat_model if s.llm_provider == "ollama" else s.bedrock_chat_model,
        "execution_accuracy": f"{acc}/{n} ({100 * acc / n:.0f}%)",
        "self_corrected": sum(1 for r in results if r["attempts"] > 1 and r["correct"]),
        "median_latency_ms": statistics.median(r["latency_ms"] for r in results),
    }
    out = Path(__file__).parent / f"results_{summary['mode']}.json"
    out.write_text(json.dumps({"summary": summary, "results": results}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
