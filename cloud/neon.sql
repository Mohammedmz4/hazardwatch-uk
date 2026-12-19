-- Once, as owner in a new dedicated project. Create hw_publisher via SQL,
-- then set its password in the Neon console before storing its direct URI.
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE ROLE hw_publisher LOGIN;
CREATE SCHEMA hw_cloud AUTHORIZATION hw_publisher;
GRANT USAGE ON SCHEMA public TO hw_publisher;
