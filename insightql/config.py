from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    # Read-only connection used to run generated SQL
    database_url: str = field(
        default_factory=lambda: _env(
            "DATABASE_URL", "postgresql://insightql_reader:reader_password_change_me@localhost:5432/insightql"
        )
    )
    knowledge_dir: Path = field(default_factory=lambda: Path(_env("KNOWLEDGE_DIR", str(ROOT / "knowledge"))))
    chroma_dir: str = field(default_factory=lambda: _env("CHROMA_DIR", str(ROOT / ".chroma")))

    # ollama | bedrock | groq (free hosted demo). Defaults to groq when a GROQ_API_KEY is present.
    llm_provider: str = field(
        default_factory=lambda: _env("LLM_PROVIDER", "groq" if os.environ.get("GROQ_API_KEY") else "ollama")
    )
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY", ""))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "llama-3.3-70b-versatile"))
    aws_region: str = field(default_factory=lambda: _env("AWS_REGION", "us-east-1"))
    bedrock_chat_model: str = field(default_factory=lambda: _env("BEDROCK_CHAT_MODEL", "amazon.nova-lite-v1:0"))
    bedrock_embed_model: str = field(
        default_factory=lambda: _env("BEDROCK_EMBED_MODEL", "amazon.titan-embed-text-v2:0")
    )
    ollama_url: str = field(default_factory=lambda: _env("OLLAMA_URL", "http://localhost:11434"))
    ollama_chat_model: str = field(default_factory=lambda: _env("OLLAMA_CHAT_MODEL", "qwen2.5-coder:7b"))
    ollama_embed_model: str = field(default_factory=lambda: _env("OLLAMA_EMBED_MODEL", "nomic-embed-text"))

    k_tables: int = field(default_factory=lambda: int(_env("K_TABLES", "3")))
    k_glossary: int = field(default_factory=lambda: int(_env("K_GLOSSARY", "3")))
    k_examples: int = field(default_factory=lambda: int(_env("K_EXAMPLES", "3")))
    max_attempts: int = field(default_factory=lambda: int(_env("MAX_ATTEMPTS", "3")))
    row_limit: int = field(default_factory=lambda: int(_env("ROW_LIMIT", "500")))
    summarize: bool = field(default_factory=lambda: _env("SUMMARIZE", "true").lower() == "true")


def get_settings() -> Settings:
    return Settings()
