import pytest

from backend import assistant, db, pole_conditions


QUESTION = "WHICH HT POLE IS DIRECTLY CONNECTED TO LT IN SBH COLONY FEEDER"


@pytest.mark.parametrize("question,first,scope_id", [
    (QUESTION + "\\", "HT", 4),
    ("How many LT poles are directly connected to HT in Pannalalnagar substation?", "LT", 1),
    ("Find direct HT-to-LT connections across all substations", "HT", None),
    ("List connections between HT and LT poles in SBH Colony feeder", "HT", 4),
    ("Which HT poles have a direct connection to LT poles in SBH Colony feeder under Pannalalnagar substation?", "HT", 4),
])
def test_pair_report(monkeypatch, question, first, scope_id):
    def resolve(q, ctx):
        if "substation" in q:
            return "substation", [dict(id=1, name="33KV PANNALALNAGAR")], False
        return "feeder", [dict(id=4, name="11 kV SBH Colony")], False

    def query(sql, params):
        assert "asset_connections" not in sql
        assert "previous_pole_id" in sql and "next_pole_id" in sql and "pole_number_id" in sql
        assert "HAVING count(DISTINCT id)=1" in sql and "u.id<>p.id" in sql
        assert params.get("scope_id") == scope_id
        assert params["first"] == first and {first, params["second"]} == {"HT", "LT"}
        return [], [["NIN1", 507, "NIN2", 391, "Previous", "A", "A", "S", 1, 1, 10, 2, 3]], False

    monkeypatch.setattr(assistant, "find_scope", resolve)
    monkeypatch.setattr(db, "scalar", lambda *args: 1)
    monkeypatch.setattr(db, "query", query)
    result = assistant.answer(question)
    assert f"1 {first} pole" in result["answer"]
    assert "Previous" in result["answer"] and "2 of 10" in result["answer"]
    assert len(result["table"]["rows"]) == 1 and result["table"]["columns"][0] == first + " NIN"


def test_no_match_and_ambiguous_scope(monkeypatch):
    session = {"ctx": {"feeder": {"id": 2, "name": "Chetna"}}}
    out = {}
    monkeypatch.setattr(db, "query", lambda *a: ([], [[0, 0, 10, 0, 3]], False))
    answer = pole_conditions.direct_links("Which HT poles are connected to LT poles in this feeder?", session, out, None)
    assert "No direct" in answer and "Chetna" in answer and "table" not in out
    for resolve in (lambda *a: (None, [], False), lambda *a: ("feeder", [{"name": "SBH Colony"}], True)):
        assert "code" in pole_conditions.direct_links(QUESTION, session, {}, resolve)
    for text in ("Connect HT pole to LT pole", "How many HT and LT poles are connected to Vishwarup Hall DTC?",
                 "HT poles in SBH feeder", "Show HT and LT pole totals"):
        assert pole_conditions.direct_links(text, session, {}, None) is None


def test_pole_sequence_preserves_branches(monkeypatch):
    def query(sql, params):
        assert "asset_connections" not in sql and params == {"id": 391}
        return [], [["A", "Next", "LT", "B", 393, "SBH"], ["A", "Next", "LT", "C", 392, "SBH"]], False
    monkeypatch.setattr(db, "query", query)
    r = assistant.answer("Show previous and next poles for pole asset 391")
    assert "No verified reference" in r["answer"]
    assert [row[3] for row in r["table"]["rows"]] == [393, 392]
