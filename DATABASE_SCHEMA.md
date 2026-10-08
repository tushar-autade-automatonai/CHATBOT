# MSEDCL Database Schema Reference

Complete documentation of the PostgreSQL database structure used by the chatbot.

## Database Overview

**Database Name**: `msedcl_poles`  
**DBMS**: PostgreSQL 15+  
**Extensions**: PostGIS, fuzzystrmatch, postgis_tiger_geocoder, postgis_topology

## Core Tables

### 1. assets
Main table containing all physical assets in the network.

```sql
CREATE TABLE assets (
    id BIGINT PRIMARY KEY,
    sap_asset_id VARCHAR(100),
    nin VARCHAR(100) NOT NULL,                    -- National Infrastructure Number
    asset_type VARCHAR(50),
    asset_type_id BIGINT,
    asset_type_code VARCHAR(100),
    site_id BIGINT,
    latitude NUMERIC(25,20),
    longitude NUMERIC(25,20),
    geom GEOMETRY(Point, 4326),                   -- PostGIS geometry
    map_icon_code VARCHAR(100),
    boundary GEOMETRY(Polygon, 4326),
    path GEOMETRY(LineString, 4326),
    is_dummy BOOLEAN,
    is_virtual BOOLEAN,
    parent_asset_id BIGINT,
    created_at TIMESTAMP WITH TIME ZONE,
    created_by VARCHAR(100),
    updated_at TIMESTAMP WITH TIME ZONE,
    updated_by VARCHAR(100),
    "isApproved" BOOLEAN
);
```

**Key Fields**:
- `nin`: Unique identifier for the asset
- `asset_type`: Type of asset (POLE, TRANSFORMER, SUBSTATION, etc.)
- `geom`: Geographic coordinates stored as PostGIS Point
- `site_id`: Reference to the physical site

**Sample Queries**:
```sql
-- Count assets by type
SELECT asset_type_code, COUNT(*) FROM assets GROUP BY asset_type_code;

-- Find assets by location
SELECT * FROM assets WHERE latitude BETWEEN 18.5 AND 19.5 AND longitude BETWEEN 72.8 AND 73.0;

-- Get asset details
SELECT id, nin, asset_type_code, latitude, longitude FROM assets LIMIT 10;
```

---

### 2. sites
Physical locations where assets are installed.

```sql
CREATE TABLE sites (
    id BIGINT PRIMARY KEY,
    name VARCHAR(255),
    code VARCHAR(100),
    address TEXT,
    city VARCHAR(100),
    district VARCHAR(100),
    state VARCHAR(100),
    latitude NUMERIC(25,20),
    longitude NUMERIC(25,20),
    geom GEOMETRY(Point, 4326),
    dtc_id BIGINT,                                -- Distribution Transformer Center
    substation_id BIGINT,
    created_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE
);
```

**Sample Queries**:
```sql
-- Get sites in specific district
SELECT * FROM sites WHERE district = 'Mumbai';

-- Count sites per substation
SELECT substation_id, COUNT(*) FROM sites GROUP BY substation_id;
```

---

### 3. poles
Specific information about pole assets.

```sql
CREATE TABLE poles (
    id BIGINT PRIMARY KEY,
    asset_id BIGINT NOT NULL,
    height NUMERIC,
    material VARCHAR(50),
    condition VARCHAR(50),
    installation_date DATE,
    last_maintenance DATE,
    cross_arm_count INTEGER,
    created_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE
);
```

**Key Fields**:
- `asset_id`: Reference to assets table
- `height`: Height of the pole in meters
- `material`: Construction material (wood, concrete, steel, etc.)
- `condition`: Current condition status

---

### 4. asset_connections
Relationships and connections between assets.

```sql
CREATE TABLE asset_connections (
    id BIGINT PRIMARY KEY,
    from_asset_id BIGINT NOT NULL,
    to_asset_id BIGINT NOT NULL,
    from_site_id BIGINT,
    to_site_id BIGINT,
    connection_type VARCHAR(50),                  -- OVERHEAD, UNDERGROUND, etc.
    voltage_level VARCHAR(50),
    connection_line_type VARCHAR(50),
    connection_status VARCHAR(50),                -- ACTIVE, INACTIVE, etc.
    from_tap_point GEOMETRY(Point, 4326),
    to_tap_point GEOMETRY(Point, 4326),
    is_bunch_connection BOOLEAN DEFAULT FALSE,
    remarks TEXT,
    created_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE
);
```

