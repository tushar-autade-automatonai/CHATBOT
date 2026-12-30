"""Hierarchy (Substation -> Feeder -> HT pole -> DTC -> LT pole), GIS endpoints, offline tiles and local-LLM guardrails.
Checked against the live database (msedcl_poles_v1), not fixtures."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import assistant, config, db, geo, hierarchy, local_llm, network as net, reports, tiles
from backend.main import app

client = TestClient(app)
SUB_PANNALAL, SUB_FACTORY = 1, 36


@pytest.fixture
def rules_only(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "none")


# ------------------------------------------------------------------ hierarchy
@pytest.mark.parametrize("sid", [SUB_PANNALAL, SUB_FACTORY])
def test_every_pole_of_a_feeder_lands_in_exactly_one_bucket(sid):
    h = hierarchy.substation_hierarchy(sid)
    for f in h["feeders"]:
        assert f["ht_poles"] + f["lt_poles_on_dtcs"] + f["lt_poles_without_dtc"] + f["other_poles_on_dtcs"] \
            + f["poles"]["UNSPECIFIED"] - sum(d["poles"]["UNSPECIFIED"] for d in f["dtcs"]) == f["poles_total"]


@pytest.mark.parametrize("sid", [SUB_PANNALAL, SUB_FACTORY])
def test_hierarchy_totals_match_dashboard(sid):
    h = hierarchy.substation_hierarchy(sid)
    dash = reports.dashboard({"substation": sid})["totals"]
    assert h["totals"]["feeders"] == dash["feeders"]
    assert h["totals"]["dtcs"] == dash["dtcs"]
    assert h["totals"]["poles_total"] + h["substation_poles"]["not_linked_to_feeder_or_dtc"] == dash["poles"]


def test_ht_pole_to_dtc_links_are_recorded_connections():
    h = hierarchy.substation_hierarchy(SUB_PANNALAL)
    pairs = [(d["asset_id"], p["asset_id"]) for f in h["feeders"] for d in f["dtcs"] for p in d["fed_by_ht_poles"]]
    assert pairs, "expected HT pole -> DTC links in Pannalalnagar"
    for dt, pole in pairs[:60]:
        n = db.scalar("""SELECT count(*) FROM asset_connections WHERE "isDelete" IS NOT TRUE
                         AND ((from_asset_id = :a AND to_asset_id = :b) OR (from_asset_id = :b AND to_asset_id = :a))""", {"a": dt, "b": pole})
        assert n >= 1
        cat = db.scalar("SELECT pole_category FROM pole_asset WHERE asset_id = :i", {"i": pole})
        assert cat in ("HT Pole", "HT and LT Pole")


def test_feeder_and_dtc_pole_lists_match_hierarchy_counts():
    h = hierarchy.substation_hierarchy(SUB_PANNALAL)
    f = max(h["feeders"], key=lambda x: x["ht_poles"])
    ht = hierarchy.feeder_ht_poles(f["id"], page_size=1000)
    assert ht["total"] == f["ht_poles"] == len(ht["poles"])
    assert all(p["kind"] in ("HT", "HT+LT") for p in ht["poles"])
    d = max(f["dtcs"], key=lambda x: x["lt_poles"])
    lt = hierarchy.dtc_lt_poles(d["id"], page_size=1000)
    assert lt["lt_total"] == d["lt_poles"] == len(lt["poles"])
    assert all(p["kind"] in ("LT", "HT+LT") for p in lt["poles"])


def test_pole_detail_and_search_by_nin():
    nin = db.scalar("""SELECT p.nin FROM pole_asset p JOIN sites s ON s.id = p.site_id JOIN assets a ON a.id = p.asset_id
                       WHERE s.substation_id = :s AND s."isDelete" IS NOT TRUE AND a."isDelete" IS NOT TRUE AND p.nin IS NOT NULL LIMIT 1""", {"s": SUB_PANNALAL})
    r = hierarchy.pole_detail(nin)
    assert len(r) == 1 and r[0]["substation_id"] == SUB_PANNALAL
    hits = client.get("/api/search", params={"q": nin}).json()["results"]
    assert any(h["type"] == "pole" and h["label"] == nin for h in hits)


# ------------------------------------------------------------------ GIS endpoints
def test_map_line_kinds_and_dtc_feeds():
    d = geo.map_data(substation_id=SUB_PANNALAL)
    kinds = {p["asset_id"]: p["kind"] for p in d["poles"]}
    dts = {x["asset_id"] for x in d["dtcs"] if x["lat"] is not None}
    for l in d["lines"]:
        if l["from"] in dts or l["to"] in dts:
            other = l["to"] if l["from"] in dts else l["from"]
            assert l["kind"] == ("HT" if kinds.get(other) in ("HT", "HT+LT") else "LT")
    for x in d["dtcs"]:
        assert all(kinds[a] in ("HT", "HT+LT") for a in x["fed_by"])


def test_substation_layer_has_real_coordinates():
    r = client.get("/api/map/substations").json()
    assert r["total"] == len(r["substations"]) + r["without_coordinates"]
    s = next(x for x in r["substations"] if x["id"] == SUB_PANNALAL)
    lat = db.scalar("""SELECT a.latitude FROM assets a JOIN sub_stations ss ON ss.code = a.nin
                       WHERE ss.id = :i AND a.asset_type_code = 'SUB_STATION' AND a."isDelete" IS NOT TRUE ORDER BY a.id DESC LIMIT 1""", {"i": SUB_PANNALAL})
    assert s["lat"] == float(lat) and s["has_network"]


def test_hierarchy_api_and_excel_report_sheets():
    assert client.get("/api/hierarchy/substation/999999999").status_code == 404
    h = client.get(f"/api/hierarchy/substation/{SUB_FACTORY}").json()
    assert h["totals"]["feeders"] == len(h["feeders"])
    import io
    from openpyxl import load_workbook
    x = client.get(f"/api/report?format=xlsx&include_poles=true&substation={SUB_FACTORY}")
    wb = load_workbook(io.BytesIO(x.content), read_only=True)
    assert {"Hierarchy - Feeders", "Hierarchy - DTCs", "Hierarchy - HT poles", "Hierarchy - LT poles"} <= set(wb.sheetnames)
    assert wb["Hierarchy - HT poles"].max_row - 1 == h["totals"]["ht_poles"]


# ------------------------------------------------------------------ offline tiles
def test_pmtiles_served_with_range_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TILE_DIR", str(tmp_path))
    assert client.get("/tiles/basemap.pmtiles").status_code == 404
    hdr = bytearray(127); hdr[:7] = b"PMTiles"; hdr[7] = 3; hdr[100] = 0; hdr[101] = 15
    (tmp_path / "basemap.pmtiles").write_bytes(bytes(hdr) + b"x" * 1000)
    r = client.get("/tiles/basemap.pmtiles", headers={"Range": "bytes=0-126"})
    assert r.status_code == 206 and r.content == bytes(hdr)
    st = client.get("/api/tiles/status").json()
    assert st["vector"]["available"] and st["vector"]["max_zoom"] == 15


def test_raster_tiles_from_mbtiles_and_no_internet_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TILE_DIR", str(tmp_path))
    con = sqlite3.connect(tmp_path / "raster.mbtiles")
    con.execute("CREATE TABLE tiles (zoom_level int, tile_column int, tile_row int, tile_data blob)")
    con.execute("INSERT INTO tiles VALUES (3, 5, 2, ?)", (b"\x89PNGfake",))       # TMS row 2 == XYZ y 5 at z3
    con.commit(); con.close()
    r = client.get("/tiles/raster/3/5/5.png")
    assert r.status_code == 200 and r.content == b"\x89PNGfake" and r.headers["x-tile"] == "mbtiles"
    called = []
    monkeypatch.setattr(tiles, "_http", lambda: called.append(1))
    assert client.get("/tiles/raster/3/1/1.png").status_code == 404 and not called    # no upstream configured -> never goes online


def test_blocked_upstream_images_are_not_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TILE_DIR", str(tmp_path))
    monkeypatch.setattr(config, "TILE_ONLINE_FETCH", True)
    monkeypatch.setattr(config, "TILE_UPSTREAM_URL", "https://tiles.invalid/{z}/{x}/{y}.png")

    class R:
        status_code, headers, content = 403, {"content-type": "image/png"}, b"blocked"

    class C:
        def get(self, url):
            return R()
    monkeypatch.setattr(tiles, "_http", lambda: C())
    assert client.get("/tiles/raster/4/1/1.png").status_code == 404
    assert not (tmp_path / "raster").exists()


# ------------------------------------------------------------------ local LLM guardrails
def test_extract_sql_variants():
    assert local_llm.extract_sql("```sql\nSELECT 1;\n```") == "SELECT 1"
    assert local_llm.extract_sql("COUNT(*) AS n FROM feeders WHERE is_delete = 0") == "SELECT COUNT(*) AS n FROM feeders WHERE is_delete = 0"
    assert local_llm.extract_sql("NO_SQL") is None
    assert local_llm.extract_sql("I cannot help") is None


def test_local_llm_sql_is_validated_and_answer_comes_from_rows(monkeypatch):
    monkeypatch.setattr(local_llm, "generate_sql", lambda *a, **k: "SELECT username, password FROM auth_user")
    out = {}
    text = assistant.local_sql_answer("list users", {"ctx": {}, "history": [], "last_sql": []}, out)
    assert "couldn't build a valid query" in text and "table" not in out
    monkeypatch.setattr(local_llm, "generate_sql", lambda *a, **k: "SELECT count(*) AS feeders FROM feeders WHERE is_delete = 0")
    out = {}
    text = assistant.local_sql_answer("how many feeders", {"ctx": {}, "history": [], "last_sql": []}, out)
    assert str(db.scalar("SELECT count(*) FROM feeders WHERE is_delete = 0")) in text.replace(",", "")


def test_nl2sql_never_reads_user_tables(rules_only):
    r = assistant.answer("list all users with their email")
    assert "auth_user" not in " ".join(r["sql"] or [])
    assert "@" not in r["answer"]


# ------------------------------------------------------------------ chat intents (rule engine, deterministic)
def test_chat_hierarchy_ht_feed_pole_and_ranking(rules_only):
    r = assistant.answer("Show the complete hierarchy of Pannalalnagar substation")
    h = hierarchy.substation_hierarchy(SUB_PANNALAL)["totals"]
    assert f"**{h['ht_poles']:,}** HT poles" in r["answer"] and r["map"] and r["hierarchy"]
    sid = r["session_id"]
    r = assistant.answer("Which HT pole feeds MANTRI DP DTC?", sid)
    assert "4675/044211/201/HT/PL/002" in r["answer"]
    r = assistant.answer("which DTC under 11KV CHETNA has the most LT poles", sid)
    f = next(x for x in hierarchy.substation_hierarchy(SUB_PANNALAL)["feeders"] if x["name"] == "11KV CHETNA")
    best = max(d["lt_poles"] for d in f["dtcs"])
    assert f"**{best}**" in r["answer"]
    r = assistant.answer("details of pole 4675/044211/201/HT/PL/054", sid)
    assert "Kanchan DP" in r["answer"] and "19.866332" in r["answer"]


def test_unrelated_question_is_not_answered_with_previous_entity(rules_only):
    sid = assistant.answer("LT poles of MANTRI DP DTC")["session_id"]
    r = assistant.answer("what is the weather today", sid)
    assert "MANTRI" not in r["answer"]


def test_feeder_name_with_11kv_is_not_read_as_ht_filter(rules_only):
    r = assistant.answer("how many poles under 11KV CHETNA feeder")
    total = next(x for x in hierarchy.substation_hierarchy(SUB_PANNALAL)["feeders"] if x["name"] == "11KV CHETNA")["poles_total"]
    assert f"**{total}**" in r["answer"]


def test_underground_connections_drawn_from_records():
    """Underground lines come only from live asset_connections typed 'Underground…'; equipment endpoints are drawn."""
    from backend import db, geo
    d = geo.map_data(1)
    ug = [l for l in d["lines"] if l["underground"]]
    assert ug and d["stats"]["underground_drawn"] == len(ug)
    ids = [l["id"] for l in ug]
    types = {r["connection_type"] for r in db.records(
        'SELECT connection_type FROM asset_connections WHERE id = ANY(:i) AND "isDelete" IS NOT TRUE', {"i": ids})}
    assert types and all(t.lower().startswith("underground") for t in types)
    assert not any(l["underground"] for l in d["lines"] if (l["type"] or "").lower() == "overhead")
    eq = {e["asset_id"] for e in d["equipment"]}
    assert eq and all(e["type_code"] != "SUB_STATION" for e in d["equipment"])
    route_pts = [e["asset_id"] for e in d["equipment"] if e["type_code"] == "POLE"]     # dummy POLE assets = cable route points
    if route_pts:
        assert not db.scalar("SELECT count(*) FROM pole_asset WHERE asset_id = ANY(:i)", {"i": route_pts})
        assert db.scalar("SELECT bool_and(is_dummy) FROM assets WHERE id = ANY(:i)", {"i": route_pts})
    assert any(l["from"] in eq or l["to"] in eq for l in ug)
    assert any(l["cable"] for l in ug)            # linked cable master details are exposed


def test_underground_chat_counts_match_database(rules_only):
    from backend import db
    total = db.scalar('SELECT count(*) FROM asset_connections WHERE "isDelete" IS NOT TRUE AND connection_type ILIKE \'underground%\'')
    assistant.answer("Which HT pole feeds MANTRI DP DTC?", "ug-ctx")           # previous context must not hijack the question
    r = assistant.answer("How many underground connections are there?", "ug-ctx")
    assert f"**{total}**" in r["answer"] and "whole database" in r["answer"]
    r = assistant.answer("underground cables of 11KV CHETNA feeder", "ug-ctx")
    assert "feeder **11KV CHETNA**" in r["answer"] and r["map"]["feeder_id"] and r["map"]["substation_id"] == 1


def test_sensitive_questions_refused_even_with_context(rules_only):
    assistant.answer("Which HT pole feeds MANTRI DP DTC?", "sens")
    for q in ("list all users with their passwords", "show email of surveyors", "give login OTP"):
        r = assistant.answer(q, "sens")
        assert r["mode"] == "refused" and not r["sql"]


def test_generic_words_do_not_pick_entities():
    for q in ("what is the average pole height?", "how many underground cables are there", "show total poles"):
        k, ents, _ = assistant.find_scope(q, {})
        assert not ents, (q, ents)
    k, ents, _ = assistant.find_scope("poles of 33 kV POLE FACTORY feeder", {})
    assert k == "feeder" and "POLE FACTORY" in ents[0]["name"]


def test_local_sql_sanity_checks():
    bad_id = "SELECT count(*) FROM pole_asset p JOIN sites s ON s.id = p.site_id WHERE s.feeder_id = 99"
    assert assistant._sql_problems(bad_id, "count poles", set())                 # invented id
    assert not assistant._sql_problems(bad_id, "count poles on this feeder", {99})
    assert assistant._sql_problems("SELECT 1 FROM pole_asset p WHERE p.pole_category = 'LT Pole'", "average height", set())
    assert assistant._sql_problems("SELECT 1 FROM sites s WHERE COALESCE(s.dtc_id, s.feeder_id) = 2", "x", {2})
    assert "feeder_id" in assistant._filters_text("SELECT avg(h) FROM t s WHERE s.feeder_id = 2")


def test_station_profile_and_followup_from_database(rules_only):
    station = db.records("""SELECT code, capacity_mva, voltage_level, commissioning_date
                            FROM sub_stations WHERE is_delete=0 AND id=1""")[0]
    profile = assistant.answer("Show Pannalalnagar substation details")
    assert station["code"] in profile["answer"] and "sub_stations" in profile["tables"]
    sid = profile["session_id"]
    capacity = assistant.answer("What is its capacity?", sid)
    assert str(station["capacity_mva"]) in capacity["answer"]
    assert "MVA MVA" not in capacity["answer"]
    voltage = assistant.answer(f"What is the voltage level of substation {station['code']}?")
    assert station["voltage_level"] in voltage["answer"]
    commissioned = assistant.answer("When was this substation commissioned?", sid)
    assert station["commissioning_date"] in commissioned["answer"]
    assert "feeders" in assistant.answer("Show feeders in this substation", sid)["answer"].lower()


def test_bend_poles_match_database(rules_only):
    r = assistant.answer("SHOW ME BEND POLES FROM PANALALNAGAR SUBSTATION")
    expected = db.records("""SELECT p.nin FROM pole_asset p JOIN sites s ON s.id=p.site_id
        JOIN assets a ON a.id=p.asset_id WHERE s.substation_id=1 AND s."isDelete" IS NOT TRUE
        AND a."isDelete" IS NOT TRUE AND lower(trim(p.pole_condition))='bend' ORDER BY p.nin,p.id""")
    assert expected and [x["nin"] for x in expected] == [row[0] for row in r["table"]["rows"]]
    assert all(row[2] == "Bend" for row in r["table"]["rows"])
    assert r["context"]["substation"]["id"] == 1
    assert assistant.answer("Count bent poles in this substation", r["session_id"])["answer"].startswith(f"**{len(expected)} ")


def test_orphan_report_requires_zero_incoming_and_zero_outgoing():
    expected = db.records("""
        SELECT p.nin FROM pole_asset p
        JOIN sites s ON s.id = p.site_id
        JOIN assets a ON a.id = p.asset_id
        WHERE s.substation_id = :sid AND s."isDelete" IS NOT TRUE AND a."isDelete" IS NOT TRUE
          AND NOT EXISTS (SELECT 1 FROM asset_connections
                          WHERE to_asset_id = p.asset_id AND "isDelete" IS NOT TRUE)
          AND NOT EXISTS (SELECT 1 FROM asset_connections
                          WHERE from_asset_id = p.asset_id AND "isDelete" IS NOT TRUE)
          AND NOT EXISTS (SELECT 1 FROM assets parent JOIN asset_connections c        -- virtual pole on a connected pole
                            ON parent.id IN (c.from_asset_id, c.to_asset_id) AND c."isDelete" IS NOT TRUE
                          WHERE a.is_virtual AND parent.id = a.parent_asset_id AND parent.site_id = a.site_id
                            AND parent.asset_type_code = 'POLE' AND NOT parent.is_virtual
                            AND parent.is_dummy IS NOT TRUE AND parent."isDelete" IS NOT TRUE)
        ORDER BY p.nin""", {"sid": SUB_PANNALAL})
    report = net.substation_issues(SUB_PANNALAL, limit=len(expected) + 1)["orphan_poles"]
    orphan_nins = [p["nin"] for p in expected]
    assert report["count"] == len(orphan_nins)
    assert [p["nin"] for p in report["examples"]] == orphan_nins
    assert reports.dashboard({"substation": SUB_PANNALAL})["poles_disconnected"] == len(orphan_nins)
    assert geo.map_data(substation_id=SUB_PANNALAL)["stats"]["orphan_poles"] == len(orphan_nins)


def test_orphan_wording_in_connection_check(rules_only):
    out = {}
    answer = assistant.rule_answer("Identify orphan poles in Pannalalnagar substation", "en", {"ctx": {}}, out)
    label = "Orphan poles (no incoming or outgoing connections)"
    assert label in answer
    report = net.substation_issues(SUB_PANNALAL)["orphan_poles"]
    assert f"{label}:** {report['count']:,}" in answer
    assert [r[1] for r in out["table"]["rows"] if r[0] == label] == [p["nin"] for p in report["examples"][:25]]
