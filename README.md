# InsightQL: RAG Text-to-SQL Analytics Assistant

**🚀 Live demo: [amit-insightql.streamlit.app](https://amit-insightql.streamlit.app)** 
Free hosted demo: Groq LLM, local embeddings, and a read-only DuckDB copy of the sample warehouse (the PostgreSQL SQL is transpiled with sqlglot).

<details><summary>Run the demo yourself</summary>

Deploy `streamlit_app.py` on [Streamlit Community Cloud](https://share.streamlit.io) (Python 3.12) and add a free [Groq API key](https://console.groq.com/keys) to the app's secrets:

```toml
GROQ_API_KEY = "gsk_..."
```
Locally: `GROQ_API_KEY=gsk_... streamlit run streamlit_app.py`. The demo needs the key to write SQL.
</details>

Ask business questions in plain English, like *"What was the return rate by category last quarter?"*, and get the answer as **SQL, a table, an auto-selected chart and a short AI-written insight**. Every answer comes from queries run on a live PostgreSQL database.

The LLM doesn't memorise the schema. **Retrieval-Augmented Generation** pulls three kinds of context from a **ChromaDB** vector store for each question:

1. **Data dictionary:** the most relevant tables and column descriptions.
2. **Business glossary:** the company's definitions of revenue, margin, AOV, return rate, "last month" and so on.
3. **Verified examples:** the closest question→SQL pairs, used as few-shot examples.

Generated SQL passes three safety layers before it touches data, and failed queries are self-corrected.

```
question ──► embed ──► ChromaDB ──► top-k tables + metric definitions + example queries
                                              │
                                              ▼
                                   LLM (Ollama / Amazon Bedrock) ──► SQL
                                              │
               ┌──────────── error fed back ◄─┤  (up to 3 attempts)
               │                              ▼
               │        sql_guard: single SELECT, allowed tables only, no pg_* functions, LIMIT
               │                              ▼
               └──── PostgreSQL: READ ONLY transaction + timeout + SELECT-only role
                                              ▼
                      pandas DataFrame ──► chart heuristic (line / bar / metric) ──► LLM summary
```

## Features

- **RAG over schema and business logic.** The prompt stays small and metric definitions stay consistent with the business (e.g. revenue excludes cancelled and returned orders).
- **Defence-in-depth SQL safety.**
  - `sqlglot` parse-tree checks block DML/DDL, multiple statements, `SELECT INTO`, system schemas and `pg_*` functions, and enforce a row limit.
  - Queries run in `READ ONLY` transactions with a `statement_timeout`.
  - The app's database role has SELECT grants only.
- **Self-correction.** Database or validation errors go back to the model with its own query, so it can fix them.
- **Analytics output.** Results come back as a DataFrame with an automatic Plotly chart and CSV download. The LLM writes a summary from the actual numbers.
- **Measured quality.** `eval/run_eval.py` scores **execution accuracy** on a held-out set of 15 questions with hand-written gold SQL. `--no-rag` runs an ablation that shows what retrieval adds.
- **Cloud deployment.** Terraform provisions **Amazon RDS for PostgreSQL** (private, encrypted) and an **EC2** host that runs the Docker containers and uses **Amazon Bedrock** through an IAM instance role.
  - Secrets live in **SSM Parameter Store**.
  - The database is reachable only from the app's security group.
  - Shell access is through Session Manager, so no SSH port is open.
- **CI.** GitHub Actions runs lint and the tests against a real Postgres service container, builds the Docker image and runs `terraform validate`.

## Run locally

```bash
# 1. LLM (free): https://ollama.com
ollama pull qwen2.5-coder:7b && ollama pull nomic-embed-text

# 2. Postgres + sample data + API + UI
docker compose up --build
# UI:  http://localhost:8501
# API: http://localhost:8000/docs
```

Without Docker:

```bash
pip install -r requirements-dev.txt
python db/seed.py --database-url postgresql://admin:admin_password@localhost:5432/insightql
uvicorn insightql.api:app --reload                 # terminal 1
streamlit run ui/app.py                            # terminal 2
```

API example:

```bash
curl -s localhost:8000/query -H 'content-type: application/json' \
  -d '{"question": "Top 5 products by gross margin this year"}' | jq '.sql, .summary, .rows[:3]'
```

## Evaluate

```bash
python eval/run_eval.py            # RAG pipeline
python eval/run_eval.py --no-rag   # same model, schema only (ablation)
```

Each run prints execution accuracy (e.g. `13/15`), how many questions self-correction rescued and median latency, and saves per-question results to `eval/results_*.json`. Results depend on the model you run. Report the numbers you measure.

## Deploy to AWS

Prerequisites: Terraform ≥ 1.5, AWS CLI configured, Bedrock access enabled for Titan Text Embeddings V2 and Nova Lite (or set `bedrock_chat_model`). Push this repo to GitHub first, because the EC2 host clones it.

```bash
cd infra
terraform init
terraform apply -var "allowed_cidr=$(curl -s https://checkip.amazonaws.com)/32"
terraform output app_url      # ready ~5-10 min after apply (RDS + container build)
```

Tear down with `terraform destroy` when you're done. The running cost is a t3.small instance, a db.t4g.micro database (free-tier eligible on new accounts) and Bedrock tokens.

## Tests

```bash
python db/seed.py --database-url postgresql://admin:admin_password@localhost:5432/insightql
pytest -q
```

The tests use a scripted LLM, so they need no model or network. They cover the SQL guard (10 attack patterns), chart selection, retrieval, the self-correction loop and the read-only database role.

## Layout

```
insightql/
  engine.py      pipeline: retrieve -> generate -> validate -> execute -> retry -> chart -> summarise
  retriever.py   ChromaDB index over tables, glossary and examples (re-embeds only when they change)
  sql_guard.py   sqlglot-based static validation + LIMIT enforcement
  db.py          read-only execution with timeout
  charts.py      chart-type heuristics
  llm.py         Ollama and Bedrock providers
  api.py         FastAPI service
ui/app.py        Streamlit front end
knowledge/       data dictionary, business glossary, verified examples (YAML, edit to add tables)
db/              schema, read-only role, synthetic data generator
eval/            held-out questions + execution-accuracy harness
infra/           Terraform: RDS PostgreSQL, EC2, IAM, SSM, security groups
```

## Using your own database

Describe your tables in `knowledge/tables.yaml`, add metric definitions to `glossary.yaml` and a few verified queries to `examples.yaml`. Then point `DATABASE_URL` at a read-only user. The vector index rebuilds automatically.
