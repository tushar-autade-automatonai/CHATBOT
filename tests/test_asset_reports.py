"""Orphan pole / orphan image reports, the no-sign-in switch and the condition-word check."""
import pytest

from backend import assistant, auth, config, db, network


@pytest.mark.parametrize("question", ["show orphan poles", "Show orphan images", "show images of pole asset 68"])
def test_reports_answer(question):
    r = assistant.answer(question)
    assert r["mode"] == "report" and r["evidence"]["source"] == "PostgreSQL"


def test_orphan_poles_keep_the_requested_feeder():
    r = assistant.answer("orphan poles in 11KV CHETNA feeder")
    assert "CHETNA" in r["answer"] and "feeder" in r["answer"]
    assert "substation" in assistant.answer("how many orphan poles in 33KV PANNALALNAGAR")["answer"]


def test_orphan_total_matches_direct_count():
    n = db.scalar(f'''SELECT count(*) FROM pole_asset p JOIN sites s ON s.id = p.site_id JOIN assets a ON a.id = p.asset_id
                      WHERE s."isDelete" IS NOT TRUE AND a."isDelete" IS NOT TRUE AND NOT {network.POLE_CONNECTED}''')
    assert f"**{n:,} orphan pole" in assistant.answer("show orphan poles")["answer"]


def test_definition_can_be_asked_directly():
    a = assistant.answer("show orphan poles")["answer"]
    b = assistant.answer("show poles not having incoming and outgoing connections")["answer"]
    assert a == b


def test_breakdown_excludes_deleted_sites():
    r = assistant.answer("Show pole condition breakdown")
    live = db.scalar('''SELECT count(*) FROM pole_asset p JOIN sites s ON s.id = p.site_id JOIN assets a ON a.id = p.asset_id
                        WHERE s."isDelete" IS NOT TRUE AND a."isDelete" IS NOT TRUE''')
    assert sum(row[1] for row in r["table"]["rows"]) == live


def test_locating_words_are_not_filters():
    for text in ("where is 11kv chetna feeder", "feeders that are in 33kv pannalalnagar"):
        assert not assistant._has_condition(text)
    assert assistant._has_condition("substations with more than 5 feeders")


def test_sign_in_switch(monkeypatch):
    assert auth.current_user(None)["role"] == "viewer"
    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    assert auth.current_user(None)["role"] == "admin" and auth.current_user("Bearer junk")["auth_disabled"]
