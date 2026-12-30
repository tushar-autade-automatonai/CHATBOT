import pytest

from backend import assistant, db, substation_chat


@pytest.mark.parametrize("question,expected", [
    ("What is a substation?", "switches circuits"),
    ("How does a distribution substation work?", "busbar"),
    ("What are the main components of a substation?", "relay"),
    ("Explain substation equipment", "circuit breaker"),
    ("What are the types of substations?", "step-up"),
    ("What is a 33/11 kV substation?", "3 to 1"),
    ("What is substation capacity?", "MVA"),
    ("उपकेंद्र म्हणजे काय?", "वीज"),
    ("उपकेंद्रातील उपकरणे", "बसबार"),
])
def test_station_notes(monkeypatch, question, expected):
    monkeypatch.setattr(db, "query", lambda *a, **kw: pytest.fail("Should be offline"))
    result = assistant.answer(question)
    assert expected in result["answer"]
    assert not result["sql"] and result["mode"] == "specialist"


@pytest.fixture
def station(monkeypatch):
    row = dict(id=7, name="33KV Testville", code="0007", voltage_level="33/11 kV",
               capacity_mva="30 MVA", no_of_power_transformers=3, is_active=False, no_of_bays=0,
               commissioning_date="2001-01-01", district="Test District")
    monkeypatch.setattr(substation_chat, "_lookup", lambda q: [row] if q in ("testville", "0007", "33kv testville") else [])
    monkeypatch.setattr(substation_chat, "_record", lambda sid: row if sid == 7 else None)
    monkeypatch.setattr(substation_chat.network, "substation_summary",
                        lambda sid: {"feeders": 5, "dtcs": 20, "poles": {"total": 100}})
    return row


@pytest.mark.parametrize("q,value", [
    ("Show Testville substation details", "5 linked feeders"),
    ("What is the voltage of Testville substation?", "33/11 kV"),
    ("Capacity of substation 0007", "30 MVA"),
    ("When was 33 kV Testville substation commissioned?", "2001-01-01"),
    ("How many power transformers are there at Testville substation?", "Power transformers: **3**"),
    ("What is the district of Testville substation?", "Test District"),
    ("Is Testville substation active?", "Active record: **No**"),
    ("What breaker type is at Testville substation?", "Breaker type: **Not recorded**"),
    ("How many bays are in Testville substation?", "Bays: **0**"),
    ("What is the current load of Testville substation?", "no verified live telemetry"),
    ("Testville उपकेंद्राची क्षमता किती आहे?", "30 MVA"),
])
def test_station_answer(station, q, value):
    r = assistant.answer(q)
    assert value in r["answer"]
    assert r["evidence"]["agent"] == "Substation records"


def test_profile_followup_and_no_guessing(station, monkeypatch):
    sid = assistant.answer("Tell me about Testville substation")["session_id"]
    assert "30 MVA" in assistant.answer("What is its capacity?", sid)["answer"]
    assert "couldn't match" in assistant.answer("Capacity of Atlantis substation", sid)["answer"]
    monkeypatch.setattr(substation_chat, "_lookup", lambda target: [station, dict(station, code="0008")])
    r = assistant.answer("Testville substation details", sid)
    assert "Several" in r["answer"] and len(r["table"]["rows"]) == 2


def test_other_network_requests_unchanged():
    for q in ("Show feeders in this substation", "Show substation map", "Move pole 123 to this substation",
              "Show complete hierarchy of Pannalalnagar substation", "Which substation has highest capacity?"):
        assert substation_chat.answer(q, {}, {}) is None


def test_partial_record_and_missing_links(station, monkeypatch):
    monkeypatch.setattr(substation_chat.network, "substation_summary",
                        lambda sid: {"feeders": 0, "dtcs": 0, "poles": {"total": 0}})
    r = assistant.answer("Information of Testville")
    assert "Partial record" in r["answer"] and "breaker type" in r["answer"]
    assert "No linked feeders recorded" in r["answer"]
    assert "30 MVA" in r["answer"]


@pytest.mark.parametrize("n", [0, 1, 2])
def test_coverage_follows_records(monkeypatch, n):
    cols = ["name", "code", "voltage_primary_kv", "breaker_type", "district", "matches"]
    rows = [[f"Station {i}", f"00{i}", 33, "VCB", "Test", n] for i in range(n)]
    monkeypatch.setattr(db, "query", lambda sql: (cols, rows, False))
    r = assistant.answer("Which substations have detailed information?")
    assert len(r["table"]["rows"]) == n
    assert ("Only **Station 0**" in r["answer"]) == (n == 1)
    assert "PANNALALNAGAR" not in r["answer"]


def test_pole_factory_profile_is_a_station(station, monkeypatch):
    monkeypatch.setattr(substation_chat, "_lookup", lambda q: [station] if q == "pole factory" else [])
    assert "Partial record" in assistant.answer("Show Pole Factory substation details")["answer"]
