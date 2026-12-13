FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY insightql ./insightql
COPY knowledge ./knowledge
COPY db ./db
COPY ui ./ui
COPY eval ./eval

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000 8501
CMD ["uvicorn", "insightql.api:app", "--host", "0.0.0.0", "--port", "8000"]
