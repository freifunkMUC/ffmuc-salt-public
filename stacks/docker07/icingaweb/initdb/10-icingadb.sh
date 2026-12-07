#!/bin/sh
# First start only: Icinga DB database and roles. icingadb owns the schema, icingadb_web may only read.
set -eu
: "${ICINGADB_PASSWORD:?}" "${ICINGADB_WEB_PASSWORD:?}"
psql -v ON_ERROR_STOP=1 -U postgres -d postgres \
  -v dbpw="$ICINGADB_PASSWORD" -v webpw="$ICINGADB_WEB_PASSWORD" <<'SQL'
CREATE ROLE icingadb LOGIN PASSWORD :'dbpw';
CREATE ROLE icingadb_web LOGIN PASSWORD :'webpw';
CREATE DATABASE icingadb OWNER icingadb TEMPLATE template0
  ENCODING 'UTF8' LC_COLLATE 'en_US.UTF-8' LC_CTYPE 'en_US.UTF-8';
\connect icingadb
CREATE EXTENSION IF NOT EXISTS citext;
GRANT USAGE ON SCHEMA public TO icingadb_web;
ALTER DEFAULT PRIVILEGES FOR ROLE icingadb IN SCHEMA public GRANT SELECT ON TABLES TO icingadb_web;
ALTER DEFAULT PRIVILEGES FOR ROLE icingadb IN SCHEMA public GRANT SELECT ON SEQUENCES TO icingadb_web;
SQL
