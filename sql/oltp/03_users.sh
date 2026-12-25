#!/bin/bash
# ETL üçün yalnız oxuma hüquqlu istifadəçi.
# pg_read_all_stats: ETL başqa sessiyaların açıq tranzaksiyalarının başlama vaxtını görməlidir.
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
     -v reader="$OLTP_READER_USER" -v pw="$OLTP_READER_PASSWORD" <<'SQL'
CREATE ROLE :"reader" LOGIN PASSWORD :'pw';
ALTER ROLE :"reader" SET default_transaction_read_only = on;
GRANT USAGE ON SCHEMA public TO :"reader";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"reader";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO :"reader";
GRANT pg_read_all_stats TO :"reader";
SQL
