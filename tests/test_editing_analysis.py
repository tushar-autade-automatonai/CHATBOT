"""Audited editing (preview -> confirm -> undo/redo), permissions, natural-language commands, connectivity / validation /
GIS analysis. Runs against the database copy selected in conftest.py; every write is undone again by the test."""
import os
import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError

from backend import assistant, auth, config, db, edits, gis_analysis, graph, sqlguard, validation, writedb
from backend import network as net
from backend.main import app

WRITE = os.getenv("MSEDCL_WRITE_TESTS") == "1" and config.EDITING_ENABLED and config.DB_NAME != "msedcl_poles_v1"
needs_write = pytest.mark.skipif(not WRITE, reason="needs the msedcl_poles_test copy with migrations applied")
client = TestClient(app)
POLE = 68            # LT pole 4675/044211/203/D/4396115/A/LT/PL/001 (DTC RAMA NAGAR, feeder 11 kV DUDH DAIRY)
SUB, FEEDER, DTC = 1, 1, 1


@pytest.fixture(scope="module")
def users():
    if not WRITE:
        pytest.skip("no writable test database")
    out = {}
    with writedb.begin() as c:
        for role in auth.ROLES:
            pw = secrets.token_urlsafe(10)
            writedb.execute(c, """INSERT INTO gis_audit.app_user (username, display_name, role, password_hash) VALUES (:u, :u, :r, :h)
                                  ON CONFLICT (username) DO UPDATE SET role = :r, password_hash = :h, is_active = true""",
                            {"u": f"pytest_{role}", "r": role, "h": auth.hash_password(pw)})
            out[role] = pw
    tok = {r: client.post("/api/auth/login", json={"username": f"pytest_{r}", "password": pw}).json()["token"] for r, pw in out.items()}
    return {r: {"Authorization": f"Bearer {t}"} for r, t in tok.items()}


def _state(aid=POLE):
    return db.records("""SELECT a.latitude::text AS lat, a.longitude::text AS lon, ST_AsEWKT(a.geom) AS g,
                                p.location_code_x::text AS x, p.location_code_y::text AS y, p.pole_condition, p.pole_height::text AS h,
                                s.latitude::text AS slat, s.longitude::text AS slon
                         FROM assets a JOIN pole_asset p ON p.asset_id = a.id JOIN sites s ON s.id = a.site_id WHERE a.id = :a""", {"a": aid})[0]


# ------------------------------------------------------------------ security layers
def test_readonly_role_cannot_write():
    with pytest.raises(DBAPIError):
        db.query("UPDATE assets SET latitude = latitude WHERE id = 68")


def test_sql_guard_blocks_audit_and_users_schema():
    for q in ("SELECT * FROM gis_audit.app_user", "SELECT * FROM gis_audit.change_txn", "UPDATE assets SET latitude = 1"):
        with pytest.raises(sqlguard.SQLRejected):
            sqlguard.validate(q, ["assets"])


@needs_write
def test_editor_role_has_only_whitelisted_columns():
    """Even a bug in our code cannot change ids, NINs of assets or soft-delete flags: the database refuses."""
    for sql in ('UPDATE assets SET nin = nin WHERE id = 68', 'UPDATE assets SET "isDelete" = "isDelete" WHERE id = 68',
                "UPDATE distribution_transformer_master SET nin = nin WHERE id = 1", "UPDATE sub_stations SET name = name WHERE id = 1",
                "DELETE FROM pole_asset WHERE id = -1", "UPDATE gis_audit.change_item SET label = label"):
        with pytest.raises(DBAPIError):
            with writedb.begin() as c:
                writedb.execute(c, sql)


def test_anonymous_is_viewer_and_bad_token_ignored():
    assert client.get("/api/auth/me").json()["role"] == "viewer"
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer forged.token"}).json()["authenticated"] is False


