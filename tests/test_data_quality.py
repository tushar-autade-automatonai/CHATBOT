"""Data-quality engine, API and chat. Read-only; needs the Excel data model in the project folder."""
import pytest
from fastapi.testclient import TestClient

from backend import assistant, db
from backend.dq import engine, model, rules
from backend.main import app

client = TestClient(app)
pytestmark = pytest.mark.skipif(not model.model_path(), reason="no Excel data model")


def test_only_real_lists_become_rules():
    assert rules.allowed_values("Pin / Disc / Shackle") == ["Pin", "Disc", "Shackle"]
    assert rules.allowed_values("1,2,3") == ["1", "2", "3"]
    for example in ("Bend", "6", "1 MVA", "0.24/0.44/Others", "kW / kVA", ""):
        assert rules.allowed_values(example) == []


def test_excel_is_mapped_to_live_columns():
    m = model.load()
    assert m["mapped"]["pole_asset"]["location_code_x"]["mandatory"]
    assert m["mapped"]["sub_stations"]["code"]["attribute"] == "Substation Code"
    for table, mapped in m["mapped"].items():
        assert set(mapped) <= set(m["tables"][table]["columns"])


def test_counts_match_direct_sql_and_pages():
    out = engine.records("pole_asset.asset_id.orphan", page_size=5)
    direct = db.scalar('''SELECT count(*) FROM pole_asset p JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE
        JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE WHERE NOT EXISTS
        (SELECT 1 FROM asset_connections c WHERE c."isDelete" IS NOT TRUE AND p.asset_id IN (c.from_asset_id, c.to_asset_id))''')
    assert out["total"] == direct and len(out["rows"]) == 5
    assert out["rows"][0]["record_id"] != engine.records("pole_asset.asset_id.orphan", page=2, page_size=5)["rows"][0]["record_id"]


def test_optional_blank_is_not_an_error():
    m = model.load()
    optional = {c for c, a in m["mapped"]["pole_asset"].items() if not a["mandatory"]}
    assert not [r for r in engine.rules_for("pole_asset") if r["category"] == "missing" and r["column"] in optional]


def test_filters_narrow_the_result():
    everything = client.get("/api/dq/summary", params={"table": "pole_asset"}).json()["totals"]
    one = client.get("/api/dq/summary", params={"table": "pole_asset", "feeder": 4}).json()["totals"]
    assert 0 < one["records"] < everything["records"]


def test_record_detail_and_errors():
    rec = engine.records("pole_asset.asset_id.orphan", page_size=1)["rows"][0]
    d = client.get("/api/dq/record", params={"table": "pole_asset", "id": rec["record_id"]}).json()
    assert any(f["id"] == "pole_asset.asset_id.orphan" for f in d["findings"]) and d["related"]
    assert client.get("/api/dq/record", params={"table": "auth_user", "id": 1}).status_code == 404
    assert client.get("/api/dq/records", params={"rule_id": "x.y.z"}).status_code == 404
    assert client.post("/api/dq/model", content=b"not a workbook").status_code in (403, 422)


@pytest.mark.parametrize("question", [
    "Find all missing values in the database", "Show all poles where mandatory attributes are missing",
    "Which substations have incomplete information?", "Find all DTC records with missing attributes",
    "Show feeders with missing feeder codes", "Find incorrect latitude and longitude values", "Find poles with invalid NIN formats",
    "Find DTC records having incorrect feeder mapping", "Find attributes containing values that do not follow the Excel data model",
    "Find poles that belong to an incorrect feeder", "Find DTCs mapped to the wrong substation",
    "Find assets with invalid parent-child relationships", "Find duplicate NIN values", "Validate all attributes in the assets table",
    "Validate all columns of poles_pole", "Check all attributes of distribution_transformer_master",
    "Find errors in the latitude attribute across all relevant tables", "Which columns are not documented?"])
def test_questions_from_the_brief(question):
    r = assistant.answer(question)
    assert r["evidence"]["agent"] == "Data validation", r["answer"]


def test_why_explains_the_previous_finding():
    first = assistant.answer("Find duplicate NIN values")
    why = assistant.answer("Why is this value incorrect?", first["session_id"])["answer"]
    assert str(first["table"]["rows"][0][2]) in why and "Rule comes from" in why


@pytest.mark.parametrize("question", ["poles not having polecategory value", "show poles without pole category",
                                      "how many poles have no pole category in 11KV CHETNA feeder"])
def test_poles_without_an_attribute(question):
    r = assistant.answer(question)
    assert "pole category" in r["answer"] and r["evidence"]["agent"] == "Data validation", r["answer"]
