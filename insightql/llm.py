"""Chat + embedding providers: Ollama (free, local) or Amazon Bedrock."""
from __future__ import annotations

import json
from typing import Protocol

import numpy as np

from insightql.config import Settings


class Provider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def chat(self, system: str, messages: list[dict]) -> str: ...


def _normalize(v) -> list[list[float]]:
    a = np.asarray(v, dtype=np.float32)
    a /= np.clip(np.linalg.norm(a, axis=1, keepdims=True), 1e-12, None)
    return a.tolist()


class OllamaProvider:
    def __init__(self, s: Settings):
        import requests

        self.s, self.http = s, requests.Session()

    def embed(self, texts):
        r = self.http.post(f"{self.s.ollama_url}/api/embed",
                           json={"model": self.s.ollama_embed_model, "input": texts}, timeout=120)
        r.raise_for_status()
        return _normalize(r.json()["embeddings"])

    def chat(self, system, messages):
        r = self.http.post(
            f"{self.s.ollama_url}/api/chat",
            json={"model": self.s.ollama_chat_model, "stream": False, "options": {"temperature": 0},
                  "messages": [{"role": "system", "content": system}, *messages]},
            timeout=300,
        )
        r.raise_for_status()
        return r.json()["message"]["content"]


class BedrockProvider:
    def __init__(self, s: Settings):
        import boto3

        self.s = s
        self.client = boto3.client("bedrock-runtime", region_name=s.aws_region)

    def embed(self, texts):
        out = []
        for t in texts:
            resp = self.client.invoke_model(modelId=self.s.bedrock_embed_model,
                                            body=json.dumps({"inputText": t, "dimensions": 512, "normalize": True}))
            out.append(json.loads(resp["body"].read())["embedding"])
        return _normalize(out)

    def chat(self, system, messages):
        resp = self.client.converse(
            modelId=self.s.bedrock_chat_model,
            system=[{"text": system}],
            messages=[{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages],
            inferenceConfig={"maxTokens": 1000, "temperature": 0},
        )
        return resp["output"]["message"]["content"][0]["text"]


class GroqProvider:
    """Free hosted demo: Groq for SQL and summaries, local fastembed model for embeddings."""

    def __init__(self, s: Settings):
        from insightql.free_providers import LocalEmbedder

        self.s = s
        self.embedder = LocalEmbedder()

    def embed(self, texts):
        return self.embedder.embed(texts).tolist()

    def chat(self, system, messages):
        from insightql.free_providers import groq_chat

        return groq_chat([{"role": "system", "content": system}, *messages], self.s.groq_api_key,
                         self.s.groq_model, temperature=0, max_tokens=1000)


def get_provider(s: Settings) -> Provider:
    if s.llm_provider == "bedrock":
        return BedrockProvider(s)
    if s.llm_provider == "ollama":
        return OllamaProvider(s)
    if s.llm_provider == "groq":
        return GroqProvider(s)
    raise ValueError(f"Unknown LLM_PROVIDER {s.llm_provider!r}")