# ------------------------------------------------------------------ preview / confirm / undo / redo
@needs_write
def test_move_preview_confirm_undo_redo_restores_exactly(users):
    before = _state()
    p = client.post("/api/edit/preview", json={"op": "move_asset", "asset_id": POLE, "lat": 19.874177, "lon": 75.331529}, headers=users["editor"]).json()
    assert _state() == before                                   # a preview never writes
    tables = {c["table"] for c in p["changes"]}
    assert tables == {"assets", "pole_asset", "sites"}          # asset + its coordinate copy + its single-asset site
    assert client.post("/api/edit/confirm", json={"pending_id": p["pending_id"]}, headers=users["viewer"]).status_code == 403
    r = client.post("/api/edit/confirm", json={"pending_id": p["pending_id"]}, headers=users["editor"])
    assert r.status_code == 200
    after = _state()
    assert after["g"] == "SRID=4326;POINT(75.331529 19.874177)" and after["x"].startswith("19.874177") and after["slat"].startswith("19.874177")
    assert client.post("/api/edit/confirm", json={"pending_id": p["pending_id"]}, headers=users["editor"]).status_code == 404   # single use
    txn = r.json()["txn_id"]
    assert client.post("/api/edit/undo", json={"txn_id": txn}, headers=users["editor"]).json()["state"] == "undone"
    assert _state() == before                                   # exact original text values, geometry included
    assert client.post("/api/edit/redo", json={"txn_id": txn}, headers=users["editor"]).json()["state"] == "applied"
    assert _state() == after
    client.post("/api/edit/undo", json={"txn_id": txn}, headers=users["editor"])
    assert _state() == before
    h = edits.history(txn_id=txn)[0]
    assert [e["event"] for e in h["events"]] == ["apply", "undo", "redo", "undo"] and h["items"][0]["row_before"] if "row_before" in h["items"][0] else True


