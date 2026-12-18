--
-- PostgreSQL database dump
--

\restrict EmenANjZGGlzLRqt3ph3C0sKQDwfHpdlN2iHQ4qMHZPQEfNrcLhipcGxojEcYAf

-- Dumped from database version 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
-- Dumped by pg_dump version 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: tiger; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA tiger;


--
-- Name: tiger_data; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA tiger_data;


--
-- Name: topology; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA topology;


--
-- Name: SCHEMA topology; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA topology IS 'PostGIS Topology schema';


--
-- Name: fuzzystrmatch; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS fuzzystrmatch WITH SCHEMA public;


--
-- Name: EXTENSION fuzzystrmatch; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION fuzzystrmatch IS 'determine similarities and distance between strings';


--
-- Name: postgis; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public;


--
-- Name: EXTENSION postgis; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis IS 'PostGIS geometry and geography spatial types and functions';


--
-- Name: postgis_tiger_geocoder; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis_tiger_geocoder WITH SCHEMA tiger;


--
-- Name: EXTENSION postgis_tiger_geocoder; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis_tiger_geocoder IS 'PostGIS tiger geocoder and reverse geocoder';


--
-- Name: postgis_topology; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS postgis_topology WITH SCHEMA topology;


--
-- Name: EXTENSION postgis_topology; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION postgis_topology IS 'PostGIS topology spatial types and functions';


