#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  --set=jarvis_password="$JARVIS_DB_PASSWORD" --set=n8n_password="$N8N_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE jarvis LOGIN PASSWORD %L', :'jarvis_password') \gexec
CREATE DATABASE jarvis OWNER jarvis;
REVOKE ALL ON DATABASE jarvis FROM PUBLIC;
SELECT format('CREATE ROLE n8n LOGIN PASSWORD %L', :'n8n_password') \gexec
CREATE DATABASE n8n OWNER n8n;
REVOKE ALL ON DATABASE n8n FROM PUBLIC;
SQL
