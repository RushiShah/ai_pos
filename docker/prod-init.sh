#!/bin/sh
# Creates the two database accounts with the passwords from the environment, on first start only.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -v owner="$POS_OWNER_PASSWORD" -v app="$POS_APP_PASSWORD" <<'SQL'
CREATE ROLE pos_owner LOGIN PASSWORD :'owner' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE pos_app LOGIN PASSWORD :'app' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE pos OWNER pos_owner;
SQL
