#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv writer_password HW_WRITER_PASSWORD
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE ROLE hw_writer LOGIN PASSWORD :'writer_password';
CREATE SCHEMA hw AUTHORIZATION hw_writer;
CREATE SCHEMA hw_cloud;
GRANT USAGE, CREATE ON SCHEMA hw_cloud TO hw_writer;
SQL
