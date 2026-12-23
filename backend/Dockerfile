FROM python:3.12-slim

WORKDIR /app

COPY backend/pyproject.toml /app/pyproject.toml
RUN pip install --no-cache-dir \
    "fastapi>=0.115" \
    "uvicorn[standard]>=0.30" \
    "sqlalchemy>=2.0" \
    "alembic>=1.13" \
    "psycopg2-binary>=2.9" \
    "cryptography>=42.0" \
    "pyjwt>=2.9" \
    "pydantic>=2.7" \
    "pydantic-settings>=2.3" \
    "python-multipart>=0.0.9" \
    "httpx>=0.27"

COPY backend/ /app/
COPY data/ /data/

ENV PYTHONPATH=/app
EXPOSE 8000

CMD ["python", "/app/entrypoint.py"]
