#!/bin/sh
# Wird von wiederherstellen.sh im Datenbank-Container aufgerufen: einspielen.sh <Datei> <Name für den alten Stand>
set -eu
sql() { psql -v ON_ERROR_STOP=1 -qAt -d "$1" -c "$2"; }
sql postgres "CREATE DATABASE cpt_neu"
trap 'psql -q -d postgres -c "DROP DATABASE IF EXISTS cpt_neu"' EXIT
ts=$(sql postgres "SELECT count(*) FROM pg_available_extensions WHERE name='timescaledb'")
if [ "$ts" = 1 ]; then sql cpt_neu "CREATE EXTENSION IF NOT EXISTS timescaledb"; sql cpt_neu "SELECT timescaledb_pre_restore()" > /dev/null; fi
pg_restore --exit-on-error --no-owner -d cpt_neu "$1"
if [ "$ts" = 1 ]; then sql cpt_neu "SELECT timescaledb_post_restore()" > /dev/null; fi
# Erst nach erfolgreichem Einspielen tauschen.
sql postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('cpt','cpt_neu') AND pid <> pg_backend_pid()" > /dev/null
sql postgres "ALTER DATABASE cpt RENAME TO $2"
sql postgres "ALTER DATABASE cpt_neu RENAME TO cpt"
trap - EXIT
