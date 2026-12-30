"""Offline agent routing, source disclosure, arithmetic and database scope."""
import pytest

from backend import assistant, specialists, config, db, local_llm


@pytest.mark.parametrize("question,expected", [
    ("What is an orphan pole?", "zero incoming and zero outgoing"),
    ("What is a DTC?", "magnetic induction"),
    ("What is the difference between kW and kVA?", "apparent power"),
    ("Why are transformers rated in kVA?", "winding losses"),
    ("Calculate 100 kVA at 0.8 PF", "80 kW"),
    ("Calculate 100 kVA at -0.8 PF", "positive"),
    ("Explain HT and LT", "HT+LT"),
    ("What is power factor?", "80 kW"),
    ("फीडर म्हणजे काय?", "उपकेंद्रातून"),
    ("Calculate 100 kVA at PF 0.8", "80 kW"),
    ("Convert 80 kW at power factor 80%", "100 kVA"),
    ("Find power factor for 40 kW and 50 kVA", "0.8"),
    ("Calculate 5 kW for 3 hours", "15 kWh"),
    ("Calculate 5 kW at PF 0", "positive"),
    ("Calculate 5 kW at PF 1.2", "positive"),
    ("Calculate 5 kW at PF -0.5", "positive"),
    ("Calculate 5 kW for 3 hours and 4 hours", "positive"),
    ("Calculate 100 kW and 50 kVA", "cannot exceed"),
])
def test_offline_answers(monkeypatch, question, expected):
    monkeypatch.setattr(db, "query", lambda *a, **kw: pytest.fail("Unexpected DB access"))
    monkeypatch.setattr(local_llm, "available", lambda: pytest.fail("Unexpected AI access"))
    r = assistant.answer(question)
    assert expected in r["answer"]
    assert r["evidence"]["source"] and not r["sql"] and not r["tables"]


def test_model_only_selects_reference_keys(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(local_llm, "available", lambda: True)

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": '{"topics":["Power factor", "invented output"]}'}}

    monkeypatch.setattr(specialists.httpx, "post", lambda *a, **kw: Response())
    r = assistant.answer("Why does low power factor increase current?")
    assert "invented output" not in r["answer"] and "resistive" in r["answer"]
    assert "Ollama" in r["evidence"]["steps"][0]


def test_privacy_precedes_tools():
    assert assistant.answer("Explain power factor and passwords")["mode"] == "refused"


def test_no_dropped_scope_or_age(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "none")
    monkeypatch.setattr(assistant, "find_scope", lambda *a: (None, [], False))
    monkeypatch.setattr(db, "query", lambda *a, **kw: pytest.fail("Unexpected total"))
    out = {}
    text = assistant.rule_answer("How many HT poles are older than 10 years?", "en", {"ctx": {}}, out)
    assert "couldn't verify" in text
    assert specialists.report("Show pole condition breakdown in CHETNA feeder", {}) is None
    assert specialists.knowledge("What is the power factor of this feeder?", "en") is None


def test_filter_checks():
    q = "count rusted poles in this feeder"
    assert specialists.check_filter("SELECT COUNT(*) FROM pole_asset WHERE is_delete=0", q, {4})
    sql = "SELECT count(*) FROM pole_asset WHERE pole_condition ILIKE '%rust%' AND feeder_id=4"
    assert specialists.check_filter(sql, q, {4}) is None
    assert specialists.check_filter(sql, q, {6})
    assert specialists.check_filter(sql, q, {4}, "feeder") is None
    assert specialists.check_filter(sql, q, {4}, "dtc")
    assert specialists.check_filter(sql.replace("feeder_id", "COALESCE(m.feeder_id, s.feeder_id)"), q, {4}, "feeder") is None
    assert specialists.check_filter(sql, "count poles older than 5 years", {4})


def test_db_failure_has_no_internal_details(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("PRIVATE_ERROR")
    monkeypatch.setattr(db, "query", fail)
    r = assistant.answer("Show pole condition breakdown")
    assert "PRIVATE_ERROR" not in r["answer"]
    assert r["mode"] == "unavailable"


def test_report_and_sql_history(monkeypatch):
    def fake_query(sql, params):
        assert params == {"height": 9, "kind": "HT"}
        assert "p.pole_height > :height" in sql
        db.replay([sql])
        return ["poles"], [[42]], False
    monkeypatch.setattr(db, "query", fake_query)
    r = assistant.answer("Count HT poles taller than 9 m")
    assert "42" in r["answer"] and "pole_asset" in r["tables"]
    assert assistant.answer("show SQL", r["session_id"])["sql"] == r["sql"]
    assert assistant.answer("What is HT?", r["session_id"])["sql"] == []

def test_offline_paraphrase_and_index(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "none")
    r = assistant.answer("Why does low power factor increase current?")
    assert "resistive losses" in r["answer"] and not r["sql"]
    for topic in specialists.NOTES:
        assert specialists.knowledge(topic, "en"), topic
