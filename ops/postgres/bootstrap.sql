-- Roles and databases; safe to run repeatedly. M2 adds n8n, M3 the DBOS system database.
SELECT 'CREATE ROLE app LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app')\gexec

ALTER ROLE app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';

SELECT 'CREATE DATABASE business_agent OWNER app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent')\gexec

SELECT 'CREATE DATABASE business_agent_test OWNER app'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'business_agent_test')\gexec
