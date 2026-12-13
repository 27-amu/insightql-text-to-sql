"""REST API: POST /query turns a business question into SQL, data, a chart spec and an insight."""
from __future__ import annotations

from functools import lru_cache

from fastapi import FastAPI
from pydantic import BaseModel, Field

from insightql.config import get_settings
from insightql.engine import InsightEngine
from insightql.llm import get_provider
from insightql.retriever import KnowledgeRetriever

app = FastAPI(title="InsightQL - RAG Text-to-SQL Analytics", version="1.0.0")


@lru_cache
def engine() -> InsightEngine:
    s = get_settings()
    provider = get_provider(s)
    return InsightEngine(s, provider, KnowledgeRetriever(provider, s.knowledge_dir, s.chroma_dir))


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    summarize: bool | None = None


@app.get("/health")
def health():
    return {"status": "ok", "tables": sorted(engine().allowed_tables)}


@app.post("/query")
def query(req: QueryRequest):
    return engine().ask(req.question, req.summarize).to_dict()
