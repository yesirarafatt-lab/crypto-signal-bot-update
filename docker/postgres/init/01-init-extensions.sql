-- Enables Postgres extensions used by the application. Runs automatically
-- on first container boot only (docker-entrypoint-initdb.d convention) —
-- it is skipped on subsequent restarts once the postgres_data volume
-- already has an initialized data directory.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
