#!/bin/bash
# Superset üçün yalnız oxuma hüquqlu istifadəçi
set -e
clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery <<SQL
CREATE USER IF NOT EXISTS ${CLICKHOUSE_BI_USER} IDENTIFIED BY '${CLICKHOUSE_BI_PASSWORD}' SETTINGS readonly = 2, session_timezone = 'Asia/Baku';
GRANT SELECT ON dwh.* TO ${CLICKHOUSE_BI_USER};
GRANT SELECT ON etl.dq_results TO ${CLICKHOUSE_BI_USER};
SQL
