-- MSEDCL GIS assistant: audited editing, undo/redo, users/roles, optional GIS layers.
-- Additive only: creates two new schemas and one role; existing tables are not altered.
-- Apply with tools/apply_migrations.sh (runs as a superuser, passes :editor_password).
\set ON_ERROR_STOP on

BEGIN;

CREATE SCHEMA IF NOT EXISTS gis_audit;
CREATE SCHEMA IF NOT EXISTS gis_ext;

-- ---------------------------------------------------------------- application users (Viewer / Editor / Administrator)
CREATE TABLE IF NOT EXISTS gis_audit.app_user (
    username      varchar(64) PRIMARY KEY CHECK (username ~ '^[a-z0-9_.-]{2,64}$'),
    display_name  varchar(150) NOT NULL DEFAULT '',
    role          varchar(10)  NOT NULL CHECK (role IN ('viewer', 'editor', 'admin')),
    password_hash text         NOT NULL,                -- pbkdf2_sha256$iterations$salt$hash
    is_active     boolean      NOT NULL DEFAULT true,
    created_at    timestamptz  NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- change transactions (one per confirmed operation)
CREATE TABLE IF NOT EXISTS gis_audit.change_txn (
    txn_id        uuid PRIMARY KEY,
    created_at    timestamptz NOT NULL DEFAULT now(),
    actor         varchar(64) NOT NULL,
    actor_role    varchar(10) NOT NULL,
    source        varchar(10) NOT NULL CHECK (source IN ('chat', 'map', 'api')),
    op            varchar(40) NOT NULL,                 -- move_asset, set_attribute, bulk_set_attribute, map_dtc_feeder, ...
    summary       text        NOT NULL,
    request_text  text,                                 -- the user's words (chat) or the API call
    state         varchar(10) NOT NULL DEFAULT 'applied' CHECK (state IN ('applied', 'undone')),
    item_count    integer     NOT NULL,
    is_bulk       boolean     NOT NULL DEFAULT false,
    backup_file   text,                                 -- extra JSON copy of the full rows, written for bulk operations
    last_event_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS change_txn_created_idx ON gis_audit.change_txn (created_at DESC);
CREATE INDEX IF NOT EXISTS change_txn_actor_idx ON gis_audit.change_txn (actor, created_at DESC);

-- one row per database row touched; old/new hold only the changed columns, row_before the complete original row
CREATE TABLE IF NOT EXISTS gis_audit.change_item (
    id          bigserial PRIMARY KEY,
    txn_id      uuid        NOT NULL REFERENCES gis_audit.change_txn (txn_id),
    seq         integer     NOT NULL,
    table_name  varchar(64) NOT NULL,
    row_pk      bigint      NOT NULL,
    asset_id    bigint,
    nin         text,
    label       text,
    old_values  jsonb       NOT NULL,
    new_values  jsonb       NOT NULL,
    row_before  jsonb       NOT NULL,
    UNIQUE (txn_id, seq)
);
CREATE INDEX IF NOT EXISTS change_item_asset_idx ON gis_audit.change_item (asset_id);
CREATE INDEX IF NOT EXISTS change_item_row_idx ON gis_audit.change_item (table_name, row_pk);
CREATE INDEX IF NOT EXISTS change_item_nin_idx ON gis_audit.change_item (nin);

-- apply / undo / redo history; never updated or deleted
CREATE TABLE IF NOT EXISTS gis_audit.txn_event (
    id         bigserial PRIMARY KEY,
    txn_id     uuid        NOT NULL REFERENCES gis_audit.change_txn (txn_id),
    event      varchar(10) NOT NULL CHECK (event IN ('apply', 'undo', 'redo')),
    actor      varchar(64) NOT NULL,
    actor_role varchar(10) NOT NULL,
    at         timestamptz NOT NULL DEFAULT now(),
    forced     boolean     NOT NULL DEFAULT false,      -- admin overrode a "changed since" conflict
    note       text
);
CREATE INDEX IF NOT EXISTS txn_event_txn_idx ON gis_audit.txn_event (txn_id, at);

-- feeder / DTC network snapshots for "compare with the previous version"
CREATE TABLE IF NOT EXISTS gis_audit.network_snapshot (
    id          bigserial PRIMARY KEY,
    scope_kind  varchar(12) NOT NULL CHECK (scope_kind IN ('substation', 'feeder', 'dtc')),
    scope_id    bigint      NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    reason      text        NOT NULL,
    txn_id      uuid,
    nodes       jsonb       NOT NULL,                   -- {asset_id: [lat, lon, type, nin]}
    edges       jsonb       NOT NULL                    -- [[connection_id, from, to], ...]
);
CREATE INDEX IF NOT EXISTS network_snapshot_scope_idx ON gis_audit.network_snapshot (scope_kind, scope_id, created_at DESC);

-- ---------------------------------------------------------------- optional GIS reference layers (imported with tools/import_gis_layer.py)
CREATE TABLE IF NOT EXISTS gis_ext.tree (
    id          bigserial PRIMARY KEY,
    geom        geometry(Point, 4326) NOT NULL,
    height_m    numeric,
    canopy_m    numeric,
    species     text,
    source      text NOT NULL,
    source_ref  text,
    imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS tree_geom_gist ON gis_ext.tree USING gist (geom);

CREATE TABLE IF NOT EXISTS gis_ext.feature (
    id          bigserial PRIMARY KEY,
    kind        varchar(20) NOT NULL CHECK (kind IN ('building', 'road', 'boundary', 'water', 'vegetation')),
    name        text,
    geom        geometry(Geometry, 4326) NOT NULL,
    source      text NOT NULL,
    source_ref  text,
    imported_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS feature_geom_gist ON gis_ext.feature USING gist (geom);
-- queries pre-filter with the geometry index (geom && ST_Expand(...)) and then measure on the spheroid; no geography index needed
DROP INDEX IF EXISTS gis_ext.tree_geog_gist;
DROP INDEX IF EXISTS gis_ext.feature_geog_gist;
CREATE INDEX IF NOT EXISTS feature_kind_idx ON gis_ext.feature (kind);

-- ---------------------------------------------------------------- editor role: the ONLY credential that can change network data
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'msedcl_editor') THEN
        CREATE ROLE msedcl_editor LOGIN;
    END IF;
END $$;
ALTER ROLE msedcl_editor WITH LOGIN PASSWORD :'editor_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;

GRANT CONNECT ON DATABASE :"dbname" TO msedcl_editor;
GRANT USAGE ON SCHEMA public, gis_audit, gis_ext TO msedcl_editor;
GRANT SELECT ON assets, pole_asset, sites, distribution_transformer_master, feeders, sub_stations, asset_connections,
                asset_type, cable, lines, circles, divisions, sub_divisions, regions, zones TO msedcl_editor;

-- column-level UPDATE grants: every other column (ids, NINs, soft-delete flags of assets, audit columns of the field app) stays read-only
GRANT UPDATE (latitude, longitude, geom, updated_at, updated_by) ON assets TO msedcl_editor;
GRANT UPDATE (latitude, longitude, geom, updated_at, updated_by,
              substation_id, substation_code, substation_name, substation_display_name,
              feeder_id, feeder_code, feeder_name, feeder_display_name,
              dtc_id, dtc_code, dtc_name, dtc_display_name) ON sites TO msedcl_editor;
GRANT UPDATE ("isDelete", deleted_at, deleted_by, updated_at, updated_by) ON asset_connections TO msedcl_editor;

DO $$
DECLARE cols text;
BEGIN
    -- pole_asset: all attribute columns except keys
    SELECT string_agg(quote_ident(column_name), ', ') INTO cols FROM information_schema.columns
     WHERE table_schema = 'public' AND table_name = 'pole_asset' AND column_name NOT IN ('id', 'asset_id', 'site_id');
    EXECUTE format('GRANT UPDATE (%s) ON pole_asset TO msedcl_editor', cols);
    -- DTC master: attributes and feeder/substation mapping; not id, nin, dtc_code (a trigger copies nin to assets), soft delete or audit columns
    SELECT string_agg(quote_ident(column_name), ', ') INTO cols FROM information_schema.columns
     WHERE table_schema = 'public' AND table_name = 'distribution_transformer_master'
       AND column_name NOT IN ('id', 'nin', 'dtc_code', 'is_delete', 'deleted_at', 'deleted_by', 'created_at', 'created_by', 'updated_by');
    EXECUTE format('GRANT UPDATE (%s) ON distribution_transformer_master TO msedcl_editor', cols);
END $$;

GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA gis_audit TO msedcl_editor;
REVOKE UPDATE ON gis_audit.txn_event, gis_audit.change_item FROM msedcl_editor;     -- history is append-only
GRANT USAGE ON ALL SEQUENCES IN SCHEMA gis_audit TO msedcl_editor;
GRANT SELECT, INSERT, DELETE ON ALL TABLES IN SCHEMA gis_ext TO msedcl_editor;      -- reference layers (trees, buildings, roads)
GRANT USAGE ON ALL SEQUENCES IN SCHEMA gis_ext TO msedcl_editor;

-- the read-only chatbot role may read history and reference layers, never the user table
GRANT USAGE ON SCHEMA gis_audit, gis_ext TO msedcl_readonly;
GRANT SELECT ON gis_audit.change_txn, gis_audit.change_item, gis_audit.txn_event, gis_audit.network_snapshot TO msedcl_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA gis_ext TO msedcl_readonly;

COMMIT;
