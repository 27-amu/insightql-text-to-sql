import hashlib
import os
import re

import numpy as np
import psycopg
import pytest

READER_URL = os.environ.get(
    "DATABASE_URL", "postgresql://insightql_reader:reader_password_change_me@localhost:5432/insightql"
)


class ScriptedProvider:
    """Deterministic stand-in for the LLM: hashing embeddings + a queue of canned replies."""

    def __init__(self, replies=None):
        self.replies = list(replies or [])
        self.calls = []

    def embed(self, texts):
        out = np.zeros((len(texts), 256), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in re.findall(r"[a-z_]+", t.lower()):
                out[i, int(hashlib.md5(tok.encode()).hexdigest(), 16) % 256] += 1
        out /= np.clip(np.linalg.norm(out, axis=1, keepdims=True), 1e-9, None)
        return out.tolist()

    def chat(self, system, messages):
        self.calls.append(messages)
        return self.replies.pop(0) if self.replies else "Revenue is highest in Electronics."


@pytest.fixture(scope="session")
def database_url():
    try:
        psycopg.connect(READER_URL, connect_timeout=3).close()
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL with seeded data not available (run db/seed.py)")
    return READER_URL
