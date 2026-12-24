-- Development-only passwords.
CREATE ROLE pos_owner LOGIN PASSWORD 'pos_owner_dev' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE pos_app LOGIN PASSWORD 'pos_app_dev' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE pos OWNER pos_owner;
CREATE DATABASE pos_test OWNER pos_owner;