@needs_write
def test_outdated_undo_is_refused_and_force_needs_admin(users):
    before = _state()
    p1 = client.post("/api/edit/preview", json={"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"pole_condition": "Average"}}, headers=users["editor"]).json()
    t1 = client.post("/api/edit/confirm", json={"pending_id": p1["pending_id"]}, headers=users["editor"]).json()["txn_id"]
    p2 = client.post("/api/edit/preview", json={"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"pole_condition": "Good"}}, headers=users["admin"]).json()
    t2 = client.post("/api/edit/confirm", json={"pending_id": p2["pending_id"]}, headers=users["admin"]).json()["txn_id"]
    r = client.post("/api/edit/undo", json={"txn_id": t1}, headers=users["editor"])
    assert r.status_code == 409 and r.json()["detail"]["conflicts"][0]["changed"]["pole_condition"]["found"] == "Good"
    assert _state()["pole_condition"] == "Good"                 # nothing changed
    assert client.post("/api/edit/undo", json={"txn_id": t1, "force": True}, headers=users["editor"]).status_code == 403
    assert client.post("/api/edit/undo", json={"txn_id": t2}, headers=users["editor"]).status_code == 403   # someone else's change
    client.post("/api/edit/undo", json={"txn_id": t2}, headers=users["admin"])
    client.post("/api/edit/undo", json={"txn_id": t1}, headers=users["editor"])
    assert _state() == before


@needs_write
def test_stale_preview_is_rejected(users):
    p1 = client.post("/api/edit/preview", json={"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"pole_height": "9"}}, headers=users["editor"]).json()
    p2 = client.post("/api/edit/preview", json={"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"pole_height": "10"}}, headers=users["editor"]).json()
    t = client.post("/api/edit/confirm", json={"pending_id": p2["pending_id"]}, headers=users["editor"]).json()["txn_id"]
    r = client.post("/api/edit/confirm", json={"pending_id": p1["pending_id"]}, headers=users["editor"])
    assert r.status_code == 409 and r.json()["detail"]["stale"]
    client.post("/api/edit/undo", json={"txn_id": t}, headers=users["editor"])


@needs_write
def test_bulk_update_backs_up_rows_and_rolls_back_as_one(users):
    p = edits.plan_bulk_set("feeder", 2, "11KV CHETNA", "pole_height", "9", "LT", "missing", user={"username": "pytest_editor", "role": "editor"})
    ids = [c["row_id"] for c in p["changes"]]
    assert p["bulk"] and len(ids) >= 10 and all(c["old"] is None for c in p["changes"])
    r = edits.confirm(p["pending_id"], {"username": "pytest_editor", "role": "editor", "authenticated": True})
    assert r["backup_file"] and os.path.isfile(r["backup_file"])
    assert db.scalar("SELECT count(*) FROM pole_asset WHERE id = ANY(:i) AND pole_height = 9", {"i": ids}) == len(ids)
    edits.undo(r["txn_id"], {"username": "pytest_editor", "role": "editor"})
    assert db.scalar("SELECT count(*) FROM pole_asset WHERE id = ANY(:i) AND pole_height IS NULL", {"i": ids}) == len(ids)


@needs_write
def test_validation_of_values(users):
    bad = [{"op": "move_asset", "asset_id": POLE, "lat": 75.33, "lon": 19.87},                       # swapped
           {"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"pole_height": "abc"}},
           {"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"no_such_column": "1"}},
           {"op": "set_attribute", "kind": "pole", "target_id": POLE, "fields": {"pole_height": "250"}}]
    for b in bad:
        assert client.post("/api/edit/preview", json=b, headers=users["editor"]).status_code == 422
    far = client.post("/api/edit/preview", json={"op": "move_asset", "asset_id": POLE, "lat": 19.1, "lon": 73.1}, headers=users["editor"]).json()
    assert far["needs_role"] == "admin"
    assert client.post("/api/edit/confirm", json={"pending_id": far["pending_id"]}, headers=users["editor"]).status_code == 403
    client.post("/api/edit/cancel", json={"pending_id": far["pending_id"]})


# ------------------------------------------------------------------ natural language
@needs_write
def test_chat_move_needs_confirmation_and_undo(users):
    me = {"username": "pytest_editor", "role": "editor", "authenticated": True}
    before = _state()
    r = assistant.answer("Move pole asset 68 to latitude 19.874177 and longitude 75.331529", None, me)
    assert r["mode"] == "command" and r["pending"]["pending_id"] and "not saved" in r["answer"] and _state() == before
    sid = r["session_id"]
    r = assistant.answer("yes", sid, me)
    assert "Saved" in r["answer"] and _state()["lat"].startswith("19.874177")
    r = assistant.answer("undo my last change", sid, me)
    assert "Undone" in r["answer"] and _state() == before
    assert "no proposed change" in assistant.answer("yes", sid, me)["answer"]


def test_chat_edit_never_guesses_ambiguous_pole():
    r = assistant.answer("move pole 053 to latitude 19.87 and longitude 75.33", None, dict(auth.ANON))
    assert "match" in r["answer"] and not r.get("pending") and len(r["table"]["rows"]) > 1


def test_chat_viewer_gets_preview_but_must_sign_in():
    r = assistant.answer("set pole_condition of pole asset 68 to Good", None, dict(auth.ANON))
    if not config.EDITING_ENABLED:
        return
    assert r["pending"] and "Editor" in r["answer"]
    edits.cancel(r["pending"]["pending_id"])


@pytest.mark.parametrize("q,expect", [
    ("Find cut points in 11KV CHETNA feeder", "cut points"),
    ("Show endpoint poles in feeder 11KV CHETNA", "endpoint"),
    ("Find isolated sections in Pannalalnagar substation", "connected section"),
    ("How many outgoing connections does DTC 4396115 have?", "outgoing LT line"),
    ("Show all DTCs and their outgoing LT lines in 11 kV DUDH DAIRY feeder", "DTC-wise outgoing"),
    ("Find all disconnected LT poles", "disconnected LT"),
    ("Show feeder-wise HT pole count", "Feeder-wise HT pole count"),
    ("Check missing attributes for all poles in Pannalalnagar substation", "Attribute validation"),
    ("Find trees within the configured safety distance of HT lines", "Tree encroachment"),
    ("Show span anomalies in POLE FACTORY substation", "anomalies"),
    ("Show the complete connectivity path from substation to pole asset 155", "Path from"),
])
def test_chat_analysis_commands(q, expect):
    r = assistant.answer(q, None, dict(auth.ANON))
    assert r["mode"] == "command" and expect in r["answer"], r["answer"][:300]


def test_existing_questions_still_reach_the_rule_engine():
    r = assistant.answer("Which HT pole feeds MANTRI DP DTC?")
    assert r["mode"] != "command"


# ------------------------------------------------------------------ analysis correctness
def test_graph_uses_only_live_recorded_connections():
    g = graph.get(fresh=True)
    n = db.scalar("""SELECT count(*) FROM asset_connections c JOIN assets a ON a.id = c.from_asset_id AND a."isDelete" IS NOT TRUE
                     JOIN assets b ON b.id = c.to_asset_id AND b."isDelete" IS NOT TRUE WHERE c."isDelete" IS NOT TRUE""")
    assert len(g.edges) == n


def test_cut_points_are_poles_with_two_or_more_outgoing():
    """Cut point = pole with 2+ recorded outgoing connections (distinct assets, live, in scope); 'affected' = assets downstream."""
    a = graph.analyze("substation", SUB, top=100000)
    g = graph.get()
    S = graph.scope_nodes(g, "substation", SUB)
    outs = {}
    for _cid, x, y, _t, _kv in g.edges:
        if x in S and y in S and x != y:
            outs.setdefault(x, set()).add(y)
    expected = {v for v, o in outs.items() if len(o) >= 2 and g.nodes[v]["pole_id"] is not None}
    got = {c["asset_id"]: c for c in a["cut_points"]}
    assert set(got) == expected and expected
    assert a["summary"]["cut_points"] == len(expected)
    for v, c in list(got.items())[:50]:
        assert c["outgoing"] == len(outs[v])
        seen, todo = {v}, [v]                      # independent downstream walk
        while todo:
            for y in outs.get(todo.pop(), ()):
                if y not in seen:
                    seen.add(y); todo.append(y)
        assert c["affected"] == len(seen) - 1


def test_isolated_poles_agree_with_validation():
    a = graph.analyze("substation", SUB)
    v = validation.validate("substation", SUB, sample=0)
    miss = next(c for c in v["pole_checks"] if c["key"] == "missing_connection")["count"]
    assert sum(1 for x in a["isolated"] if x["type"] == "POLE") == miss


def test_dtc_outgoing_lines_are_recorded_connections():
    o = graph.dtc_outgoing(DTC)
    t = o["transformer_asset_id"]
    g = graph.get()
    for c in o["circuits"]:
        assert c["first"]["asset_id"] in g.adj[t]


def test_validation_counts_match_sql():
    v = validation.validate("substation", SUB, sample=0)
    dup = next(c for c in v["pole_checks"] if c["key"] == "duplicate_nin")["count"]
    sql = db.scalar("""SELECT count(*) FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
                       LEFT JOIN sites s ON s.id = p.site_id LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
                       WHERE (s.substation_id = 1 OR COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id) IN (SELECT id FROM feeders WHERE sub_station_id = 1))
                         AND s."isDelete" IS NOT TRUE AND p.nin IN (SELECT p2.nin FROM pole_asset p2 JOIN assets a2 ON a2.id = p2.asset_id
                         AND a2."isDelete" IS NOT TRUE GROUP BY 1 HAVING count(*) > 1)""")
    assert dup == sql and 0 <= v["score"] <= 100


def test_gis_findings_are_labelled_and_distance_matches_postgis():
    e = gis_analysis.encroachment("substation", SUB)
    assert e["survey_flagged_poles"]["basis"] == "database" and e["spans_through_vegetation"]["basis"] == "gis"
    assert e["survey_flagged_poles"]["count"] == db.scalar("""SELECT count(*) FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
                                                             WHERE p.tree_encroachment AND a.id = ANY(:i)""", {"i": sorted(graph.scope_nodes(graph.get(), "substation", SUB))})
    d = gis_analysis.distance(68, 155)
    pg = db.scalar("SELECT ST_Distance(a.geom::geography, b.geom::geography) FROM assets a, assets b WHERE a.id = 68 AND b.id = 155")
    assert abs(d["straight_m"] - pg) < 0.01


def test_export_neutralises_formulas():
    r = client.post("/api/export", json={"columns": ["a"], "rows": [["=HYPERLINK(\"x\")"], ["-12.5"]], "format": "csv"})
    import csv
    rows = list(csv.reader(r.content.decode("utf-8-sig").splitlines()))
    assert rows[1][0].startswith("'=") and rows[2][0] == "-12.5"


# ------------------------------------------------------------------ each question stands on its own, typos tolerated
def test_question_without_back_reference_does_not_reuse_previous_scope():
    sid = "pytest-independent"
    assistant.answer("How many HT poles in 11KV CHETNA feeder?", sid)
    r = assistant.answer("how many dtcs are there?", sid)
    assert "CHETNA" not in r["answer"]
    n = db.scalar("SELECT count(*) FROM distribution_transformer_master WHERE is_delete = 0")
    assert f"{n:,}" in r["answer"]


def test_back_reference_uses_the_kind_it_names():
    sid = "pytest-backref"
    assistant.answer("how many outgoing connections does dtc MANTRI DP have", sid)      # context: DTC + its feeder
    r = assistant.answer("How many poles in this feeder", sid)
    assert "Feeder **11KV CHETNA**" in r["answer"]


def test_misspelt_and_uppercase_questions_are_understood():
    from backend import spelling
    assert spelling.correct("find tree encrochment in pannalalnagr substaion")[0] == "find tree encroachment in pannalalnagr substation"
    assert spelling.correct("Pole 4675/044211/201/HT/PL/054 histroy")[0] == "Pole 4675/044211/201/HT/PL/054 history"   # NIN untouched
    r = assistant.answer("FIND CUTPOINTS IN 11kv chetna FEDER")
    assert "11KV CHETNA" in r["answer"] and "cut points" in r["answer"]
    r = assistant.answer("how many outgong conections does dtc MANTRI DP have")
    assert "outgoing LT line" in r["answer"] and "read as" in r["answer"]


def test_network_wide_ht_pole_count_respects_category():
    r = assistant.answer("how many HT poles are there")
    n = db.scalar(f"""SELECT count(*) FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE WHERE {net.KIND} = 'HT'""")
    assert f"**{n:,} HT poles**" in r["answer"]


def test_feeder_named_inside_substation_is_the_scope_and_no_outgoing_is_answered():
    r = assistant.answer("Tell me the count of HT poles with no outgoing connection in water works feeder IN PANNALALNAGAR SUBSTATION")
    assert "feeder 11 kV WATER WORKS" in r["answer"] and "no outgoing connection" in r["answer"]
    fid = r["map"]["feeder_id"]
    expected = db.records(f"""SELECT a.id FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
        JOIN sites s ON s.id = a.site_id AND s."isDelete" IS NOT TRUE
        WHERE s.feeder_id = :f AND {net.KIND} IN ('HT', 'HT+LT') AND NOT EXISTS (
            SELECT 1 FROM asset_connections c JOIN assets t ON t.id = c.to_asset_id AND t."isDelete" IS NOT TRUE
            WHERE c.from_asset_id = a.id AND c."isDelete" IS NOT TRUE)""", {"f": fid})
    assert sorted(x[0] for x in r["table"]["rows"]) == sorted(e["id"] for e in expected)
    assert r["map"]["analysis"]["show"] == "no_outgoing" and r["map"]["analysis"]["pole_kind"] == "HT"


def test_ordinary_words_are_not_taken_as_asset_names():
    """'more than 5 feeders' must not pick DTC MORE; 'poles that have no NIN' must not reuse an earlier scope."""
    from backend import assistant
    assert assistant.find_scope("show substations which have more than 5 feeders", {"feeder": {"id": 2, "name": "X"}})[1] == []
    assert not assistant.FOLLOW_UP.search("how many poles that have no nin")
    assert assistant.FOLLOW_UP.search("how many poles in this feeder")
    assert net.resolve("dtc", "poles of dtc more")[0]["name"].lower() == "more"


def test_attribute_questions_are_filtered_not_totals():
    """'poles with no NIN' / 'pole type is missing' return the attribute's own count, never the unfiltered pole total."""
    from backend import assistant
    r = assistant.answer("how many poles have no NIN")
    assert "no NIN" in r["answer"] and "5,117" not in r["answer"]
    r2 = assistant.answer("count poles where pole type is missing")
    assert "pole type" in r2["answer"]
    assert assistant._repair_having_alias("SELECT COUNT(f.id) AS n FROM f GROUP BY 1 HAVING n > 5", 'column "n" does not exist').endswith("HAVING COUNT(f.id) > 5")


@needs_write
def test_chat_relative_move_round_trip(users):
    me = {"username": "pytest_editor", "role": "editor", "authenticated": True}
    before = _state()
    r = assistant.answer(f"Shift pole asset {POLE} by 5 metres east", None, me)
    assert r["pending"]["map"]["distance_m"] == 5 and _state() == before
    saved = assistant.answer("yes", r["session_id"], me)
    txn = saved["saved_txn"]
    try:
        assert saved["resolved_preview"] == r["pending"]["pending_id"]
        assert float(_state()["lon"]) > float(before["lon"])
    finally:
        undo = edits.undo(txn, me)
    assert _state() == before
    assert undo["map"]["after"] == [float(before["lat"]), float(before["lon"])]
