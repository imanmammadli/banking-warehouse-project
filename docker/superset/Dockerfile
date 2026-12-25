FROM apache/superset:6.1.0
USER root
RUN uv pip install --python /app/.venv/bin/python --no-cache psycopg2-binary "clickhouse-connect>=0.8,<1"
USER superset
