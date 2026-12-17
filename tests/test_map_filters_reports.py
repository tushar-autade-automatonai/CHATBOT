"""Map, hierarchy filters and report exports - checked against the live database, not fixtures."""
import io

import pytest
from fastapi.testclient import TestClient

from backend import db, geo, reports
from backend.main import app

client = TestClient(app)
SUB_PANNALAL, SUB_FACTORY = 1, 36


def test_map_lines_come_only_from_recorded_connections():
    d = geo.map_data(substation_id=SUB_PANNALAL)
    assert d["lines"], "expected recorded connections for this substation"
    ids = [l["id"] for l in d["lines"]]
    live = db.scalar('SELECT count(*) FROM asset_connections WHERE id = ANY(:i) AND "isDelete" IS NOT TRUE', {"i": ids})
    assert live == len(ids)                                     # every drawn line is a live DB record
    pos = {p["asset_id"]: (p["lat"], p["lon"]) for p in d["poles"]}
    pos.update({x["asset_id"]: (x["lat"], x["lon"]) for x in d["dtcs"] if x["lat"] is not None})
    pos[d["substation"]["asset_id"]] = (d["substation"]["lat"], d["substation"]["lon"])
    pos.update({e["asset_id"]: (e["lat"], e["lon"]) for e in d["equipment"]})   # pillars / RMUs / switches (own coordinates)
    for l in d["lines"]:                                        # endpoints are the assets' own coordinates, not interpolated
        assert tuple(l["a"]) == pos[l["from"]] and tuple(l["b"]) == pos[l["to"]]


def test_map_counts_match_dashboard():
    for sid in (SUB_PANNALAL, SUB_FACTORY):
        d = geo.map_data(substation_id=sid)
        dash = reports.dashboard({"substation": sid})
        assert d["stats"]["poles_total"] == dash["totals"]["poles"]
        assert d["stats"]["dtcs"] == dash["totals"]["dtcs"]
        assert len(d["feeders"]) == dash["totals"]["feeders"]


def test_unconnected_poles_are_flagged_not_linked():
    d = geo.map_data(substation_id=SUB_FACTORY)
    linked = {l["from"] for l in d["lines"]} | {l["to"] for l in d["lines"]}
    for p in d["poles"]:
        if not p["connected"]:
            assert p["asset_id"] not in linked
    assert d["stats"]["orphan_poles"] == sum(1 for p in d["poles"] if not p["connected"])


def test_feeder_and_dtc_scopes_are_subsets():
    full = geo.map_data(substation_id=SUB_PANNALAL)
    f = full["feeders"][0]["id"]
    fm = geo.map_data(feeder_id=f)
    assert {p["asset_id"] for p in fm["poles"]} <= {p["asset_id"] for p in full["poles"]}
    dt = next(d for d in full["dtcs"] if d["lat"] is not None)
    dm = geo.map_data(dtc_id=dt["id"])
    assert dm["scope"] == "dtc" and {p["asset_id"] for p in dm["poles"]} <= {p["asset_id"] for p in fm["poles"]} | {p["asset_id"] for p in full["poles"]}


def test_filters_narrow_each_other():
    allo = reports.options({})
    sub = reports.options({"substation": SUB_PANNALAL})
    assert len(sub["region"]) == 1 and len(allo["region"]) > 1
    assert len(sub["feeder"]) == 7
    assert all(f["id"] for f in sub["feeder"])


def test_filter_input_is_sanitised():
    r = client.get("/api/dashboard", params={"bu": "x'; DROP TABLE sites;--"})   # treated as data and bound as a parameter
    assert r.status_code == 200 and r.json()["totals"]["poles"] == 0
    assert db.scalar("SELECT count(*) FROM sites") > 0
    assert client.get("/api/dashboard", params={"region": "abc"}).status_code == 422


def test_excel_report_contents_match_database():
    r = client.get("/api/report", params={"format": "xlsx", "substation": SUB_FACTORY, "include_poles": "true"})
    assert r.status_code == 200
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    assert {"Summary", "Substations", "Feeders", "DTCs", "Poles"} <= set(wb.sheetnames)
    summary = {row[0].value: row[1].value for row in wb["Summary"].iter_rows(min_row=5)}
    assert summary["Poles (total)"] == reports.dashboard({"substation": SUB_FACTORY})["totals"]["poles"]
    assert wb["Poles"].max_row - 1 == summary["Poles (total)"]


def test_pdf_report_and_bad_format():
    r = client.get("/api/report", params={"format": "pdf", "substation": SUB_PANNALAL})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert client.get("/api/report", params={"format": "exe"}).status_code == 422


def test_map_endpoint_rejects_missing_scope():
    assert client.get("/api/map").status_code == 404
    assert client.get("/api/map", params={"substation_id": 999999999}).status_code == 404


def test_chat_map_follow_up_uses_context():
    from backend import assistant
    sid = "pytest-map"
    assistant.answer("Show all feeders in 33KV PANNALALNAGAR", sid)
    assistant.answer("Show DTCs in 11 KV DEVA NAGARI", sid)
    r = assistant.answer("Show their HT and LT poles on the map", sid)
    assert r["map"] and r["map"]["scope"] == "feeder"
    st = geo.map_data(feeder_id=r["map"]["feeder_id"])["stats"]
    assert str(st["poles_total"]) in r["answer"] and str(st["connections_drawn"]) in r["answer"]


