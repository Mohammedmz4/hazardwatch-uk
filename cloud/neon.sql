-- Once, as owner in a new dedicated project. Create hw_publisher via SQL,
-- then set its password in the Neon console before storing its direct URI.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE ROLE hw_publisher LOGIN;
CREATE SCHEMA IF NOT EXISTS hw_cloud;
GRANT USAGE, CREATE ON SCHEMA hw_cloud TO hw_publisher;
GRANT USAGE ON SCHEMA public TO hw_publisher;
