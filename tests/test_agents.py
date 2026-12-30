"""Agents against the real database (read-only)."""
import json

import pytest
from fastapi.testclient import TestClient

from backend import assistant, db, network
from backend.agents import memory, orchestrator, report_agent
from backend.main import app


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "LOG", tmp_path / "runs.jsonl")
    monkeypatch.setattr(report_agent, "FOLDER", tmp_path)
    monkeypatch.setattr(orchestrator, "_llm_steps", lambda q: [])


def ask(q, sid=None):
    return assistant.answer(q, sid)


def agents_of(r):
    return [a["agent"] for a in r["agents"] or []]


def orphans(where="TRUE", **p):
    return db.scalar(f"""SELECT count(*) FROM pole_asset p JOIN assets a ON a.id = p.asset_id JOIN sites s ON s.id = p.site_id
        WHERE a."isDelete" IS NOT TRUE AND s."isDelete" IS NOT TRUE AND NOT {network.POLE_CONNECTED} AND {where}""", p)


def motibag():
    return db.scalar("SELECT id FROM sub_stations WHERE code = '134045'")


def test_analysis_uses_several_agents_and_matches_the_database():
    r = ask("Analyze the complete Motibag substation network.")
    assert r["mode"] == "agents"
    assert agents_of(r) == ["database", "electrical", "electrical", "gis", "database", "supervisor"]
    assert all(a["status"] == "ok" for a in r["agents"])
    n = orphans("s.substation_id = :s", s=motibag())
    assert f"{n:,} poles have no incoming and no outgoing connection" in r["answer"]
    assert "Conflict" not in r["answer"]


def test_disconnected_ht_poles_on_the_map():
    r = ask("Find all disconnected HT poles in Motibag substation and show them on the map.")
    assert 0 < len(r["table"]["rows"]) <= orphans("s.substation_id = :s", s=motibag())
    assert {row[3] for row in r["table"]["rows"]} <= {"HT", "HT+LT"}
    assert r["map"]["substation_id"] == motibag() and r["map"]["analysis"]["pole_kind"] == "HT"


def test_this_feeder_follows_the_conversation():
    first = ask("Find all disconnected poles in this feeder.")
    assert "No feeder has been selected" in first["answer"]
    second = ask("Find all disconnected poles in Bachat Bhawan feeder", first["session_id"])
    third = ask("Find all disconnected poles in this feeder.", first["session_id"])
    assert len(third["table"]["rows"]) == len(second["table"]["rows"]) > 0


def test_dtcs_over_a_pole_count():
    r = ask("Show all DTCs having more than 50 LT poles.")
    assert r["table"]["rows"] and all(row[r["table"]["columns"].index("lt_poles")] > 50 for row in r["table"]["rows"])


def test_pole_troubleshooting_and_follow_up():
    pole = db.scalar("""SELECT a.id FROM pole_asset p JOIN assets a ON a.id = p.asset_id JOIN sites s ON s.id = p.site_id
        WHERE a."isDelete" IS NOT TRUE AND s."isDelete" IS NOT TRUE AND NOT a.is_virtual AND NOT EXISTS (SELECT 1 FROM asset_connections c
              WHERE c."isDelete" IS NOT TRUE AND a.id IN (c.from_asset_id, c.to_asset_id)) ORDER BY a.id LIMIT 1""")
    r = ask(f"Why is pole asset {pole} disconnected?")
    assert "no active connection record" in r["answer"]
    again = ask("How many outgoing connections does this pole have?", r["session_id"])
    assert "0 outgoing" in again["answer"]


def test_report_is_downloadable(tmp_path):
    r = ask("Generate HT pole inventory report for Motibag substation as csv")
    meta = r["files"][0]
    assert meta["rows"] > 0 and (tmp_path / meta["name"]).is_file()
    client = TestClient(app)
    assert client.get(meta["url"]).status_code == 200
    assert "DB_PASSWORD" not in client.get("/api/agents/report/..%2F..%2F.env").text
    assert client.get("/api/agents/report/.env").status_code == 404


def test_coordinate_change_without_values_asks_and_saves_nothing():
    r = ask("Change pole coordinates after showing me the old and new locations.")
    assert "latitude" in r["answer"] and not r["pending"] and not r["refresh"]


@pytest.mark.parametrize("question", ["show orphan poles", "Find all disconnected LT poles",
                                      "Find isolated sections in Pannalalnagar substation",
                                      "How many outgoing connections does DTC 4396115 have?"])
def test_existing_questions_keep_their_handler(question):
    assert ask(question)["mode"] != "agents"


def test_stream_reports_each_step_then_the_answer():
    client = TestClient(app)
    with client.stream("POST", "/api/agents/chat", json={"message": "Find missing connections between HT poles."}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert r.status_code == 200
    assert events[0]["type"] == "plan" and events[-1]["type"] == "answer"
    assert any(e.get("status") == "running" for e in events)
    stats = client.get("/api/agents/stats").json()
    assert stats["completed"] >= 2 and stats["total_agents"] == 8


def test_virtual_pole_on_a_connected_pole_is_not_an_orphan():
    virtual = db.scalar(f"""SELECT a.id FROM pole_asset p JOIN assets a ON a.id = p.asset_id JOIN sites s ON s.id = p.site_id
        WHERE a."isDelete" IS NOT TRUE AND s."isDelete" IS NOT TRUE AND NOT {network.DIRECT_CONNECTION}
          AND {network.CONNECTED_PARENT} IS NOT NULL ORDER BY a.id LIMIT 1""")
    assert virtual
    listed = {row[0] for row in ask("show orphan poles")["table"]["rows"]}
    assert virtual not in listed
    assert "It is not disconnected" in ask(f"Why is pole asset {virtual} disconnected?")["answer"]
