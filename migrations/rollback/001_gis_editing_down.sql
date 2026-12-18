-- Rollback of 001_gis_editing.sql. DESTROYS the audit log, undo history, app users and imported GIS layers -
-- take a backup first:  pg_dump -n gis_audit -n gis_ext ... > gis_backup.sql
-- Network tables are not touched (the migration never altered them).
--   psql -h localhost -p 5434 -U postgres -d msedcl_poles_v1 -f migrations/rollback/001_gis_editing_down.sql
\set ON_ERROR_STOP on
BEGIN;
REVOKE ALL ON assets, pole_asset, sites, distribution_transformer_master, feeders, sub_stations, asset_connections,
              asset_type, cable, lines, circles, divisions, sub_divisions, regions, zones FROM msedcl_editor;
DROP SCHEMA IF EXISTS gis_audit CASCADE;
DROP SCHEMA IF EXISTS gis_ext CASCADE;
REVOKE ALL ON SCHEMA public FROM msedcl_editor;
COMMIT;
-- the role is shared by all databases of this server; drop it only when no other database uses it:
--   REVOKE CONNECT ON DATABASE msedcl_poles_v1 FROM msedcl_editor;  DROP ROLE msedcl_editor;
