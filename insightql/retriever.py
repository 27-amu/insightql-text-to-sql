"""Schema-aware retrieval with ChromaDB.

The data dictionary, business glossary and verified example queries are embedded into
one Chroma collection. For each question we retrieve the most relevant tables, metric
definitions and few-shot examples separately, so the prompt stays small even when the
warehouse has hundreds of tables.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import chromadb
import yaml

from insightql.llm import Provider


@dataclass
class Context:
    tables: list[str] = field(default_factory=list)
    table_docs: list[str] = field(default_factory=list)
    glossary: list[str] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    relationships: str = ""


def load_knowledge(knowledge_dir: Path) -> tuple[list[dict], str]:
    tables_yaml = yaml.safe_load((knowledge_dir / "tables.yaml").read_text())
    glossary = yaml.safe_load((knowledge_dir / "glossary.yaml").read_text())
    examples = yaml.safe_load((knowledge_dir / "examples.yaml").read_text())

    docs: list[dict] = []
    for name, t in tables_yaml["tables"].items():
        cols = "\n".join(f"  - {c}: {d}" for c, d in t["columns"].items())
        docs.append({"id": f"table:{name}", "kind": "table", "name": name,
                     "text": f"Table {name}: {t['description']}\nColumns:\n{cols}"})
    for i, g in enumerate(glossary):
        docs.append({"id": f"glossary:{i}", "kind": "glossary", "name": g["term"],
                     "text": f"{g['term']}: {g['definition'].strip()}"})
    for i, e in enumerate(examples):
        docs.append({"id": f"example:{i}", "kind": "example", "name": e["question"],
                     "text": f"Question: {e['question']}\nSQL:\n{e['sql'].strip()}"})
    return docs, tables_yaml["relationships"].strip()


class KnowledgeRetriever:
    def __init__(self, provider: Provider, knowledge_dir: Path, persist_dir: str | None = None):
        self.provider = provider
        client = chromadb.PersistentClient(path=persist_dir) if persist_dir else chromadb.EphemeralClient()
        self.docs, self.relationships = load_knowledge(knowledge_dir)
        self.table_names = sorted(d["name"] for d in self.docs if d["kind"] == "table")

        # Re-embed only when the knowledge files change (collection name includes a content hash).
        digest = hashlib.sha1("".join(d["text"] for d in self.docs).encode()).hexdigest()[:10]
        self.collection = client.get_or_create_collection(
            name=f"knowledge_{digest}", embedding_function=None, metadata={"hnsw:space": "cosine"}
        )
        if self.collection.count() != len(self.docs):
            self.collection.upsert(
                ids=[d["id"] for d in self.docs],
                documents=[d["text"] for d in self.docs],
                metadatas=[{"kind": d["kind"], "name": d["name"]} for d in self.docs],
                embeddings=self.provider.embed([d["text"] for d in self.docs]),
            )

    def _query(self, vec, kind: str, k: int) -> list[tuple[str, str]]:
        res = self.collection.query(query_embeddings=[vec], n_results=k, where={"kind": kind})
        return list(zip([m["name"] for m in res["metadatas"][0]], res["documents"][0], strict=True))

    def retrieve(self, question: str, k_tables: int = 3, k_glossary: int = 3, k_examples: int = 3) -> Context:
        vec = self.provider.embed([question])[0]
        tables = self._query(vec, "table", k_tables)
        return Context(
            tables=[n for n, _ in tables],
            table_docs=[d for _, d in tables],
            glossary=[d for _, d in self._query(vec, "glossary", k_glossary)],
            examples=[d for _, d in self._query(vec, "example", k_examples)],
            relationships=self.relationships,
        )
