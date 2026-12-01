\getenv ingestion_password INGESTION_DB_PASSWORD
\getenv analytics_password ANALYTICS_DB_PASSWORD
\getenv api_password API_DB_PASSWORD

BEGIN;

CREATE ROLE ingestion_user LOGIN PASSWORD :'ingestion_password';
CREATE ROLE analytics_user LOGIN PASSWORD :'analytics_password';
CREATE ROLE api_user LOGIN PASSWORD :'api_password';

REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"DBNAME" TO ingestion_user, analytics_user, api_user;
REVOKE ALL ON SCHEMA public FROM PUBLIC;

COMMIT;
