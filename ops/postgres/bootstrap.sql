-- Roles and databases; safe to run repeatedly.
SELECT 'CREATE ROLE app LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app')\gexec

ALTER ROLE app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';

-- Owner of the application's databases and schemas; only the migrations log in with it
-- (milestone 9). app reads and writes data (migration 0017).
SELECT 'CREATE ROLE app_owner LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_owner')\gexec

ALTER ROLE app_owner WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_owner_password';

SELECT 'CREATE DATABASE business_agent OWNER app_owner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent')\gexec

SELECT 'CREATE DATABASE business_agent_test OWNER app_owner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_test')\gexec

-- DBOS workflow state: one database for the running service and one for tests.
SELECT 'CREATE DATABASE business_agent_dbos OWNER app_owner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_dbos')\gexec

SELECT 'CREATE DATABASE business_agent_dbos_test OWNER app_owner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_dbos_test')\gexec

-- Databases created before milestone 9 belonged to app (bootstrap.sh hands over their objects).
ALTER DATABASE business_agent OWNER TO app_owner;
ALTER DATABASE business_agent_test OWNER TO app_owner;
ALTER DATABASE business_agent_dbos OWNER TO app_owner;
ALTER DATABASE business_agent_dbos_test OWNER TO app_owner;

-- n8n: own role and database; n8n creates its tables in the public schema of its own database.
SELECT 'CREATE ROLE n8n LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'n8n')\gexec

ALTER ROLE n8n WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'n8n_password';

SELECT 'CREATE DATABASE n8n OWNER n8n'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'n8n')\gexec

-- Mock systems: own role, one database for the running service and one for tests.
SELECT 'CREATE ROLE mocks LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'mocks')\gexec

ALTER ROLE mocks WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'mocks_password';

SELECT 'CREATE DATABASE mocks OWNER mocks'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'mocks')\gexec

SELECT 'CREATE DATABASE mocks_test OWNER mocks'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'mocks_test')\gexec

-- Read-only access for DBeaver on the server (decision 0066): SELECT only, never the schema auth.
SELECT 'CREATE ROLE reader LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'reader')\gexec

ALTER ROLE reader WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'reader_password';

-- Every role connects only to its own databases (milestone 9). Owners keep their rights.
REVOKE ALL ON DATABASE postgres, business_agent, business_agent_test, business_agent_dbos,
  business_agent_dbos_test, n8n, mocks, mocks_test FROM PUBLIC;
GRANT CONNECT ON DATABASE business_agent, business_agent_test, business_agent_dbos,
  business_agent_dbos_test TO app;
GRANT CONNECT ON DATABASE business_agent, business_agent_test, business_agent_dbos,
  business_agent_dbos_test TO reader;
-- DBOS's migration checks there whether its database exists (dbos/_sys_db_postgres.py).
GRANT CONNECT ON DATABASE postgres TO app_owner;
