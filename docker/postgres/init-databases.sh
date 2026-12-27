#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  --set=jarvis_password="$JARVIS_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE jarvis LOGIN PASSWORD %L', :'jarvis_password') \gexec
CREATE DATABASE jarvis OWNER jarvis;
REVOKE ALL ON DATABASE jarvis FROM PUBLIC;
SQL