--
-- Name: sync_dt_master_nin_to_assets(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_dt_master_nin_to_assets() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    UPDATE assets
    SET nin = NEW.nin, updated_at = now()
    WHERE asset_type = 'DISTRIBUTION_TRANSFORMER'
      AND nin IS DISTINCT FROM NEW.nin
      AND site_id IN (SELECT id FROM sites WHERE dtc_id = NEW.id);
    RETURN NEW;
END;
$$;


--
-- Name: sync_new_asset_nin_from_master(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_new_asset_nin_from_master() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE
    resolved_nin varchar;
BEGIN
    IF NEW.asset_type = 'DISTRIBUTION_TRANSFORMER' THEN
        SELECT dtm.nin INTO resolved_nin
        FROM sites s
        JOIN distribution_transformer_master dtm ON dtm.id = s.dtc_id
        WHERE s.id = NEW.site_id;
    ELSIF NEW.asset_type = 'SUB_STATION' THEN
        SELECT ss.code INTO resolved_nin
        FROM sites s
        JOIN sub_stations ss ON ss.id = s.substation_id
        WHERE s.id = NEW.site_id;
    END IF;

    IF resolved_nin IS NOT NULL THEN
        NEW.nin := resolved_nin;
    END IF;

    RETURN NEW;
END;
$$;


--
-- Name: sync_substation_code_to_assets(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.sync_substation_code_to_assets() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    UPDATE assets
    SET nin = NEW.code, updated_at = now()
    WHERE asset_type = 'SUB_STATION'
      AND nin IS DISTINCT FROM NEW.code
      AND site_id IN (SELECT id FROM sites WHERE substation_id = NEW.id);
    RETURN NEW;
END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: access_scope_levels; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.access_scope_levels (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
    hierarchy_order smallint NOT NULL,
    is_active boolean DEFAULT true
);


--
-- Name: asset_connections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.asset_connections (
    id bigint NOT NULL,
    from_site_id bigint,
    to_site_id bigint,
    connection_type character varying(50) NOT NULL,
    voltage_level character varying(50) NOT NULL,
    connection_line_type character varying(50) NOT NULL,
    connection_status character varying(50) NOT NULL,
    remarks text,
    "isDelete" boolean NOT NULL,
    created_by character varying(100),
    created_at timestamp with time zone NOT NULL,
    updated_by character varying(100),
    updated_at timestamp with time zone NOT NULL,
    deleted_by character varying(100),
    deleted_at timestamp with time zone,
    from_asset_id bigint NOT NULL,
    to_asset_id bigint NOT NULL,
    continues_connection_id bigint,
    is_bunch_connection boolean DEFAULT false NOT NULL,
    from_tap_point public.geometry(Point,4326),
    to_tap_point public.geometry(Point,4326),
    nin character varying(150),
    cable_master_id bigint,
    substation_line_id bigint,
    CONSTRAINT chk_asset_connections_different_assets CHECK ((NOT (from_asset_id = to_asset_id)))
);


--
-- Name: asset_connections_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.asset_connections ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.asset_connections_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: asset_log_changes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.asset_log_changes (
    id bigint NOT NULL,
    field_group character varying(10) NOT NULL,
    field_name character varying(64) NOT NULL,
    old_value text,
    new_value text,
    old_display text,
    new_display text,
    log_id bigint NOT NULL
);


--
-- Name: asset_log_changes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.asset_log_changes ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.asset_log_changes_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: asset_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.asset_logs (
    id bigint NOT NULL,
    asset_nin character varying(100),
    asset_type_code character varying(100),
    changed_by_username character varying(150),
    changed_by_name character varying(255),
    reason text,
    source character varying(20) NOT NULL,
    modification_type character varying(10) NOT NULL,
    changed_field_count smallint NOT NULL,
    changed_at timestamp with time zone NOT NULL,
    asset_id bigint,
    changed_by_id integer,
    site_id bigint,
    CONSTRAINT asset_logs_changed_field_count_check CHECK ((changed_field_count >= 0))
);


--
-- Name: asset_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.asset_logs ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.asset_logs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: asset_type; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.asset_type (
    id bigint NOT NULL,
    asset_type_code character varying(100) NOT NULL,
    asset_type_name character varying(150) NOT NULL,
    description text,
    is_active boolean NOT NULL,
    is_allowed_multiple boolean,
    requires_location boolean DEFAULT false NOT NULL
);


--
-- Name: asset_type_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.asset_type ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.asset_type_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: assets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assets (
    id bigint NOT NULL,
    sap_asset_id character varying(100),
    nin character varying(100) NOT NULL,
    asset_type character varying(50),
    created_by character varying(100),
    created_at timestamp with time zone NOT NULL,
    updated_by character varying(100),
    updated_at timestamp with time zone NOT NULL,
    "isApproved" boolean,
    site_id bigint,
    asset_type_id bigint,
    asset_type_code character varying(100),
    is_dummy boolean NOT NULL,
    latitude numeric(25,20),
    longitude numeric(25,20),
    geom public.geometry(Point,4326),
    map_icon_code character varying(100),
    boundary public.geometry(Polygon,4326),
    is_virtual boolean NOT NULL,
    parent_asset_id bigint,
    path public.geometry(LineString,4326),
    deleted_at timestamp with time zone,
    deleted_by character varying(100),
    "isDelete" boolean DEFAULT false NOT NULL
);


--
-- Name: assets_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.assets ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.assets_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_group; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_group (
    id integer NOT NULL,
    name character varying(150) NOT NULL
);


--
-- Name: auth_group_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_group ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_group_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_group_permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_group_permissions (
    id bigint NOT NULL,
    group_id integer NOT NULL,
    permission_id integer NOT NULL
);


--
-- Name: auth_group_permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_group_permissions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_group_permissions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_permission; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_permission (
    id integer NOT NULL,
    name character varying(255) NOT NULL,
    content_type_id integer NOT NULL,
    codename character varying(100) NOT NULL
);


--
-- Name: auth_permission_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_permission ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_permission_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_user; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_user (
    id integer NOT NULL,
    password character varying(128) NOT NULL,
    last_login timestamp with time zone,
    is_superuser boolean NOT NULL,
    username character varying(150) NOT NULL,
    first_name character varying(150) NOT NULL,
    last_name character varying(150) NOT NULL,
    email character varying(254) NOT NULL,
    is_staff boolean NOT NULL,
    is_active boolean NOT NULL,
    date_joined timestamp with time zone NOT NULL,
    role_id bigint,
    cpf_number character varying(50),
    mobile_no character varying(15),
    alternate_email character varying(254),
    contact_number character varying(20),
    alternate_contact_number character varying(20),
    is_delete boolean DEFAULT false NOT NULL,
    is_survey_user boolean DEFAULT false NOT NULL
);


--
-- Name: auth_user_groups; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_user_groups (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    group_id integer NOT NULL
);


--
-- Name: auth_user_groups_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_user_groups ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_user_groups_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_user_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_user ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_user_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_user_user_permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_user_user_permissions (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    permission_id integer NOT NULL
);


--
-- Name: auth_user_user_permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_user_user_permissions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.auth_user_user_permissions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: authtoken_token; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.authtoken_token (
    key character varying(40) NOT NULL,
    created timestamp with time zone NOT NULL,
    user_id integer NOT NULL
);


--
-- Name: busbar; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.busbar (
    id bigint NOT NULL,
    nin character varying(100),
    feeder_name_feeder_id_1 text,
    feeder_name_feeder_id_2 text,
    feeder_code_feeder_id_1 text,
    feeder_code_feeder_id_2 text,
    scheme_name text,
    voltage_kv text,
    type text,
    rated_amps text,
    class text,
    phase text,
    conductor_type text,
    conductor_material text,
    surveyor_remarks text,
    substation_dtc_name text,
    associated_panels text,
    manufacturer text,
    year_of_manufacture text,
    year_of_commissioning text,
    configuration text,
    bus_coupler_provided boolean,
    rated_voltage text,
    rated_current text,
    rated_frequency text,
    short_time_withstand_current text,
    peak_withstand_current text,
    power_frequency_withstand_voltage text,
    lightning_impulse_withstand_voltage text,
    busbar_material text,
    cross_section text,
    busbar_joint_type text,
    busbar_support_type text,
    busbar_insulation_type text,
    type_of_enclosure text,
    degree_of_protection text,
    bus_duct_type text,
    busbar_length text,
    phase_spacing text,
    height_of_busbar text,
    insulator_spacing text,
    mounting_arrangement text,
    earthing_provided boolean,
    earthing_resistance text,
    busbar_condition text,
    dust_corrosion boolean,
    busbar_identification_marking text,
    coupler_switchgear_type text,
    o_and_m_section text,
    o_and_m_in_charge text,
    date_of_last_inspection text,
    ir_insulation_resistance_value text,
    thermography_test_done boolean,
    hot_spot_observed boolean,
    contact_resistance_test text,
    busbar_tightness_check text,
    paint_anti_corrosive_coating text,
    maintenance_record_available boolean,
    tripping_linked_panels text,
    gis_feature_id text,
    three_d_drone_image_captured boolean,
    rfid_qr_tag text,
    digital_sld_tagging boolean,
    scada_integration boolean,
    communication_protocol text,
    asset_health_index text,
    image_reference text,
    test_certificates text,
    commissioning_report text,
    maintenance_log text,
    safety_audit_status text,
    earthing_drawing text,
    warranty_status text,
    spare_busbar_section text,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    power_transformer_id bigint,
    electric_trace_weight bigint,
    feeder_info text
);


--
-- Name: busbar_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.busbar ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.busbar_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: cable; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cable (
    id bigint NOT NULL,
    nin character varying(100),
    feeder_name character varying(255),
    feeder_code character varying(100),
    scheme_name character varying(100),
    scheme_code character varying(100),
    rated_voltage_kv numeric(10,2),
    type_of_layment character varying(100),
    number_of_core numeric(4,1),
    section_length numeric(12,3),
    phase character varying(100),
    number_of_circuits character varying(100),
    insulation_type character varying(100),
    cable_size character varying(150),
    cable_depth numeric(12,3),
    rated_current numeric(12,3),
    conductor_material character varying(100),
    mech_protection_type character varying(100),
    source_switch_no_source_equipment character varying(150),
    destination_switch_no_destination_equipment character varying(150),
    surveyor_remarks text,
    cable_type character varying(100),
    armoured character varying(20),
    manufacturer character varying(150),
    year_of_manufacture integer,
    year_of_laying integer,
    frequency numeric(10,2),
    insulation_thickness numeric(12,3),
    overall_diameter numeric(12,3),
    conductor_resistance numeric(12,3),
    insulation_resistance numeric(12,3),
    cable_rating_buried numeric(12,3),
    cable_rating_air numeric(12,3),
    test_voltage numeric(12,3),
    short_circuit_capacity numeric(12,3),
    soil_type character varying(100),
    route_drawing_available character varying(50),
    protection_cover character varying(150),
    route_marker_distance numeric(12,3),
    cable_identification_tag character varying(50),
    spare_cable_laid text,
    present_condition text,
    date_of_last_megger_test date,
    fault_history text,
    fault_location_technique_used text,
    joint_heating_found boolean,
    water_ingress boolean,
    rodent_termite_damage boolean,
    overload_observed boolean,
    overheating_hotspot boolean,
    maintenance_record_available boolean,
    gis_feature_id text,
    route_map_digitized boolean,
    rfid_qr_tag text,
    scada_rtu_linked boolean,
    health_index numeric(5,2),
    route_length_verified boolean,
    cable_schedule text,
    route_diagram text,
    jointing_record text,
    megger_test_report text,
    laying_certificate text,
    manufacturers_test_certificate text,
    type_test_report text,
    commissioning_report text,
    warranty_status text,
    spare_drum_balance numeric(12,3),
    om_manual text,
    asset_id bigint,
    feeder_id_main bigint,
    feeder_id_standby bigint,
    site_id bigint,
    electric_trace_weight bigint,
    feeder_info text,
    ug_lt_cable_trench_asset_linked boolean,
    created_at timestamp with time zone,
    created_by integer,
    updated_at timestamp with time zone,
    updated_by integer
);


--
-- Name: cable_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.cable ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.cable_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: cable_joint; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cable_joint (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    scheme_name text,
    type text,
    class text,
    phase text,
    date text,
    surveyor_remarks text,
    joint_id text,
    cable_id_linked text,
    feeder_name text,
    voltage_level text,
    circuit_no text,
    location_type text,
    associated_equipment text,
    model_product_code text,
    year_of_installation text,
    installed_by text,
    type_of_sealing text,
    shielding text,
    insulation_resistance text,
    dielectric_strength text,
    earth_bonding text,
    installation_method text,
    chamber_provided text,
    chamber_type text,
    chamber_size text,
    chamber_cover_type text,
    cable_entry_direction text,
    no_of_cables_jointed text,
    termination_distance_from_joint text,
    joint_depth text,
    backfill_material text,
    protective_tile_provided boolean,
    drainage_provided boolean,
    present_condition text,
    date_of_last_inspection text,
    visual_damage boolean,
    water_ingress boolean,
    heating_marks boolean,
    joint_leakage boolean,
    insulation_test_done boolean,
    fault_history text,
    joint_replacement_record text,
    cable_core_condition text,
    joint_temperature_thermal_scan text,
    maintenance_required boolean,
    gis_feature_id text,
    drone_image_captured boolean,
    geo_tagged_photo boolean,
    qr_rfid_tag text,
    linked_cable_start_id text,
    linked_cable_end_id text,
    gis_network_connectivity_verified boolean,
    health_index text,
    route_digitized text,
    jointing_record_available boolean,
    work_order_no text,
    jointing_crew_name text,
    megger_test_report text,
    type_test_report text,
    manufacturer_test_certificate text,
    site_test_record text,
    warranty_status text,
    o_and_m_manual text,
    asset_id bigint,
    site_id bigint,
    joint_identification_tag boolean,
    make text
);


--
-- Name: cable_joint_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.cable_joint ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.cable_joint_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: cable_master_gis_feature_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.cable_master_gis_feature_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: capacitor_bank; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.capacitor_bank (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    scheme_name character varying(100),
    voltage numeric(10,3),
    breakers boolean,
    phase character varying(10),
    capacity_kvar numeric(12,3),
    reactance numeric(12,3),
    amps numeric(12,3),
    vector_group character varying(20),
    surveyor_remarks text,
    bank_type character varying(50),
    location_type character varying(50),
    associated_feeder_busbar character varying(100),
    manufacturer character varying(150),
    model_type character varying(100),
    serial_number character varying(100),
    year_of_manufacture integer,
    year_of_commissioning integer,
    rated_voltage numeric(10,3),
    frequency numeric(10,3),
    no_of_steps integer,
    step_rating numeric(12,3),
    connection_type character varying(50),
    rated_discharge_time numeric(10,3),
    maximum_overvoltage numeric(6,2),
    maximum_overcurrent numeric(6,2),
    power_factor_correction_range character varying(50),
    switching_device character varying(50),
    control_relay_type character varying(50),
    no_of_capacitor_units integer,
    bank_configuration character varying(50),
    mounting_type character varying(50),
    cooling_type character varying(50),
    insulation_level character varying(100),
    enclosure_type character varying(100),
    enclosure_protection_class character varying(50),
    earthing_provided boolean,
    earthing_resistance numeric(12,3),
    temperature_sensor boolean,
    fire_extinguisher_provided boolean,
    associated_breaker_id character varying(100),
    associated_pt_ct_ids text,
    series_reactor_installed boolean,
    reactor_rating character varying(50),
    surge_arrestor_provided boolean,
    unbalance_protection_enabled boolean,
    contactor_make_model character varying(150),
    cable_size_type character varying(100),
    control_panel_provided boolean,
    o_and_m_section character varying(150),
    o_and_m_in_charge character varying(150),
    date_of_last_maintenance date,
    maintenance_type character varying(50),
    ir_value numeric(12,3),
    overheating_detected boolean,
    fuse_blown boolean,
    harmonic_filter_installed boolean,
    pf_before_after_installation character varying(50),
    thermography_test_done boolean,
    hotspot_found boolean,
    ambient_temp_during_test numeric(6,2),
    dust_rust_condition character varying(50),
    cleaning_painting_done boolean,
    maintenance_record_available boolean,
    gis_feature_id character varying(100),
    drone_3d_image_captured boolean,
    rfid_qr_tag character varying(50),
    scada_integration boolean,
    communication_protocol character varying(50),
    remote_monitoring_system character varying(50),
    asset_health_index numeric(5,2),
    image_reference character varying(255),
    nameplate_data_photo character varying(50),
    manufacturer_test_certificate character varying(50),
    type_test_report character varying(50),
    routine_test_report character varying(50),
    commissioning_report character varying(50),
    om_manual character varying(50),
    safety_clearance character varying(50),
    earthing_drawing character varying(50),
    warranty_status character varying(50),
    spare_unit_availability boolean,
    asset_id bigint,
    site_id bigint,
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text
);


--
-- Name: capacitor_bank_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.capacitor_bank ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.capacitor_bank_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: circles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.circles (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    created_by integer,
    deleted_by integer,
    updated_by integer,
    region_id bigint,
    zone_id bigint,
    display_name character varying(255) NOT NULL,
    district_name text
);


--
-- Name: circle_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.circles ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.circle_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: circuit_breaker; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.circuit_breaker (
    id bigint NOT NULL,
    breaker_id text,
    substation_feeder_name text,
    associated_voltage_level text,
    breaker_type text,
    breaker_position text,
    panel_number text,
    make_manufacturer text,
    model_type text,
    serial_number text,
    year_of_manufacture text,
    year_of_commissioning text,
    rated_operating_mechanism text,
    rated_voltage text,
    rated_frequency text,
    rated_normal_current text,
    short_circuit_breaking_capacity text,
    making_capacity text,
    short_time_current_3_sec text,
    power_frequency_withstand_voltage text,
    lightning_impulse_withstand_voltage text,
    operating_duty text,
    control_voltage text,
    auxiliary_circuit_voltage text,
    insulation_medium text,
    mechanism_type text,
    closing_time text,
    opening_time text,
    total_break_time text,
    number_of_operations_total text,
    mechanical_endurance_rating text,
    pole_type text,
    interlocking_provided boolean,
    shunt_trip_coil boolean,
    closing_coil boolean,
    anti_pumping_device boolean,
    mechanical_counter text,
    manual_operation_provision boolean,
    relay_type text,
    relay_make_model text,
    ct_ratio text,
    pt_ratio text,
    trip_coil_current text,
    trip_logic text,
    remote_control boolean,
    scada_integration boolean,
    auto_reclosing_feature boolean,
    inter_trip_function boolean,
    alarms_connected text,
    control_panel_type text,
    mounting_type text,
    installation_mode text,
    enclosure_type text,
    protection_class text,
    height_from_base text,
    ambient_temp_limit text,
    noise_level text,
    earth_switch_provided boolean,
    space_heater boolean,
    illumination_inside_panel boolean,
    panel_colour_code text,
    breaker_condition text,
    date_of_last_maintenance text,
    type_of_last_maintenance text,
    number_of_fault_trippings text,
    thermography_test_done boolean,
    hotspot_found boolean,
    contact_resistance_per_phase text,
    insulation_resistance text,
    sf_6_gas_pressure_if_applicable text,
    vacuum_integrity_if_vcb text,
    spare_trip_coil_available boolean,
    lubrication_done boolean,
    maintenance_record text,
    dgps_coordinates text,
    gis_feature_id text,
    three_d_drone_image_captured boolean,
    rfid_qr_tag text,
    image_reference text,
    asset_health_index text,
    linked_equipment_hierarchy text,
    nameplate_photo text,
    manufacturer_test_certificate text,
    type_test_report text,
    routine_test_report text,
    commissioning_report text,
    o_m_manual text,
    safety_clearance text,
    warranty_status text,
    spare_parts_availability boolean,
    remarks text,
    asset_id bigint,
    site_id bigint,
    incoming_substation_code character varying(100),
    incoming_feeder_code character varying(100),
    sequence_number integer,
    incoming_sequence_number character varying(20),
    outgoing_feeder_code character varying(100),
    power_transformer_id bigint
);


--
-- Name: circuit_breaker_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.circuit_breaker ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.circuit_breaker_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: connection_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.connection_logs (
    id bigint NOT NULL,
    event_type character varying(10) NOT NULL,
    from_asset_nin character varying(100),
    to_asset_nin character varying(100),
    connection_type character varying(50),
    voltage_level character varying(50),
    connection_line_type character varying(50),
    nin character varying(150),
    changed_by_username character varying(150),
    changed_by_name character varying(255),
    reason text,
    changed_at timestamp with time zone NOT NULL,
    changed_by_id integer,
    connection_id bigint,
    from_asset_id bigint,
    from_site_id bigint,
    to_asset_id bigint,
    to_site_id bigint
);


--
-- Name: connection_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.connection_logs ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.connection_logs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: current_transformer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.current_transformer (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    feeder_name text,
    feeder_code text,
    scheme_name text,
    installed_location_details text,
    voltage text,
    core_class text,
    core_number text,
    core_purpose text,
    type_of_ct text,
    ct_installation_type text,
    phase text,
    ct_ratio text,
    make text,
    permitted_load text,
    ctpt_combined boolean,
    serial_number text,
    year_of_dispatch_manufacturing text,
    date_of_commissioning text,
    tn_number text,
    surveyor_remarks text,
    ct_burden_va text,
    associated_equipment text,
    application text,
    connection_type text,
    installed_by text,
    ownership text,
    rated_system_voltage text,
    rated_primary_current text,
    rated_secondary_current text,
    rated_frequency text,
    rated_short_time_current text,
    instrument_security_factor_isf text,
    accuracy_class_metering text,
    accuracy_class_protection text,
    burden_metering text,
    burden_protection text,
    insulation_level text,
    core_type text,
    number_of_cores text,
    core_utilization text,
    polarity_marking text,
    secondary_terminal_box text,
    earthing_of_secondary text,
    knee_point_voltage_for_ps_class text,
    magnetizing_current_at_vk_4 text,
    ratio_error text,
    phase_displacement text,
    temperature_rise text,
    ambient_temperature text,
    enclosure_housing_type text,
    mounting_type text,
    tank_body_material text,
    height text,
    weight text,
    creepage_distance text,
    terminal_markings text,
    secondary_box_gland text,
    drain_valve boolean,
    pressure_relief_device boolean,
    foundation_type text,
    foundation_size text,
    earthing_points text,
    phase_identification_mark boolean,
    condition text,
    cracks_physical_damage boolean,
    rusting_observed boolean,
    oil_leakage_if_applicable boolean,
    moisture_or_condensation boolean,
    ct_polarity_verified boolean,
    secondary_shorting_provided boolean,
    earthing_verified boolean,
    ir_value_primary_to_earth text,
    ir_value_secondary_to_earth text,
    maintenance_required boolean,
    date_of_last_testing text,
    last_test_result text,
    gis_feature_id text,
    drone_image_captured boolean,
    geo_tagged_photo boolean,
    qr_rfid_tag text,
    gis_linkage text,
    scada_integration boolean,
    route_digitized boolean,
    health_index text,
    manufacturer_test_certificate text,
    type_test_report text,
    routine_test_report text,
    commissioning_report text,
    o_and_m_manual text,
    calibration_certificate text,
    work_order_reference text,
    warranty_status text,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    incoming_substation_code character varying(100),
    incoming_feeder_code character varying(100),
    sequence_number integer,
    incoming_sequence_number character varying(20),
    electric_trace_weight bigint,
    feeder_info text
);


--
-- Name: current_transformer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.current_transformer ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.current_transformer_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dashboard_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dashboard_snapshots (
    id bigint NOT NULL,
    snapshot_key character varying(64) NOT NULL,
    payload jsonb NOT NULL,
    computed_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: dashboard_snapshots_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.dashboard_snapshots ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.dashboard_snapshots_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: device_tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.device_tokens (
    id bigint NOT NULL,
    token character varying(512) NOT NULL,
    platform character varying(20) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    user_id integer NOT NULL
);


--
-- Name: device_tokens_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.device_tokens ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.device_tokens_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: distribution_box; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.distribution_box (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    scheme_name text,
    voltage_kv text,
    phase text,
    no_of_service_connections text,
    current_rating text,
    surveyor_remarks text,
    distribution_box_id text,
    location_description text,
    associated_dtc text,
    type_of_distribution_box text,
    application text,
    installation_type text,
    mounting_details text,
    ownership text,
    year_of_installation text,
    installed_by text,
    asset_status text,
    rated_voltage text,
    frequency text,
    no_of_outgoing_circuits text,
    fuse_type text,
    fuse_rating text,
    incoming_cable_size text,
    outgoing_cable_size text,
    neutral_link_provided text,
    earth_link_provided text,
    bus_bar_material text,
    bus_bar_rating text,
    insulation_type text,
    surge_protection_device text,
    spd_rating text,
    meter_provided boolean,
    meter_type text,
    earthing_resistance text,
    enclosure_material text,
    ip_protection text,
    enclosure_size_hx_wx_d text,
    color text,
    locking_arrangement text,
    transparent_door boolean,
    danger_board_provided boolean,
    cable_gland_provided boolean,
    number_of_cable_entries text,
    earthing_provided boolean,
    foundation_type text,
    foundation_size text,
    canopy_provided boolean,
    ventilation_provided boolean,
    condition text,
    rusting_observed boolean,
    door_alignment text,
    cable_termination text,
    earthing_condition text,
    heating_observed boolean,
    moisture_inside boolean,
    leakage_current_observed boolean,
    paint_condition text,
    maintenance_required boolean,
    date_of_last_maintenance text,
    maintenance_agency text,
    gis_feature_id text,
    drone_image_captured boolean,
    geo_tagged_photograph boolean,
    qr_rfid_tag text,
    gis_linkage text,
    route_digitized boolean,
    asset_condition_index text,
    installation_drawing_available boolean,
    manufacturer_test_certificate text,
    type_test_report text,
    commissioning_report text,
    inspection_report text,
    o_and_m_manual text,
    work_order_reference text,
    warranty_status text,
    asset_id bigint,
    site_id bigint
);


--
-- Name: distribution_box_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.distribution_box ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.distribution_box_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: distribution_transformer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.distribution_transformer (
    id bigint NOT NULL,
    scheme_code character varying(50),
    scheme_name character varying(100),
    ownership character varying(100),
    phase character varying(10),
    capacity character varying(20),
    star_rating smallint,
    percentage_impedance numeric(6,3),
    consumer_class_code character varying(50),
    high_voltage_side_kv numeric(8,3),
    hv_protection character varying(100),
    hv_protection_position character varying(50),
    isolator_condition character varying(50),
    low_voltage_side_volts_kv numeric(8,3),
    lv_protection character varying(100),
    no_of_lv_feeders integer,
    transformer_mounting character varying(100),
    dtc_phase_category character varying(50),
    town_code character varying(50),
    rtu_available boolean,
    transformer_type character varying(100),
    transformer_height_from_ground numeric(10,3),
    type_of_core character varying(50),
    purpose_of_meter_installed character varying(100),
    no_of_dtc_meters character varying(20),
    earthing_provided boolean,
    stay_sets boolean,
    vector_group character varying(50),
    guarantee_period boolean,
    dt_with_fencing boolean,
    number_of_lt_circuits integer,
    lt_feeder_protection character varying(100),
    csp_type character varying(50),
    dtc_code character varying(100),
    dtc_name character varying(255),
    maximum_demand_monthly numeric(12,3),
    po_or_job_number character varying(100),
    consumer_sanctioned_load numeric(12,3),
    hv_side_current_rating numeric(12,3),
    lv_side_current_rating numeric(12,3),
    cooling_type character varying(50),
    earthing_type character varying(50),
    cpf_no_sec_officer character varying(50),
    cpf_no_janamitra character varying(50),
    dtc_type character varying(100),
    make character varying(100),
    condition character varying(50),
    hv_current_capacity numeric(12,3),
    no_load_losses_iron_losses numeric(12,3),
    full_load_losses_copper_loss numeric(12,3),
    serial_number character varying(100),
    year_of_dispatch_manufacturing smallint,
    date_of_commissioning date,
    tn_number character varying(100),
    surveyor_remarks text,
    maximum_tap numeric(8,3),
    minimum_tap numeric(8,3),
    adopted_tap numeric(8,3),
    fuse_units character varying(100),
    fencing_type character varying(100),
    name_plate_condition character varying(50),
    dtc_board_installed boolean,
    dtc_board_details text,
    total_connected_load numeric(12,3),
    no_of_consumers integer,
    consumer_mix character varying(100),
    lt_circuit_details text,
    dtc_loading numeric(8,3),
    overload_instances integer,
    theft_tamper_reported boolean,
    dtc_meter_installed boolean,
    meter_make character varying(100),
    meter_serial_number character varying(100),
    meter_communication character varying(50),
    meter_working_status character varying(50),
    dtc_fuse_do_switch boolean,
    lightning_arrestors integer,
    ab_switch_installed boolean,
    lt_pillar_box character varying(50),
    lt_cables text,
    date_of_last_maintenance date,
    last_oil_filtration date,
    oil_leakage character varying(50),
    silica_gel_condition character varying(100),
    lightning_arrestor_status character varying(50),
    fuse_status character varying(50),
    earthing_resistance numeric(10,3),
    safety_audit_done boolean,
    gis_feature_id character varying(100),
    drone_image_captured boolean,
    condition_assessment_via_drone character varying(150),
    drone_observation text,
    asset_qr_tag_rfid boolean,
    ai_model_validated boolean,
    network_topology character varying(50),
    map_layer_verified character varying(10),
    dtc_layout_diagram character varying(50),
    dtc_earthing_test_record character varying(50),
    name_plate_photo character varying(50),
    dtc_board_photo character varying(50),
    thermography_image character varying(50),
    asset_health_index numeric(6,2),
    asset_id bigint NOT NULL,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint NOT NULL,
    dtc_status character varying(50),
    cir_div_subd_bu_sec character varying(255),
    connected_ht_pole text,
    connected_ht_pole_type character varying(50),
    customer_class_code character varying(50),
    district character varying(100),
    electric_trace_weight bigint,
    feeder_info text,
    location_description text,
    network_type character varying(100),
    no_of_lt_poles integer,
    outage_type character varying(100),
    taluka character varying(100),
    village_census_code character varying(100),
    village_name character varying(150)
);


--
-- Name: distribution_transformer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.distribution_transformer ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.distribution_transformer_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: distribution_transformer_master; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.distribution_transformer_master (
    id bigint NOT NULL,
    dtc_code character varying(100) NOT NULL,
    dtc_name character varying(255) NOT NULL,
    display_name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    scheme_code character varying(50),
    scheme_name character varying(100),
    ownership character varying(100),
    phase character varying(10),
    capacity character varying(20),
    star_rating smallint,
    percentage_impedance numeric(6,3),
    consumer_class_code character varying(50),
    high_voltage_side_kv numeric(8,3),
    hv_protection character varying(100),
    hv_protection_position character varying(50),
    isolator_condition character varying(50),
    low_voltage_side_volts_kv numeric(8,3),
    lv_protection character varying(100),
    no_of_lv_feeders integer,
    transformer_mounting character varying(100),
    dtc_phase_category character varying(50),
    town_code character varying(50),
    rtu_available boolean,
    transformer_type character varying(100),
    transformer_height_from_ground numeric(10,3),
    type_of_core character varying(50),
    purpose_of_meter_installed character varying(100),
    no_of_dtc_meters character varying(20),
    earthing_provided boolean,
    stay_sets boolean,
    vector_group character varying(50),
    guarantee_period boolean,
    dt_with_fencing boolean,
    number_of_lt_circuits integer,
    lt_feeder_protection character varying(100),
    csp_type character varying(50),
    maximum_demand_monthly numeric(12,3),
    po_or_job_number character varying(100),
    consumer_sanctioned_load numeric(12,3),
    hv_side_current_rating numeric(12,3),
    lv_side_current_rating numeric(12,3),
    cooling_type character varying(50),
    earthing_type character varying(50),
    cpf_no_sec_officer character varying(50),
    cpf_no_janamitra character varying(50),
    dtc_type character varying(100),
    make character varying(100),
    condition character varying(50),
    hv_current_capacity numeric(12,3),
    no_load_losses_iron_losses numeric(12,3),
    full_load_losses_copper_loss numeric(12,3),
    serial_number character varying(100),
    year_of_dispatch_manufacturing smallint,
    date_of_commissioning date,
    tn_number character varying(100),
    surveyor_remarks text,
    maximum_tap numeric(8,3),
    minimum_tap numeric(8,3),
    adopted_tap numeric(8,3),
    fuse_units character varying(100),
    fencing_type character varying(100),
    name_plate_condition character varying(50),
    dtc_board_installed boolean,
    dtc_board_details text,
    total_connected_load numeric(12,3),
    no_of_consumers integer,
    consumer_mix character varying(100),
    lt_circuit_details text,
    dtc_loading numeric(8,3),
    overload_instances integer,
    theft_tamper_reported boolean,
    dtc_meter_installed boolean,
    meter_make character varying(100),
    meter_serial_number character varying(100),
    meter_communication character varying(50),
    meter_working_status character varying(50),
    dtc_fuse_do_switch boolean,
    lightning_arrestors integer,
    ab_switch_installed boolean,
    lt_pillar_box character varying(50),
    lt_cables text,
    date_of_last_maintenance date,
    last_oil_filtration date,
    oil_leakage character varying(50),
    silica_gel_condition character varying(100),
    lightning_arrestor_status character varying(50),
    fuse_status character varying(50),
    earthing_resistance numeric(10,3),
    safety_audit_done boolean,
    gis_feature_id character varying(100),
    drone_image_captured boolean,
    condition_assessment_via_drone character varying(150),
    drone_observation text,
    asset_qr_tag_rfid boolean,
    ai_model_validated boolean,
    network_topology character varying(50),
    map_layer_verified character varying(10),
    dtc_layout_diagram character varying(50),
    dtc_earthing_test_record character varying(50),
    name_plate_photo character varying(50),
    dtc_board_photo character varying(50),
    thermography_image character varying(50),
    asset_health_index numeric(6,2),
    dtc_status character varying(50),
    circle_id bigint,
    division_id bigint,
    feeder_id bigint,
    feeder_1_id bigint,
    feeder_2_id bigint,
    region_id bigint,
    sub_division_id bigint,
    sub_station_id bigint,
    zone_id bigint,
    nin character varying(255),
    cir_div_subd_bu_sec character varying(255),
    connected_ht_pole text,
    connected_ht_pole_type character varying(50),
    customer_class_code character varying(50),
    district character varying(100),
    electric_trace_weight bigint,
    feeder_info text,
    location_description text,
    network_type character varying(100),
    no_of_lt_poles integer,
    outage_type character varying(100),
    taluka character varying(100),
    village_census_code character varying(100),
    village_name character varying(150)
);


--
-- Name: distribution_transformer_master_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.distribution_transformer_master ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.distribution_transformer_master_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: district_police_verification_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.district_police_verification_documents (
    id bigint NOT NULL,
    district_name character varying(255) NOT NULL,
    file character varying(100) NOT NULL,
    original_file_name character varying(255) NOT NULL,
    content_type character varying(100),
    file_size bigint,
    created_at timestamp with time zone NOT NULL,
    is_delete boolean NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by_id integer,
    uploaded_by_id integer,
    CONSTRAINT district_police_verification_documents_file_size_check CHECK ((file_size >= 0))
);


--
-- Name: district_police_verification_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.district_police_verification_documents ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.district_police_verification_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: divisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.divisions (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    circle_id bigint,
    created_by integer,
    deleted_by integer,
    updated_by integer,
    region_id bigint,
    zone_id bigint,
    display_name character varying(255) NOT NULL
);


--
-- Name: division_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.divisions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.division_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_admin_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_admin_log (
    id integer NOT NULL,
    action_time timestamp with time zone NOT NULL,
    object_id text,
    object_repr character varying(200) NOT NULL,
    action_flag smallint NOT NULL,
    change_message text NOT NULL,
    content_type_id integer,
    user_id integer NOT NULL,
    CONSTRAINT django_admin_log_action_flag_check CHECK ((action_flag >= 0))
);


--
-- Name: django_admin_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.django_admin_log ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.django_admin_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_content_type; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_content_type (
    id integer NOT NULL,
    app_label character varying(100) NOT NULL,
    model character varying(100) NOT NULL
);


--
-- Name: django_content_type_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.django_content_type ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.django_content_type_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_migrations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_migrations (
    id bigint NOT NULL,
    app character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    applied timestamp with time zone NOT NULL
);


--
-- Name: django_migrations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.django_migrations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.django_migrations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: django_session; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.django_session (
    session_key character varying(40) NOT NULL,
    session_data text NOT NULL,
    expire_date timestamp with time zone NOT NULL
);


--
-- Name: dtc_meter_photo_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dtc_meter_photo_records (
    id bigint NOT NULL,
    dtc_name character varying(255) NOT NULL,
    dtc_code character varying(100) NOT NULL,
    meter_serial_number character varying(100),
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    is_delete boolean NOT NULL,
    deleted_at timestamp with time zone,
    created_by_id integer,
    deleted_by_id integer
);


--
-- Name: dtc_meter_photo_records_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.dtc_meter_photo_records ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.dtc_meter_photo_records_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: dtc_meter_photos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.dtc_meter_photos (
    id bigint NOT NULL,
    photo character varying(100) NOT NULL,
    original_file_name character varying(255) NOT NULL,
    content_type character varying(100),
    file_size bigint,
    created_at timestamp with time zone NOT NULL,
    dtc_meter_photo_record_id bigint NOT NULL,
    CONSTRAINT dtc_meter_photos_file_size_check CHECK ((file_size >= 0))
);


--
-- Name: dtc_meter_photos_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.dtc_meter_photos ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.dtc_meter_photos_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: earth_switch; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.earth_switch (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    feeder_name text,
    feeder_code text,
    scheme_name text,
    installed_location_details text,
    voltage text,
    normal_rated_current text,
    short_circuit_rated_current text,
    make text,
    serial_number text,
    phase text,
    surveyor_remarks text,
    asset_id bigint,
    feeder_id_main bigint,
    site_id bigint,
    incoming_substation_code character varying(100),
    incoming_feeder_code character varying(100),
    sequence_number integer,
    incoming_sequence_number character varying(20),
    asset_id_temp character varying(100),
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text,
    gis_feature_id character varying(100)
);


--
-- Name: earth_switch_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.earth_switch ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.earth_switch_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: feeders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.feeders (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    circle_id bigint,
    created_by integer,
    deleted_by integer,
    division_id bigint,
    updated_by integer,
    region_id bigint,
    sub_division_id bigint,
    sub_station_id bigint,
    zone_id bigint,
    display_name character varying(255) NOT NULL,
    auto_recloser_installed boolean,
    average_outage_duration numeric(12,3),
    average_pole_span character varying(100),
    cable_route_marker_installed boolean,
    cable_type_for_ug character varying(150),
    conductor_category character varying(150),
    conductor_material character varying(150),
    conductor_size character varying(150),
    conductor_spacing character varying(150),
    conductor_type character varying(150),
    configuration character varying(150),
    cross_arms character varying(150),
    current_carrying_capacity numeric(12,3),
    cut_point_distance numeric(12,3),
    cutpoint boolean,
    date_of_last_maintenance date,
    dgps_verified boolean,
    drone_imagery_captured text,
    fault_level character varying(100),
    feeder_automation_device character varying(150),
    feeder_breaker_make_type character varying(150),
    feeder_category character varying(150),
    feeder_current_carrying_capacity character varying(100),
    feeder_feeding_type character varying(150),
    feeder_in_charge character varying(150),
    feeder_layout_route_type character varying(150),
    feeder_length numeric(12,3),
    feeder_load_factor numeric(12,3),
    feeder_pillar_junction_boxes character varying(150),
    feeder_protection_relay character varying(150),
    feeder_route_end_point character varying(150),
    feeder_route_start_point character varying(150),
    feeder_single_line_diagram_sld character varying(150),
    feeder_total_connected_load_kw numeric(12,3),
    feeder_trace_polyline text,
    feeder_type character varying(150),
    flag character varying(100),
    gis_feature_id character varying(100),
    ground_clearance character varying(150),
    guarded_line_details character varying(150),
    insulator character varying(150),
    intermediate_supports text,
    isolators character varying(150),
    joints boolean,
    last_thermography_test text,
    length_of_conductor numeric(12,3),
    line_crossings text,
    load_at_peak_hours character varying(100),
    load_break_switches character varying(150),
    loss_estimation_technical character varying(150),
    material_of_conductor character varying(150),
    max_current_recorded numeric(12,3),
    network_topology character varying(150),
    neutral_conductor boolean,
    neutral_earthing character varying(150),
    no_of_distribution_transformers_dtcs integer,
    no_of_interruptions_per_month integer,
    number_of_conductors smallint,
    number_of_connections_consumers integer,
    number_of_insulators integer,
    number_of_phase character varying(50),
    number_of_taps integer,
    numer_of_circuits character varying(100),
    o_and_m_section_office character varying(150),
    ownership character varying(100),
    percentage_vr numeric(12,3),
    phase character varying(50),
    pole_numbering_completed boolean,
    pole_type character varying(150),
    power_factor numeric(12,3),
    rated_current character varying(100),
    remarks text,
    safety_audit_status text,
    scada_enabled boolean,
    scheme_code character varying(100),
    scheme_name character varying(100),
    sectionalizers_rmus text,
    size_of_neutral_conductor character varying(150),
    source_breaker_id character varying(150),
    source_incomer_outgoing character varying(150),
    source_outgoing character varying(150),
    substation_id bigint,
    substation_name character varying(150),
    surge_arrestors boolean,
    surveyor_remarks text,
    teeoff boolean,
    total_connected_load character varying(100),
    total_poles integer,
    town_code character varying(100),
    type_of_support character varying(150),
    voltage_kv character varying(50),
    linked_consumers_count_ht integer,
    linked_consumers_count_lt integer
);


--
-- Name: feeder_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.feeders ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.feeder_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: feeder_inspection_notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.feeder_inspection_notifications (
    id bigint NOT NULL,
    inspection_date date NOT NULL,
    recipient_emails text NOT NULL,
    error_message text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    feeder_id bigint NOT NULL,
    initiated_by_id integer
);


--
-- Name: feeder_inspection_notifications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.feeder_inspection_notifications ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.feeder_inspection_notifications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: feeder_inspection_notifications_recipients; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.feeder_inspection_notifications_recipients (
    id bigint NOT NULL,
    feederinspectionnotification_id bigint NOT NULL,
    user_id integer NOT NULL
);


--
-- Name: feeder_inspection_notifications_recipients_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.feeder_inspection_notifications_recipients ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.feeder_inspection_notifications_recipients_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: feeder_pillar; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.feeder_pillar (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    dtc_code text,
    scheme_name text,
    scheme_code text,
    rated_voltage text,
    rated_current text,
    phase text,
    subtype_cd text,
    feeder_pillar_way text,
    feeder_pillar_id text,
    number_of_bays text,
    date_of_installation text,
    name text,
    surveyor_remarks text,
    circuits text,
    previous_pole_feeder_pillar_id text,
    installation_location_type text,
    conductor_type text,
    no_of_outgoing_feeders text,
    type_of_foundation text,
    painted_number text,
    feeder_pillar_strength text,
    lv_feeder_protection text,
    feeder_code text,
    type_of_feeder_pillar text,
    installation_location text,
    mounting_type text,
    feeder_pillar_make text,
    model_product_code text,
    installed_by text,
    ownership text,
    bus_bar_material text,
    bus_bar_rating text,
    fuse_type text,
    fuse_rating text,
    incoming_cable_size text,
    outgoing_cable_size text,
    neutral_bus_provided boolean,
    earthing_bus_provided boolean,
    insulation_type text,
    breaking_capacity text,
    protection_provided text,
    meter_type text,
    enclosure_material text,
    enclosure_type text,
    enclosure_color text,
    enclosure_size_hx_wx_d text,
    foundation_size text,
    locking_arrangement text,
    danger_board text,
    feeder_nameplate text,
    cable_glands text,
    earthing_points text,
    feeder_pillar_height text,
    ventilation_provided boolean,
    canopy_provided boolean,
    condition text,
    rusting_observed boolean,
    paint_condition text,
    door_alignment text,
    gasket_condition text,
    cable_entry_sealed boolean,
    earth_resistance text,
    earth_pit_connected boolean,
    leakage_current_observed boolean,
    heating_observed boolean,
    termination_condition text,
    visual_defects text,
    maintenance_required boolean,
    date_of_last_maintenance text,
    gis_feature_id text,
    drone_image_captured boolean,
    geo_tagged_photo boolean,
    qr_rfid_tag text,
    network_connectivity_verified text,
    route_digitized boolean,
    health_index text,
    asset_id bigint,
    site_id bigint,
    sequence_number integer
);


--
-- Name: feeder_pillar_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.feeder_pillar ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.feeder_pillar_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: fuse; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.fuse (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    db_id text,
    feeder_pillar_id text,
    feeder_id_1 text,
    mini_pillar_id text,
    scheme_name text,
    fault_current_amps text,
    make text,
    serial_number text,
    rating text,
    ea_equipment_system_parameter text,
    voltage_kv text,
    type text,
    phase text,
    fuse_installation_position text,
    asset_id bigint,
    site_id bigint,
    sequence_number integer,
    electric_trace_weight bigint,
    feeder_info text,
    gis_feature_id character varying(100),
    normal_position_a character varying(50),
    normal_position_b character varying(50),
    normal_position_c character varying(50),
    normal_position_r character varying(50),
    normal_position_y character varying(50),
    surveyor_remarks text
);


--
-- Name: fuse_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.fuse ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.fuse_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: incoming_feeder; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.incoming_feeder (
    id bigint NOT NULL,
    substation_code character varying(100),
    feeder_code character varying(100),
    voltage_kv text,
    asset_id bigint,
    site_id bigint,
    incoming_sequence_number character varying(20)
);


--
-- Name: incoming_feeder_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.incoming_feeder ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.incoming_feeder_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: lightning_arrestor; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.lightning_arrestor (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    feeder_name text,
    feeder_code text,
    scheme_name text,
    associated_with text,
    voltage_kv text,
    discharge_current_rating text,
    phase text,
    installation_date text,
    serial_number text,
    make text,
    class text,
    drain_voltage text,
    surveyor_remarks text,
    feeder_bay_association text,
    type_of_lightning_arrester text,
    installation_type text,
    application text,
    installed_by text,
    ownership text,
    rated_system_voltage text,
    maximum_continuous_operating_voltage_mcov text,
    nominal_discharge_current text,
    rated_discharge_current text,
    residual_voltage text,
    power_frequency_withstand_voltage text,
    lightning_impulse_withstand_voltage_1_2_50_us text,
    switching_impulse_withstand_voltage text,
    leakage_current text,
    energy_absorption_capability text,
    class_of_arrester text,
    insulation_coordination_level text,
    discharge_counter_provided boolean,
    counter_reading text,
    earth_resistance text,
    arrestor_gap text,
    earthing_connection_type text,
    neutral_connection boolean,
    housing_material text,
    creepage_distance text,
    number_of_units_columns text,
    mounting_type text,
    support_structure text,
    foundation_size text,
    height text,
    weight text,
    phase_identification text,
    terminal_connection text,
    protection_cover boolean,
    condition text,
    cracks_breakage boolean,
    rusting_of_hardware boolean,
    leakage_current_observation text,
    counter_functionality text,
    earthing_verified boolean,
    counter_reading_change_noted boolean,
    discharge_marks_found boolean,
    moisture_ingress boolean,
    maintenance_required boolean,
    last_inspection_date text,
    gis_feature_id text,
    geo_tagged_photograph boolean,
    drone_image_captured boolean,
    qr_rfid_tag text,
    gis_linkage text,
    scada_rms_integration boolean,
    route_digitized boolean,
    health_index text,
    manufacturer_test_certificate text,
    routine_test_report boolean,
    type_test_report text,
    commissioning_report text,
    warranty_status text,
    o_m_manual text,
    work_order_reference text,
    amc_or_maintenance_record boolean,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    incoming_substation_code character varying(100),
    incoming_feeder_code character varying(100),
    sequence_number integer,
    incoming_sequence_number character varying(20),
    electric_trace_weight bigint,
    feeder_info text,
    installed_location text
);


--
-- Name: lightning_arrestor_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.lightning_arrestor ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.lightning_arrestor_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: line_feeder; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.line_feeder (
    id bigint NOT NULL,
    scheme_name character varying(100),
    scheme_code character varying(100),
    conductor_category character varying(50),
    feeder_code character varying(100),
    feeder_name character varying(255),
    feeder_type character varying(100),
    town_code character varying(100),
    feeder_layout_route_type character varying(50),
    voltage_kv character varying(20),
    conductor_type character varying(100),
    conductor_material character varying(50),
    conductor_size character varying(50),
    current_carrying_capacity numeric(12,2),
    max_current_recorded numeric(12,2),
    number_of_taps integer,
    source_incomer_outgoing character varying(100),
    source_outgoing character varying(100),
    material_of_conductor character varying(100),
    percentage_vr numeric(6,2),
    feeder_total_connected_load_kw numeric(14,2),
    feeder_feeding_type character varying(50),
    phase character varying(20),
    number_of_conductors smallint,
    numer_of_circuits character varying(50),
    number_of_phase character varying(50),
    flag character varying(100),
    neutral_conductor boolean,
    size_of_neutral_conductor character varying(50),
    cut_point_distance numeric(12,3),
    joints boolean,
    ground_clearance character varying(50),
    conductor_spacing character varying(50),
    guarded_line_details character varying(100),
    type_of_support character varying(100),
    configuration character varying(50),
    length_of_conductor numeric(14,3),
    surveyor_remarks text,
    number_of_connections_consumers integer,
    pole_id character varying(100),
    teeoff boolean,
    cutpoint boolean,
    insulator character varying(100),
    cross_arms character varying(100),
    number_of_insulators integer,
    substation_name character varying(255),
    feeder_category character varying(100),
    feeder_length numeric(14,3),
    ownership character varying(100),
    source_breaker_id character varying(100),
    feeder_breaker_make_type character varying(255),
    rated_current character varying(100),
    fault_level character varying(100),
    load_at_peak_hours character varying(100),
    power_factor numeric(5,3),
    no_of_distribution_transformers_dtcs integer,
    total_connected_load character varying(100),
    feeder_current_carrying_capacity character varying(100),
    neutral_earthing character varying(100),
    feeder_route_start_point character varying(255),
    feeder_route_end_point character varying(255),
    cable_type_for_ug character varying(100),
    pole_type character varying(100),
    average_pole_span character varying(255),
    total_poles integer,
    intermediate_supports text,
    line_crossings text,
    feeder_protection_relay character varying(255),
    auto_recloser_installed boolean,
    sectionalizers_rmus text,
    load_break_switches character varying(255),
    isolators character varying(100),
    surge_arrestors boolean,
    feeder_pillar_junction_boxes character varying(255),
    scada_enabled boolean,
    feeder_automation_device character varying(100),
    o_and_m_section_office character varying(255),
    feeder_in_charge character varying(255),
    date_of_last_maintenance date,
    feeder_load_factor numeric(6,2),
    no_of_interruptions_per_month integer,
    average_outage_duration numeric(10,2),
    loss_estimation_technical character varying(100),
    remarks_condition text,
    gis_feature_id character varying(100),
    feeder_trace_polyline text,
    dgps_verified boolean,
    linked_dtc_list text,
    linked_consumers text,
    network_topology character varying(50),
    drone_imagery_captured text,
    feeder_single_line_diagram_sld character varying(100),
    last_thermography_test text,
    safety_audit_status text,
    pole_numbering_completed boolean,
    cable_route_marker_installed boolean,
    remarks text,
    asset_id bigint NOT NULL,
    site_id bigint NOT NULL,
    substation_id bigint
);


--
-- Name: line_feeder_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.line_feeder ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.line_feeder_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: line_gis_feature_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.line_gis_feature_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.lines (
    id bigint NOT NULL,
    name character varying(255) NOT NULL,
    code character varying(255) NOT NULL,
    display_name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    circle_id bigint,
    division_id bigint,
    feeder_id bigint,
    region_id bigint,
    sub_division_id bigint,
    sub_station_id bigint,
    zone_id bigint,
    conductor_category character varying(150),
    conductor_material character varying(150),
    conductor_size character varying(150),
    conductor_spacing character varying(150),
    conductor_type character varying(150),
    configuration character varying(150),
    cross_arms character varying(150),
    current_carrying_capacity numeric(12,3),
    cut_point_distance numeric(12,3),
    cutpoint boolean,
    dgps_verified boolean,
    feeder_category character varying(150),
    feeder_feeding_type character varying(150),
    feeder_layout_route_type character varying(150),
    feeder_total_connected_load_kw numeric(12,3),
    feeder_type character varying(150),
    flag character varying(100),
    gis_feature_id character varying(100),
    ground_clearance character varying(150),
    guarded_line_details character varying(150),
    insulator character varying(150),
    joints boolean,
    length_of_conductor numeric(12,3),
    line_crossings text,
    material_of_conductor character varying(150),
    max_current_recorded numeric(12,3),
    network_topology character varying(150),
    neutral_conductor boolean,
    number_of_conductors smallint,
    number_of_connections_consumers integer,
    number_of_insulators integer,
    number_of_phase character varying(50),
    number_of_taps integer,
    numer_of_circuits character varying(100),
    ownership character varying(100),
    percentage_vr numeric(12,3),
    phase character varying(50),
    scada_enabled boolean,
    scheme_code character varying(100),
    scheme_name character varying(100),
    size_of_neutral_conductor character varying(150),
    surveyor_remarks text,
    teeoff boolean,
    town_code character varying(100),
    type_of_support character varying(150),
    voltage_kv character varying(50),
    dtc_id bigint,
    fuse character varying(10),
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text,
    linked_consumers integer
);


--
-- Name: lines_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.lines ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.lines_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: login_otps; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.login_otps (
    id bigint NOT NULL,
    otp_hash character varying(128) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    attempts smallint NOT NULL,
    is_used boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    user_id integer NOT NULL,
    CONSTRAINT login_otps_attempts_check CHECK ((attempts >= 0))
);


--
-- Name: login_otps_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.login_otps ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.login_otps_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: menu_actions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.menu_actions (
    id bigint NOT NULL,
    name character varying(150) NOT NULL,
    code character varying(150) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    menu_id bigint NOT NULL
);


--
-- Name: menu_actions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.menu_actions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.menu_actions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: menus; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.menus (
    id bigint NOT NULL,
    name character varying(150) NOT NULL,
    code character varying(150) NOT NULL,
    route character varying(255),
    icon character varying(100),
    sort_order integer NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    parent_id bigint
);


--
-- Name: menus_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.menus ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.menus_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: meter; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.meter (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    feeder_name character varying(255),
    feeder_code character varying(100),
    scheme_name character varying(100),
    installation_purpose character varying(100),
    type_of_meter character varying(100),
    meter_communication character varying(50),
    httvm character varying(100),
    lttvm character varying(100),
    data_communication_type character varying(50),
    kw boolean,
    kvar boolean,
    kva boolean,
    ampere numeric(10,2),
    no_of_digits_reading_freq character varying(50),
    multiply_factor numeric(12,4),
    power_factor numeric(5,3),
    meter_accuracy_class character varying(20),
    auxillary_voltage_working_voltage_volts numeric(10,3),
    current_rating character varying(50),
    consumption_at_disconnection numeric(12,3),
    maximum_demand_monthly numeric(12,3),
    meter_ctr character varying(50),
    ct_ratio character varying(50),
    pt_ratio character varying(100),
    phase character varying(10),
    kwh numeric(12,3),
    cross_over boolean,
    old_meter_no character varying(100),
    serial_number character varying(100),
    seal_no character varying(100),
    make character varying(100),
    box_seal character varying(50),
    body_seal character varying(50),
    terminal_seal character varying(50),
    date_and_time timestamp with time zone,
    tn_number character varying(100),
    surveyor_remarks text,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    is_primary boolean DEFAULT false NOT NULL,
    working_status character varying(50),
    incoming_power_transformer character varying(100),
    outgoing_power_transformer character varying(100),
    electric_trace_weight bigint,
    feeder_info text,
    gis_feature_id character varying(100)
);


--
-- Name: meter_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.meter ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.meter_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notifications (
    id bigint NOT NULL,
    alert_type character varying(30) NOT NULL,
    title character varying(255) NOT NULL,
    message text NOT NULL,
    is_read boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    recipient_id integer NOT NULL,
    site_id bigint,
    submission_id bigint,
    review_comment_id bigint
);


--
-- Name: notifications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.notifications ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.notifications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: override_cable; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.override_cable (
    id bigint NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    rated_voltage_kv numeric(10,2),
    type_of_layment character varying(100),
    number_of_core numeric(4,1),
    section_length numeric(12,3),
    phase character varying(100),
    number_of_circuits character varying(100),
    insulation_type character varying(100),
    cable_size character varying(150),
    cable_depth numeric(12,3),
    rated_current numeric(12,3),
    conductor_material character varying(100),
    mech_protection_type character varying(100),
    source_switch_no_source_equipment character varying(150),
    destination_switch_no_destination_equipment character varying(150),
    surveyor_remarks text,
    cable_type character varying(100),
    armoured character varying(20),
    manufacturer character varying(150),
    year_of_manufacture integer,
    year_of_laying integer,
    frequency numeric(10,2),
    insulation_thickness numeric(12,3),
    overall_diameter numeric(12,3),
    conductor_resistance numeric(12,3),
    insulation_resistance numeric(12,3),
    cable_rating_buried numeric(12,3),
    cable_rating_air numeric(12,3),
    test_voltage numeric(12,3),
    short_circuit_capacity numeric(12,3),
    soil_type character varying(100),
    route_drawing_available character varying(50),
    protection_cover character varying(150),
    route_marker_distance numeric(12,3),
    spare_cable_laid text,
    present_condition text,
    date_of_last_megger_test date,
    fault_history text,
    fault_location_technique_used text,
    joint_heating_found boolean,
    water_ingress boolean,
    rodent_termite_damage boolean,
    overload_observed boolean,
    overheating_hotspot boolean,
    maintenance_record_available boolean,
    route_map_digitized boolean,
    scada_rtu_linked boolean,
    ug_lt_cable_trench_asset_linked boolean,
    health_index numeric(5,2),
    route_length_verified boolean,
    cable_schedule text,
    route_diagram text,
    jointing_record text,
    megger_test_report text,
    laying_certificate text,
    manufacturers_test_certificate text,
    type_test_report text,
    commissioning_report text,
    warranty_status text,
    spare_drum_balance numeric(12,3),
    om_manual text,
    asset_connection_id bigint NOT NULL,
    cable_id bigint NOT NULL
);


--
-- Name: override_cable_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.override_cable ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.override_cable_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: override_feeder; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.override_feeder (
    id bigint NOT NULL,
    is_active boolean NOT NULL,
    feeder_layout_route_type character varying(150),
    feeder_route_start_point character varying(150),
    feeder_route_end_point character varying(150),
    feeder_length numeric(12,3),
    total_poles integer,
    average_pole_span character varying(100),
    pole_type character varying(150),
    type_of_support character varying(150),
    configuration character varying(150),
    intermediate_supports text,
    line_crossings text,
    ground_clearance character varying(150),
    guarded_line_details character varying(150),
    conductor_category character varying(150),
    conductor_type character varying(150),
    conductor_material character varying(150),
    material_of_conductor character varying(150),
    conductor_size character varying(150),
    conductor_spacing character varying(150),
    number_of_conductors smallint,
    length_of_conductor numeric(12,3),
    cross_arms character varying(150),
    insulator character varying(150),
    number_of_insulators integer,
    neutral_conductor boolean,
    size_of_neutral_conductor character varying(150),
    cable_type_for_ug character varying(150),
    voltage_kv character varying(50),
    phase character varying(50),
    number_of_phase character varying(50),
    numer_of_circuits character varying(100),
    feeder_feeding_type character varying(150),
    current_carrying_capacity numeric(12,3),
    feeder_current_carrying_capacity character varying(100),
    max_current_recorded numeric(12,3),
    rated_current character varying(100),
    fault_level character varying(100),
    power_factor numeric(12,3),
    percentage_vr numeric(12,3),
    load_at_peak_hours character varying(100),
    feeder_total_connected_load_kw numeric(12,3),
    total_connected_load character varying(100),
    number_of_taps integer,
    neutral_earthing character varying(150),
    no_of_distribution_transformers_dtcs integer,
    number_of_connections_consumers integer,
    linked_consumers_count_ht integer,
    linked_consumers_count_lt integer,
    feeder_protection_relay character varying(150),
    feeder_breaker_make_type character varying(150),
    source_breaker_id character varying(150),
    source_incomer_outgoing character varying(150),
    source_outgoing character varying(150),
    load_break_switches character varying(150),
    isolators character varying(150),
    sectionalizers_rmus text,
    surge_arrestors boolean,
    feeder_pillar_junction_boxes character varying(150),
    auto_recloser_installed boolean,
    teeoff boolean,
    cutpoint boolean,
    cut_point_distance numeric(12,3),
    joints boolean,
    scada_enabled boolean,
    feeder_automation_device character varying(150),
    network_topology character varying(150),
    gis_feature_id character varying(100),
    dgps_verified boolean,
    feeder_trace_polyline text,
    drone_imagery_captured text,
    feeder_single_line_diagram_sld character varying(150),
    cable_route_marker_installed boolean,
    pole_numbering_completed boolean,
    o_and_m_section_office character varying(150),
    feeder_in_charge character varying(150),
    date_of_last_maintenance date,
    feeder_load_factor numeric(12,3),
    no_of_interruptions_per_month integer,
    average_outage_duration numeric(12,3),
    loss_estimation_technical character varying(150),
    last_thermography_test text,
    safety_audit_status text,
    surveyor_remarks text,
    remarks text,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    asset_connection_id bigint NOT NULL,
    feeder_id bigint NOT NULL
);


--
-- Name: override_feeder_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.override_feeder ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.override_feeder_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: override_line; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.override_line (
    id bigint NOT NULL,
    is_active boolean NOT NULL,
    feeder_layout_route_type character varying(150),
    type_of_support character varying(150),
    configuration character varying(150),
    line_crossings text,
    ground_clearance character varying(150),
    guarded_line_details character varying(150),
    conductor_category character varying(150),
    conductor_type character varying(150),
    conductor_material character varying(150),
    material_of_conductor character varying(150),
    conductor_size character varying(150),
    conductor_spacing character varying(150),
    number_of_conductors smallint,
    length_of_conductor numeric(12,3),
    cross_arms character varying(150),
    insulator character varying(150),
    number_of_insulators integer,
    neutral_conductor boolean,
    size_of_neutral_conductor character varying(150),
    voltage_kv character varying(50),
    phase character varying(50),
    number_of_phase character varying(50),
    numer_of_circuits character varying(100),
    feeder_feeding_type character varying(150),
    current_carrying_capacity numeric(12,3),
    max_current_recorded numeric(12,3),
    percentage_vr numeric(12,3),
    feeder_total_connected_load_kw numeric(12,3),
    number_of_taps integer,
    number_of_connections_consumers integer,
    teeoff boolean,
    cutpoint boolean,
    cut_point_distance numeric(12,3),
    joints boolean,
    scada_enabled boolean,
    network_topology character varying(150),
    gis_feature_id character varying(100),
    dgps_verified boolean,
    surveyor_remarks text,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    asset_connection_id bigint NOT NULL,
    line_id bigint NOT NULL,
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text,
    linked_consumers integer
);


--
-- Name: override_line_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.override_line ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.override_line_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: override_substation_line; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.override_substation_line (
    id bigint NOT NULL,
    is_active boolean NOT NULL,
    feeder_layout_route_type character varying(150),
    type_of_support character varying(150),
    configuration character varying(150),
    line_crossings text,
    ground_clearance character varying(150),
    guarded_line_details character varying(150),
    conductor_category character varying(150),
    conductor_type character varying(150),
    conductor_material character varying(150),
    material_of_conductor character varying(150),
    conductor_size character varying(150),
    conductor_spacing character varying(150),
    number_of_conductors smallint,
    length_of_conductor numeric(12,3),
    cross_arms character varying(150),
    insulator character varying(150),
    number_of_insulators integer,
    neutral_conductor boolean,
    size_of_neutral_conductor character varying(150),
    voltage_kv character varying(50),
    phase character varying(50),
    number_of_phase character varying(50),
    numer_of_circuits character varying(100),
    feeder_feeding_type character varying(150),
    current_carrying_capacity numeric(12,3),
    max_current_recorded numeric(12,3),
    percentage_vr numeric(12,3),
    feeder_total_connected_load_kw numeric(12,3),
    number_of_taps integer,
    number_of_connections_consumers integer,
    teeoff boolean,
    cutpoint boolean,
    cut_point_distance numeric(12,3),
    joints boolean,
    scada_enabled boolean,
    network_topology character varying(150),
    gis_feature_id character varying(100),
    dgps_verified boolean,
    surveyor_remarks text,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    source_incomer_outgoing character varying(150),
    source_outgoing character varying(150),
    feeder_length numeric(12,3),
    source_breaker_id character varying(150),
    feeder_breaker_make_type character varying(150),
    rated_current character varying(100),
    fault_level character varying(100),
    load_at_peak_hours character varying(100),
    power_factor numeric(12,3),
    no_of_distribution_transformers_dtcs integer,
    total_connected_load character varying(100),
    feeder_current_carrying_capacity character varying(100),
    neutral_earthing character varying(150),
    feeder_route_start_point character varying(150),
    feeder_route_end_point character varying(150),
    cable_type_for_ug character varying(150),
    pole_type character varying(150),
    average_pole_span character varying(100),
    total_poles integer,
    intermediate_supports text,
    feeder_protection_relay character varying(150),
    auto_recloser_installed boolean,
    sectionalizers_rmus text,
    load_break_switches character varying(150),
    isolators character varying(150),
    surge_arrestors boolean,
    feeder_pillar_junction_boxes character varying(150),
    feeder_automation_device character varying(150),
    o_and_m_section_office character varying(150),
    feeder_in_charge character varying(150),
    date_of_last_maintenance date,
    feeder_load_factor numeric(12,3),
    no_of_interruptions_per_month integer,
    average_outage_duration numeric(12,3),
    loss_estimation_technical character varying(150),
    feeder_trace_polyline text,
    drone_imagery_captured text,
    feeder_single_line_diagram_sld character varying(150),
    last_thermography_test text,
    safety_audit_status text,
    pole_numbering_completed boolean,
    cable_route_marker_installed boolean,
    linked_consumers_count_ht integer,
    linked_consumers_count_lt integer,
    remarks text,
    asset_connection_id bigint NOT NULL,
    substation_line_id bigint NOT NULL
);


--
-- Name: override_substation_line_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.override_substation_line ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.override_substation_line_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: platform_metrics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.platform_metrics (
    id bigint NOT NULL,
    metric_key character varying(64) NOT NULL,
    metric_value bigint NOT NULL,
    computed_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: platform_metrics_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.platform_metrics ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.platform_metrics_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: pole_asset; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pole_asset (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(25,20),
    location_code_y numeric(25,20),
    previous_pole_id character varying(100),
    painted_pole_number character varying(100),
    scheme_name character varying(100),
    pole_number_id text,
    shared_double_supply boolean,
    no_of_circuits_initial integer,
    pole_type character varying(150),
    type_of_light_fixture_street_light character varying(50),
    pole_height numeric(5,2),
    pole_category character varying(50),
    cut_point boolean,
    end_point boolean,
    shared boolean,
    cable_line_placement character varying(100),
    pole_structure character varying(100),
    pole_support character varying(100),
    earth boolean,
    pole_muffing boolean,
    stay_insulator boolean,
    pole_condition character varying(50),
    surveyor_remarks text,
    number_of_stays integer,
    number_of_stay_insulators integer,
    guarding boolean,
    voltage_level character varying(50),
    ownership character varying(100),
    installation_date date,
    area_classification character varying(100),
    cross_arm_type character varying(100),
    cross_arm_condition character varying(100),
    top_clamp_bracket character varying(50),
    number_of_cross_arms integer,
    pole_number_marking character varying(100),
    painting_condition character varying(100),
    anti_climbing_device character varying(50),
    street_light_fixture character varying(50),
    junction_box_fuse_set boolean,
    no_of_circuits integer,
    insulator_type character varying(100),
    insulator_condition character varying(100),
    jumper_condition character varying(100),
    jumper_type character varying(100),
    lt_tap_off boolean,
    neutral_provided boolean,
    altitude numeric(10,5),
    route_sequence_no integer,
    line_crossing_type character varying(100),
    crossing_details text,
    nearby_landmark character varying(150),
    drone_image_reference character varying(150),
    qr_code_rfid_tag character varying(50),
    gis_feature_id character varying(100),
    lean_tilt_observed boolean,
    tree_encroachment boolean,
    clearance_from_ground numeric(10,2),
    clearance_from_building_road character varying(50),
    nearby_tree_height numeric(10,2),
    pole_condition_photo character varying(50),
    thermography_reading character varying(100),
    rust_corrosion_observed boolean,
    damage_level character varying(50),
    maintenance_required boolean,
    maintenance_date_last date,
    verification_by character varying(100),
    verification_date date,
    asset_health_index integer,
    inspection_frequency character varying(50),
    safety_compliance_status character varying(50),
    asset_id bigint,
    site_id bigint,
    pole_number_id_is_manual boolean NOT NULL,
    pole_number character varying(20),
    previous_pole_number character varying(20),
    next_pole_id character varying(100)
);


--
-- Name: pole_asset_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.pole_asset ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.pole_asset_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: pole_images_from_mobile; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pole_images_from_mobile (
    id bigint NOT NULL,
    latitude double precision NOT NULL,
    longitude double precision NOT NULL,
    detection_status character varying(20) NOT NULL,
    detection_count integer NOT NULL,
    detection_confidence double precision,
    created_at timestamp with time zone NOT NULL,
    pole_type character varying(150),
    pole_material character varying(25),
    pole_status character varying(20) NOT NULL,
    height character varying(25),
    circuit_count character varying(20),
    condition_score character varying(20),
    phase_type character varying(100),
    ward character varying(100),
    feeder_id bigint,
    user_id integer NOT NULL,
    CONSTRAINT pole_images_from_mobile_detection_count_check CHECK ((detection_count >= 0))
);


--
-- Name: pole_images_from_mobile_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.pole_images_from_mobile ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.pole_images_from_mobile_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: pole_mobile_images_urls; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pole_mobile_images_urls (
    id bigint NOT NULL,
    image_url character varying(500) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    upload_id bigint NOT NULL,
    user_id integer NOT NULL
);


--
-- Name: pole_mobile_images_urls_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.pole_mobile_images_urls ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.pole_mobile_images_urls_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: pole_status; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pole_status (
    id bigint NOT NULL,
    name character varying(100) NOT NULL,
    description text,
    "isActive" boolean NOT NULL
);


--
-- Name: pole_status_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.pole_status ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.pole_status_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: pole_type; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pole_type (
    id bigint NOT NULL,
    pole_type character varying(150) NOT NULL,
    pole_description text,
    pole_colour character varying(25),
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    created_by_id integer,
    deleted_by_id integer,
    updated_by_id integer
);


--
-- Name: pole_type_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.pole_type ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.pole_type_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: poles_apitoken; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.poles_apitoken (
    id bigint NOT NULL,
    token uuid NOT NULL,
    created_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone,
    is_active boolean NOT NULL,
    user_id integer NOT NULL
);


--
-- Name: poles_apitoken_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.poles_apitoken ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.poles_apitoken_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: poles_images; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.poles_images (
    id bigint NOT NULL,
    image_name character varying(255) NOT NULL,
    image_file character varying(100) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    pole_id bigint NOT NULL
);


--
-- Name: poles_images_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.poles_images ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.poles_images_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: poles_pole; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.poles_pole (
    id bigint NOT NULL,
    pole_id character varying(50) NOT NULL,
    latitude double precision NOT NULL,
    longitude double precision NOT NULL,
    geom public.geometry(Point,4326),
    notes text,
    height text,
    created_at timestamp with time zone NOT NULL,
    material character varying(25),
    ward character varying(100),
    phase character varying(100),
    circuit_count integer,
    codition_score numeric(5,2),
    lean_observed boolean,
    transformer_mounted boolean,
    do_fuse_present boolean,
    la_present boolean,
    isolator_present boolean,
    lt_box_present boolean,
    is_approved boolean,
    info_source text,
    landmark text,
    address text,
    detection_status character varying(50),
    detection_confidence double precision,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_deleted boolean NOT NULL,
    circle_id bigint,
    created_by integer,
    deleted_by integer,
    division_id bigint,
    feeder_id bigint,
    updated_by integer,
    pole_status_id bigint,
    pole_type_id bigint,
    region_id bigint,
    subdivision_id bigint,
    substation_id bigint,
    zone_id bigint,
    CONSTRAINT poles_pole_circuit_count_check CHECK ((circuit_count >= 0))
);


--
-- Name: poles_pole_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.poles_pole ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.poles_pole_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: poles_polerelation; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.poles_polerelation (
    id bigint NOT NULL,
    connection_type character varying(20) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    child_pole_id bigint NOT NULL,
    parent_pole_id bigint NOT NULL
);


--
-- Name: poles_polerelation_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.poles_polerelation ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.poles_polerelation_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: police_verification_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.police_verification_documents (
    id bigint NOT NULL,
    file character varying(100) NOT NULL,
    original_file_name character varying(255) NOT NULL,
    content_type character varying(100),
    file_size bigint,
    created_at timestamp with time zone NOT NULL,
    is_delete boolean NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by_id integer,
    sub_station_id bigint NOT NULL,
    uploaded_by_id integer,
    CONSTRAINT police_verification_documents_file_size_check CHECK ((file_size >= 0))
);


--
-- Name: police_verification_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.police_verification_documents ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.police_verification_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: potential_transformer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.potential_transformer (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    installed_location_details text,
    bus_pt_1_voltage text,
    bus_pt_2_voltage text,
    scheme_name text,
    feeder_pt text,
    feeder_name text,
    feeder_code text,
    voltage text,
    number_of_core text,
    core_class text,
    core_purpose text,
    type_of_pt text,
    pt_installation_type text,
    burden_va text,
    phase text,
    pt_ratio text,
    make text,
    serial_number text,
    year_of_dispatch_manufacturing text,
    date_of_commissioning text,
    tn_number text,
    asset_id bigint,
    site_id bigint,
    sequence_number integer,
    incoming_sequence_number character varying(20),
    incoming_substation_code character varying(100),
    incoming_feeder_code character varying(100),
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text,
    gis_feature_id character varying(100),
    surveyor_remarks text
);


--
-- Name: potential_transformer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.potential_transformer ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.potential_transformer_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: power_transformer; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.power_transformer (
    id bigint NOT NULL,
    nin character varying(100),
    latitude numeric(10,8),
    longitude numeric(11,8),
    scheme_name character varying(100),
    scheme_code character varying(100),
    power_transformer_code character varying(100) NOT NULL,
    number_of_feeders_connected integer,
    make character varying(200),
    installed_location_details text,
    maximum_demand_recorded_monthly numeric(12,3),
    high_voltage_side_volts_kv numeric(10,3),
    low_voltage_side_volts_kv numeric(10,3),
    hv_side_current_rating numeric(12,3),
    lv_side_current_rating numeric(12,3),
    type_of_core character varying(50),
    capacity_mva character varying(50),
    no_load_loss_w numeric(12,3),
    full_load_loss_w numeric(12,3),
    short_circuit_voltage numeric(12,3),
    rated_voltage_tertiary_side numeric(12,3),
    connection_of_tertiary_side character varying(100),
    magnetizing_current numeric(12,3),
    impedance_percent numeric(8,3),
    iron_losses numeric(12,3),
    copper_losses numeric(12,3),
    cooling_type_dry_oil character varying(20),
    oil_level character varying(20),
    date_of_filteration date,
    vector_group character varying(100),
    number_of_tap_changers integer,
    normal_tap_no integer,
    total_tap_available integer,
    present_tap_no integer,
    tap_step_voltage numeric(12,3),
    tap_changer character varying(50),
    tap_changer_id character varying(100),
    earthing_available character varying(10),
    earthing_type character varying(50),
    phase character varying(20),
    serial_number character varying(100),
    condition character varying(50),
    guarantee_period character varying(100),
    year_of_dispatch_manufacturing integer,
    date_of_commissioning date,
    tn_number character varying(100),
    surveyor_remarks text,
    star_rating integer,
    transformer_name character varying(150),
    voltage_class character varying(50),
    frequency numeric(8,3),
    number_of_cooling_fans integer,
    tap_range character varying(100),
    winding_material character varying(50),
    core_type character varying(50),
    oil_quantity numeric(12,3),
    oil_type character varying(50),
    insulation_class character varying(50),
    temperature_rise numeric(8,3),
    short_circuit_withstand character varying(100),
    buchholz_relay character varying(100),
    oil_temperature_indicator character varying(100),
    winding_temperature_indicator character varying(100),
    pressure_relief_device character varying(100),
    breather_type character varying(100),
    oil_level_gauge character varying(100),
    surge_arresters character varying(100),
    differential_protection character varying(100),
    ref_protection character varying(100),
    oltc_control_panel character varying(100),
    scada_iot_sensor_interface character varying(100),
    foundation_type character varying(100),
    plinth_level character varying(100),
    transformer_bay character varying(100),
    fencing_safety character varying(100),
    lightning_arrestors character varying(100),
    cable_termination character varying(100),
    last_oil_filtration_date date,
    last_ir_test_value_mohm numeric(12,3),
    last_bdv_test_result_kv numeric(12,3),
    dga_test_conducted character varying(10),
    dga_observations text,
    load_history numeric(8,3),
    condition_rating character varying(100),
    last_maintenance_date date,
    gis_feature_id character varying(100),
    dgps_verified character varying(10),
    drone_image text,
    manufacturers_test_report character varying(100),
    type_test_certificates character varying(100),
    drawing_reference character varying(150),
    warranty_status character varying(50),
    asset_ownership character varying(100),
    asset_id bigint,
    site_id bigint,
    sequence_number integer,
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text
);


--
-- Name: power_transformer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.power_transformer ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.power_transformer_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: reactor; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.reactor (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    scheme_name text,
    capacitor_bank_1 text,
    capacitor_bank_2 text,
    voltage text,
    phase text,
    make text,
    serial_number text,
    reactor_capacitance text,
    reactor_type text,
    construction_type text,
    assigned_to_power_transformer text,
    rated_current text,
    inductance_milli_henry text,
    surveyor_remarks text,
    location_name text,
    application text,
    connection_type text,
    installation_location text,
    installation_year text,
    installed_by text,
    model_product_code text,
    asset_ownership text,
    rated_voltage text,
    rated_reactive_power text,
    rated_frequency text,
    inductance text,
    resistance text,
    reactance text,
    losses_no_load text,
    losses_load text,
    impedance text,
    neutral_grounding text,
    temperature_rise text,
    cooling_type text,
    insulation_level text,
    bushing_type text,
    c_ts_p_ts_mounted boolean,
    surge_arrestor_provided boolean,
    overload_capacity text,
    protection_type text,
    control_panel text,
    current_transformer_details text,
    reactor_tank_type text,
    tank_material text,
    tank_capacity text,
    oil_type text,
    oil_quantity text,
    oil_level_indicator text,
    buchholz_relay boolean,
    pressure_relief_device boolean,
    temperature_gauge boolean,
    cooling_fans text,
    radiators text,
    foundation_type text,
    foundation_size text,
    mounting_type text,
    earthing_points text,
    height text,
    weight text,
    condition text,
    oil_leakage_observed boolean,
    noise_level text,
    temperature_recorded text,
    earthing_resistance text,
    protective_relays_working boolean,
    surge_arrestors_condition text,
    alarm_circuit_functional boolean,
    rusting_corrosion boolean,
    paint_condition text,
    maintenance_required text,
    date_of_last_maintenance text,
    thermal_scanning_done boolean,
    gis_feature_id text,
    drone_image_captured boolean,
    geo_tagged_photo boolean,
    qr_rfid_tag text,
    gis_linked_feeder_bus text,
    scada_integration boolean,
    route_digitized boolean,
    asset_health_index text,
    installation_drawing_available boolean,
    manufacturer_test_certificate text,
    type_test_report text,
    factory_test_report text,
    commissioning_report text,
    maintenance_log_book text,
    work_order_reference text,
    o_and_m_manual text,
    warranty_status text,
    asset_id bigint,
    site_id bigint,
    electric_trace_weight bigint,
    feeder_id_2 character varying(100),
    feeder_info text
);


--
-- Name: reactor_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.reactor ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.reactor_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: regions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.regions (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    created_by integer,
    deleted_by integer,
    updated_by integer,
    display_name character varying(255) NOT NULL
);


--
-- Name: region_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.regions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.region_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: rmu; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rmu (
    id bigint NOT NULL,
    nin character varying(100),
    latitude numeric(10,8),
    longitude numeric(11,8),
    location_name character varying(255),
    scheme_name character varying(100),
    rmu_arrangement character varying(100),
    voltage_kv character varying(20),
    make character varying(100),
    number_incomers character varying(50),
    number_outgoing character varying(50),
    rated_current character varying(20),
    phase character varying(20),
    type character varying(100),
    type_of_insulation character varying(50),
    relay character varying(100),
    asset_type character varying(50),
    serial_number character varying(100),
    year_of_dispatch_manufacturing integer,
    date_of_commissioning date,
    tn_number character varying(100),
    asset_id bigint,
    site_id bigint,
    sequence_number integer,
    gis_feature_id character varying(100),
    surveyor_remarks text
);


--
-- Name: rmu_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.rmu ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.rmu_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: role; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.role (
    id bigint NOT NULL,
    role_name character varying(150) NOT NULL,
    role_description text,
    role_colour character varying(20),
    role_level integer NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    created_by_id integer,
    deleted_by_id integer,
    master_data_scope_id integer NOT NULL,
    parent_role_id bigint,
    updated_by_id integer,
    CONSTRAINT role_role_level_check CHECK ((role_level >= 0))
);


--
-- Name: role_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.role ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.role_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: role_permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.role_permissions (
    id bigint NOT NULL,
    is_allowed boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    role_id bigint NOT NULL,
    menu_action_id bigint NOT NULL,
    created_by integer,
    updated_at timestamp with time zone NOT NULL,
    updated_by integer
);


--
-- Name: role_permission_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.role_permissions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.role_permission_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: schedule_survey_emails; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.schedule_survey_emails (
    id bigint NOT NULL,
    scheduled_date date NOT NULL,
    recipient_emails text NOT NULL,
    error_message text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    sent_by_id integer,
    sub_station_id bigint NOT NULL,
    is_reschedule boolean NOT NULL,
    previous_scheduled_date date,
    reschedule_reason text NOT NULL,
    delivery_status character varying(10) NOT NULL,
    sender_email character varying(254) NOT NULL,
    subject character varying(255) NOT NULL
);


--
-- Name: schedule_survey_emails_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.schedule_survey_emails ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.schedule_survey_emails_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: service_point; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_point (
    id bigint NOT NULL,
    nin character varying(100),
    feeder_name text,
    feeder_code text,
    scheme_name text,
    poleid text,
    dtc_code_details text,
    number_of_consumers_connected text,
    voltage text,
    phase text,
    htc_number text,
    sanctioned_load text,
    surveyor_remarks text,
    consumer_type text,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    building_id character varying(100),
    electric_trace_weight bigint,
    feeder_info text
);


--
-- Name: service_point_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.service_point ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.service_point_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: shunt_capacitor; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.shunt_capacitor (
    id bigint NOT NULL,
    nin character varying(100),
    location_code_x numeric(12,8),
    location_code_y numeric(12,8),
    feeder_name character varying(255),
    feeder_code character varying(100),
    scheme_name character varying(100),
    rated_voltage numeric(10,3),
    phase character varying(20),
    rvt_available boolean,
    breakers boolean,
    make character varying(255),
    capacity_in_kvar numeric(12,3),
    shunt_reactance_multiplication_factor numeric(12,4),
    setting character varying(100),
    vector_group character varying(50),
    serial_number character varying(100),
    shunt_reactance numeric(12,4),
    date_of_installation date,
    surveyor_remarks text,
    location_type character varying(100),
    bank_type character varying(100),
    mounting_type character varying(100),
    control_type character varying(100),
    model_type character varying(255),
    year_of_commissioning integer,
    no_of_steps integer,
    step_rating character varying(100),
    connection_type character varying(50),
    rated_frequency_hz numeric(10,2),
    rated_current_a numeric(12,3),
    reactive_power_kvar numeric(12,3),
    capacitance_per_unit_uf numeric(12,3),
    total_capacitance_uf numeric(12,3),
    discharge_resistor_value_ohm numeric(12,3),
    tolerance_percent numeric(6,2),
    loss_angle_tan_delta_percent numeric(6,3),
    inrush_current_a numeric(12,3),
    insulation_level character varying(100),
    neutral_grounding character varying(50),
    harmonic_filter_provided boolean,
    detuning_reactor character varying(50),
    detuning_reactor_rating character varying(100),
    breaker_contactor_control character varying(100),
    protection_scheme character varying(100),
    control_panel_type character varying(100),
    pf_relay_settings character varying(100),
    relay_type character varying(100),
    control_mode character varying(100),
    overcurrent_protection character varying(50),
    overvoltage_protection character varying(50),
    unbalance_protection character varying(50),
    earth_fault_relay boolean,
    surge_arrestor character varying(50),
    discharge_device character varying(50),
    interlock_with_breaker boolean,
    alarm_trip_contacts boolean,
    remote_scada_integration boolean,
    enclosure_type character varying(100),
    cooling_type character varying(100),
    number_of_units integer,
    unit_arrangement character varying(100),
    cable_entry character varying(50),
    earthing_provided boolean,
    lightning_protection boolean,
    panel_size_hxwxd_mm character varying(100),
    weight_of_bank_kg numeric(12,3),
    space_availability character varying(50),
    installation_condition character varying(50),
    vibration_level character varying(50),
    present_condition character varying(50),
    date_of_last_maintenance date,
    date_of_last_testing date,
    ir_value_mohm numeric(12,3),
    capacitance_value_checked_uf numeric(12,3),
    oil_level character varying(50),
    leakage_observed boolean,
    physical_damage boolean,
    fuse_condition character varying(50),
    harmonic_distortion_percent_thd numeric(6,2),
    pf_improvement_observed boolean,
    fault_history text,
    gis_feature_id character varying(100),
    drone_image_captured boolean,
    geo_tagged_photograph boolean,
    rfid_qr_tag character varying(50),
    asset_digitized_in_gis boolean,
    health_index_percent numeric(6,2),
    remote_monitoring_available boolean,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint
);


--
-- Name: shunt_capacitor_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.shunt_capacitor ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.shunt_capacitor_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_approval_audit_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_approval_audit_log (
    id bigint NOT NULL,
    action character varying(30) NOT NULL,
    remarks text,
    created_at timestamp with time zone NOT NULL,
    actor_id integer,
    from_level_id integer,
    to_level_id integer,
    submission_id bigint NOT NULL
);


--
-- Name: site_approval_audit_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_approval_audit_log ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_approval_audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_approval_request; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_approval_request (
    id bigint NOT NULL,
    status character varying(20) NOT NULL,
    remarks text,
    acted_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    assigned_to_id integer NOT NULL,
    hierarchy_level_id integer,
    submission_id bigint NOT NULL
);


--
-- Name: site_approval_request_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_approval_request ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_approval_request_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_approval_submission; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_approval_submission (
    id bigint NOT NULL,
    status character varying(20) NOT NULL,
    approval_count integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    current_role_id bigint,
    site_id bigint NOT NULL,
    submitted_by_id integer NOT NULL
);


--
-- Name: site_approval_submission_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_approval_submission ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_approval_submission_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_connections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_connections (
    id bigint NOT NULL,
    connection_type character varying(50) NOT NULL,
    voltage_level character varying(50) NOT NULL,
    connection_line_type character varying(50) NOT NULL,
    connection_status character varying(50) NOT NULL,
    remarks text,
    "isDelete" boolean NOT NULL,
    created_by character varying(100),
    created_at timestamp with time zone NOT NULL,
    updated_by character varying(100),
    updated_at timestamp with time zone NOT NULL,
    deleted_by character varying(100),
    deleted_at timestamp with time zone,
    from_site_id bigint NOT NULL,
    to_site_id bigint NOT NULL,
    continues_connection_id bigint,
    CONSTRAINT chk_site_connections_different_sites CHECK ((NOT (from_site_id = to_site_id)))
);


--
-- Name: site_connections_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_connections ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_connections_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_images; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_images (
    id bigint NOT NULL,
    image_name character varying(255) NOT NULL,
    image_file character varying(100) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    site_id bigint NOT NULL
);


--
-- Name: site_images_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_images ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_images_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_log_changes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_log_changes (
    id bigint NOT NULL,
    field_name character varying(30) NOT NULL,
    old_value text,
    new_value text,
    old_display text,
    new_display text,
    log_id bigint NOT NULL
);


--
-- Name: site_log_changes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_log_changes ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_log_changes_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_logs (
    id bigint NOT NULL,
    changed_by_username character varying(150),
    changed_by_name character varying(255),
    reason text,
    source character varying(20) NOT NULL,
    changed_field_count smallint NOT NULL,
    changed_at timestamp with time zone NOT NULL,
    changed_by_id integer,
    site_id bigint NOT NULL,
    CONSTRAINT site_logs_changed_field_count_check CHECK ((changed_field_count >= 0))
);


--
-- Name: site_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_logs ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_logs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_review_comments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_review_comments (
    id bigint NOT NULL,
    comment text NOT NULL,
    is_resolved boolean NOT NULL,
    resolution_comment text,
    resolved_at timestamp with time zone,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    raised_by_id integer NOT NULL,
    resolved_by_id integer,
    site_id bigint NOT NULL
);


--
-- Name: site_review_comments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_review_comments ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_review_comments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: site_videos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.site_videos (
    id bigint NOT NULL,
    video_name character varying(255) NOT NULL,
    video_file character varying(100) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    site_id bigint NOT NULL
);


--
-- Name: site_videos_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.site_videos ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.site_videos_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: sites; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sites (
    id bigint NOT NULL,
    latitude numeric(25,20),
    longitude numeric(25,20),
    landmark text,
    address text,
    "isDelete" boolean NOT NULL,
    created_by character varying(100),
    created_at timestamp with time zone NOT NULL,
    updated_by character varying(100),
    updated_at timestamp with time zone NOT NULL,
    deleted_by character varying(100),
    deleted_at timestamp with time zone,
    remarks text,
    geom public.geometry(Point,4326),
    tiles_data jsonb NOT NULL,
    substation_id bigint,
    is_approved boolean,
    feeder_id bigint,
    feeder_code character varying(255),
    feeder_display_name character varying(255),
    feeder_name character varying(255),
    substation_code character varying(255),
    substation_display_name character varying(255),
    substation_name character varying(255),
    data_source character varying(50),
    line_id bigint,
    line_code character varying(255),
    line_display_name character varying(255),
    line_name character varying(255),
    dtc_id bigint,
    dtc_code character varying(255),
    dtc_display_name character varying(255),
    dtc_name character varying(255),
    is_dummy boolean NOT NULL,
    is_dtc_code_update boolean DEFAULT false NOT NULL
);


--
-- Name: sites_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sites ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.sites_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: solar_plant; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.solar_plant (
    id bigint NOT NULL,
    plant_name text,
    plant_type text,
    ownership text,
    installed_capacity_mw text,
    commissioning_date text,
    elevation_m text,
    grid_connectivity_voltage text,
    substation_name text,
    utility_name text,
    power_purchase_agreement_ppa_no text,
    ppa_tariff_rs_kwh text,
    developer_epc_contractor text,
    o_m_contractor text,
    warranty_expiry text,
    expected_life_years text,
    plant_status text,
    module_id text,
    make_manufacturer text,
    model_no text,
    technology_type text,
    capacity_per_module_wp text,
    efficiency text,
    tilt_angle_deg text,
    azimuth_deg text,
    installation_date text,
    no_of_modules text,
    mounting_structure_type text,
    cleaning_mechanism text,
    warranty_years text,
    inverter_id text,
    type text,
    make_model text,
    capacity_kw text,
    input_voltage_range_v text,
    output_voltage_v text,
    associated_array_string text,
    cooling_type text,
    communication text,
    box_id text,
    no_of_inputs_outputs text,
    fuse_rating_a text,
    spd_rating text,
    associated_inverter text,
    rating_mva_kva text,
    voltage_ratio text,
    impedance text,
    oil_type text,
    associated_feeder text,
    maintenance_history text,
    cable_id text,
    cable_type text,
    from_to_location text,
    laying_type text,
    data_logger_id text,
    communication_type text,
    weather_station_id text,
    parameters_measured text,
    integration_status text,
    lighting_system text,
    security_cctv text,
    fire_fighting_system text,
    drainage_system text,
    roads_fencing text,
    dc_capacity_mwp text,
    ac_capacity_mwac text,
    average_daily_generation_kwh text,
    capacity_utilization_factor_cuf text,
    performance_ratio_pr text,
    downtime_hrs_month text,
    energy_exported_to_grid text,
    auxiliary_consumption text,
    maintenance_type text,
    last_maintenance_date text,
    next_due_date text,
    spare_parts_used text,
    technician_name_team text,
    remarks text,
    asset_id bigint,
    site_id bigint,
    connectivity_bus text,
    distance_to_substation_km text,
    earthing_provided text,
    gat_survey_no text,
    gis_feature_id text,
    image_reference text,
    inverter_capacity text,
    land_area text,
    land_ownership text,
    location text,
    plant_code text,
    plant_in_charge text,
    plant_structure text
);


--
-- Name: solar_plant_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.solar_plant ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.solar_plant_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: sub_divisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sub_divisions (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    circle_id bigint,
    created_by integer,
    deleted_by integer,
    division_id bigint,
    region_id bigint,
    updated_by integer,
    zone_id bigint,
    display_name character varying(255) NOT NULL,
    bu_code character varying(255) NOT NULL
);


--
-- Name: sub_division_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sub_divisions ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.sub_division_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: sub_division_reminder_emails; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sub_division_reminder_emails (
    id bigint NOT NULL,
    scheduled_date date NOT NULL,
    recipient_emails text NOT NULL,
    cc_emails text NOT NULL,
    sender_email character varying(254) NOT NULL,
    subject character varying(255) NOT NULL,
    delivery_status character varying(10) NOT NULL,
    error_message text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    sent_by_id integer,
    sub_division_id bigint NOT NULL
);


--
-- Name: sub_division_reminder_emails_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sub_division_reminder_emails ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.sub_division_reminder_emails_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: sub_division_schedule_survey_emails; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sub_division_schedule_survey_emails (
    id bigint NOT NULL,
    scheduled_date date NOT NULL,
    recipient_emails text NOT NULL,
    is_reschedule boolean NOT NULL,
    previous_scheduled_date date,
    reschedule_reason text NOT NULL,
    sender_email character varying(254) NOT NULL,
    subject character varying(255) NOT NULL,
    delivery_status character varying(10) NOT NULL,
    error_message text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    sent_by_id integer,
    sub_division_id bigint NOT NULL,
    cc_emails text NOT NULL
);


--
-- Name: sub_division_schedule_survey_emails_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sub_division_schedule_survey_emails ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.sub_division_schedule_survey_emails_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: sub_division_survey_readiness; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sub_division_survey_readiness (
    id bigint NOT NULL,
    marked_ready_at timestamp with time zone NOT NULL,
    marked_ready_by_id integer,
    sub_division_id bigint NOT NULL
);


--
-- Name: sub_division_survey_readiness_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sub_division_survey_readiness ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.sub_division_survey_readiness_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: sub_stations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sub_stations (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    voltage_level character varying(50),
    capacity_mva character varying(20),
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    circle_id bigint,
    created_by integer,
    deleted_by integer,
    division_id bigint,
    region_id bigint,
    sub_division_id bigint,
    updated_by integer,
    zone_id bigint,
    display_name character varying(255) NOT NULL,
    breaker_type character varying(100),
    cable_trenches boolean,
    capacitor_bank numeric(8,3),
    commissioning_date date,
    communication_tower_type character varying(100),
    compound_wall boolean,
    condition_rating character varying(100),
    connectivity_level character varying(100),
    control_panel_type character varying(150),
    control_room_status character varying(150),
    criticality_level character varying(20),
    district character varying(100),
    earthing_system text,
    elevation numeric(12,3),
    fencing boolean,
    fire_protection boolean,
    gis_feature_id character varying(100),
    incoming_feeders_count integer,
    last_inspection_date date,
    last_majar_repair_date date,
    maintenance_contractor character varying(150),
    maximum_demand numeric(12,3),
    metering_arrangement character varying(150),
    mounting_type character varying(100),
    nearest_pole_number character varying(100),
    no_of_bays integer,
    no_of_power_transformers integer,
    operating_section_office character varying(150),
    outgoing_feeders_count integer,
    owner character varying(50),
    physical_status character varying(50),
    plinth_type character varying(100),
    protection_scheme text,
    road_access_type character varying(150),
    scheme_code character varying(100),
    scheme_name character varying(100),
    security_room boolean,
    solar_wind_gas_capacity numeric(12,3),
    solar_wind_gas_commission_date date,
    source character varying(200),
    space_available_for_additional_bay boolean,
    space_for_additional_transformer boolean,
    spare_outgoing_feeders integer,
    street_lighting boolean,
    substation_incharge character varying(150),
    surveyor_remarks text,
    switchgear_type character varying(100),
    switching_station boolean,
    taluka character varying(100),
    topology_type character varying(50),
    total_area numeric(12,3),
    total_outgoing_bays_used integer,
    transformer_capacity numeric(12,3),
    transformer_ratings character varying(255),
    village_census_code character varying(100),
    village_name character varying(150),
    voltage_primary_kv numeric(8,3),
    voltage_secondary_kv numeric(8,3),
    water_supply_type character varying(100),
    attribute_excel_received boolean NOT NULL,
    ready_for_review boolean NOT NULL,
    ready_for_review_at timestamp with time zone,
    ready_for_review_by integer,
    is_verified boolean NOT NULL,
    verified_at timestamp with time zone,
    verified_by integer,
    verification_comments text,
    drone_image character varying(500),
    incoming_feeder_codes text,
    incoming_feeder_names text,
    location_details text,
    outgoing_feeder_codes text,
    substation_image character varying(500),
    substation_subtype character varying(100)
);


--
-- Name: sub_station_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.sub_stations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.sub_station_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_lineman_unavailable_emails; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_lineman_unavailable_emails (
    id bigint NOT NULL,
    recipient_emails text NOT NULL,
    cc_emails text NOT NULL,
    sender_email character varying(254) NOT NULL,
    subject character varying(255) NOT NULL,
    delivery_status character varying(10) NOT NULL,
    error_message text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    sent_by_id integer,
    sub_division_id bigint,
    sub_station_id bigint NOT NULL
);


--
-- Name: substation_lineman_unavailable_emails_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_lineman_unavailable_emails ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_lineman_unavailable_emails_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_linemen; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_linemen (
    id bigint NOT NULL,
    name character varying(150) NOT NULL,
    phone_number character varying(20) NOT NULL,
    created_at timestamp with time zone NOT NULL,
    is_delete boolean NOT NULL,
    deleted_at timestamp with time zone,
    created_by_id integer,
    deleted_by_id integer,
    sub_station_id bigint NOT NULL
);


--
-- Name: substation_linemen_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_linemen ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_linemen_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_lines (
    id bigint NOT NULL,
    name character varying(255) NOT NULL,
    code character varying(255) NOT NULL,
    display_name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    created_by integer,
    updated_by integer,
    deleted_at timestamp with time zone,
    deleted_by integer,
    is_delete integer NOT NULL,
    scheme_name character varying(100),
    scheme_code character varying(100),
    conductor_category character varying(150),
    feeder_type character varying(150),
    town_code character varying(100),
    feeder_layout_route_type character varying(150),
    voltage_kv character varying(50),
    conductor_type character varying(150),
    conductor_material character varying(150),
    conductor_size character varying(150),
    current_carrying_capacity numeric(12,3),
    max_current_recorded numeric(12,3),
    number_of_taps integer,
    source_incomer_outgoing character varying(150),
    source_outgoing character varying(150),
    material_of_conductor character varying(150),
    percentage_vr numeric(12,3),
    feeder_total_connected_load_kw numeric(12,3),
    feeder_feeding_type character varying(150),
    phase character varying(50),
    number_of_conductors smallint,
    numer_of_circuits character varying(100),
    number_of_phase character varying(50),
    flag character varying(100),
    neutral_conductor boolean,
    size_of_neutral_conductor character varying(150),
    cut_point_distance numeric(12,3),
    joints boolean,
    ground_clearance character varying(150),
    conductor_spacing character varying(150),
    guarded_line_details character varying(150),
    type_of_support character varying(150),
    configuration character varying(150),
    length_of_conductor numeric(12,3),
    surveyor_remarks text,
    number_of_connections_consumers integer,
    teeoff boolean,
    cutpoint boolean,
    insulator character varying(150),
    cross_arms character varying(150),
    number_of_insulators integer,
    substation_name character varying(150),
    feeder_category character varying(150),
    feeder_length numeric(12,3),
    ownership character varying(100),
    source_breaker_id character varying(150),
    feeder_breaker_make_type character varying(150),
    rated_current character varying(100),
    fault_level character varying(100),
    load_at_peak_hours character varying(100),
    power_factor numeric(12,3),
    no_of_distribution_transformers_dtcs integer,
    total_connected_load character varying(100),
    feeder_current_carrying_capacity character varying(100),
    neutral_earthing character varying(150),
    feeder_route_start_point character varying(150),
    feeder_route_end_point character varying(150),
    cable_type_for_ug character varying(150),
    pole_type character varying(150),
    average_pole_span character varying(100),
    total_poles integer,
    intermediate_supports text,
    line_crossings text,
    feeder_protection_relay character varying(150),
    auto_recloser_installed boolean,
    sectionalizers_rmus text,
    load_break_switches character varying(150),
    isolators character varying(150),
    surge_arrestors boolean,
    feeder_pillar_junction_boxes character varying(150),
    scada_enabled boolean,
    feeder_automation_device character varying(150),
    o_and_m_section_office character varying(150),
    feeder_in_charge character varying(150),
    date_of_last_maintenance date,
    feeder_load_factor numeric(12,3),
    no_of_interruptions_per_month integer,
    average_outage_duration numeric(12,3),
    loss_estimation_technical character varying(150),
    gis_feature_id character varying(100),
    feeder_trace_polyline text,
    dgps_verified boolean,
    linked_consumers_count_ht integer,
    linked_consumers_count_lt integer,
    network_topology character varying(150),
    drone_imagery_captured text,
    feeder_single_line_diagram_sld character varying(150),
    last_thermography_test text,
    safety_audit_status text,
    pole_numbering_completed boolean,
    cable_route_marker_installed boolean,
    remarks text,
    region_id bigint,
    zone_id bigint,
    circle_id bigint,
    division_id bigint,
    sub_division_id bigint,
    sub_station_id bigint NOT NULL
);


--
-- Name: substation_lines_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_lines ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_lines_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_sld_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_sld_documents (
    id bigint NOT NULL,
    sld_type character varying(20) NOT NULL,
    file character varying(100) NOT NULL,
    original_file_name character varying(255) NOT NULL,
    content_type character varying(100),
    file_size bigint,
    created_at timestamp with time zone NOT NULL,
    is_delete boolean NOT NULL,
    deleted_at timestamp with time zone,
    deleted_by_id integer,
    sub_station_id bigint NOT NULL,
    uploaded_by_id integer,
    CONSTRAINT substation_sld_documents_file_size_check CHECK ((file_size >= 0))
);


--
-- Name: substation_sld_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_sld_documents ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_sld_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_survey_completed; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_survey_completed (
    id bigint NOT NULL,
    marked_at timestamp with time zone NOT NULL,
    marked_by_id integer,
    sub_station_id bigint NOT NULL
);


--
-- Name: substation_survey_completed_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_survey_completed ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_survey_completed_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_survey_data_collected; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_survey_data_collected (
    id bigint NOT NULL,
    marked_at timestamp with time zone NOT NULL,
    marked_by_id integer,
    sub_station_id bigint NOT NULL
);


--
-- Name: substation_survey_data_collected_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_survey_data_collected ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_survey_data_collected_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_survey_notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_survey_notifications (
    id bigint NOT NULL,
    recipient_emails text NOT NULL,
    error_message text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    initiated_by_id integer
);


--
-- Name: substation_survey_notifications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_survey_notifications ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_survey_notifications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_survey_notifications_sub_stations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_survey_notifications_sub_stations (
    id bigint NOT NULL,
    substationsurveynotification_id bigint NOT NULL,
    substation_id bigint NOT NULL
);


--
-- Name: substation_survey_notifications_sub_stations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_survey_notifications_sub_stations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_survey_notifications_sub_stations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substation_survey_readiness; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substation_survey_readiness (
    id bigint NOT NULL,
    marked_ready_at timestamp with time zone NOT NULL,
    marked_ready_by_id integer,
    sub_station_id bigint NOT NULL
);


--
-- Name: substation_survey_readiness_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substation_survey_readiness ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substation_survey_readiness_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: substations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.substations (
    id bigint NOT NULL,
    region_name character varying(100),
    zone_name character varying(100),
    circle_name character varying(100),
    division_name character varying(100),
    sub_division_name character varying(100),
    sub_station_name character varying(100),
    feeder_name character varying(100),
    region_code character varying(100),
    zone_code character varying(100),
    circle_code character varying(100),
    division_code character varying(100),
    sub_division_code character varying(100),
    sub_station_code character varying(100),
    feeder_code character varying(100),
    region_display_name character varying(100),
    zone_display_name character varying(100),
    circle_display_name character varying(100),
    division_display_name character varying(100),
    sub_division_display_name character varying(100),
    sub_station_display_name character varying(100),
    feeder_display_name character varying(100),
    village_census_code character varying(100),
    village_name character varying(150),
    district character varying(100),
    taluka character varying(100),
    solar_wind_gas_commission_date date,
    solar_wind_gas_capacity numeric(12,3),
    owner character varying(50),
    transformer_capacity numeric(12,3),
    capacity_mva character varying(20),
    switching_station boolean,
    voltage_primary_kv numeric(8,3),
    voltage_secondary_kv numeric(8,3),
    no_of_bays integer,
    total_outgoing_bays_used integer,
    space_available_for_additional_bay boolean,
    incoming_feeders_count integer,
    outgoing_feeders_count integer,
    spare_outgoing_feeders integer,
    mounting_type character varying(100),
    scheme_code character varying(100),
    scheme_name character varying(100),
    switchgear_type character varying(100),
    source character varying(200),
    capacitor_bank numeric(8,3),
    physical_status character varying(50),
    commissioning_date date,
    no_of_power_transformers integer,
    space_for_additional_transformer boolean,
    communication_tower_type character varying(100),
    surveyor_remarks text,
    nearest_pole_number character varying(100),
    maximum_demand numeric(12,3),
    elevation numeric(12,3),
    transformer_ratings jsonb,
    breaker_type character varying(100),
    earthing_system text,
    metering_arrangement character varying(150),
    protection_scheme text,
    control_panel_type character varying(150),
    total_area numeric(12,3),
    compound_wall boolean,
    security_room boolean,
    control_room_status character varying(150),
    plinth_type character varying(100),
    cable_trenches boolean,
    fire_protection boolean,
    street_lighting boolean,
    water_supply_type character varying(100),
    road_access_type character varying(150),
    fencing boolean,
    operating_section_office character varying(150),
    substation_incharge character varying(150),
    maintenance_contractor character varying(150),
    last_inspection_date date,
    criticality_level character varying(20),
    gis_feature_id character varying(100),
    connectivity_level character varying(100),
    topology_type character varying(50),
    condition_rating character varying(100),
    last_majar_repair_date date,
    asset_id bigint,
    circle_id bigint,
    division_id bigint,
    feeder_id bigint,
    region_id bigint,
    site_id bigint,
    sub_division_id bigint,
    sub_station_id bigint,
    zone_id bigint,
    drone_image character varying(500),
    incoming_feeder_codes text,
    incoming_feeder_names text,
    location_details text,
    outgoing_feeder_codes text,
    substation_image character varying(500),
    substation_subtype character varying(100)
);


--
-- Name: substations_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.substations ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.substations_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: switch; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.switch (
    id bigint NOT NULL,
    nin character varying(100),
    latitude numeric(10,8),
    longitude numeric(11,8),
    feeder_name character varying(255),
    feeder_code character varying(100),
    scheme_name character varying(50),
    operation_type character varying(100),
    voltage numeric(6,2),
    category character varying(100),
    phase character varying(10),
    motorised boolean,
    normal_position character varying(50),
    serial_number character varying(100),
    rating_amps numeric(10,2),
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    sequence_number integer,
    substation_sequence_number integer,
    electric_trace_weight bigint,
    feeder_info text,
    gis_feature_id character varying(100),
    make character varying(100),
    normal_position_a character varying(50),
    normal_position_b character varying(50),
    normal_position_c character varying(50),
    normal_position_r character varying(50),
    normal_position_y character varying(50),
    surveyor_remarks text
);


--
-- Name: switch_gear; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.switch_gear (
    id bigint NOT NULL,
    nin character varying(100),
    feeder_name character varying(255),
    feeder_code character varying(100),
    scheme_name character varying(100),
    installed_location_details text,
    voltage_kv numeric(10,2),
    phase character varying(10),
    higher_system_voltage character varying(100),
    rating_amps numeric(10,2),
    bus_coupler_available boolean,
    motorised boolean,
    make character varying(255),
    insulation_type character varying(100),
    tripping_system character varying(20),
    battery_condition character varying(50),
    serial_number character varying(100),
    ct_ratio character varying(100),
    potential_transformer_ratio character varying(100),
    symmetrical_breaking_current character varying(100),
    normal_current_rating character varying(100),
    mechanism character varying(100),
    switch_gear_type character varying(100),
    normal_position character varying(50),
    year_of_dispatch_manufacturing smallint,
    date_of_commissioning date,
    tn_number character varying(100),
    control_relay_panel boolean,
    no_of_relays integer,
    energy_meter character varying(50),
    rtu boolean,
    mft_multi_function_transducer boolean,
    surveyor_remarks text,
    location_type character varying(255),
    associated_equipment character varying(255),
    equipment_function character varying(100),
    model_type_no character varying(100),
    rated_frequency character varying(100),
    rated_short_circuit_breaking_capacity character varying(100),
    rated_short_circuit_making_capacity character varying(100),
    rated_short_time_withstand_current character varying(100),
    insulation_level character varying(100),
    control_supply_voltage character varying(100),
    closing_coil_voltage character varying(100),
    trip_coil_voltage character varying(100),
    operating_mechanism character varying(100),
    type_of_enclosure character varying(100),
    degree_of_protection character varying(100),
    protection_type character varying(255),
    relay_make character varying(255),
    relay_type character varying(100),
    pt_ratio character varying(100),
    indication_lamps character varying(255),
    remote_operation character varying(100),
    trip_circuit_supervision character varying(100),
    interlocking_type character varying(100),
    panel_type character varying(100),
    no_of_panels_modules integer,
    breaker_condition character varying(100),
    enclosure_condition character varying(100),
    cable_entry_type character varying(100),
    cable_termination character varying(100),
    cable_size character varying(100),
    earthing_provided boolean,
    earthing_resistance numeric(10,3),
    mounting_type character varying(100),
    operating_handle_condition character varying(100),
    panel_numbering character varying(100),
    door_interlock character varying(100),
    last_maintenance_date date,
    last_contact_resistance_test character varying(255),
    insulation_resistance_ir_value character varying(100),
    breaker_operation_count integer,
    trip_timing_test character varying(255),
    closing_timing_test character varying(255),
    operating_cycle_test_done boolean,
    thermography_done boolean,
    observed_hot_spots boolean,
    gis_feature_id character varying(100),
    switchgear_location character varying(100),
    drone_imagery_captured character varying(20),
    qr_rfid_tag character varying(50),
    digital_sld_reference character varying(50),
    scada_integration boolean,
    communication_protocol character varying(100),
    asset_health_index numeric(5,2),
    relay_settings_sheet character varying(50),
    manufacturer_drawing character varying(50),
    safety_audit_status character varying(50),
    warranty_status character varying(50),
    spare_parts_availability character varying(50),
    annual_maintenance_contract boolean,
    asset_id bigint,
    feeder_id_1 bigint,
    feeder_id_2 bigint,
    site_id bigint,
    alarms_connected text,
    ambient_temp_limit text,
    anti_pumping_device text,
    auto_reclosing_feature text,
    closing_coil text,
    closing_time text,
    commissioning_report text,
    contact_resistance_per_phase text,
    earth_switch_provided text,
    electric_trace_weight bigint,
    enclosure_type text,
    feeder_in_charge text,
    feeder_info text,
    feeder_load_factor text,
    feeder_total_connected_load_k_w text,
    height_from_base text,
    hotspot_found text,
    illumination_inside_panel text,
    image_reference text,
    insulation_resistance text,
    inter_trip_function text,
    interlocking_provided text,
    last_thermography_test text,
    linked_dtc_list text,
    lubrication_done text,
    maintenance_record text,
    manual_operation_provision text,
    manufacturer_test_certificate text,
    mechanical_counter text,
    mechanical_endurance_rating text,
    three_d_drone_image_captured text,
    nameplate_photo text,
    noise_level text,
    normal_position_a character varying(50),
    normal_position_b character varying(50),
    normal_position_c character varying(50),
    normal_position_r character varying(50),
    normal_position_y character varying(50),
    number_of_fault_trippings text,
    number_of_operations_total text,
    o_and_m_manual text,
    o_and_m_section_office text,
    opening_time text,
    operating_duty text,
    panel_colour_code text,
    panel_number text,
    pole_type text,
    power_factor text,
    protection_class text,
    relay_test_reports text,
    remote_control text,
    rfid_qr_tag text,
    safety_clearance text,
    sf6_gas_pressure_if_applicable text,
    shunt_trip_coil text,
    space_heater text,
    spare_trip_coil_available text,
    thermography_test_done text,
    total_break_time text,
    trip_logic text,
    vacuum_integrity_if_vcb text
);


--
-- Name: switch_gear_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.switch_gear ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.switch_gear_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: switch_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.switch ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.switch_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_auth_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_auth_events (
    id bigint NOT NULL,
    event_type character varying(10) NOT NULL,
    ip_address inet,
    created_at timestamp with time zone NOT NULL,
    user_id integer NOT NULL
);


--
-- Name: user_auth_events_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.user_auth_events ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.user_auth_events_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: user_role_master_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.user_role_master_assignments (
    id bigint NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    scope_level_id integer NOT NULL,
    user_id integer NOT NULL,
    region_id bigint,
    zone_id bigint,
    circle_id bigint,
    division_id bigint,
    sub_division_id bigint,
    sub_station_id bigint,
    feeder_id bigint,
    is_delete boolean DEFAULT false NOT NULL,
    created_by character varying(100),
    updated_by character varying(100),
    CONSTRAINT chk_hierarchy_required_by_scope CHECK ((((scope_level_id = 1) AND (region_id IS NOT NULL) AND (zone_id IS NULL) AND (circle_id IS NULL) AND (division_id IS NULL) AND (sub_division_id IS NULL) AND (sub_station_id IS NULL) AND (feeder_id IS NULL)) OR ((scope_level_id = 2) AND (region_id IS NOT NULL) AND (zone_id IS NOT NULL) AND (circle_id IS NULL) AND (division_id IS NULL) AND (sub_division_id IS NULL) AND (sub_station_id IS NULL) AND (feeder_id IS NULL)) OR ((scope_level_id = 3) AND (region_id IS NOT NULL) AND (zone_id IS NOT NULL) AND (circle_id IS NOT NULL) AND (division_id IS NULL) AND (sub_division_id IS NULL) AND (sub_station_id IS NULL) AND (feeder_id IS NULL)) OR ((scope_level_id = 4) AND (region_id IS NOT NULL) AND (zone_id IS NOT NULL) AND (circle_id IS NOT NULL) AND (division_id IS NOT NULL) AND (sub_division_id IS NULL) AND (sub_station_id IS NULL) AND (feeder_id IS NULL)) OR ((scope_level_id = 5) AND (region_id IS NOT NULL) AND (zone_id IS NOT NULL) AND (circle_id IS NOT NULL) AND (division_id IS NOT NULL) AND (sub_division_id IS NOT NULL) AND (sub_station_id IS NULL) AND (feeder_id IS NULL)) OR ((scope_level_id = 6) AND (region_id IS NOT NULL) AND (zone_id IS NOT NULL) AND (circle_id IS NOT NULL) AND (division_id IS NOT NULL) AND (sub_division_id IS NOT NULL) AND (sub_station_id IS NOT NULL) AND (feeder_id IS NULL)) OR ((scope_level_id = 7) AND (region_id IS NOT NULL) AND (zone_id IS NOT NULL) AND (circle_id IS NOT NULL) AND (division_id IS NOT NULL) AND (sub_division_id IS NOT NULL) AND (sub_station_id IS NOT NULL) AND (feeder_id IS NOT NULL))))
);


--
-- Name: user_hierarchy_assignment_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.user_role_master_assignments ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.user_hierarchy_assignment_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: zones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.zones (
    id bigint NOT NULL,
    code character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    is_active boolean NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    deleted_at timestamp with time zone,
    is_delete integer NOT NULL,
    created_by integer,
    deleted_by integer,
    region_id bigint,
    updated_by integer,
    display_name character varying(255) NOT NULL
);


--
-- Name: zone_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.zones ALTER COLUMN id ADD GENERATED BY DEFAULT AS IDENTITY (
    SEQUENCE NAME public.zone_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: access_scope_levels access_scope_levels_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.access_scope_levels
    ADD CONSTRAINT access_scope_levels_pkey PRIMARY KEY (id);


--
-- Name: asset_connections asset_connections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_connections
    ADD CONSTRAINT asset_connections_pkey PRIMARY KEY (id);


--
-- Name: asset_log_changes asset_log_changes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_log_changes
    ADD CONSTRAINT asset_log_changes_pkey PRIMARY KEY (id);


--
-- Name: asset_logs asset_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_logs
    ADD CONSTRAINT asset_logs_pkey PRIMARY KEY (id);


--
-- Name: asset_type asset_type_asset_type_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_type
    ADD CONSTRAINT asset_type_asset_type_code_key UNIQUE (asset_type_code);


--
-- Name: asset_type asset_type_asset_type_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_type
    ADD CONSTRAINT asset_type_asset_type_name_key UNIQUE (asset_type_name);


--
-- Name: asset_type asset_type_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_type
    ADD CONSTRAINT asset_type_pkey PRIMARY KEY (id);


--
-- Name: assets assets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT assets_pkey PRIMARY KEY (id);


--
-- Name: auth_group auth_group_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_name_key UNIQUE (name);


--
-- Name: auth_group_permissions auth_group_permissions_group_id_permission_id_0cd325b0_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_permission_id_0cd325b0_uniq UNIQUE (group_id, permission_id);


--
-- Name: auth_group_permissions auth_group_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_pkey PRIMARY KEY (id);


--
-- Name: auth_group auth_group_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_pkey PRIMARY KEY (id);


--
-- Name: auth_permission auth_permission_content_type_id_codename_01ab375a_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_codename_01ab375a_uniq UNIQUE (content_type_id, codename);


--
-- Name: auth_permission auth_permission_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_pkey PRIMARY KEY (id);


--
-- Name: auth_user_groups auth_user_groups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_pkey PRIMARY KEY (id);


--
-- Name: auth_user_groups auth_user_groups_user_id_group_id_94350c0c_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_user_id_group_id_94350c0c_uniq UNIQUE (user_id, group_id);


--
-- Name: auth_user auth_user_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user
    ADD CONSTRAINT auth_user_pkey PRIMARY KEY (id);


--
-- Name: auth_user_user_permissions auth_user_user_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_pkey PRIMARY KEY (id);


--
-- Name: auth_user_user_permissions auth_user_user_permissions_user_id_permission_id_14a6b632_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_user_id_permission_id_14a6b632_uniq UNIQUE (user_id, permission_id);


--
-- Name: auth_user auth_user_username_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user
    ADD CONSTRAINT auth_user_username_key UNIQUE (username);


--
-- Name: authtoken_token authtoken_token_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.authtoken_token
    ADD CONSTRAINT authtoken_token_pkey PRIMARY KEY (key);


--
-- Name: authtoken_token authtoken_token_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.authtoken_token
    ADD CONSTRAINT authtoken_token_user_id_key UNIQUE (user_id);


--
-- Name: busbar busbar_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.busbar
    ADD CONSTRAINT busbar_pkey PRIMARY KEY (id);


--
-- Name: cable_joint cable_joint_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable_joint
    ADD CONSTRAINT cable_joint_pkey PRIMARY KEY (id);


--
-- Name: cable cable_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable
    ADD CONSTRAINT cable_pkey PRIMARY KEY (id);


--
-- Name: capacitor_bank capacitor_bank_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.capacitor_bank
    ADD CONSTRAINT capacitor_bank_pkey PRIMARY KEY (id);


--
-- Name: circles circle_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circles
    ADD CONSTRAINT circle_pkey PRIMARY KEY (id);


--
-- Name: circuit_breaker circuit_breaker_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circuit_breaker
    ADD CONSTRAINT circuit_breaker_pkey PRIMARY KEY (id);


--
-- Name: connection_logs connection_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_pkey PRIMARY KEY (id);


--
-- Name: current_transformer current_transformer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.current_transformer
    ADD CONSTRAINT current_transformer_pkey PRIMARY KEY (id);


--
-- Name: dashboard_snapshots dashboard_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dashboard_snapshots
    ADD CONSTRAINT dashboard_snapshots_pkey PRIMARY KEY (id);


--
-- Name: dashboard_snapshots dashboard_snapshots_snapshot_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dashboard_snapshots
    ADD CONSTRAINT dashboard_snapshots_snapshot_key_key UNIQUE (snapshot_key);


--
-- Name: device_tokens device_tokens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.device_tokens
    ADD CONSTRAINT device_tokens_pkey PRIMARY KEY (id);


--
-- Name: device_tokens device_tokens_token_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.device_tokens
    ADD CONSTRAINT device_tokens_token_key UNIQUE (token);


--
-- Name: distribution_box distribution_box_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_box
    ADD CONSTRAINT distribution_box_pkey PRIMARY KEY (id);


--
-- Name: distribution_transformer_master distribution_transformer_master_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transformer_master_pkey PRIMARY KEY (id);


--
-- Name: distribution_transformer distribution_transformer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer
    ADD CONSTRAINT distribution_transformer_pkey PRIMARY KEY (id);


--
-- Name: district_police_verification_documents district_police_verification_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.district_police_verification_documents
    ADD CONSTRAINT district_police_verification_documents_pkey PRIMARY KEY (id);


--
-- Name: divisions division_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.divisions
    ADD CONSTRAINT division_pkey PRIMARY KEY (id);


--
-- Name: django_admin_log django_admin_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_admin_log
    ADD CONSTRAINT django_admin_log_pkey PRIMARY KEY (id);


--
-- Name: django_content_type django_content_type_app_label_model_76bd3d3b_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_app_label_model_76bd3d3b_uniq UNIQUE (app_label, model);


--
-- Name: django_content_type django_content_type_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_pkey PRIMARY KEY (id);


--
-- Name: django_migrations django_migrations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_migrations
    ADD CONSTRAINT django_migrations_pkey PRIMARY KEY (id);


--
-- Name: django_session django_session_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_session
    ADD CONSTRAINT django_session_pkey PRIMARY KEY (session_key);


--
-- Name: dtc_meter_photo_records dtc_meter_photo_records_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dtc_meter_photo_records
    ADD CONSTRAINT dtc_meter_photo_records_pkey PRIMARY KEY (id);


--
-- Name: dtc_meter_photos dtc_meter_photos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dtc_meter_photos
    ADD CONSTRAINT dtc_meter_photos_pkey PRIMARY KEY (id);


--
-- Name: earth_switch earth_switch_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.earth_switch
    ADD CONSTRAINT earth_switch_pkey PRIMARY KEY (id);


--
-- Name: feeder_inspection_notifications_recipients feeder_inspection_notifi_feederinspectionnotifica_9c608e06_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications_recipients
    ADD CONSTRAINT feeder_inspection_notifi_feederinspectionnotifica_9c608e06_uniq UNIQUE (feederinspectionnotification_id, user_id);


--
-- Name: feeder_inspection_notifications feeder_inspection_notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications
    ADD CONSTRAINT feeder_inspection_notifications_pkey PRIMARY KEY (id);


--
-- Name: feeder_inspection_notifications_recipients feeder_inspection_notifications_recipients_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications_recipients
    ADD CONSTRAINT feeder_inspection_notifications_recipients_pkey PRIMARY KEY (id);


--
-- Name: feeder_pillar feeder_pillar_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_pillar
    ADD CONSTRAINT feeder_pillar_pkey PRIMARY KEY (id);


--
-- Name: feeders feeder_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_pkey PRIMARY KEY (id);


--
-- Name: fuse fuse_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fuse
    ADD CONSTRAINT fuse_pkey PRIMARY KEY (id);


--
-- Name: incoming_feeder incoming_feeder_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incoming_feeder
    ADD CONSTRAINT incoming_feeder_pkey PRIMARY KEY (id);


--
-- Name: lightning_arrestor lightning_arrestor_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lightning_arrestor
    ADD CONSTRAINT lightning_arrestor_pkey PRIMARY KEY (id);


--
-- Name: line_feeder line_feeder_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_feeder
    ADD CONSTRAINT line_feeder_pkey PRIMARY KEY (id);


--
-- Name: lines lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_pkey PRIMARY KEY (id);


--
-- Name: login_otps login_otps_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.login_otps
    ADD CONSTRAINT login_otps_pkey PRIMARY KEY (id);


--
-- Name: menu_actions menu_actions_menu_id_code_8abf7e0f_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menu_actions
    ADD CONSTRAINT menu_actions_menu_id_code_8abf7e0f_uniq UNIQUE (menu_id, code);


--
-- Name: menu_actions menu_actions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menu_actions
    ADD CONSTRAINT menu_actions_pkey PRIMARY KEY (id);


--
-- Name: menus menus_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menus
    ADD CONSTRAINT menus_code_key UNIQUE (code);


--
-- Name: menus menus_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menus
    ADD CONSTRAINT menus_pkey PRIMARY KEY (id);


--
-- Name: meter meter_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.meter
    ADD CONSTRAINT meter_pkey PRIMARY KEY (id);


--
-- Name: notifications notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_pkey PRIMARY KEY (id);


--
-- Name: override_cable override_cable_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_cable
    ADD CONSTRAINT override_cable_pkey PRIMARY KEY (id);


--
-- Name: override_feeder override_feeder_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_feeder
    ADD CONSTRAINT override_feeder_pkey PRIMARY KEY (id);


--
-- Name: override_line override_line_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_line
    ADD CONSTRAINT override_line_pkey PRIMARY KEY (id);


--
-- Name: override_substation_line override_substation_line_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_substation_line
    ADD CONSTRAINT override_substation_line_pkey PRIMARY KEY (id);


--
-- Name: platform_metrics platform_metrics_metric_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.platform_metrics
    ADD CONSTRAINT platform_metrics_metric_key_key UNIQUE (metric_key);


--
-- Name: platform_metrics platform_metrics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.platform_metrics
    ADD CONSTRAINT platform_metrics_pkey PRIMARY KEY (id);


--
-- Name: pole_asset pole_asset_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_asset
    ADD CONSTRAINT pole_asset_pkey PRIMARY KEY (id);


--
-- Name: pole_images_from_mobile pole_images_from_mobile_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_images_from_mobile
    ADD CONSTRAINT pole_images_from_mobile_pkey PRIMARY KEY (id);


--
-- Name: pole_mobile_images_urls pole_mobile_images_urls_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_mobile_images_urls
    ADD CONSTRAINT pole_mobile_images_urls_pkey PRIMARY KEY (id);


--
-- Name: pole_status pole_status_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_status
    ADD CONSTRAINT pole_status_name_key UNIQUE (name);


--
-- Name: pole_status pole_status_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_status
    ADD CONSTRAINT pole_status_pkey PRIMARY KEY (id);


--
-- Name: pole_type pole_type_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_type
    ADD CONSTRAINT pole_type_pkey PRIMARY KEY (id);


--
-- Name: pole_type pole_type_pole_type_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_type
    ADD CONSTRAINT pole_type_pole_type_key UNIQUE (pole_type);


--
-- Name: poles_apitoken poles_apitoken_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_apitoken
    ADD CONSTRAINT poles_apitoken_pkey PRIMARY KEY (id);


--
-- Name: poles_apitoken poles_apitoken_token_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_apitoken
    ADD CONSTRAINT poles_apitoken_token_key UNIQUE (token);


--
-- Name: poles_apitoken poles_apitoken_user_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_apitoken
    ADD CONSTRAINT poles_apitoken_user_id_key UNIQUE (user_id);


--
-- Name: poles_images poles_images_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_images
    ADD CONSTRAINT poles_images_pkey PRIMARY KEY (id);


--
-- Name: poles_pole poles_pole_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_pkey PRIMARY KEY (id);


--
-- Name: poles_pole poles_pole_pole_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_pole_id_key UNIQUE (pole_id);


--
-- Name: poles_polerelation poles_polerelation_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_polerelation
    ADD CONSTRAINT poles_polerelation_pkey PRIMARY KEY (id);


--
-- Name: police_verification_documents police_verification_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.police_verification_documents
    ADD CONSTRAINT police_verification_documents_pkey PRIMARY KEY (id);


--
-- Name: potential_transformer potential_transformer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.potential_transformer
    ADD CONSTRAINT potential_transformer_pkey PRIMARY KEY (id);


--
-- Name: power_transformer power_transformer_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.power_transformer
    ADD CONSTRAINT power_transformer_pkey PRIMARY KEY (id);


--
-- Name: power_transformer power_transformer_power_transformer_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.power_transformer
    ADD CONSTRAINT power_transformer_power_transformer_code_key UNIQUE (power_transformer_code);


--
-- Name: reactor reactor_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reactor
    ADD CONSTRAINT reactor_pkey PRIMARY KEY (id);


--
-- Name: regions region_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.regions
    ADD CONSTRAINT region_pkey PRIMARY KEY (id);


--
-- Name: rmu rmu_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rmu
    ADD CONSTRAINT rmu_pkey PRIMARY KEY (id);


--
-- Name: role_permissions role_permission_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permission_pkey PRIMARY KEY (id);


--
-- Name: role_permissions role_permissions_role_id_menu_action_id_d4ea6e87_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_role_id_menu_action_id_d4ea6e87_uniq UNIQUE (role_id, menu_action_id);


--
-- Name: role role_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_pkey PRIMARY KEY (id);


--
-- Name: role role_role_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_role_name_key UNIQUE (role_name);


--
-- Name: schedule_survey_emails schedule_survey_emails_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.schedule_survey_emails
    ADD CONSTRAINT schedule_survey_emails_pkey PRIMARY KEY (id);


--
-- Name: service_point service_point_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_point
    ADD CONSTRAINT service_point_pkey PRIMARY KEY (id);


--
-- Name: shunt_capacitor shunt_capacitor_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shunt_capacitor
    ADD CONSTRAINT shunt_capacitor_pkey PRIMARY KEY (id);


--
-- Name: site_approval_audit_log site_approval_audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_audit_log
    ADD CONSTRAINT site_approval_audit_log_pkey PRIMARY KEY (id);


--
-- Name: site_approval_request site_approval_request_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_request
    ADD CONSTRAINT site_approval_request_pkey PRIMARY KEY (id);


--
-- Name: site_approval_submission site_approval_submission_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_submission
    ADD CONSTRAINT site_approval_submission_pkey PRIMARY KEY (id);


--
-- Name: site_connections site_connections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_connections
    ADD CONSTRAINT site_connections_pkey PRIMARY KEY (id);


--
-- Name: site_images site_images_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_images
    ADD CONSTRAINT site_images_pkey PRIMARY KEY (id);


--
-- Name: site_log_changes site_log_changes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_log_changes
    ADD CONSTRAINT site_log_changes_pkey PRIMARY KEY (id);


--
-- Name: site_logs site_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_logs
    ADD CONSTRAINT site_logs_pkey PRIMARY KEY (id);


--
-- Name: site_review_comments site_review_comments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_review_comments
    ADD CONSTRAINT site_review_comments_pkey PRIMARY KEY (id);


--
-- Name: site_videos site_videos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_videos
    ADD CONSTRAINT site_videos_pkey PRIMARY KEY (id);


--
-- Name: sites sites_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sites
    ADD CONSTRAINT sites_pkey PRIMARY KEY (id);


--
-- Name: solar_plant solar_plant_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solar_plant
    ADD CONSTRAINT solar_plant_pkey PRIMARY KEY (id);


--
-- Name: sub_divisions sub_division_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_divisions
    ADD CONSTRAINT sub_division_pkey PRIMARY KEY (id);


--
-- Name: sub_division_reminder_emails sub_division_reminder_emails_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_reminder_emails
    ADD CONSTRAINT sub_division_reminder_emails_pkey PRIMARY KEY (id);


--
-- Name: sub_division_schedule_survey_emails sub_division_schedule_survey_emails_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_schedule_survey_emails
    ADD CONSTRAINT sub_division_schedule_survey_emails_pkey PRIMARY KEY (id);


--
-- Name: sub_division_survey_readiness sub_division_survey_readiness_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_survey_readiness
    ADD CONSTRAINT sub_division_survey_readiness_pkey PRIMARY KEY (id);


--
-- Name: sub_division_survey_readiness sub_division_survey_readiness_sub_division_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_survey_readiness
    ADD CONSTRAINT sub_division_survey_readiness_sub_division_id_key UNIQUE (sub_division_id);


--
-- Name: sub_stations sub_station_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_stations
    ADD CONSTRAINT sub_station_pkey PRIMARY KEY (id);


--
-- Name: substation_lineman_unavailable_emails substation_lineman_unavailable_emails_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lineman_unavailable_emails
    ADD CONSTRAINT substation_lineman_unavailable_emails_pkey PRIMARY KEY (id);


--
-- Name: substation_linemen substation_linemen_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_linemen
    ADD CONSTRAINT substation_linemen_pkey PRIMARY KEY (id);


--
-- Name: substation_lines substation_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_pkey PRIMARY KEY (id);


--
-- Name: substation_sld_documents substation_sld_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_sld_documents
    ADD CONSTRAINT substation_sld_documents_pkey PRIMARY KEY (id);


--
-- Name: substation_survey_completed substation_survey_completed_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_completed
    ADD CONSTRAINT substation_survey_completed_pkey PRIMARY KEY (id);


--
-- Name: substation_survey_completed substation_survey_completed_sub_station_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_completed
    ADD CONSTRAINT substation_survey_completed_sub_station_id_key UNIQUE (sub_station_id);


--
-- Name: substation_survey_data_collected substation_survey_data_collected_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_data_collected
    ADD CONSTRAINT substation_survey_data_collected_pkey PRIMARY KEY (id);


--
-- Name: substation_survey_data_collected substation_survey_data_collected_sub_station_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_data_collected
    ADD CONSTRAINT substation_survey_data_collected_sub_station_id_key UNIQUE (sub_station_id);


--
-- Name: substation_survey_notifications_sub_stations substation_survey_notifi_substationsurveynotifica_d8ad9deb_uniq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_notifications_sub_stations
    ADD CONSTRAINT substation_survey_notifi_substationsurveynotifica_d8ad9deb_uniq UNIQUE (substationsurveynotification_id, substation_id);


--
-- Name: substation_survey_notifications substation_survey_notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_notifications
    ADD CONSTRAINT substation_survey_notifications_pkey PRIMARY KEY (id);


--
-- Name: substation_survey_notifications_sub_stations substation_survey_notifications_sub_stations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_notifications_sub_stations
    ADD CONSTRAINT substation_survey_notifications_sub_stations_pkey PRIMARY KEY (id);


--
-- Name: substation_survey_readiness substation_survey_readiness_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_readiness
    ADD CONSTRAINT substation_survey_readiness_pkey PRIMARY KEY (id);


--
-- Name: substation_survey_readiness substation_survey_readiness_sub_station_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_readiness
    ADD CONSTRAINT substation_survey_readiness_sub_station_id_key UNIQUE (sub_station_id);


--
-- Name: substations substations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_pkey PRIMARY KEY (id);


--
-- Name: switch_gear switch_gear_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch_gear
    ADD CONSTRAINT switch_gear_pkey PRIMARY KEY (id);


--
-- Name: switch switch_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch
    ADD CONSTRAINT switch_pkey PRIMARY KEY (id);


--
-- Name: asset_log_changes unique_asset_log_change_field; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_log_changes
    ADD CONSTRAINT unique_asset_log_change_field UNIQUE (log_id, field_group, field_name);


--
-- Name: poles_images unique_pole_image_name; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_images
    ADD CONSTRAINT unique_pole_image_name UNIQUE (pole_id, image_name);


--
-- Name: poles_polerelation unique_pole_relation; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_polerelation
    ADD CONSTRAINT unique_pole_relation UNIQUE (parent_pole_id, child_pole_id);


--
-- Name: site_log_changes unique_site_log_change_field; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_log_changes
    ADD CONSTRAINT unique_site_log_change_field UNIQUE (log_id, field_name);


--
-- Name: user_role_master_assignments unique_user_role_master_assignment; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT unique_user_role_master_assignment UNIQUE (user_id, scope_level_id, region_id, zone_id, circle_id, division_id, sub_division_id, sub_station_id, feeder_id);


--
-- Name: user_auth_events user_auth_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_auth_events
    ADD CONSTRAINT user_auth_events_pkey PRIMARY KEY (id);


--
-- Name: user_role_master_assignments user_hierarchy_assignment_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_hierarchy_assignment_pkey PRIMARY KEY (id);


--
-- Name: zones zone_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT zone_pkey PRIMARY KEY (id);


--
-- Name: asset_conn_from_asset_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_conn_from_asset_idx ON public.asset_connections USING btree (from_asset_id);


--
-- Name: asset_conn_from_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_conn_from_site_idx ON public.asset_connections USING btree (from_site_id);


--
-- Name: asset_conn_to_asset_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_conn_to_asset_idx ON public.asset_connections USING btree (to_asset_id);


--
-- Name: asset_conn_to_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_conn_to_site_idx ON public.asset_connections USING btree (to_site_id);


--
-- Name: asset_connections_cable_master_id_a6740e02; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_connections_cable_master_id_a6740e02 ON public.asset_connections USING btree (cable_master_id);


--
-- Name: asset_connections_continues_connection_id_830f7cac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_connections_continues_connection_id_830f7cac ON public.asset_connections USING btree (continues_connection_id);


--
-- Name: asset_connections_from_asset_id_7367ab24; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_connections_from_asset_id_7367ab24 ON public.asset_connections USING btree (from_asset_id);


--
-- Name: asset_connections_substation_line_id_a39574fe; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_connections_substation_line_id_a39574fe ON public.asset_connections USING btree (substation_line_id);


--
-- Name: asset_connections_to_asset_id_add7996b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_connections_to_asset_id_add7996b ON public.asset_connections USING btree (to_asset_id);


--
-- Name: asset_log_changes_log_id_3b7c9552; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_log_changes_log_id_3b7c9552 ON public.asset_log_changes USING btree (log_id);


--
-- Name: asset_logs_asset_id_55aab58f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_asset_id_55aab58f ON public.asset_logs USING btree (asset_id);


--
-- Name: asset_logs_asset_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_asset_idx ON public.asset_logs USING btree (asset_id, changed_at DESC);


--
-- Name: asset_logs_changed_at_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_changed_at_idx ON public.asset_logs USING btree (changed_at DESC);


--
-- Name: asset_logs_changed_by_id_1dcc5e8b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_changed_by_id_1dcc5e8b ON public.asset_logs USING btree (changed_by_id);


--
-- Name: asset_logs_changed_by_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_changed_by_idx ON public.asset_logs USING btree (changed_by_id, changed_at DESC);


--
-- Name: asset_logs_mod_type_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_mod_type_idx ON public.asset_logs USING btree (modification_type);


--
-- Name: asset_logs_site_id_82d14f30; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_site_id_82d14f30 ON public.asset_logs USING btree (site_id);


--
-- Name: asset_logs_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_logs_site_idx ON public.asset_logs USING btree (site_id, changed_at DESC);


--
-- Name: asset_type_asset_type_code_f3c6052e_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_type_asset_type_code_f3c6052e_like ON public.asset_type USING btree (asset_type_code varchar_pattern_ops);


--
-- Name: asset_type_asset_type_name_0481d93e_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX asset_type_asset_type_name_0481d93e_like ON public.asset_type USING btree (asset_type_name varchar_pattern_ops);


--
-- Name: assets_asset_type_id_21c80ec7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX assets_asset_type_id_21c80ec7 ON public.assets USING btree (asset_type_id);


--
-- Name: assets_boundary_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX assets_boundary_gist ON public.assets USING gist (boundary);


--
-- Name: assets_geom_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX assets_geom_gist ON public.assets USING gist (geom);


--
-- Name: assets_parent_asset_id_13c6214b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX assets_parent_asset_id_13c6214b ON public.assets USING btree (parent_asset_id);


--
-- Name: assets_path_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX assets_path_gist ON public.assets USING gist (path);


--
-- Name: assets_site_id_a6d1efdf; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX assets_site_id_a6d1efdf ON public.assets USING btree (site_id);


--
-- Name: auth_event_type_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_event_type_created_idx ON public.user_auth_events USING btree (event_type, created_at);


--
-- Name: auth_event_user_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_event_user_created_idx ON public.user_auth_events USING btree (user_id, created_at);


--
-- Name: auth_group_name_a6ea08ec_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_group_name_a6ea08ec_like ON public.auth_group USING btree (name varchar_pattern_ops);


--
-- Name: auth_group_permissions_group_id_b120cbf9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_group_permissions_group_id_b120cbf9 ON public.auth_group_permissions USING btree (group_id);


--
-- Name: auth_group_permissions_permission_id_84c5c92e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_group_permissions_permission_id_84c5c92e ON public.auth_group_permissions USING btree (permission_id);


--
-- Name: auth_permission_content_type_id_2f476e4b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_permission_content_type_id_2f476e4b ON public.auth_permission USING btree (content_type_id);


--
-- Name: auth_user_cpf_number_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX auth_user_cpf_number_uniq ON public.auth_user USING btree (cpf_number) WHERE (cpf_number IS NOT NULL);


--
-- Name: auth_user_groups_group_id_97559544; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_user_groups_group_id_97559544 ON public.auth_user_groups USING btree (group_id);


--
-- Name: auth_user_groups_user_id_6a12ed8b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_user_groups_user_id_6a12ed8b ON public.auth_user_groups USING btree (user_id);


--
-- Name: auth_user_role_id_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_user_role_id_idx ON public.auth_user USING btree (role_id);


--
-- Name: auth_user_user_permissions_permission_id_1fbb5f2c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_user_user_permissions_permission_id_1fbb5f2c ON public.auth_user_user_permissions USING btree (permission_id);


--
-- Name: auth_user_user_permissions_user_id_a95ead1b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_user_user_permissions_user_id_a95ead1b ON public.auth_user_user_permissions USING btree (user_id);


--
-- Name: auth_user_username_6821ab7c_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_user_username_6821ab7c_like ON public.auth_user USING btree (username varchar_pattern_ops);


--
-- Name: authtoken_token_key_10f0b77e_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX authtoken_token_key_10f0b77e_like ON public.authtoken_token USING btree (key varchar_pattern_ops);


--
-- Name: busbar_asset_id_1e71d5de; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX busbar_asset_id_1e71d5de ON public.busbar USING btree (asset_id);


--
-- Name: busbar_feeder_id_1_1f36169e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX busbar_feeder_id_1_1f36169e ON public.busbar USING btree (feeder_id_1);


--
-- Name: busbar_feeder_id_2_7257e5b3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX busbar_feeder_id_2_7257e5b3 ON public.busbar USING btree (feeder_id_2);


--
-- Name: busbar_power_transformer_id_6d1bb3e2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX busbar_power_transformer_id_6d1bb3e2 ON public.busbar USING btree (power_transformer_id);


--
-- Name: busbar_site_id_963af699; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX busbar_site_id_963af699 ON public.busbar USING btree (site_id);


--
-- Name: cable_asset_id_89db3034; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cable_asset_id_89db3034 ON public.cable USING btree (asset_id);


--
-- Name: cable_feeder_id_main_46a19f2f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cable_feeder_id_main_46a19f2f ON public.cable USING btree (feeder_id_main);


--
-- Name: cable_feeder_id_standby_2616a5ea; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cable_feeder_id_standby_2616a5ea ON public.cable USING btree (feeder_id_standby);


--
-- Name: cable_joint_asset_id_960632e7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cable_joint_asset_id_960632e7 ON public.cable_joint USING btree (asset_id);


--
-- Name: cable_joint_site_id_7047652e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cable_joint_site_id_7047652e ON public.cable_joint USING btree (site_id);


--
-- Name: cable_master_gis_feature_id_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX cable_master_gis_feature_id_uniq ON public.cable USING btree (gis_feature_id) WHERE ((asset_id IS NULL) AND (site_id IS NULL) AND (gis_feature_id IS NOT NULL));


--
-- Name: cable_site_id_157c58e8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX cable_site_id_157c58e8 ON public.cable USING btree (site_id);


--
-- Name: capacitor_bank_asset_id_2c58c8a1; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX capacitor_bank_asset_id_2c58c8a1 ON public.capacitor_bank USING btree (asset_id);


--
-- Name: capacitor_bank_site_id_ba12b6c3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX capacitor_bank_site_id_ba12b6c3 ON public.capacitor_bank USING btree (site_id);


--
-- Name: circle_circle_code_0171b9f6_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX circle_circle_code_0171b9f6_like ON public.circles USING btree (code varchar_pattern_ops);


--
-- Name: circle_region_id_0f55ddea; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX circle_region_id_0f55ddea ON public.circles USING btree (region_id);


--
-- Name: circle_zone_id_296abfec; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX circle_zone_id_296abfec ON public.circles USING btree (zone_id);


--
-- Name: circuit_breaker_asset_id_54e01107; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX circuit_breaker_asset_id_54e01107 ON public.circuit_breaker USING btree (asset_id);


--
-- Name: circuit_breaker_power_transformer_id_37b0c983; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX circuit_breaker_power_transformer_id_37b0c983 ON public.circuit_breaker USING btree (power_transformer_id);


--
-- Name: circuit_breaker_site_id_8becc9bb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX circuit_breaker_site_id_8becc9bb ON public.circuit_breaker USING btree (site_id);


--
-- Name: conn_logs_changed_at_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX conn_logs_changed_at_idx ON public.connection_logs USING btree (changed_at DESC);


--
-- Name: conn_logs_connection_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX conn_logs_connection_idx ON public.connection_logs USING btree (connection_id, changed_at DESC);


--
-- Name: conn_logs_from_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX conn_logs_from_site_idx ON public.connection_logs USING btree (from_site_id, changed_at DESC);


--
-- Name: conn_logs_to_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX conn_logs_to_site_idx ON public.connection_logs USING btree (to_site_id, changed_at DESC);


--
-- Name: connection_logs_changed_by_id_9348a685; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX connection_logs_changed_by_id_9348a685 ON public.connection_logs USING btree (changed_by_id);


--
-- Name: connection_logs_connection_id_75b3a85c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX connection_logs_connection_id_75b3a85c ON public.connection_logs USING btree (connection_id);


--
-- Name: connection_logs_from_asset_id_cd76dec0; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX connection_logs_from_asset_id_cd76dec0 ON public.connection_logs USING btree (from_asset_id);


--
-- Name: connection_logs_from_site_id_ff499f94; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX connection_logs_from_site_id_ff499f94 ON public.connection_logs USING btree (from_site_id);


--
-- Name: connection_logs_to_asset_id_13448bbe; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX connection_logs_to_asset_id_13448bbe ON public.connection_logs USING btree (to_asset_id);


--
-- Name: connection_logs_to_site_id_276a07f2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX connection_logs_to_site_id_276a07f2 ON public.connection_logs USING btree (to_site_id);


--
-- Name: current_transformer_asset_id_8a46deb6; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX current_transformer_asset_id_8a46deb6 ON public.current_transformer USING btree (asset_id);


--
-- Name: current_transformer_feeder_id_1_75643c21; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX current_transformer_feeder_id_1_75643c21 ON public.current_transformer USING btree (feeder_id_1);


--
-- Name: current_transformer_feeder_id_2_f16367f9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX current_transformer_feeder_id_2_f16367f9 ON public.current_transformer USING btree (feeder_id_2);


--
-- Name: current_transformer_site_id_defc9f60; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX current_transformer_site_id_defc9f60 ON public.current_transformer USING btree (site_id);


--
-- Name: dashboard_snapshots_snapshot_key_d79b647b_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX dashboard_snapshots_snapshot_key_d79b647b_like ON public.dashboard_snapshots USING btree (snapshot_key varchar_pattern_ops);


--
-- Name: device_tokens_token_c7a2bbe4_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX device_tokens_token_c7a2bbe4_like ON public.device_tokens USING btree (token varchar_pattern_ops);


--
-- Name: device_tokens_user_id_e45e697f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX device_tokens_user_id_e45e697f ON public.device_tokens USING btree (user_id);


--
-- Name: distribution_box_asset_id_912b6742; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_box_asset_id_912b6742 ON public.distribution_box USING btree (asset_id);


--
-- Name: distribution_box_site_id_ab68d0bb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_box_site_id_ab68d0bb ON public.distribution_box USING btree (site_id);


--
-- Name: distribution_transformer_asset_id_ffc63eac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_asset_id_ffc63eac ON public.distribution_transformer USING btree (asset_id);


--
-- Name: distribution_transformer_feeder_id_1_bdd277ac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_feeder_id_1_bdd277ac ON public.distribution_transformer USING btree (feeder_id_1);


--
-- Name: distribution_transformer_feeder_id_2_607c854a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_feeder_id_2_607c854a ON public.distribution_transformer USING btree (feeder_id_2);


--
-- Name: distribution_transformer_master_circle_id_62d64e1e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_circle_id_62d64e1e ON public.distribution_transformer_master USING btree (circle_id);


--
-- Name: distribution_transformer_master_division_id_dd1bac62; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_division_id_dd1bac62 ON public.distribution_transformer_master USING btree (division_id);


--
-- Name: distribution_transformer_master_feeder_1_id_c323eccf; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_feeder_1_id_c323eccf ON public.distribution_transformer_master USING btree (feeder_1_id);


--
-- Name: distribution_transformer_master_feeder_2_id_d6932cac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_feeder_2_id_d6932cac ON public.distribution_transformer_master USING btree (feeder_2_id);


--
-- Name: distribution_transformer_master_feeder_id_394fde96; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_feeder_id_394fde96 ON public.distribution_transformer_master USING btree (feeder_id);


--
-- Name: distribution_transformer_master_region_id_694c73fd; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_region_id_694c73fd ON public.distribution_transformer_master USING btree (region_id);


--
-- Name: distribution_transformer_master_sub_division_id_44a72f70; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_sub_division_id_44a72f70 ON public.distribution_transformer_master USING btree (sub_division_id);


--
-- Name: distribution_transformer_master_sub_station_id_ad870359; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_sub_station_id_ad870359 ON public.distribution_transformer_master USING btree (sub_station_id);


--
-- Name: distribution_transformer_master_zone_id_95396fe2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_master_zone_id_95396fe2 ON public.distribution_transformer_master USING btree (zone_id);


--
-- Name: distribution_transformer_site_id_3709f443; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX distribution_transformer_site_id_3709f443 ON public.distribution_transformer USING btree (site_id);


--
-- Name: district_police_verif_doc_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX district_police_verif_doc_idx ON public.district_police_verification_documents USING btree (district_name);


--
-- Name: district_police_verifica_district_name_fd2eaa08_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX district_police_verifica_district_name_fd2eaa08_like ON public.district_police_verification_documents USING btree (district_name varchar_pattern_ops);


--
-- Name: district_police_verification_documents_deleted_by_id_875e0e7b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX district_police_verification_documents_deleted_by_id_875e0e7b ON public.district_police_verification_documents USING btree (deleted_by_id);


--
-- Name: district_police_verification_documents_district_name_fd2eaa08; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX district_police_verification_documents_district_name_fd2eaa08 ON public.district_police_verification_documents USING btree (district_name);


--
-- Name: district_police_verification_documents_uploaded_by_id_8797b357; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX district_police_verification_documents_uploaded_by_id_8797b357 ON public.district_police_verification_documents USING btree (uploaded_by_id);


--
-- Name: division_circle_id_1095d116; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX division_circle_id_1095d116 ON public.divisions USING btree (circle_id);


--
-- Name: division_division_code_4fec287c_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX division_division_code_4fec287c_like ON public.divisions USING btree (code varchar_pattern_ops);


--
-- Name: division_region_id_759e49e9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX division_region_id_759e49e9 ON public.divisions USING btree (region_id);


--
-- Name: division_zone_id_2391a83e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX division_zone_id_2391a83e ON public.divisions USING btree (zone_id);


--
-- Name: django_admin_log_content_type_id_c4bce8eb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX django_admin_log_content_type_id_c4bce8eb ON public.django_admin_log USING btree (content_type_id);


--
-- Name: django_admin_log_user_id_c564eba6; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX django_admin_log_user_id_c564eba6 ON public.django_admin_log USING btree (user_id);


--
-- Name: django_session_expire_date_a5c62663; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX django_session_expire_date_a5c62663 ON public.django_session USING btree (expire_date);


--
-- Name: django_session_session_key_c0390e0f_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX django_session_session_key_c0390e0f_like ON public.django_session USING btree (session_key varchar_pattern_ops);


--
-- Name: dtc_meter_photo_rec_code_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX dtc_meter_photo_rec_code_idx ON public.dtc_meter_photo_records USING btree (dtc_code);


--
-- Name: dtc_meter_photo_record_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX dtc_meter_photo_record_idx ON public.dtc_meter_photos USING btree (dtc_meter_photo_record_id);


--
-- Name: dtc_meter_photo_records_created_by_id_95fa6029; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX dtc_meter_photo_records_created_by_id_95fa6029 ON public.dtc_meter_photo_records USING btree (created_by_id);


--
-- Name: dtc_meter_photo_records_deleted_by_id_61cf836e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX dtc_meter_photo_records_deleted_by_id_61cf836e ON public.dtc_meter_photo_records USING btree (deleted_by_id);


--
-- Name: dtc_meter_photos_dtc_meter_photo_record_id_f3b824d5; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX dtc_meter_photos_dtc_meter_photo_record_id_f3b824d5 ON public.dtc_meter_photos USING btree (dtc_meter_photo_record_id);


--
-- Name: earth_switch_asset_id_e5575a6b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX earth_switch_asset_id_e5575a6b ON public.earth_switch USING btree (asset_id);


--
-- Name: earth_switch_feeder_id_main_0fa1b757; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX earth_switch_feeder_id_main_0fa1b757 ON public.earth_switch USING btree (feeder_id_main);


--
-- Name: earth_switch_site_id_10bbe03e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX earth_switch_site_id_10bbe03e ON public.earth_switch USING btree (site_id);


--
-- Name: feeder_circle_id_5dcbb31a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_circle_id_5dcbb31a ON public.feeders USING btree (circle_id);


--
-- Name: feeder_division_id_cfa0fc16; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_division_id_cfa0fc16 ON public.feeders USING btree (division_id);


--
-- Name: feeder_feeder_code_0a0b55de_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_feeder_code_0a0b55de_like ON public.feeders USING btree (code varchar_pattern_ops);


--
-- Name: feeder_insp_feeder__4907d6_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_insp_feeder__4907d6_idx ON public.feeder_inspection_notifications USING btree (feeder_id, created_at DESC);


--
-- Name: feeder_inspection_notifica_feederinspectionnotificati_5ce91294; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_inspection_notifica_feederinspectionnotificati_5ce91294 ON public.feeder_inspection_notifications_recipients USING btree (feederinspectionnotification_id);


--
-- Name: feeder_inspection_notifications_feeder_id_993937c8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_inspection_notifications_feeder_id_993937c8 ON public.feeder_inspection_notifications USING btree (feeder_id);


--
-- Name: feeder_inspection_notifications_initiated_by_id_613818c4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_inspection_notifications_initiated_by_id_613818c4 ON public.feeder_inspection_notifications USING btree (initiated_by_id);


--
-- Name: feeder_inspection_notifications_recipients_user_id_2585f50a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_inspection_notifications_recipients_user_id_2585f50a ON public.feeder_inspection_notifications_recipients USING btree (user_id);


--
-- Name: feeder_pillar_asset_id_e1e50539; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_pillar_asset_id_e1e50539 ON public.feeder_pillar USING btree (asset_id);


--
-- Name: feeder_pillar_site_id_83abff52; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_pillar_site_id_83abff52 ON public.feeder_pillar USING btree (site_id);


--
-- Name: feeder_region_id_bc0cad40; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_region_id_bc0cad40 ON public.feeders USING btree (region_id);


--
-- Name: feeder_sub_division_id_34d6c68c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_sub_division_id_34d6c68c ON public.feeders USING btree (sub_division_id);


--
-- Name: feeder_sub_station_id_14ea6b3d; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_sub_station_id_14ea6b3d ON public.feeders USING btree (sub_station_id);


--
-- Name: feeder_zone_id_edae8510; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX feeder_zone_id_edae8510 ON public.feeders USING btree (zone_id);


--
-- Name: fuse_asset_id_bee80fd7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX fuse_asset_id_bee80fd7 ON public.fuse USING btree (asset_id);


--
-- Name: fuse_site_id_174487a5; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX fuse_site_id_174487a5 ON public.fuse USING btree (site_id);


--
-- Name: incoming_feeder_asset_id_3899b4f1; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX incoming_feeder_asset_id_3899b4f1 ON public.incoming_feeder USING btree (asset_id);


--
-- Name: incoming_feeder_site_id_1710a7d6; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX incoming_feeder_site_id_1710a7d6 ON public.incoming_feeder USING btree (site_id);


--
-- Name: lightning_arrestor_asset_id_b1bbe11d; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lightning_arrestor_asset_id_b1bbe11d ON public.lightning_arrestor USING btree (asset_id);


--
-- Name: lightning_arrestor_feeder_id_1_eb007e67; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lightning_arrestor_feeder_id_1_eb007e67 ON public.lightning_arrestor USING btree (feeder_id_1);


--
-- Name: lightning_arrestor_feeder_id_2_3f441d36; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lightning_arrestor_feeder_id_2_3f441d36 ON public.lightning_arrestor USING btree (feeder_id_2);


--
-- Name: lightning_arrestor_site_id_09e3ed7d; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lightning_arrestor_site_id_09e3ed7d ON public.lightning_arrestor USING btree (site_id);


--
-- Name: line_feeder_asset_id_acac862e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX line_feeder_asset_id_acac862e ON public.line_feeder USING btree (asset_id);


--
-- Name: line_feeder_site_id_4bdbac72; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX line_feeder_site_id_4bdbac72 ON public.line_feeder USING btree (site_id);


--
-- Name: line_feeder_substation_id_11ac0adc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX line_feeder_substation_id_11ac0adc ON public.line_feeder USING btree (substation_id);


--
-- Name: lines_circle_id_b5b6ea9c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_circle_id_b5b6ea9c ON public.lines USING btree (circle_id);


--
-- Name: lines_division_id_bb188f62; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_division_id_bb188f62 ON public.lines USING btree (division_id);


--
-- Name: lines_dtc_id_928ab369; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_dtc_id_928ab369 ON public.lines USING btree (dtc_id);


--
-- Name: lines_feeder_id_18d12f27; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_feeder_id_18d12f27 ON public.lines USING btree (feeder_id);


--
-- Name: lines_gis_feature_id_uniq; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX lines_gis_feature_id_uniq ON public.lines USING btree (gis_feature_id) WHERE (gis_feature_id IS NOT NULL);


--
-- Name: lines_region_id_cd7aa3d8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_region_id_cd7aa3d8 ON public.lines USING btree (region_id);


--
-- Name: lines_sub_division_id_df349c96; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_sub_division_id_df349c96 ON public.lines USING btree (sub_division_id);


--
-- Name: lines_sub_station_id_d2216d9f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_sub_station_id_d2216d9f ON public.lines USING btree (sub_station_id);


--
-- Name: lines_zone_id_5462df68; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX lines_zone_id_5462df68 ON public.lines USING btree (zone_id);


--
-- Name: login_otp_user_active_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX login_otp_user_active_idx ON public.login_otps USING btree (user_id, is_used, expires_at);


--
-- Name: login_otp_user_created_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX login_otp_user_created_idx ON public.login_otps USING btree (user_id, created_at);


--
-- Name: login_otps_user_id_779bc7af; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX login_otps_user_id_779bc7af ON public.login_otps USING btree (user_id);


--
-- Name: menu_actions_menu_id_8414ba6b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX menu_actions_menu_id_8414ba6b ON public.menu_actions USING btree (menu_id);


--
-- Name: menus_code_24ae76fc_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX menus_code_24ae76fc_like ON public.menus USING btree (code varchar_pattern_ops);


--
-- Name: menus_parent_id_52b006c5; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX menus_parent_id_52b006c5 ON public.menus USING btree (parent_id);


--
-- Name: meter_asset_id_cd54a5df; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX meter_asset_id_cd54a5df ON public.meter USING btree (asset_id);


--
-- Name: meter_feeder_id_1_aa875e6b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX meter_feeder_id_1_aa875e6b ON public.meter USING btree (feeder_id_1);


--
-- Name: meter_feeder_id_2_46c32110; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX meter_feeder_id_2_46c32110 ON public.meter USING btree (feeder_id_2);


--
-- Name: meter_site_id_acaf441b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX meter_site_id_acaf441b ON public.meter USING btree (site_id);


--
-- Name: notificatio_recipie_583549_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX notificatio_recipie_583549_idx ON public.notifications USING btree (recipient_id, is_read);


--
-- Name: notifications_recipient_id_e1133bac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX notifications_recipient_id_e1133bac ON public.notifications USING btree (recipient_id);


--
-- Name: notifications_review_comment_id_a9044b93; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX notifications_review_comment_id_a9044b93 ON public.notifications USING btree (review_comment_id);


--
-- Name: notifications_site_id_112a6330; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX notifications_site_id_112a6330 ON public.notifications USING btree (site_id);


--
-- Name: notifications_submission_id_73356de6; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX notifications_submission_id_73356de6 ON public.notifications USING btree (submission_id);


--
-- Name: override_cable_asset_connection_id_5bcc0368; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_cable_asset_connection_id_5bcc0368 ON public.override_cable USING btree (asset_connection_id);


--
-- Name: override_cable_cable_id_5ef74400; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_cable_cable_id_5ef74400 ON public.override_cable USING btree (cable_id);


--
-- Name: override_feeder_asset_connection_id_87b00c55; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_feeder_asset_connection_id_87b00c55 ON public.override_feeder USING btree (asset_connection_id);


--
-- Name: override_feeder_feeder_id_5f6c26ba; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_feeder_feeder_id_5f6c26ba ON public.override_feeder USING btree (feeder_id);


--
-- Name: override_line_asset_connection_id_6d3c04f8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_line_asset_connection_id_6d3c04f8 ON public.override_line USING btree (asset_connection_id);


--
-- Name: override_line_line_id_5ef9f20a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_line_line_id_5ef9f20a ON public.override_line USING btree (line_id);


--
-- Name: override_substation_line_asset_connection_id_ffd7fd67; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_substation_line_asset_connection_id_ffd7fd67 ON public.override_substation_line USING btree (asset_connection_id);


--
-- Name: override_substation_line_substation_line_id_9b9febb3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX override_substation_line_substation_line_id_9b9febb3 ON public.override_substation_line USING btree (substation_line_id);


--
-- Name: platform_metrics_metric_key_067d0e52_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX platform_metrics_metric_key_067d0e52_like ON public.platform_metrics USING btree (metric_key varchar_pattern_ops);


--
-- Name: pole_asset_asset_id_a4b950ab; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_asset_asset_id_a4b950ab ON public.pole_asset USING btree (asset_id);


--
-- Name: pole_asset_site_id_1e77c5d9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_asset_site_id_1e77c5d9 ON public.pole_asset USING btree (site_id);


--
-- Name: pole_images_from_mobile_feeder_id_5d3130b1; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_images_from_mobile_feeder_id_5d3130b1 ON public.pole_images_from_mobile USING btree (feeder_id);


--
-- Name: pole_images_from_mobile_user_id_9e83e8be; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_images_from_mobile_user_id_9e83e8be ON public.pole_images_from_mobile USING btree (user_id);


--
-- Name: pole_images_user_id_177ce8_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_images_user_id_177ce8_idx ON public.pole_images_from_mobile USING btree (user_id, detection_status);


--
-- Name: pole_images_user_id_394ebd_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_images_user_id_394ebd_idx ON public.pole_images_from_mobile USING btree (user_id, created_at);


--
-- Name: pole_mobile_images_urls_upload_id_004db7f2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_mobile_images_urls_upload_id_004db7f2 ON public.pole_mobile_images_urls USING btree (upload_id);


--
-- Name: pole_mobile_images_urls_user_id_eb086a75; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_mobile_images_urls_user_id_eb086a75 ON public.pole_mobile_images_urls USING btree (user_id);


--
-- Name: pole_mobile_upload__5012e4_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_mobile_upload__5012e4_idx ON public.pole_mobile_images_urls USING btree (upload_id);


--
-- Name: pole_mobile_user_id_8ab440_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_mobile_user_id_8ab440_idx ON public.pole_mobile_images_urls USING btree (user_id, created_at);


--
-- Name: pole_status_name_f7fba484_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_status_name_f7fba484_like ON public.pole_status USING btree (name varchar_pattern_ops);


--
-- Name: pole_type_created_by_id_036bdd21; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_type_created_by_id_036bdd21 ON public.pole_type USING btree (created_by_id);


--
-- Name: pole_type_deleted_by_id_92625312; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_type_deleted_by_id_92625312 ON public.pole_type USING btree (deleted_by_id);


--
-- Name: pole_type_pole_type_325aa779_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_type_pole_type_325aa779_like ON public.pole_type USING btree (pole_type varchar_pattern_ops);


--
-- Name: pole_type_updated_by_id_34c000ca; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX pole_type_updated_by_id_34c000ca ON public.pole_type USING btree (updated_by_id);


--
-- Name: poles_images_name_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_images_name_idx ON public.poles_images USING btree (image_name);


--
-- Name: poles_images_pole_id_305accde; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_images_pole_id_305accde ON public.poles_images USING btree (pole_id);


--
-- Name: poles_images_pole_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_images_pole_idx ON public.poles_images USING btree (pole_id);


--
-- Name: poles_pole_active_geom_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_active_geom_gist ON public.poles_pole USING gist (geom);


--
-- Name: poles_pole_circle_id_f957fa87; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_circle_id_f957fa87 ON public.poles_pole USING btree (circle_id);


--
-- Name: poles_pole_circle_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_circle_idx ON public.poles_pole USING btree (circle_id);


--
-- Name: poles_pole_crby_del_crtd_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_crby_del_crtd_idx ON public.poles_pole USING btree (created_by, is_deleted, created_at);


--
-- Name: poles_pole_created_by_fe1f91cf; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_created_by_fe1f91cf ON public.poles_pole USING btree (created_by);


--
-- Name: poles_pole_del_crtd_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_del_crtd_idx ON public.poles_pole USING btree (is_deleted, created_at DESC);


--
-- Name: poles_pole_del_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_del_status_idx ON public.poles_pole USING btree (is_deleted, pole_status_id);


--
-- Name: poles_pole_del_type_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_del_type_idx ON public.poles_pole USING btree (is_deleted, pole_type_id);


--
-- Name: poles_pole_deleted_by_a9a922ee; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_deleted_by_a9a922ee ON public.poles_pole USING btree (deleted_by);


--
-- Name: poles_pole_deleted_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_deleted_idx ON public.poles_pole USING btree (is_deleted);


--
-- Name: poles_pole_div_del_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_div_del_status_idx ON public.poles_pole USING btree (division_id, is_deleted, pole_status_id);


--
-- Name: poles_pole_division_id_0839acab; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_division_id_0839acab ON public.poles_pole USING btree (division_id);


--
-- Name: poles_pole_division_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_division_idx ON public.poles_pole USING btree (division_id);


--
-- Name: poles_pole_fdr_del_status_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_fdr_del_status_idx ON public.poles_pole USING btree (feeder_id, is_deleted, pole_status_id);


--
-- Name: poles_pole_feeder_id_2d97e652; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_feeder_id_2d97e652 ON public.poles_pole USING btree (feeder_id);


--
-- Name: poles_pole_feeder_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_feeder_idx ON public.poles_pole USING btree (feeder_id);


--
-- Name: poles_pole_geom_afefda96_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_geom_afefda96_id ON public.poles_pole USING gist (geom);


--
-- Name: poles_pole_geom_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_geom_gist ON public.poles_pole USING gist (geom);


--
-- Name: poles_pole_latitud_a15642_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_latitud_a15642_idx ON public.poles_pole USING btree (latitude, longitude);


--
-- Name: poles_pole_pole_id_8ec7e1b7_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_pole_id_8ec7e1b7_like ON public.poles_pole USING btree (pole_id varchar_pattern_ops);


--
-- Name: poles_pole_pole_status_id_460fce60; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_pole_status_id_460fce60 ON public.poles_pole USING btree (pole_status_id);


--
-- Name: poles_pole_region_id_13fd8b05; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_region_id_13fd8b05 ON public.poles_pole USING btree (region_id);


--
-- Name: poles_pole_region_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_region_idx ON public.poles_pole USING btree (region_id);


--
-- Name: poles_pole_status_ref_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_status_ref_idx ON public.poles_pole USING btree (pole_status_id);


--
-- Name: poles_pole_subdiv_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_subdiv_idx ON public.poles_pole USING btree (subdivision_id);


--
-- Name: poles_pole_subdivision_id_61ec31a7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_subdivision_id_61ec31a7 ON public.poles_pole USING btree (subdivision_id);


--
-- Name: poles_pole_substat_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_substat_idx ON public.poles_pole USING btree (substation_id);


--
-- Name: poles_pole_substation_id_9eb7cf43; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_substation_id_9eb7cf43 ON public.poles_pole USING btree (substation_id);


--
-- Name: poles_pole_type_ref_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_type_ref_idx ON public.poles_pole USING btree (pole_type_id);


--
-- Name: poles_pole_updated_by_84eb6111; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_updated_by_84eb6111 ON public.poles_pole USING btree (updated_by);


--
-- Name: poles_pole_zone_id_085d88cb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_zone_id_085d88cb ON public.poles_pole USING btree (zone_id);


--
-- Name: poles_pole_zone_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_pole_zone_idx ON public.poles_pole USING btree (zone_id);


--
-- Name: poles_poler_child_p_f01ff9_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_poler_child_p_f01ff9_idx ON public.poles_polerelation USING btree (child_pole_id);


--
-- Name: poles_poler_connect_c83b7b_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_poler_connect_c83b7b_idx ON public.poles_polerelation USING btree (connection_type);


--
-- Name: poles_poler_parent__4950de_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_poler_parent__4950de_idx ON public.poles_polerelation USING btree (parent_pole_id);


--
-- Name: poles_polerelation_child_pole_id_572b0395; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_polerelation_child_pole_id_572b0395 ON public.poles_polerelation USING btree (child_pole_id);


--
-- Name: poles_polerelation_parent_pole_id_d3cd98a8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_polerelation_parent_pole_id_d3cd98a8 ON public.poles_polerelation USING btree (parent_pole_id);


--
-- Name: poles_rel_child_id_cover_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_rel_child_id_cover_idx ON public.poles_polerelation USING btree (child_pole_id, id) INCLUDE (parent_pole_id, connection_type);


--
-- Name: poles_rel_parent_id_cover_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX poles_rel_parent_id_cover_idx ON public.poles_polerelation USING btree (parent_pole_id, id) INCLUDE (child_pole_id, connection_type);


--
-- Name: police_verif_doc_sub_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX police_verif_doc_sub_idx ON public.police_verification_documents USING btree (sub_station_id);


--
-- Name: police_verification_documents_deleted_by_id_1f59ddb3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX police_verification_documents_deleted_by_id_1f59ddb3 ON public.police_verification_documents USING btree (deleted_by_id);


--
-- Name: police_verification_documents_sub_station_id_67b09958; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX police_verification_documents_sub_station_id_67b09958 ON public.police_verification_documents USING btree (sub_station_id);


--
-- Name: police_verification_documents_uploaded_by_id_dea3785b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX police_verification_documents_uploaded_by_id_dea3785b ON public.police_verification_documents USING btree (uploaded_by_id);


--
-- Name: potential_transformer_asset_id_3451ece2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX potential_transformer_asset_id_3451ece2 ON public.potential_transformer USING btree (asset_id);


--
-- Name: potential_transformer_site_id_073c9161; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX potential_transformer_site_id_073c9161 ON public.potential_transformer USING btree (site_id);


--
-- Name: power_transformer_asset_id_f4d09825; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX power_transformer_asset_id_f4d09825 ON public.power_transformer USING btree (asset_id);


--
-- Name: power_transformer_power_transformer_code_20363f64_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX power_transformer_power_transformer_code_20363f64_like ON public.power_transformer USING btree (power_transformer_code varchar_pattern_ops);


--
-- Name: power_transformer_site_id_d89670a5; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX power_transformer_site_id_d89670a5 ON public.power_transformer USING btree (site_id);


--
-- Name: reactor_asset_id_cc5e3b56; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX reactor_asset_id_cc5e3b56 ON public.reactor USING btree (asset_id);


--
-- Name: reactor_site_id_c714b399; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX reactor_site_id_c714b399 ON public.reactor USING btree (site_id);


--
-- Name: region_region_code_f1dd6e83_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX region_region_code_f1dd6e83_like ON public.regions USING btree (code varchar_pattern_ops);


--
-- Name: rmu_asset_id_7b866f77; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rmu_asset_id_7b866f77 ON public.rmu USING btree (asset_id);


--
-- Name: rmu_site_id_4bd47631; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX rmu_site_id_4bd47631 ON public.rmu USING btree (site_id);


--
-- Name: role_created_by_id_bffd5752; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_created_by_id_bffd5752 ON public.role USING btree (created_by_id);


--
-- Name: role_deleted_by_id_86e0e270; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_deleted_by_id_86e0e270 ON public.role USING btree (deleted_by_id);


--
-- Name: role_master_data_scope_id_9f70eff2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_master_data_scope_id_9f70eff2 ON public.role USING btree (master_data_scope_id);


--
-- Name: role_parent_role_id_a3d7080f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_parent_role_id_a3d7080f ON public.role USING btree (parent_role_id);


--
-- Name: role_permission_role_id_877a80a4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_permission_role_id_877a80a4 ON public.role_permissions USING btree (role_id);


--
-- Name: role_permissions_created_by_id_2fe0b1c9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_permissions_created_by_id_2fe0b1c9 ON public.role_permissions USING btree (created_by);


--
-- Name: role_permissions_menu_action_id_ec9c2947; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_permissions_menu_action_id_ec9c2947 ON public.role_permissions USING btree (menu_action_id);


--
-- Name: role_permissions_updated_by_id_18797f1a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_permissions_updated_by_id_18797f1a ON public.role_permissions USING btree (updated_by);


--
-- Name: role_role_name_d4cf81e5_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_role_name_d4cf81e5_like ON public.role USING btree (role_name varchar_pattern_ops);


--
-- Name: role_updated_by_id_883ac6ff; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX role_updated_by_id_883ac6ff ON public.role USING btree (updated_by_id);


--
-- Name: schedule_survey_email_sub_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX schedule_survey_email_sub_idx ON public.schedule_survey_emails USING btree (sub_station_id);


--
-- Name: schedule_survey_emails_sent_by_id_2ff15c3b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX schedule_survey_emails_sent_by_id_2ff15c3b ON public.schedule_survey_emails USING btree (sent_by_id);


--
-- Name: schedule_survey_emails_sub_station_id_31b721f4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX schedule_survey_emails_sub_station_id_31b721f4 ON public.schedule_survey_emails USING btree (sub_station_id);


--
-- Name: service_point_asset_id_0adbffcb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX service_point_asset_id_0adbffcb ON public.service_point USING btree (asset_id);


--
-- Name: service_point_feeder_id_1_c26c031d; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX service_point_feeder_id_1_c26c031d ON public.service_point USING btree (feeder_id_1);


--
-- Name: service_point_feeder_id_2_1d283175; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX service_point_feeder_id_2_1d283175 ON public.service_point USING btree (feeder_id_2);


--
-- Name: service_point_site_id_2af24fd5; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX service_point_site_id_2af24fd5 ON public.service_point USING btree (site_id);


--
-- Name: shunt_capacitor_asset_id_28820df3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX shunt_capacitor_asset_id_28820df3 ON public.shunt_capacitor USING btree (asset_id);


--
-- Name: shunt_capacitor_feeder_id_1_b4f45fd0; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX shunt_capacitor_feeder_id_1_b4f45fd0 ON public.shunt_capacitor USING btree (feeder_id_1);


--
-- Name: shunt_capacitor_feeder_id_2_3139d6ff; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX shunt_capacitor_feeder_id_2_3139d6ff ON public.shunt_capacitor USING btree (feeder_id_2);


--
-- Name: shunt_capacitor_site_id_3d4c61f0; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX shunt_capacitor_site_id_3d4c61f0 ON public.shunt_capacitor USING btree (site_id);


--
-- Name: site_approval_audit_log_actor_id_33cdb9fc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_audit_log_actor_id_33cdb9fc ON public.site_approval_audit_log USING btree (actor_id);


--
-- Name: site_approval_audit_log_from_level_id_60072560; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_audit_log_from_level_id_60072560 ON public.site_approval_audit_log USING btree (from_level_id);


--
-- Name: site_approval_audit_log_submission_id_e45a41a3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_audit_log_submission_id_e45a41a3 ON public.site_approval_audit_log USING btree (submission_id);


--
-- Name: site_approval_audit_log_to_level_id_146f9dc1; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_audit_log_to_level_id_146f9dc1 ON public.site_approval_audit_log USING btree (to_level_id);


--
-- Name: site_approval_request_assigned_to_id_bc0da80b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_request_assigned_to_id_bc0da80b ON public.site_approval_request USING btree (assigned_to_id);


--
-- Name: site_approval_request_hierarchy_level_id_826b46db; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_request_hierarchy_level_id_826b46db ON public.site_approval_request USING btree (hierarchy_level_id);


--
-- Name: site_approval_request_submission_id_e4ad9175; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_request_submission_id_e4ad9175 ON public.site_approval_request USING btree (submission_id);


--
-- Name: site_approval_submission_current_role_id_495adb14; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_submission_current_role_id_495adb14 ON public.site_approval_submission USING btree (current_role_id);


--
-- Name: site_approval_submission_site_id_d64105e8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_submission_site_id_d64105e8 ON public.site_approval_submission USING btree (site_id);


--
-- Name: site_approval_submission_submitted_by_id_633e6317; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_approval_submission_submitted_by_id_633e6317 ON public.site_approval_submission USING btree (submitted_by_id);


--
-- Name: site_connec_from_si_2f1710_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_connec_from_si_2f1710_idx ON public.site_connections USING btree (from_site_id);


--
-- Name: site_connec_to_site_536ab5_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_connec_to_site_536ab5_idx ON public.site_connections USING btree (to_site_id);


--
-- Name: site_connections_continues_connection_id_8a16a68b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_connections_continues_connection_id_8a16a68b ON public.site_connections USING btree (continues_connection_id);


--
-- Name: site_connections_from_site_id_4ac69ba6; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_connections_from_site_id_4ac69ba6 ON public.site_connections USING btree (from_site_id);


--
-- Name: site_connections_to_site_id_cae917e8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_connections_to_site_id_cae917e8 ON public.site_connections USING btree (to_site_id);


--
-- Name: site_images_site_id_bfc38328; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_images_site_id_bfc38328 ON public.site_images USING btree (site_id);


--
-- Name: site_images_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_images_site_idx ON public.site_images USING btree (site_id);


--
-- Name: site_log_changes_log_id_8dc761bd; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_log_changes_log_id_8dc761bd ON public.site_log_changes USING btree (log_id);


--
-- Name: site_logs_changed_at_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_logs_changed_at_idx ON public.site_logs USING btree (changed_at DESC);


--
-- Name: site_logs_changed_by_id_f8b949a1; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_logs_changed_by_id_f8b949a1 ON public.site_logs USING btree (changed_by_id);


--
-- Name: site_logs_changed_by_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_logs_changed_by_idx ON public.site_logs USING btree (changed_by_id, changed_at DESC);


--
-- Name: site_logs_site_id_e0fae20b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_logs_site_id_e0fae20b ON public.site_logs USING btree (site_id);


--
-- Name: site_logs_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_logs_site_idx ON public.site_logs USING btree (site_id, changed_at DESC);


--
-- Name: site_review_comments_raised_by_id_510ae906; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_review_comments_raised_by_id_510ae906 ON public.site_review_comments USING btree (raised_by_id);


--
-- Name: site_review_comments_resolved_by_id_87373f32; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_review_comments_resolved_by_id_87373f32 ON public.site_review_comments USING btree (resolved_by_id);


--
-- Name: site_review_comments_site_id_30a26e03; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_review_comments_site_id_30a26e03 ON public.site_review_comments USING btree (site_id);


--
-- Name: site_review_raised__aa658a_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_review_raised__aa658a_idx ON public.site_review_comments USING btree (raised_by_id, is_resolved);


--
-- Name: site_review_site_id_f55cdc_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_review_site_id_f55cdc_idx ON public.site_review_comments USING btree (site_id, raised_by_id);


--
-- Name: site_videos_site_id_a7132db2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_videos_site_id_a7132db2 ON public.site_videos USING btree (site_id);


--
-- Name: site_videos_site_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX site_videos_site_idx ON public.site_videos USING btree (site_id);


--
-- Name: sites_active_geom_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sites_active_geom_gist ON public.sites USING gist (geom);


--
-- Name: sites_dtc_id_4ba7f868; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sites_dtc_id_4ba7f868 ON public.sites USING btree (dtc_id);


--
-- Name: sites_geom_97386a9c_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sites_geom_97386a9c_id ON public.sites USING gist (geom);


--
-- Name: sites_geom_gist; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sites_geom_gist ON public.sites USING gist (geom);


--
-- Name: sites_line_id_fe8cf6d9; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sites_line_id_fe8cf6d9 ON public.sites USING btree (line_id);


--
-- Name: sites_substations_id_de6be498; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sites_substations_id_de6be498 ON public.sites USING btree (substation_id);


--
-- Name: solar_plant_asset_id_34ffaf08; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX solar_plant_asset_id_34ffaf08 ON public.solar_plant USING btree (asset_id);


--
-- Name: solar_plant_site_id_2c3c0a45; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX solar_plant_site_id_2c3c0a45 ON public.solar_plant USING btree (site_id);


--
-- Name: sub_division_circle_id_bef04442; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_circle_id_bef04442 ON public.sub_divisions USING btree (circle_id);


--
-- Name: sub_division_division_id_d9290735; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_division_id_d9290735 ON public.sub_divisions USING btree (division_id);


--
-- Name: sub_division_region_id_78b01d0b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_region_id_78b01d0b ON public.sub_divisions USING btree (region_id);


--
-- Name: sub_division_reminder_emails_sent_by_id_b3d56e94; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_reminder_emails_sent_by_id_b3d56e94 ON public.sub_division_reminder_emails USING btree (sent_by_id);


--
-- Name: sub_division_reminder_emails_sub_division_id_c5cf54d7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_reminder_emails_sub_division_id_c5cf54d7 ON public.sub_division_reminder_emails USING btree (sub_division_id);


--
-- Name: sub_division_schedule_survey_emails_sent_by_id_057ac223; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_schedule_survey_emails_sent_by_id_057ac223 ON public.sub_division_schedule_survey_emails USING btree (sent_by_id);


--
-- Name: sub_division_schedule_survey_emails_sub_division_id_13527bd8; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_schedule_survey_emails_sub_division_id_13527bd8 ON public.sub_division_schedule_survey_emails USING btree (sub_division_id);


--
-- Name: sub_division_sub_division_code_31e57f29_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_sub_division_code_31e57f29_like ON public.sub_divisions USING btree (code varchar_pattern_ops);


--
-- Name: sub_division_survey_readiness_marked_ready_by_id_8f4c5333; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_survey_readiness_marked_ready_by_id_8f4c5333 ON public.sub_division_survey_readiness USING btree (marked_ready_by_id);


--
-- Name: sub_division_zone_id_777f12e7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_division_zone_id_777f12e7 ON public.sub_divisions USING btree (zone_id);


--
-- Name: sub_lineman_sub_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_lineman_sub_idx ON public.substation_linemen USING btree (sub_station_id);


--
-- Name: sub_sld_doc_sub_type_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_sld_doc_sub_type_idx ON public.substation_sld_documents USING btree (sub_station_id, sld_type);


--
-- Name: sub_station_circle_id_818159ed; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_station_circle_id_818159ed ON public.sub_stations USING btree (circle_id);


--
-- Name: sub_station_division_id_5c8022ab; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_station_division_id_5c8022ab ON public.sub_stations USING btree (division_id);


--
-- Name: sub_station_region_id_f67dcd7e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_station_region_id_f67dcd7e ON public.sub_stations USING btree (region_id);


--
-- Name: sub_station_sub_division_id_34e1b60c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_station_sub_division_id_34e1b60c ON public.sub_stations USING btree (sub_division_id);


--
-- Name: sub_station_sub_station_code_26060e8a_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_station_sub_station_code_26060e8a_like ON public.sub_stations USING btree (code varchar_pattern_ops);


--
-- Name: sub_station_zone_id_1589496b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX sub_station_zone_id_1589496b ON public.sub_stations USING btree (zone_id);


--
-- Name: subdiv_reminder_email_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX subdiv_reminder_email_idx ON public.sub_division_reminder_emails USING btree (sub_division_id);


--
-- Name: subdiv_sched_survey_email_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX subdiv_sched_survey_email_idx ON public.sub_division_schedule_survey_emails USING btree (sub_division_id);


--
-- Name: substation_lineman_unavail_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lineman_unavail_idx ON public.substation_lineman_unavailable_emails USING btree (sub_station_id);


--
-- Name: substation_lineman_unavailable_emails_sent_by_id_8b0effcc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lineman_unavailable_emails_sent_by_id_8b0effcc ON public.substation_lineman_unavailable_emails USING btree (sent_by_id);


--
-- Name: substation_lineman_unavailable_emails_sub_division_id_db30a50d; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lineman_unavailable_emails_sub_division_id_db30a50d ON public.substation_lineman_unavailable_emails USING btree (sub_division_id);


--
-- Name: substation_lineman_unavailable_emails_sub_station_id_bd28d563; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lineman_unavailable_emails_sub_station_id_bd28d563 ON public.substation_lineman_unavailable_emails USING btree (sub_station_id);


--
-- Name: substation_linemen_created_by_id_1dd8b972; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_linemen_created_by_id_1dd8b972 ON public.substation_linemen USING btree (created_by_id);


--
-- Name: substation_linemen_deleted_by_id_d86587ed; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_linemen_deleted_by_id_d86587ed ON public.substation_linemen USING btree (deleted_by_id);


--
-- Name: substation_linemen_sub_station_id_e2412db4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_linemen_sub_station_id_e2412db4 ON public.substation_linemen USING btree (sub_station_id);


--
-- Name: substation_lines_circle_id_25bd1efc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lines_circle_id_25bd1efc ON public.substation_lines USING btree (circle_id);


--
-- Name: substation_lines_division_id_8e5234d2; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lines_division_id_8e5234d2 ON public.substation_lines USING btree (division_id);


--
-- Name: substation_lines_region_id_ff32108f; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lines_region_id_ff32108f ON public.substation_lines USING btree (region_id);


--
-- Name: substation_lines_sub_division_id_56252d71; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lines_sub_division_id_56252d71 ON public.substation_lines USING btree (sub_division_id);


--
-- Name: substation_lines_sub_station_id_fe5edd8c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lines_sub_station_id_fe5edd8c ON public.substation_lines USING btree (sub_station_id);


--
-- Name: substation_lines_zone_id_bf8a8474; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_lines_zone_id_bf8a8474 ON public.substation_lines USING btree (zone_id);


--
-- Name: substation_sld_documents_deleted_by_id_258eca55; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_sld_documents_deleted_by_id_258eca55 ON public.substation_sld_documents USING btree (deleted_by_id);


--
-- Name: substation_sld_documents_sub_station_id_66bb7d7a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_sld_documents_sub_station_id_66bb7d7a ON public.substation_sld_documents USING btree (sub_station_id);


--
-- Name: substation_sld_documents_uploaded_by_id_6d1adc44; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_sld_documents_uploaded_by_id_6d1adc44 ON public.substation_sld_documents USING btree (uploaded_by_id);


--
-- Name: substation_survey_completed_marked_by_id_eca74518; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_survey_completed_marked_by_id_eca74518 ON public.substation_survey_completed USING btree (marked_by_id);


--
-- Name: substation_survey_data_collected_marked_by_id_fbbe99ce; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_survey_data_collected_marked_by_id_fbbe99ce ON public.substation_survey_data_collected USING btree (marked_by_id);


--
-- Name: substation_survey_notifica_substation_id_5405f734; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_survey_notifica_substation_id_5405f734 ON public.substation_survey_notifications_sub_stations USING btree (substation_id);


--
-- Name: substation_survey_notifica_substationsurveynotificati_bbd39c37; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_survey_notifica_substationsurveynotificati_bbd39c37 ON public.substation_survey_notifications_sub_stations USING btree (substationsurveynotification_id);


--
-- Name: substation_survey_notifications_initiated_by_id_8ffe1a97; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_survey_notifications_initiated_by_id_8ffe1a97 ON public.substation_survey_notifications USING btree (initiated_by_id);


--
-- Name: substation_survey_readiness_marked_ready_by_id_13cea885; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substation_survey_readiness_marked_ready_by_id_13cea885 ON public.substation_survey_readiness USING btree (marked_ready_by_id);


--
-- Name: substations_asset_id_d28776cb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_asset_id_d28776cb ON public.substations USING btree (asset_id);


--
-- Name: substations_circle_id_005be590; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_circle_id_005be590 ON public.substations USING btree (circle_id);


--
-- Name: substations_division_id_06fc0ea1; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_division_id_06fc0ea1 ON public.substations USING btree (division_id);


--
-- Name: substations_feeder_id_ac050279; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_feeder_id_ac050279 ON public.substations USING btree (feeder_id);


--
-- Name: substations_region_id_4c6cf0c4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_region_id_4c6cf0c4 ON public.substations USING btree (region_id);


--
-- Name: substations_site_id_38de59ee; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_site_id_38de59ee ON public.substations USING btree (site_id);


--
-- Name: substations_sub_division_id_330f4643; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_sub_division_id_330f4643 ON public.substations USING btree (sub_division_id);


--
-- Name: substations_sub_station_id_80809734; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_sub_station_id_80809734 ON public.substations USING btree (sub_station_id);


--
-- Name: substations_zone_id_a6651877; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX substations_zone_id_a6651877 ON public.substations USING btree (zone_id);


--
-- Name: switch_asset_id_e7cdf34b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_asset_id_e7cdf34b ON public.switch USING btree (asset_id);


--
-- Name: switch_feeder_id_1_fdbdf161; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_feeder_id_1_fdbdf161 ON public.switch USING btree (feeder_id_1);


--
-- Name: switch_feeder_id_2_6e6cc9b3; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_feeder_id_2_6e6cc9b3 ON public.switch USING btree (feeder_id_2);


--
-- Name: switch_gear_asset_id_d55d24d7; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_gear_asset_id_d55d24d7 ON public.switch_gear USING btree (asset_id);


--
-- Name: switch_gear_feeder_id_1_a1d29014; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_gear_feeder_id_1_a1d29014 ON public.switch_gear USING btree (feeder_id_1);


--
-- Name: switch_gear_feeder_id_2_5062728e; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_gear_feeder_id_2_5062728e ON public.switch_gear USING btree (feeder_id_2);


--
-- Name: switch_gear_site_id_2266cffe; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_gear_site_id_2266cffe ON public.switch_gear USING btree (site_id);


--
-- Name: switch_site_id_e2786c5d; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX switch_site_id_e2786c5d ON public.switch USING btree (site_id);


--
-- Name: uniq_line_fuse_per_dtc; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uniq_line_fuse_per_dtc ON public.lines USING btree (dtc_id, fuse) WHERE (is_delete = 0);


--
-- Name: uniq_override_cable_per_connection; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uniq_override_cable_per_connection ON public.override_cable USING btree (asset_connection_id, cable_id) WHERE (is_delete = 0);


--
-- Name: uniq_override_feeder_per_connection; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uniq_override_feeder_per_connection ON public.override_feeder USING btree (asset_connection_id, feeder_id) WHERE (is_delete = 0);


--
-- Name: uniq_override_line_per_connection; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uniq_override_line_per_connection ON public.override_line USING btree (asset_connection_id, line_id) WHERE (is_delete = 0);


--
-- Name: uniq_override_substation_line_per_connection; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uniq_override_substation_line_per_connection ON public.override_substation_line USING btree (asset_connection_id, substation_line_id) WHERE (is_delete = 0);


--
-- Name: uniq_substation_line_code_per_substation; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uniq_substation_line_code_per_substation ON public.substation_lines USING btree (sub_station_id, code) WHERE (is_delete = 0);


--
-- Name: unique_site_latitude_longitude; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX unique_site_latitude_longitude ON public.sites USING btree (latitude, longitude) WHERE (NOT "isDelete");


--
-- Name: user_auth_events_user_id_d60d67ef; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX user_auth_events_user_id_d60d67ef ON public.user_auth_events USING btree (user_id);


--
-- Name: user_hierarchy_assignment_hierarchy_level_id_bef6343c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX user_hierarchy_assignment_hierarchy_level_id_bef6343c ON public.user_role_master_assignments USING btree (scope_level_id);


--
-- Name: user_hierarchy_assignment_user_id_a037a315; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX user_hierarchy_assignment_user_id_a037a315 ON public.user_role_master_assignments USING btree (user_id);


--
-- Name: usr_role_mas_circle_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_circle_idx ON public.user_role_master_assignments USING btree (circle_id);


--
-- Name: usr_role_mas_division_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_division_idx ON public.user_role_master_assignments USING btree (division_id);


--
-- Name: usr_role_mas_feeder_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_feeder_idx ON public.user_role_master_assignments USING btree (feeder_id);


--
-- Name: usr_role_mas_region_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_region_idx ON public.user_role_master_assignments USING btree (region_id);


--
-- Name: usr_role_mas_scope_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_scope_idx ON public.user_role_master_assignments USING btree (scope_level_id);


--
-- Name: usr_role_mas_sub_div_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_sub_div_idx ON public.user_role_master_assignments USING btree (sub_division_id);


--
-- Name: usr_role_mas_sub_stat_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_sub_stat_idx ON public.user_role_master_assignments USING btree (sub_station_id);


--
-- Name: usr_role_mas_user_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_user_idx ON public.user_role_master_assignments USING btree (user_id);


--
-- Name: usr_role_mas_zone_idx; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX usr_role_mas_zone_idx ON public.user_role_master_assignments USING btree (zone_id);


--
-- Name: zone_region_id_d806a9c4; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX zone_region_id_d806a9c4 ON public.zones USING btree (region_id);


--
-- Name: zone_zone_code_902d81de_like; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX zone_zone_code_902d81de_like ON public.zones USING btree (code varchar_pattern_ops);


--
-- Name: distribution_transformer_master trg_sync_dt_master_nin_to_assets; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_sync_dt_master_nin_to_assets AFTER UPDATE OF nin ON public.distribution_transformer_master FOR EACH ROW WHEN ((((new.nin)::text IS DISTINCT FROM (old.nin)::text) AND (new.nin IS NOT NULL))) EXECUTE FUNCTION public.sync_dt_master_nin_to_assets();


--
-- Name: assets trg_sync_new_asset_nin_from_master; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_sync_new_asset_nin_from_master BEFORE INSERT ON public.assets FOR EACH ROW WHEN (((new.asset_type)::text = ANY (ARRAY[('DISTRIBUTION_TRANSFORMER'::character varying)::text, ('SUB_STATION'::character varying)::text]))) EXECUTE FUNCTION public.sync_new_asset_nin_from_master();


--
-- Name: sub_stations trg_sync_substation_code_to_assets; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_sync_substation_code_to_assets AFTER UPDATE OF code ON public.sub_stations FOR EACH ROW WHEN ((((new.code)::text IS DISTINCT FROM (old.code)::text) AND (new.code IS NOT NULL))) EXECUTE FUNCTION public.sync_substation_code_to_assets();


--
-- Name: asset_connections asset_connections_cable_master_id_a6740e02_fk_cable_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_connections
    ADD CONSTRAINT asset_connections_cable_master_id_a6740e02_fk_cable_id FOREIGN KEY (cable_master_id) REFERENCES public.cable(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_connections asset_connections_continues_connection_830f7cac_fk_asset_con; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_connections
    ADD CONSTRAINT asset_connections_continues_connection_830f7cac_fk_asset_con FOREIGN KEY (continues_connection_id) REFERENCES public.asset_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_connections asset_connections_from_asset_id_7367ab24_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_connections
    ADD CONSTRAINT asset_connections_from_asset_id_7367ab24_fk_assets_id FOREIGN KEY (from_asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_connections asset_connections_substation_line_id_a39574fe_fk_substatio; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_connections
    ADD CONSTRAINT asset_connections_substation_line_id_a39574fe_fk_substatio FOREIGN KEY (substation_line_id) REFERENCES public.substation_lines(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_connections asset_connections_to_asset_id_add7996b_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_connections
    ADD CONSTRAINT asset_connections_to_asset_id_add7996b_fk_assets_id FOREIGN KEY (to_asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_log_changes asset_log_changes_log_id_3b7c9552_fk_asset_logs_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_log_changes
    ADD CONSTRAINT asset_log_changes_log_id_3b7c9552_fk_asset_logs_id FOREIGN KEY (log_id) REFERENCES public.asset_logs(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_logs asset_logs_asset_id_55aab58f_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_logs
    ADD CONSTRAINT asset_logs_asset_id_55aab58f_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_logs asset_logs_changed_by_id_1dcc5e8b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_logs
    ADD CONSTRAINT asset_logs_changed_by_id_1dcc5e8b_fk_auth_user_id FOREIGN KEY (changed_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: asset_logs asset_logs_site_id_82d14f30_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.asset_logs
    ADD CONSTRAINT asset_logs_site_id_82d14f30_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: assets assets_asset_type_id_21c80ec7_fk_asset_type_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT assets_asset_type_id_21c80ec7_fk_asset_type_id FOREIGN KEY (asset_type_id) REFERENCES public.asset_type(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: assets assets_parent_asset_id_13c6214b_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT assets_parent_asset_id_13c6214b_fk_assets_id FOREIGN KEY (parent_asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: assets assets_site_id_a6d1efdf_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT assets_site_id_a6d1efdf_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_group_permissions auth_group_permissio_permission_id_84c5c92e_fk_auth_perm; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissio_permission_id_84c5c92e_fk_auth_perm FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_group_permissions auth_group_permissions_group_id_b120cbf9_fk_auth_group_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_b120cbf9_fk_auth_group_id FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_permission auth_permission_content_type_id_2f476e4b_fk_django_co; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_2f476e4b_fk_django_co FOREIGN KEY (content_type_id) REFERENCES public.django_content_type(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_groups auth_user_groups_group_id_97559544_fk_auth_group_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_group_id_97559544_fk_auth_group_id FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_groups auth_user_groups_user_id_6a12ed8b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_user_id_6a12ed8b_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user auth_user_role_id_fk_role; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user
    ADD CONSTRAINT auth_user_role_id_fk_role FOREIGN KEY (role_id) REFERENCES public.role(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_user_permissions auth_user_user_permi_permission_id_1fbb5f2c_fk_auth_perm; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permi_permission_id_1fbb5f2c_fk_auth_perm FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_user_permissions auth_user_user_permissions_user_id_a95ead1b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_user_id_a95ead1b_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: authtoken_token authtoken_token_user_id_35299eff_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.authtoken_token
    ADD CONSTRAINT authtoken_token_user_id_35299eff_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: busbar busbar_asset_id_1e71d5de_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.busbar
    ADD CONSTRAINT busbar_asset_id_1e71d5de_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: busbar busbar_feeder_id_1_1f36169e_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.busbar
    ADD CONSTRAINT busbar_feeder_id_1_1f36169e_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: busbar busbar_feeder_id_2_7257e5b3_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.busbar
    ADD CONSTRAINT busbar_feeder_id_2_7257e5b3_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: busbar busbar_power_transformer_id_6d1bb3e2_fk_power_transformer_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.busbar
    ADD CONSTRAINT busbar_power_transformer_id_6d1bb3e2_fk_power_transformer_id FOREIGN KEY (power_transformer_id) REFERENCES public.power_transformer(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: busbar busbar_site_id_963af699_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.busbar
    ADD CONSTRAINT busbar_site_id_963af699_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: cable cable_asset_id_89db3034_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable
    ADD CONSTRAINT cable_asset_id_89db3034_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: cable cable_feeder_id_main_46a19f2f_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable
    ADD CONSTRAINT cable_feeder_id_main_46a19f2f_fk_feeders_id FOREIGN KEY (feeder_id_main) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: cable cable_feeder_id_standby_2616a5ea_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable
    ADD CONSTRAINT cable_feeder_id_standby_2616a5ea_fk_feeders_id FOREIGN KEY (feeder_id_standby) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: cable_joint cable_joint_asset_id_960632e7_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable_joint
    ADD CONSTRAINT cable_joint_asset_id_960632e7_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: cable_joint cable_joint_site_id_7047652e_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable_joint
    ADD CONSTRAINT cable_joint_site_id_7047652e_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: cable cable_site_id_157c58e8_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cable
    ADD CONSTRAINT cable_site_id_157c58e8_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: capacitor_bank capacitor_bank_asset_id_2c58c8a1_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.capacitor_bank
    ADD CONSTRAINT capacitor_bank_asset_id_2c58c8a1_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: capacitor_bank capacitor_bank_site_id_ba12b6c3_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.capacitor_bank
    ADD CONSTRAINT capacitor_bank_site_id_ba12b6c3_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: circles circle_region_id_0f55ddea_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circles
    ADD CONSTRAINT circle_region_id_0f55ddea_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: circles circle_zone_id_296abfec_fk_zone_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circles
    ADD CONSTRAINT circle_zone_id_296abfec_fk_zone_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: circuit_breaker circuit_breaker_asset_id_54e01107_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circuit_breaker
    ADD CONSTRAINT circuit_breaker_asset_id_54e01107_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: circuit_breaker circuit_breaker_power_transformer_id_37b0c983_fk_power_tra; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circuit_breaker
    ADD CONSTRAINT circuit_breaker_power_transformer_id_37b0c983_fk_power_tra FOREIGN KEY (power_transformer_id) REFERENCES public.power_transformer(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: circuit_breaker circuit_breaker_site_id_8becc9bb_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.circuit_breaker
    ADD CONSTRAINT circuit_breaker_site_id_8becc9bb_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: connection_logs connection_logs_changed_by_id_9348a685_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_changed_by_id_9348a685_fk_auth_user_id FOREIGN KEY (changed_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: connection_logs connection_logs_connection_id_75b3a85c_fk_asset_connections_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_connection_id_75b3a85c_fk_asset_connections_id FOREIGN KEY (connection_id) REFERENCES public.asset_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: connection_logs connection_logs_from_asset_id_cd76dec0_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_from_asset_id_cd76dec0_fk_assets_id FOREIGN KEY (from_asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: connection_logs connection_logs_from_site_id_ff499f94_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_from_site_id_ff499f94_fk_sites_id FOREIGN KEY (from_site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: connection_logs connection_logs_to_asset_id_13448bbe_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_to_asset_id_13448bbe_fk_assets_id FOREIGN KEY (to_asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: connection_logs connection_logs_to_site_id_276a07f2_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.connection_logs
    ADD CONSTRAINT connection_logs_to_site_id_276a07f2_fk_sites_id FOREIGN KEY (to_site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: current_transformer current_transformer_asset_id_8a46deb6_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.current_transformer
    ADD CONSTRAINT current_transformer_asset_id_8a46deb6_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: current_transformer current_transformer_feeder_id_1_75643c21_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.current_transformer
    ADD CONSTRAINT current_transformer_feeder_id_1_75643c21_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: current_transformer current_transformer_feeder_id_2_f16367f9_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.current_transformer
    ADD CONSTRAINT current_transformer_feeder_id_2_f16367f9_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: current_transformer current_transformer_site_id_defc9f60_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.current_transformer
    ADD CONSTRAINT current_transformer_site_id_defc9f60_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: device_tokens device_tokens_user_id_e45e697f_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.device_tokens
    ADD CONSTRAINT device_tokens_user_id_e45e697f_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_box distribution_box_asset_id_912b6742_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_box
    ADD CONSTRAINT distribution_box_asset_id_912b6742_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_box distribution_box_site_id_ab68d0bb_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_box
    ADD CONSTRAINT distribution_box_site_id_ab68d0bb_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_circle_id_62d64e1e_fk_circles_i; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_circle_id_62d64e1e_fk_circles_i FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_division_id_dd1bac62_fk_divisions; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_division_id_dd1bac62_fk_divisions FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_feeder_1_id_c323eccf_fk_feeders_i; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_feeder_1_id_c323eccf_fk_feeders_i FOREIGN KEY (feeder_1_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_feeder_2_id_d6932cac_fk_feeders_i; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_feeder_2_id_d6932cac_fk_feeders_i FOREIGN KEY (feeder_2_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_feeder_id_394fde96_fk_feeders_i; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_feeder_id_394fde96_fk_feeders_i FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_region_id_694c73fd_fk_regions_i; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_region_id_694c73fd_fk_regions_i FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_sub_division_id_44a72f70_fk_sub_divis; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_sub_division_id_44a72f70_fk_sub_divis FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transfo_sub_station_id_ad870359_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transfo_sub_station_id_ad870359_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer distribution_transformer_asset_id_ffc63eac_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer
    ADD CONSTRAINT distribution_transformer_asset_id_ffc63eac_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer distribution_transformer_feeder_id_1_bdd277ac_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer
    ADD CONSTRAINT distribution_transformer_feeder_id_1_bdd277ac_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer distribution_transformer_feeder_id_2_607c854a_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer
    ADD CONSTRAINT distribution_transformer_feeder_id_2_607c854a_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer_master distribution_transformer_master_zone_id_95396fe2_fk_zones_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer_master
    ADD CONSTRAINT distribution_transformer_master_zone_id_95396fe2_fk_zones_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: distribution_transformer distribution_transformer_site_id_3709f443_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.distribution_transformer
    ADD CONSTRAINT distribution_transformer_site_id_3709f443_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: district_police_verification_documents district_police_veri_deleted_by_id_875e0e7b_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.district_police_verification_documents
    ADD CONSTRAINT district_police_veri_deleted_by_id_875e0e7b_fk_auth_user FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: district_police_verification_documents district_police_veri_uploaded_by_id_8797b357_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.district_police_verification_documents
    ADD CONSTRAINT district_police_veri_uploaded_by_id_8797b357_fk_auth_user FOREIGN KEY (uploaded_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: divisions division_circle_id_1095d116_fk_circle_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.divisions
    ADD CONSTRAINT division_circle_id_1095d116_fk_circle_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: divisions division_region_id_759e49e9_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.divisions
    ADD CONSTRAINT division_region_id_759e49e9_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: divisions division_zone_id_2391a83e_fk_zone_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.divisions
    ADD CONSTRAINT division_zone_id_2391a83e_fk_zone_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: django_admin_log django_admin_log_content_type_id_c4bce8eb_fk_django_co; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_admin_log
    ADD CONSTRAINT django_admin_log_content_type_id_c4bce8eb_fk_django_co FOREIGN KEY (content_type_id) REFERENCES public.django_content_type(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: django_admin_log django_admin_log_user_id_c564eba6_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.django_admin_log
    ADD CONSTRAINT django_admin_log_user_id_c564eba6_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: dtc_meter_photo_records dtc_meter_photo_records_created_by_id_95fa6029_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dtc_meter_photo_records
    ADD CONSTRAINT dtc_meter_photo_records_created_by_id_95fa6029_fk_auth_user_id FOREIGN KEY (created_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: dtc_meter_photo_records dtc_meter_photo_records_deleted_by_id_61cf836e_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dtc_meter_photo_records
    ADD CONSTRAINT dtc_meter_photo_records_deleted_by_id_61cf836e_fk_auth_user_id FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: dtc_meter_photos dtc_meter_photos_dtc_meter_photo_reco_f3b824d5_fk_dtc_meter; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.dtc_meter_photos
    ADD CONSTRAINT dtc_meter_photos_dtc_meter_photo_reco_f3b824d5_fk_dtc_meter FOREIGN KEY (dtc_meter_photo_record_id) REFERENCES public.dtc_meter_photo_records(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: earth_switch earth_switch_asset_id_e5575a6b_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.earth_switch
    ADD CONSTRAINT earth_switch_asset_id_e5575a6b_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: earth_switch earth_switch_feeder_id_main_0fa1b757_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.earth_switch
    ADD CONSTRAINT earth_switch_feeder_id_main_0fa1b757_fk_feeders_id FOREIGN KEY (feeder_id_main) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: earth_switch earth_switch_site_id_10bbe03e_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.earth_switch
    ADD CONSTRAINT earth_switch_site_id_10bbe03e_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeders feeder_circle_id_5dcbb31a_fk_circle_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_circle_id_5dcbb31a_fk_circle_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeders feeder_division_id_cfa0fc16_fk_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_division_id_cfa0fc16_fk_division_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeder_inspection_notifications feeder_inspection_no_feeder_id_993937c8_fk_feeders_i; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications
    ADD CONSTRAINT feeder_inspection_no_feeder_id_993937c8_fk_feeders_i FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeder_inspection_notifications_recipients feeder_inspection_no_feederinspectionnoti_5ce91294_fk_feeder_in; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications_recipients
    ADD CONSTRAINT feeder_inspection_no_feederinspectionnoti_5ce91294_fk_feeder_in FOREIGN KEY (feederinspectionnotification_id) REFERENCES public.feeder_inspection_notifications(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeder_inspection_notifications feeder_inspection_no_initiated_by_id_613818c4_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications
    ADD CONSTRAINT feeder_inspection_no_initiated_by_id_613818c4_fk_auth_user FOREIGN KEY (initiated_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeder_inspection_notifications_recipients feeder_inspection_no_user_id_2585f50a_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_inspection_notifications_recipients
    ADD CONSTRAINT feeder_inspection_no_user_id_2585f50a_fk_auth_user FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeder_pillar feeder_pillar_asset_id_e1e50539_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_pillar
    ADD CONSTRAINT feeder_pillar_asset_id_e1e50539_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeder_pillar feeder_pillar_site_id_83abff52_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeder_pillar
    ADD CONSTRAINT feeder_pillar_site_id_83abff52_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeders feeder_region_id_bc0cad40_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_region_id_bc0cad40_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeders feeder_sub_division_id_34d6c68c_fk_sub_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_sub_division_id_34d6c68c_fk_sub_division_id FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeders feeder_sub_station_id_14ea6b3d_fk_sub_station_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_sub_station_id_14ea6b3d_fk_sub_station_id FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: feeders feeder_zone_id_edae8510_fk_zone_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.feeders
    ADD CONSTRAINT feeder_zone_id_edae8510_fk_zone_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: fuse fuse_asset_id_bee80fd7_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fuse
    ADD CONSTRAINT fuse_asset_id_bee80fd7_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: fuse fuse_site_id_174487a5_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.fuse
    ADD CONSTRAINT fuse_site_id_174487a5_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: incoming_feeder incoming_feeder_asset_id_3899b4f1_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incoming_feeder
    ADD CONSTRAINT incoming_feeder_asset_id_3899b4f1_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: incoming_feeder incoming_feeder_site_id_1710a7d6_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.incoming_feeder
    ADD CONSTRAINT incoming_feeder_site_id_1710a7d6_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lightning_arrestor lightning_arrestor_asset_id_b1bbe11d_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lightning_arrestor
    ADD CONSTRAINT lightning_arrestor_asset_id_b1bbe11d_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lightning_arrestor lightning_arrestor_feeder_id_1_eb007e67_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lightning_arrestor
    ADD CONSTRAINT lightning_arrestor_feeder_id_1_eb007e67_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lightning_arrestor lightning_arrestor_feeder_id_2_3f441d36_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lightning_arrestor
    ADD CONSTRAINT lightning_arrestor_feeder_id_2_3f441d36_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lightning_arrestor lightning_arrestor_site_id_09e3ed7d_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lightning_arrestor
    ADD CONSTRAINT lightning_arrestor_site_id_09e3ed7d_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: line_feeder line_feeder_asset_id_acac862e_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_feeder
    ADD CONSTRAINT line_feeder_asset_id_acac862e_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: line_feeder line_feeder_site_id_4bdbac72_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_feeder
    ADD CONSTRAINT line_feeder_site_id_4bdbac72_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: line_feeder line_feeder_substation_id_11ac0adc_fk_sub_stations_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.line_feeder
    ADD CONSTRAINT line_feeder_substation_id_11ac0adc_fk_sub_stations_id FOREIGN KEY (substation_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_circle_id_b5b6ea9c_fk_circles_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_circle_id_b5b6ea9c_fk_circles_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_division_id_bb188f62_fk_divisions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_division_id_bb188f62_fk_divisions_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_dtc_id_928ab369_fk_distribution_transformer_master_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_dtc_id_928ab369_fk_distribution_transformer_master_id FOREIGN KEY (dtc_id) REFERENCES public.distribution_transformer_master(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_feeder_id_18d12f27_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_feeder_id_18d12f27_fk_feeders_id FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_region_id_cd7aa3d8_fk_regions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_region_id_cd7aa3d8_fk_regions_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_sub_division_id_df349c96_fk_sub_divisions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_sub_division_id_df349c96_fk_sub_divisions_id FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_sub_station_id_d2216d9f_fk_sub_stations_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_sub_station_id_d2216d9f_fk_sub_stations_id FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: lines lines_zone_id_5462df68_fk_zones_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lines
    ADD CONSTRAINT lines_zone_id_5462df68_fk_zones_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: login_otps login_otps_user_id_779bc7af_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.login_otps
    ADD CONSTRAINT login_otps_user_id_779bc7af_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: menu_actions menu_actions_menu_id_8414ba6b_fk_menus_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menu_actions
    ADD CONSTRAINT menu_actions_menu_id_8414ba6b_fk_menus_id FOREIGN KEY (menu_id) REFERENCES public.menus(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: menus menus_parent_id_52b006c5_fk_menus_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.menus
    ADD CONSTRAINT menus_parent_id_52b006c5_fk_menus_id FOREIGN KEY (parent_id) REFERENCES public.menus(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: meter meter_asset_id_cd54a5df_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.meter
    ADD CONSTRAINT meter_asset_id_cd54a5df_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: meter meter_feeder_id_1_aa875e6b_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.meter
    ADD CONSTRAINT meter_feeder_id_1_aa875e6b_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: meter meter_feeder_id_2_46c32110_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.meter
    ADD CONSTRAINT meter_feeder_id_2_46c32110_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: meter meter_site_id_acaf441b_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.meter
    ADD CONSTRAINT meter_site_id_acaf441b_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: notifications notifications_recipient_id_e1133bac_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_recipient_id_e1133bac_fk_auth_user_id FOREIGN KEY (recipient_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: notifications notifications_review_comment_id_a9044b93_fk_site_revi; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_review_comment_id_a9044b93_fk_site_revi FOREIGN KEY (review_comment_id) REFERENCES public.site_review_comments(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: notifications notifications_site_id_112a6330_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_site_id_112a6330_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: notifications notifications_submission_id_73356de6_fk_site_appr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT notifications_submission_id_73356de6_fk_site_appr FOREIGN KEY (submission_id) REFERENCES public.site_approval_submission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_cable override_cable_asset_connection_id_5bcc0368_fk_asset_con; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_cable
    ADD CONSTRAINT override_cable_asset_connection_id_5bcc0368_fk_asset_con FOREIGN KEY (asset_connection_id) REFERENCES public.asset_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_cable override_cable_cable_id_5ef74400_fk_cable_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_cable
    ADD CONSTRAINT override_cable_cable_id_5ef74400_fk_cable_id FOREIGN KEY (cable_id) REFERENCES public.cable(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_feeder override_feeder_asset_connection_id_87b00c55_fk_asset_con; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_feeder
    ADD CONSTRAINT override_feeder_asset_connection_id_87b00c55_fk_asset_con FOREIGN KEY (asset_connection_id) REFERENCES public.asset_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_feeder override_feeder_feeder_id_5f6c26ba_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_feeder
    ADD CONSTRAINT override_feeder_feeder_id_5f6c26ba_fk_feeders_id FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_line override_line_asset_connection_id_6d3c04f8_fk_asset_con; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_line
    ADD CONSTRAINT override_line_asset_connection_id_6d3c04f8_fk_asset_con FOREIGN KEY (asset_connection_id) REFERENCES public.asset_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_line override_line_line_id_5ef9f20a_fk_lines_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_line
    ADD CONSTRAINT override_line_line_id_5ef9f20a_fk_lines_id FOREIGN KEY (line_id) REFERENCES public.lines(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_substation_line override_substation__asset_connection_id_ffd7fd67_fk_asset_con; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_substation_line
    ADD CONSTRAINT override_substation__asset_connection_id_ffd7fd67_fk_asset_con FOREIGN KEY (asset_connection_id) REFERENCES public.asset_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: override_substation_line override_substation__substation_line_id_9b9febb3_fk_substatio; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.override_substation_line
    ADD CONSTRAINT override_substation__substation_line_id_9b9febb3_fk_substatio FOREIGN KEY (substation_line_id) REFERENCES public.substation_lines(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_asset pole_asset_asset_id_a4b950ab_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_asset
    ADD CONSTRAINT pole_asset_asset_id_a4b950ab_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_asset pole_asset_site_id_1e77c5d9_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_asset
    ADD CONSTRAINT pole_asset_site_id_1e77c5d9_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_images_from_mobile pole_images_from_mobile_feeder_id_5d3130b1_fk_feeder_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_images_from_mobile
    ADD CONSTRAINT pole_images_from_mobile_feeder_id_5d3130b1_fk_feeder_id FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_images_from_mobile pole_images_from_mobile_user_id_9e83e8be_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_images_from_mobile
    ADD CONSTRAINT pole_images_from_mobile_user_id_9e83e8be_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_mobile_images_urls pole_mobile_images_u_upload_id_004db7f2_fk_pole_imag; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_mobile_images_urls
    ADD CONSTRAINT pole_mobile_images_u_upload_id_004db7f2_fk_pole_imag FOREIGN KEY (upload_id) REFERENCES public.pole_images_from_mobile(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_mobile_images_urls pole_mobile_images_urls_user_id_eb086a75_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_mobile_images_urls
    ADD CONSTRAINT pole_mobile_images_urls_user_id_eb086a75_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_type pole_type_created_by_id_036bdd21_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_type
    ADD CONSTRAINT pole_type_created_by_id_036bdd21_fk_auth_user_id FOREIGN KEY (created_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_type pole_type_deleted_by_id_92625312_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_type
    ADD CONSTRAINT pole_type_deleted_by_id_92625312_fk_auth_user_id FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: pole_type pole_type_updated_by_id_34c000ca_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pole_type
    ADD CONSTRAINT pole_type_updated_by_id_34c000ca_fk_auth_user_id FOREIGN KEY (updated_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_apitoken poles_apitoken_user_id_b5cf1acc_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_apitoken
    ADD CONSTRAINT poles_apitoken_user_id_b5cf1acc_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_images poles_images_pole_id_305accde_fk_poles_pole_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_images
    ADD CONSTRAINT poles_images_pole_id_305accde_fk_poles_pole_id FOREIGN KEY (pole_id) REFERENCES public.poles_pole(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_circle_id_f957fa87_fk_circle_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_circle_id_f957fa87_fk_circle_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_created_by_fe1f91cf_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_created_by_fe1f91cf_fk_auth_user_id FOREIGN KEY (created_by) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_deleted_by_a9a922ee_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_deleted_by_a9a922ee_fk_auth_user_id FOREIGN KEY (deleted_by) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_division_id_0839acab_fk_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_division_id_0839acab_fk_division_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_feeder_id_2d97e652_fk_feeder_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_feeder_id_2d97e652_fk_feeder_id FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_pole_status_id_460fce60_fk_pole_status_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_pole_status_id_460fce60_fk_pole_status_id FOREIGN KEY (pole_status_id) REFERENCES public.pole_status(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_region_id_13fd8b05_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_region_id_13fd8b05_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_subdivision_id_61ec31a7_fk_sub_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_subdivision_id_61ec31a7_fk_sub_division_id FOREIGN KEY (subdivision_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_substation_id_9eb7cf43_fk_sub_station_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_substation_id_9eb7cf43_fk_sub_station_id FOREIGN KEY (substation_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_updated_by_84eb6111_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_updated_by_84eb6111_fk_auth_user_id FOREIGN KEY (updated_by) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_pole poles_pole_zone_id_085d88cb_fk_zone_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_pole
    ADD CONSTRAINT poles_pole_zone_id_085d88cb_fk_zone_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_polerelation poles_polerelation_child_pole_id_572b0395_fk_poles_pole_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_polerelation
    ADD CONSTRAINT poles_polerelation_child_pole_id_572b0395_fk_poles_pole_id FOREIGN KEY (child_pole_id) REFERENCES public.poles_pole(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: poles_polerelation poles_polerelation_parent_pole_id_d3cd98a8_fk_poles_pole_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.poles_polerelation
    ADD CONSTRAINT poles_polerelation_parent_pole_id_d3cd98a8_fk_poles_pole_id FOREIGN KEY (parent_pole_id) REFERENCES public.poles_pole(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: police_verification_documents police_verification__deleted_by_id_1f59ddb3_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.police_verification_documents
    ADD CONSTRAINT police_verification__deleted_by_id_1f59ddb3_fk_auth_user FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: police_verification_documents police_verification__sub_station_id_67b09958_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.police_verification_documents
    ADD CONSTRAINT police_verification__sub_station_id_67b09958_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: police_verification_documents police_verification__uploaded_by_id_dea3785b_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.police_verification_documents
    ADD CONSTRAINT police_verification__uploaded_by_id_dea3785b_fk_auth_user FOREIGN KEY (uploaded_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: potential_transformer potential_transformer_asset_id_3451ece2_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.potential_transformer
    ADD CONSTRAINT potential_transformer_asset_id_3451ece2_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: potential_transformer potential_transformer_site_id_073c9161_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.potential_transformer
    ADD CONSTRAINT potential_transformer_site_id_073c9161_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: power_transformer power_transformer_asset_id_f4d09825_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.power_transformer
    ADD CONSTRAINT power_transformer_asset_id_f4d09825_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: power_transformer power_transformer_site_id_d89670a5_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.power_transformer
    ADD CONSTRAINT power_transformer_site_id_d89670a5_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: reactor reactor_asset_id_cc5e3b56_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reactor
    ADD CONSTRAINT reactor_asset_id_cc5e3b56_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: reactor reactor_site_id_c714b399_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.reactor
    ADD CONSTRAINT reactor_site_id_c714b399_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: rmu rmu_asset_id_7b866f77_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rmu
    ADD CONSTRAINT rmu_asset_id_7b866f77_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: rmu rmu_site_id_4bd47631_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rmu
    ADD CONSTRAINT rmu_site_id_4bd47631_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role role_created_by_id_bffd5752_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_created_by_id_bffd5752_fk_auth_user_id FOREIGN KEY (created_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role role_deleted_by_id_86e0e270_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_deleted_by_id_86e0e270_fk_auth_user_id FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role role_master_data_scope_id_fk_access_scope_levels; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_master_data_scope_id_fk_access_scope_levels FOREIGN KEY (master_data_scope_id) REFERENCES public.access_scope_levels(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role role_parent_role_id_a3d7080f_fk_role_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_parent_role_id_a3d7080f_fk_role_id FOREIGN KEY (parent_role_id) REFERENCES public.role(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role_permissions role_permission_role_id_877a80a4_fk_role_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permission_role_id_877a80a4_fk_role_id FOREIGN KEY (role_id) REFERENCES public.role(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role_permissions role_permissions_created_by_f5db152b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_created_by_f5db152b_fk_auth_user_id FOREIGN KEY (created_by) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role_permissions role_permissions_menu_action_id_ec9c2947_fk_menu_actions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_menu_action_id_ec9c2947_fk_menu_actions_id FOREIGN KEY (menu_action_id) REFERENCES public.menu_actions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role_permissions role_permissions_updated_by_d3ce420b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role_permissions
    ADD CONSTRAINT role_permissions_updated_by_d3ce420b_fk_auth_user_id FOREIGN KEY (updated_by) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: role role_updated_by_id_883ac6ff_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.role
    ADD CONSTRAINT role_updated_by_id_883ac6ff_fk_auth_user_id FOREIGN KEY (updated_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: schedule_survey_emails schedule_survey_emai_sub_station_id_31b721f4_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.schedule_survey_emails
    ADD CONSTRAINT schedule_survey_emai_sub_station_id_31b721f4_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: schedule_survey_emails schedule_survey_emails_sent_by_id_2ff15c3b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.schedule_survey_emails
    ADD CONSTRAINT schedule_survey_emails_sent_by_id_2ff15c3b_fk_auth_user_id FOREIGN KEY (sent_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: service_point service_point_asset_id_0adbffcb_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_point
    ADD CONSTRAINT service_point_asset_id_0adbffcb_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: service_point service_point_feeder_id_1_c26c031d_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_point
    ADD CONSTRAINT service_point_feeder_id_1_c26c031d_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: service_point service_point_feeder_id_2_1d283175_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_point
    ADD CONSTRAINT service_point_feeder_id_2_1d283175_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: service_point service_point_site_id_2af24fd5_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_point
    ADD CONSTRAINT service_point_site_id_2af24fd5_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: shunt_capacitor shunt_capacitor_asset_id_28820df3_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shunt_capacitor
    ADD CONSTRAINT shunt_capacitor_asset_id_28820df3_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: shunt_capacitor shunt_capacitor_feeder_id_1_b4f45fd0_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shunt_capacitor
    ADD CONSTRAINT shunt_capacitor_feeder_id_1_b4f45fd0_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: shunt_capacitor shunt_capacitor_feeder_id_2_3139d6ff_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shunt_capacitor
    ADD CONSTRAINT shunt_capacitor_feeder_id_2_3139d6ff_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: shunt_capacitor shunt_capacitor_site_id_3d4c61f0_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.shunt_capacitor
    ADD CONSTRAINT shunt_capacitor_site_id_3d4c61f0_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_audit_log site_approval_audit__from_level_id_60072560_fk_access_sc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_audit_log
    ADD CONSTRAINT site_approval_audit__from_level_id_60072560_fk_access_sc FOREIGN KEY (from_level_id) REFERENCES public.access_scope_levels(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_audit_log site_approval_audit__submission_id_e45a41a3_fk_site_appr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_audit_log
    ADD CONSTRAINT site_approval_audit__submission_id_e45a41a3_fk_site_appr FOREIGN KEY (submission_id) REFERENCES public.site_approval_submission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_audit_log site_approval_audit__to_level_id_146f9dc1_fk_access_sc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_audit_log
    ADD CONSTRAINT site_approval_audit__to_level_id_146f9dc1_fk_access_sc FOREIGN KEY (to_level_id) REFERENCES public.access_scope_levels(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_audit_log site_approval_audit_log_actor_id_33cdb9fc_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_audit_log
    ADD CONSTRAINT site_approval_audit_log_actor_id_33cdb9fc_fk_auth_user_id FOREIGN KEY (actor_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_request site_approval_reques_hierarchy_level_id_826b46db_fk_access_sc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_request
    ADD CONSTRAINT site_approval_reques_hierarchy_level_id_826b46db_fk_access_sc FOREIGN KEY (hierarchy_level_id) REFERENCES public.access_scope_levels(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_request site_approval_reques_submission_id_e4ad9175_fk_site_appr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_request
    ADD CONSTRAINT site_approval_reques_submission_id_e4ad9175_fk_site_appr FOREIGN KEY (submission_id) REFERENCES public.site_approval_submission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_request site_approval_request_assigned_to_id_bc0da80b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_request
    ADD CONSTRAINT site_approval_request_assigned_to_id_bc0da80b_fk_auth_user_id FOREIGN KEY (assigned_to_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_submission site_approval_submis_submitted_by_id_633e6317_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_submission
    ADD CONSTRAINT site_approval_submis_submitted_by_id_633e6317_fk_auth_user FOREIGN KEY (submitted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_submission site_approval_submission_current_role_id_495adb14_fk_role_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_submission
    ADD CONSTRAINT site_approval_submission_current_role_id_495adb14_fk_role_id FOREIGN KEY (current_role_id) REFERENCES public.role(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_approval_submission site_approval_submission_site_id_d64105e8_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_approval_submission
    ADD CONSTRAINT site_approval_submission_site_id_d64105e8_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_connections site_connections_continues_connection_8a16a68b_fk_site_conn; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_connections
    ADD CONSTRAINT site_connections_continues_connection_8a16a68b_fk_site_conn FOREIGN KEY (continues_connection_id) REFERENCES public.site_connections(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_connections site_connections_from_site_id_4ac69ba6_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_connections
    ADD CONSTRAINT site_connections_from_site_id_4ac69ba6_fk_sites_id FOREIGN KEY (from_site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_connections site_connections_to_site_id_cae917e8_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_connections
    ADD CONSTRAINT site_connections_to_site_id_cae917e8_fk_sites_id FOREIGN KEY (to_site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_images site_images_site_id_bfc38328_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_images
    ADD CONSTRAINT site_images_site_id_bfc38328_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_log_changes site_log_changes_log_id_8dc761bd_fk_site_logs_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_log_changes
    ADD CONSTRAINT site_log_changes_log_id_8dc761bd_fk_site_logs_id FOREIGN KEY (log_id) REFERENCES public.site_logs(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_logs site_logs_changed_by_id_f8b949a1_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_logs
    ADD CONSTRAINT site_logs_changed_by_id_f8b949a1_fk_auth_user_id FOREIGN KEY (changed_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_logs site_logs_site_id_e0fae20b_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_logs
    ADD CONSTRAINT site_logs_site_id_e0fae20b_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_review_comments site_review_comments_raised_by_id_510ae906_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_review_comments
    ADD CONSTRAINT site_review_comments_raised_by_id_510ae906_fk_auth_user_id FOREIGN KEY (raised_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_review_comments site_review_comments_resolved_by_id_87373f32_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_review_comments
    ADD CONSTRAINT site_review_comments_resolved_by_id_87373f32_fk_auth_user_id FOREIGN KEY (resolved_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_review_comments site_review_comments_site_id_30a26e03_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_review_comments
    ADD CONSTRAINT site_review_comments_site_id_30a26e03_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: site_videos site_videos_site_id_a7132db2_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.site_videos
    ADD CONSTRAINT site_videos_site_id_a7132db2_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: solar_plant solar_plant_asset_id_34ffaf08_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solar_plant
    ADD CONSTRAINT solar_plant_asset_id_34ffaf08_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: solar_plant solar_plant_site_id_2c3c0a45_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solar_plant
    ADD CONSTRAINT solar_plant_site_id_2c3c0a45_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_divisions sub_division_circle_id_bef04442_fk_circle_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_divisions
    ADD CONSTRAINT sub_division_circle_id_bef04442_fk_circle_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_divisions sub_division_division_id_d9290735_fk_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_divisions
    ADD CONSTRAINT sub_division_division_id_d9290735_fk_division_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_divisions sub_division_region_id_78b01d0b_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_divisions
    ADD CONSTRAINT sub_division_region_id_78b01d0b_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_division_reminder_emails sub_division_reminde_sent_by_id_b3d56e94_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_reminder_emails
    ADD CONSTRAINT sub_division_reminde_sent_by_id_b3d56e94_fk_auth_user FOREIGN KEY (sent_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_division_reminder_emails sub_division_reminde_sub_division_id_c5cf54d7_fk_sub_divis; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_reminder_emails
    ADD CONSTRAINT sub_division_reminde_sub_division_id_c5cf54d7_fk_sub_divis FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_division_schedule_survey_emails sub_division_schedul_sent_by_id_057ac223_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_schedule_survey_emails
    ADD CONSTRAINT sub_division_schedul_sent_by_id_057ac223_fk_auth_user FOREIGN KEY (sent_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_division_schedule_survey_emails sub_division_schedul_sub_division_id_13527bd8_fk_sub_divis; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_schedule_survey_emails
    ADD CONSTRAINT sub_division_schedul_sub_division_id_13527bd8_fk_sub_divis FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_division_survey_readiness sub_division_survey__marked_ready_by_id_8f4c5333_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_survey_readiness
    ADD CONSTRAINT sub_division_survey__marked_ready_by_id_8f4c5333_fk_auth_user FOREIGN KEY (marked_ready_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_division_survey_readiness sub_division_survey__sub_division_id_6d02b668_fk_sub_divis; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_division_survey_readiness
    ADD CONSTRAINT sub_division_survey__sub_division_id_6d02b668_fk_sub_divis FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_divisions sub_division_zone_id_777f12e7_fk_zone_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_divisions
    ADD CONSTRAINT sub_division_zone_id_777f12e7_fk_zone_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_stations sub_station_circle_id_818159ed_fk_circle_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_stations
    ADD CONSTRAINT sub_station_circle_id_818159ed_fk_circle_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_stations sub_station_division_id_5c8022ab_fk_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_stations
    ADD CONSTRAINT sub_station_division_id_5c8022ab_fk_division_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_stations sub_station_region_id_f67dcd7e_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_stations
    ADD CONSTRAINT sub_station_region_id_f67dcd7e_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_stations sub_station_sub_division_id_34e1b60c_fk_sub_division_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_stations
    ADD CONSTRAINT sub_station_sub_division_id_34e1b60c_fk_sub_division_id FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: sub_stations sub_station_zone_id_1589496b_fk_zone_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sub_stations
    ADD CONSTRAINT sub_station_zone_id_1589496b_fk_zone_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lineman_unavailable_emails substation_lineman_u_sent_by_id_8b0effcc_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lineman_unavailable_emails
    ADD CONSTRAINT substation_lineman_u_sent_by_id_8b0effcc_fk_auth_user FOREIGN KEY (sent_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lineman_unavailable_emails substation_lineman_u_sub_division_id_db30a50d_fk_sub_divis; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lineman_unavailable_emails
    ADD CONSTRAINT substation_lineman_u_sub_division_id_db30a50d_fk_sub_divis FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lineman_unavailable_emails substation_lineman_u_sub_station_id_bd28d563_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lineman_unavailable_emails
    ADD CONSTRAINT substation_lineman_u_sub_station_id_bd28d563_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_linemen substation_linemen_created_by_id_1dd8b972_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_linemen
    ADD CONSTRAINT substation_linemen_created_by_id_1dd8b972_fk_auth_user_id FOREIGN KEY (created_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_linemen substation_linemen_deleted_by_id_d86587ed_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_linemen
    ADD CONSTRAINT substation_linemen_deleted_by_id_d86587ed_fk_auth_user_id FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_linemen substation_linemen_sub_station_id_e2412db4_fk_sub_stations_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_linemen
    ADD CONSTRAINT substation_linemen_sub_station_id_e2412db4_fk_sub_stations_id FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lines substation_lines_circle_id_25bd1efc_fk_circles_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_circle_id_25bd1efc_fk_circles_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lines substation_lines_division_id_8e5234d2_fk_divisions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_division_id_8e5234d2_fk_divisions_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lines substation_lines_region_id_ff32108f_fk_regions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_region_id_ff32108f_fk_regions_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lines substation_lines_sub_division_id_56252d71_fk_sub_divisions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_sub_division_id_56252d71_fk_sub_divisions_id FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lines substation_lines_sub_station_id_fe5edd8c_fk_sub_stations_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_sub_station_id_fe5edd8c_fk_sub_stations_id FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_lines substation_lines_zone_id_bf8a8474_fk_zones_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_lines
    ADD CONSTRAINT substation_lines_zone_id_bf8a8474_fk_zones_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_sld_documents substation_sld_docum_sub_station_id_66bb7d7a_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_sld_documents
    ADD CONSTRAINT substation_sld_docum_sub_station_id_66bb7d7a_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_sld_documents substation_sld_docum_uploaded_by_id_6d1adc44_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_sld_documents
    ADD CONSTRAINT substation_sld_docum_uploaded_by_id_6d1adc44_fk_auth_user FOREIGN KEY (uploaded_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_sld_documents substation_sld_documents_deleted_by_id_258eca55_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_sld_documents
    ADD CONSTRAINT substation_sld_documents_deleted_by_id_258eca55_fk_auth_user_id FOREIGN KEY (deleted_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_completed substation_survey_co_marked_by_id_eca74518_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_completed
    ADD CONSTRAINT substation_survey_co_marked_by_id_eca74518_fk_auth_user FOREIGN KEY (marked_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_completed substation_survey_co_sub_station_id_6e0afd3a_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_completed
    ADD CONSTRAINT substation_survey_co_sub_station_id_6e0afd3a_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_data_collected substation_survey_da_marked_by_id_fbbe99ce_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_data_collected
    ADD CONSTRAINT substation_survey_da_marked_by_id_fbbe99ce_fk_auth_user FOREIGN KEY (marked_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_data_collected substation_survey_da_sub_station_id_2ff8808e_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_data_collected
    ADD CONSTRAINT substation_survey_da_sub_station_id_2ff8808e_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_notifications substation_survey_no_initiated_by_id_8ffe1a97_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_notifications
    ADD CONSTRAINT substation_survey_no_initiated_by_id_8ffe1a97_fk_auth_user FOREIGN KEY (initiated_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_notifications_sub_stations substation_survey_no_substation_id_5405f734_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_notifications_sub_stations
    ADD CONSTRAINT substation_survey_no_substation_id_5405f734_fk_sub_stati FOREIGN KEY (substation_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_notifications_sub_stations substation_survey_no_substationsurveynoti_bbd39c37_fk_substatio; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_notifications_sub_stations
    ADD CONSTRAINT substation_survey_no_substationsurveynoti_bbd39c37_fk_substatio FOREIGN KEY (substationsurveynotification_id) REFERENCES public.substation_survey_notifications(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_readiness substation_survey_re_marked_ready_by_id_13cea885_fk_auth_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_readiness
    ADD CONSTRAINT substation_survey_re_marked_ready_by_id_13cea885_fk_auth_user FOREIGN KEY (marked_ready_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substation_survey_readiness substation_survey_re_sub_station_id_1169bf15_fk_sub_stati; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substation_survey_readiness
    ADD CONSTRAINT substation_survey_re_sub_station_id_1169bf15_fk_sub_stati FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_asset_id_d28776cb_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_asset_id_d28776cb_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_circle_id_005be590_fk_circles_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_circle_id_005be590_fk_circles_id FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_division_id_06fc0ea1_fk_divisions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_division_id_06fc0ea1_fk_divisions_id FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_feeder_id_ac050279_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_feeder_id_ac050279_fk_feeders_id FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_region_id_4c6cf0c4_fk_regions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_region_id_4c6cf0c4_fk_regions_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_site_id_38de59ee_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_site_id_38de59ee_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_sub_division_id_330f4643_fk_sub_divisions_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_sub_division_id_330f4643_fk_sub_divisions_id FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_sub_station_id_80809734_fk_sub_stations_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_sub_station_id_80809734_fk_sub_stations_id FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: substations substations_zone_id_a6651877_fk_zones_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.substations
    ADD CONSTRAINT substations_zone_id_a6651877_fk_zones_id FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch switch_asset_id_e7cdf34b_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch
    ADD CONSTRAINT switch_asset_id_e7cdf34b_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch switch_feeder_id_1_fdbdf161_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch
    ADD CONSTRAINT switch_feeder_id_1_fdbdf161_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch switch_feeder_id_2_6e6cc9b3_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch
    ADD CONSTRAINT switch_feeder_id_2_6e6cc9b3_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch_gear switch_gear_asset_id_d55d24d7_fk_assets_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch_gear
    ADD CONSTRAINT switch_gear_asset_id_d55d24d7_fk_assets_id FOREIGN KEY (asset_id) REFERENCES public.assets(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch_gear switch_gear_feeder_id_1_a1d29014_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch_gear
    ADD CONSTRAINT switch_gear_feeder_id_1_a1d29014_fk_feeders_id FOREIGN KEY (feeder_id_1) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch_gear switch_gear_feeder_id_2_5062728e_fk_feeders_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch_gear
    ADD CONSTRAINT switch_gear_feeder_id_2_5062728e_fk_feeders_id FOREIGN KEY (feeder_id_2) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch_gear switch_gear_site_id_2266cffe_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch_gear
    ADD CONSTRAINT switch_gear_site_id_2266cffe_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: switch switch_site_id_e2786c5d_fk_sites_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.switch
    ADD CONSTRAINT switch_site_id_e2786c5d_fk_sites_id FOREIGN KEY (site_id) REFERENCES public.sites(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_auth_events user_auth_events_user_id_d60d67ef_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_auth_events
    ADD CONSTRAINT user_auth_events_user_id_d60d67ef_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_hierarchy_assignment_user_id_a037a315_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_hierarchy_assignment_user_id_a037a315_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_circle_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_circle_fk FOREIGN KEY (circle_id) REFERENCES public.circles(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_division_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_division_fk FOREIGN KEY (division_id) REFERENCES public.divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_feeder_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_feeder_fk FOREIGN KEY (feeder_id) REFERENCES public.feeders(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_region_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_region_fk FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_scope_level_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_scope_level_fk FOREIGN KEY (scope_level_id) REFERENCES public.access_scope_levels(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_sub_division_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_sub_division_fk FOREIGN KEY (sub_division_id) REFERENCES public.sub_divisions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_sub_station_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_sub_station_fk FOREIGN KEY (sub_station_id) REFERENCES public.sub_stations(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: user_role_master_assignments user_role_master_zone_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.user_role_master_assignments
    ADD CONSTRAINT user_role_master_zone_fk FOREIGN KEY (zone_id) REFERENCES public.zones(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: zones zone_region_id_d806a9c4_fk_region_id; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.zones
    ADD CONSTRAINT zone_region_id_d806a9c4_fk_region_id FOREIGN KEY (region_id) REFERENCES public.regions(id) DEFERRABLE INITIALLY DEFERRED;


--
-- PostgreSQL database dump complete
--

\unrestrict EmenANjZGGlzLRqt3ph3C0sKQDwfHpdlN2iHQ4qMHZPQEfNrcLhipcGxojEcYAf