**Key Fields**:
- `connection_status`: ACTIVE, INACTIVE, MAINTENANCE, FAULT
- `voltage_level`: LT (Low Tension), HT (High Tension), EHT (Extra High Tension)
- `connection_type`: OVERHEAD, UNDERGROUND, CABLE

---

### 5. distribution_transformer_master
Master data for distribution transformers.

```sql
CREATE TABLE distribution_transformer_master (
    id BIGINT PRIMARY KEY,
    nin VARCHAR(100) NOT NULL,                    -- Transformer identification
    code VARCHAR(100),
    name VARCHAR(255),
    capacity NUMERIC,                            -- Capacity in KVA
    voltage_in VARCHAR(50),
    voltage_out VARCHAR(50),
    tap_points INTEGER,
    installation_date DATE,
    manufacturing_date DATE,
    last_service_date DATE,
    condition VARCHAR(50),
    location_details TEXT,
    created_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE
);
```

**Sample Queries**:
```sql
-- Get high capacity transformers
SELECT nin, name, capacity FROM distribution_transformer_master WHERE capacity > 100;

-- Count transformers by condition
SELECT condition, COUNT(*) FROM distribution_transformer_master GROUP BY condition;
```

---

### 6. sub_stations
Substation master information.

```sql
CREATE TABLE sub_stations (
    id BIGINT PRIMARY KEY,
    code VARCHAR(100) NOT NULL,
    name VARCHAR(255),
    type VARCHAR(50),
    voltage_in VARCHAR(50),
    voltage_out VARCHAR(50),
    capacity NUMERIC,
    location TEXT,
    latitude NUMERIC(25,20),
    longitude NUMERIC(25,20),
    geom GEOMETRY(Point, 4326),
    created_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE
);
```

---

### 7. asset_type
Asset type classification and definitions.

```sql
CREATE TABLE asset_type (
    id BIGINT PRIMARY KEY,
    asset_type_code VARCHAR(100) NOT NULL,
    asset_type_name VARCHAR(150) NOT NULL,
    description TEXT,
    is_active BOOLEAN,
    is_allowed_multiple BOOLEAN,
    requires_location BOOLEAN
);
```

**Common Asset Types**:
- POLE
- TRANSFORMER
- SUBSTATION
- BREAKER
- DISCONNECTOR
- CAPACITOR
- CONDUCTOR

---

### 8. access_scope_levels
Access control and permissions hierarchy.

```sql
CREATE TABLE access_scope_levels (
    id INTEGER PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    hierarchy_order SMALLINT NOT NULL,
    is_active BOOLEAN DEFAULT TRUE
);
```

---

## Geographic Queries

### PostGIS Spatial Queries

```sql
-- Find assets within a radius (5 km)
SELECT * FROM assets 
WHERE ST_DWithin(geom, ST_GeomFromText('POINT(72.8 19.0)', 4326), 5000);

-- Distance between two points
SELECT ST_Distance(geom, ST_GeomFromText('POINT(72.8 19.0)', 4326)) 
FROM assets WHERE id = 1;

-- Get assets in a polygon
SELECT * FROM assets 
WHERE ST_Contains(ST_GeomFromText('POLYGON(...)', 4326), geom);

-- Get nearest assets
SELECT * FROM assets 
ORDER BY ST_Distance(geom, ST_GeomFromText('POINT(72.8 19.0)', 4326))
LIMIT 10;
```

---

## Useful Queries for Chatbot

### Asset Statistics
```sql
-- Total assets count
SELECT COUNT(*) as total_assets FROM assets;

-- Assets by type
SELECT asset_type_code, COUNT(*) as count 
FROM assets 
GROUP BY asset_type_code 
ORDER BY count DESC;

-- Distribution percentage
SELECT asset_type_code, 
       COUNT(*) as count,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM assets), 2) as percentage
FROM assets
GROUP BY asset_type_code;
```

