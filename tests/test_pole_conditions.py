import pytest
from backend import assistant, db, specialists, pole_conditions, config

QUESTION = "SHOW ME BEND POLES FROM PANALALNAGAR SUBSTATION"


def test_validator_rejects_substitutions():
    for condition in ["Rusted", "Good", "Damaged"]:
        sql = f"SELECT nin FROM pole_asset p WHERE p.pole_condition ILIKE '%{condition}%'"
        assert specialists.check_filter(sql, QUESTION, set())
    assert specialists.check_filter("SELECT nin FROM pole_asset WHERE pole_condition='Bend'", QUESTION, set()) is None


@pytest.mark.parametrize("question,label", [(QUESTION, "bend"), ("Show bent poles from Panalalnagar substation", "bend"),
    ("list good poles", "good"), ("Show rusted poles", "rusted"), ("Show LT bent poles", "bend")])
def test_condition_report(monkeypatch, question, label):
    monkeypatch.setattr(config, "LLM_ENABLED", True)
    monkeypatch.setattr(assistant, "llm_answer", lambda *a: pytest.fail("Model should not select the condition"))
    monkeypatch.setattr(assistant, "find_scope", lambda *args: ("substation", [dict(id=1, name="33KV PANNALALNAGAR")], False))
    def query(sql, params):
        assert "lower(trim(p.pole_condition)) = :condition" in sql
        assert params["condition"] == label
        if "substation" in question.lower():
            assert params["scope_id"] == 1
        if "LT" in question:
            assert params["category"] == "LT"
        return ["pole_condition", "total"], [[label.title(), 1]], False
    monkeypatch.setattr(db, "query", query)
    r = assistant.answer(question)
    assert r["table"]["rows"] == [[label.title()]]
    assert r["evidence"]["filters"][0][1] == label.title()


def test_conditions_fail_closed(monkeypatch):
    monkeypatch.setattr(db, "query", lambda *a: pytest.fail("Unexpected unfiltered query"))
    for q in ("Show bent and rusted poles", "Show poles that are not bent", "Show good poles in this feeder",
              "Show bent poles in Atlantis substation", "Show bent poles in CHETNA feeder with missing GPS"):
        assert pole_conditions.answer(q, {"ctx": {}}, {}, lambda *a: (None, [], False))
    assert pole_conditions.answer("Set pole condition to Good", {}, {}, None) is None
