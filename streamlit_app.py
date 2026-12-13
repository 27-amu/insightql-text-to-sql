"""Free hosted demo of InsightQL (Streamlit Community Cloud).

Runs the full pipeline in-process: ChromaDB retrieval -> Groq LLM writes PostgreSQL ->
sqlglot guard -> transpiled and run on a read-only DuckDB copy of the sample warehouse.
Set GROQ_API_KEY in the app's secrets.
"""
from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import streamlit as st

try:  # Streamlit secrets -> environment variables
    for _k, _v in st.secrets.items():
        if isinstance(_v, str):
            os.environ.setdefault(_k, _v)
except Exception:
    pass

from db.seed import load_duckdb  # noqa: E402
from insightql.config import get_settings  # noqa: E402
from insightql.engine import InsightEngine  # noqa: E402
from insightql.llm import get_provider  # noqa: E402
from insightql.retriever import KnowledgeRetriever  # noqa: E402
from ui.render import example_buttons, render_result  # noqa: E402

DB_PATH = "/tmp/insightql_demo.duckdb"
st.set_page_config(page_title="InsightQL demo", page_icon="📊", layout="wide")


@st.cache_resource(show_spinner="Building the sample warehouse and indexing the data dictionary...")
def build_engine():
    if not Path(DB_PATH).exists():
        load_duckdb(DB_PATH)  # ~20k orders, regenerated so dates always cover the last 24 months
    settings = replace(get_settings(), database_url=f"duckdb://{DB_PATH}")
    provider = get_provider(settings)
    return InsightEngine(settings, provider, KnowledgeRetriever(provider, settings.knowledge_dir)), settings


st.title("📊 InsightQL")
st.caption("Ask a business question in plain English. The AI retrieves the relevant tables and metric "
           "definitions (RAG), writes SQL, checks it is safe, runs it and charts the answer.")

if not os.environ.get("GROQ_API_KEY"):
    st.warning("This demo needs a free Groq API key: add `GROQ_API_KEY` in the app's secrets.")
    st.stop()

engine, settings = build_engine()
with st.sidebar:
    example_buttons()
    summarize = st.toggle("Write an AI summary", value=True)
    st.divider()
    st.caption("Sample e-commerce data: 2,000 customers, 20,000 orders, 5 tables (synthetic).")
    st.markdown("[Source code on GitHub](https://github.com/27-amu/insightql-text-to-sql)")

question = st.text_input("Your question", key="question", placeholder="e.g. Revenue by category this year")
if st.button("Ask", type="primary") and question:
    with st.spinner("Retrieving schema context, writing SQL and running it..."):
        try:
            res = engine.ask(question, summarize).to_dict()
        except Exception as e:
            st.error(f"LLM call failed: {e}")
            st.stop()
    render_result(res)
