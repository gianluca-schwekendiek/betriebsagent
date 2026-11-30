-- Roles and databases; safe to run repeatedly.
SELECT 'CREATE ROLE app LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app')\gexec

ALTER ROLE app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';

SELECT 'CREATE DATABASE business_agent OWNER app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent')\gexec

SELECT 'CREATE DATABASE business_agent_test OWNER app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_test')\gexec

-- DBOS workflow state: one database for the running service and one for tests.
SELECT 'CREATE DATABASE business_agent_dbos OWNER app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_dbos')\gexec

SELECT 'CREATE DATABASE business_agent_dbos_test OWNER app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_dbos_test')\gexec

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