def _feeder_dtcs(name_like):
    return {r["name"] for r in db.records("""SELECT m.dtc_name AS name FROM distribution_transformer_master m JOIN feeders f ON f.id = m.feeder_id
                                             WHERE m.is_delete = 0 AND f.name ILIKE :n""", {"n": name_like})}


@pytest.mark.parametrize("q", ["give me dtc in rangamandit feeder", "dtcs under rangmandir feeder", "show dtc in RANGAMANDIR feeder"])
def test_dtcs_of_one_feeder_not_whole_substation(q):
    from backend import assistant
    sid = f"pytest-fd-{abs(hash(q))}"
    assistant.answer("Show all feeders in 33KV PANNALALNAGAR", sid)          # puts the substation in context
    r = assistant.answer(q, sid)
    assert "RANGAMANDIR" in r["answer"] and r["table"]
    rows = r["table"]["rows"]
    assert {row[1] for row in rows[:-2]} == _feeder_dtcs("%RANGAMANDIR%")      # exactly that feeder's DTCs ...
    assert len(rows) - 2 == 35 and "feeder line" in rows[-2][1].lower()          # ... plus the feeder-line row and a total


def test_unknown_feeder_name_is_reported_not_widened():
    from backend import assistant
    sid = "pytest-fd-unknown"
    assistant.answer("Show all feeders in 33KV PANNALALNAGAR", sid)
    r = assistant.answer("give me dtc in zzqqxx feeder", sid)
    assert "couldn't find a feeder" in r["answer"] and not r["table"]


def test_feeder_table_accounts_for_every_pole_including_ht():
    from backend import assistant
    sid = "pytest-fd-total"
    r = assistant.answer("show dtcs in rangamandir feeder", sid)
    rows = r["table"]["rows"]
    dtc_rows, line, total = rows[:-2], rows[-2], rows[-1]
    for col in (3, 4, 5, 6):                                   # HT, LT, HT+LT, total: DTC rows + feeder line == total row
        assert sum(x[col] for x in dtc_rows) + line[col] == total[col]
    fid = db.scalar("SELECT id FROM feeders WHERE name ILIKE '%RANGAMANDIR%' AND is_delete = 0")
    live = db.scalar("""SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id
                        AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) WHERE s.feeder_id = :f AND s."isDelete" IS NOT TRUE""", {"f": fid})
    ht = db.scalar("""SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id
                      AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) WHERE s.feeder_id = :f AND s."isDelete" IS NOT TRUE AND p.pole_category = 'HT Pole'""", {"f": fid})
    assert total[6] == live and total[3] == ht == 59


@pytest.mark.parametrize("q", ["dtc in polefactory substations", "dtc in pole factory substation", "give me dtcs of Pole Factory substation"])
def test_dtcs_of_pole_factory_substation_ignores_previous_substation(q):
    from backend import assistant
    sid = f"pytest-pf-{abs(hash(q))}"
    assistant.answer("Show all feeders in 33KV PANNALALNAGAR", sid)             # context says Pannalalnagar ...
    r = assistant.answer(q, sid)                                                # ... but the user named Pole Factory
    assert "POLE FACTORY SUB-STATION" in r["answer"] and "PANNALALNAGAR" not in r["answer"]
    rows = r["table"]["rows"]
    dtc_rows = [x for x in rows if isinstance(x[0], int)]
    n = db.scalar("SELECT count(*) FROM distribution_transformer_master WHERE sub_station_id = 36 AND is_delete = 0")
    assert len(dtc_rows) == n == 86
    assert rows[-1][1] == "TOTAL" and rows[-1][7] == reports.dashboard({"substation": 36})["totals"]["poles"]
    assert "similar name" in r["answer"]                                        # tells the user the same-named empty substations were skipped


def test_unknown_substation_name_is_reported_not_replaced_by_context():
    from backend import assistant
    sid = "pytest-xyz-sub"
    assistant.answer("Show all feeders in 33KV PANNALALNAGAR", sid)
    r = assistant.answer("dtcs in xyzzy substation", sid)
    assert "couldn't find a substation" in r["answer"] and not r["table"]


def test_feeders_in_substation_not_mistaken_for_a_dtc_with_same_name():
    from backend import assistant
    r = assistant.answer("Show all feeders in 33KV PANNALALNAGAR", "pytest-fd-sub")
    assert r["table"]["columns"][1] == "feeder" and len(r["table"]["rows"]) == 7


def test_abbreviated_feeder_pole_question():
    """'HT poles in SBH feeder' (SBH = part of '11 kV SBH Colony') lists that feeder's HT poles and the counts agree."""
    from backend import assistant
    d = assistant.answer("HT POLES IN SBH FEEDER", None)
    assert "couldn't work out" not in d["answer"] and "SBH Colony" in d["answer"]
    # HT poles = the feeder line's HT and HT+LT poles (hierarchy definition: Substation -> Feeder -> HT pole -> DTC -> LT pole)
    from backend import hierarchy
    fid = next(f["id"] for f in hierarchy.substation_hierarchy(1)["feeders"] if "SBH" in f["name"])
    n = hierarchy.feeder_ht_poles(fid)["total"]
    assert f"**{n}** HT poles" in d["answer"] and len(d["table"]["rows"]) == n
    assert all(r[2] in ("HT", "HT+LT") for r in d["table"]["rows"])
    a = assistant.answer("poles in sbh feeder", None)
    assert "351** poles" in a["answer"] and "feeder total: 351" in a["answer"]