### Connection Analysis
```sql
-- Active connections
SELECT COUNT(*) as active_connections 
FROM asset_connections 
WHERE connection_status = 'ACTIVE';

-- Connections by type
SELECT connection_type, connection_status, COUNT(*) as count
FROM asset_connections
GROUP BY connection_type, connection_status;

-- Connection health
SELECT 
    SUM(CASE WHEN connection_status = 'ACTIVE' THEN 1 ELSE 0 END) as active,
    SUM(CASE WHEN connection_status = 'INACTIVE' THEN 1 ELSE 0 END) as inactive,
    SUM(CASE WHEN connection_status = 'FAULT' THEN 1 ELSE 0 END) as faults
FROM asset_connections;
```

### Asset Condition Analysis
```sql
-- Asset condition distribution
SELECT condition, COUNT(*) as count
FROM poles
GROUP BY condition;

-- Recent maintenance
SELECT asset_id, last_maintenance
FROM poles
WHERE last_maintenance > CURRENT_DATE - INTERVAL '30 days'
ORDER BY last_maintenance DESC;
```

### Transformer Analysis
```sql
-- High capacity transformers
SELECT nin, name, capacity 
FROM distribution_transformer_master 
WHERE capacity > 100 
ORDER BY capacity DESC;

-- Transformers needing service
SELECT nin, name, last_service_date
FROM distribution_transformer_master
WHERE last_service_date < CURRENT_DATE - INTERVAL '365 days';
```

---

## Indexing for Performance

Recommended indexes for frequently queried columns:

```sql
-- Asset indexes
CREATE INDEX idx_assets_nin ON assets(nin);
CREATE INDEX idx_assets_type ON assets(asset_type_code);
CREATE INDEX idx_assets_site ON assets(site_id);
CREATE INDEX idx_assets_geom ON assets USING GIST(geom);

-- Connection indexes
CREATE INDEX idx_connections_from ON asset_connections(from_asset_id);
CREATE INDEX idx_connections_to ON asset_connections(to_asset_id);
CREATE INDEX idx_connections_status ON asset_connections(connection_status);

-- Site indexes
CREATE INDEX idx_sites_district ON sites(district);
CREATE INDEX idx_sites_substation ON sites(substation_id);

-- Pole indexes
CREATE INDEX idx_poles_asset ON poles(asset_id);
CREATE INDEX idx_poles_condition ON poles(condition);
```

---

## Data Integrity Constraints

### Foreign Keys
- `assets.site_id` → `sites.id`
- `assets.asset_type_id` → `asset_type.id`
- `sites.dtc_id` → `distribution_transformer_master.id`
- `sites.substation_id` → `sub_stations.id`
- `poles.asset_id` → `assets.id`

### Check Constraints
- `asset_connections`: `from_asset_id ≠ to_asset_id`

---

## Maintenance Statistics

```sql
-- Database size
SELECT pg_size_pretty(pg_database_size('msedcl_poles'));

-- Table sizes
SELECT relname, pg_size_pretty(pg_total_relation_size(relid)) 
FROM pg_stat_user_tables 
ORDER BY pg_total_relation_size(relid) DESC;

-- Record counts
SELECT schemaname, tablename, n_live_tup 
FROM pg_stat_user_tables 
ORDER BY n_live_tup DESC;
```

---

## Migration and Backup

### Backup Database
```bash
pg_dump msedcl_poles > backup.sql
```

### Restore Database
```bash
psql msedcl_poles < backup.sql
```

### Connection String
```
postgresql://user:password@localhost:5432/msedcl_poles
```

---

## Performance Tips

1. **Use indexes**: Ensure indexes exist on frequently queried columns
2. **Limit results**: Use `LIMIT` clause in queries
3. **Filter early**: Apply WHERE conditions to reduce data
4. **PostGIS optimization**: Use spatial indexes for geographic queries
5. **Connection pooling**: Use SQLAlchemy connection pooling (already configured)

---

For more information about PostGIS, visit: https://postgis.net/docs/
