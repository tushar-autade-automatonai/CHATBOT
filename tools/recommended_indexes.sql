-- Run once as the database OWNER / admin (the chatbot's read-only role cannot create indexes):
--   sudo -u postgres psql -p 5434 -d msedcl_poles_v1 -f tools/recommended_indexes.sql
-- Indexes for the hierarchy, map and search queries. CONCURRENTLY = no table lock; safe on a live database.
CREATE INDEX CONCURRENTLY IF NOT EXISTS sites_feeder_id_idx ON sites (feeder_id);                  -- feeder -> HT poles
CREATE INDEX CONCURRENTLY IF NOT EXISTS assets_nin_type_idx ON assets (nin, asset_type_code);      -- DTC / substation asset by NIN
CREATE INDEX CONCURRENTLY IF NOT EXISTS dtm_nin_idx ON distribution_transformer_master (nin);
CREATE INDEX CONCURRENTLY IF NOT EXISTS pole_asset_nin_upper_idx ON pole_asset (upper(nin));        -- pole lookup by NIN
CREATE INDEX CONCURRENTLY IF NOT EXISTS pole_asset_painted_no_upper_idx ON pole_asset (upper(painted_pole_number));
ANALYZE sites; ANALYZE assets; ANALYZE pole_asset; ANALYZE asset_connections; ANALYZE distribution_transformer_master;

-- Defence in depth: the chatbot role never needs credential / session tables (the app already blocks them in code).
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['auth_user','auth_user_groups','auth_user_user_permissions','authtoken_token','login_otps',
                           'django_session','django_admin_log','user_auth_events','poles_apitoken'] LOOP
    IF to_regclass('public.' || t) IS NOT NULL THEN
      EXECUTE format('REVOKE ALL ON public.%I FROM msedcl_readonly', t);
    END IF;
  END LOOP;
END $$;
