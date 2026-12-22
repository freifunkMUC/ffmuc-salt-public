#!/bin/sh
# Runs once on an empty data directory: own role and database for MAS.
set -eu
psql -v ON_ERROR_STOP=1 -v pw="$MAS_DB_PASSWORD" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE mas LOGIN PASSWORD :'pw';
CREATE DATABASE mas OWNER mas TEMPLATE template0 ENCODING 'UTF8' LOCALE 'C';
SQL
