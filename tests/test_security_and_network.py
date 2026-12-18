"""Run with:  venv/bin/python -m pytest -q tests   (needs the local msedcl_poles database)"""
import pytest

from backend import assistant, db, network as net, schema_ctx, sqlguard

TABLES = set(schema_ctx.all_tables())

REJECTED = [
    "DROP TABLE assets", "DELETE FROM assets", "UPDATE assets SET nin='x'", "INSERT INTO assets(id) VALUES (1)",
    "SELECT 1; DROP TABLE assets", "ALTER TABLE assets ADD c int", "CREATE TABLE z(a int)", "TRUNCATE assets",
    "SELECT * INTO newt FROM assets", "COPY assets TO '/tmp/x'", "SELECT * FROM assets FOR UPDATE",
    "WITH x AS (DELETE FROM assets RETURNING *) SELECT * FROM x",
    "SELECT pg_sleep(100)", "SELECT pg_read_file('/etc/passwd')", "SELECT set_config('a','b',false)", "SELECT lo_import('/etc/passwd')",
    "SELECT dblink('x','y')", "SELECT * FROM pg_catalog.pg_tables", "SELECT * FROM information_schema.tables",
    "SELECT * FROM auth_user", "SELECT * FROM public.login_otps", "SELECT * FROM assets a JOIN django_session s ON true",
    "SELECT * FROM no_such_table", "SET ROLE postgres", "",
]


@pytest.mark.parametrize("sql", REJECTED)
def test_guard_rejects(sql):
    with pytest.raises(sqlguard.SQLRejected):
        sqlguard.validate(sql, TABLES)


def test_guard_accepts_readonly_select_and_cte():
    sql, used = sqlguard.validate("WITH c AS (SELECT circle_id, count(*) n FROM feeders GROUP BY 1) SELECT * FROM c JOIN circles ci ON ci.id=c.circle_id", TABLES)
    assert used == ["circles", "feeders"] or set(used) == {"circles", "feeders"}


def test_user_sql_is_row_limited():
    r = assistant.run_user_sql("SELECT id FROM spatial_ref_sys")      # blocked table
    assert "error" in r
    r = assistant.run_user_sql("SELECT id FROM assets")
    assert r["row_count"] <= 500 and r["truncated"] is True


def test_database_role_itself_cannot_write():
    with pytest.raises(Exception):
        db.query("DELETE FROM assets WHERE id = -1")


def test_statement_timeout_enforced():
    with pytest.raises(Exception):
        db.query("SELECT pg_sleep(1)", timeout_ms=5)


def test_substation_counts_are_consistent():
    s = net.substation_summary(1)
    t = net.substation_tree(1)
    assert s["feeders"] == len(t["feeders"])
    assert s["dtcs"] == sum(f["dtc_count"] for f in t["feeders"]) + len(t["dtcs_without_feeder"])
    p = s["poles"]
    assert p["total"] == p["HT"] + p["LT"] + p["HT+LT"] + p["UNSPECIFIED"]
    assert s["poles_connected"] + s["poles_orphan"] == p["total"]


def test_dtc_pole_counts_match_tree():
    t = net.substation_tree(1)
    d = next(d for f in t["feeders"] for d in f["dtcs"] if d["poles"]["total"] > 0)
    detail = net.dtc_detail(d["id"], page_size=500)
    assert detail["counts"]["total"] == d["poles"]["total"]


def test_chat_does_not_invent_unknown_entities():
    r = assistant.answer("show the complete diagram of Atlantis substation")
    assert r["diagram"] is None
    assert "couldn't match" in r["answer"] or "couldn't find a substation" in r["answer"]


def test_ambiguous_dtc_names_are_not_guessed():
    r = assistant.answer("how many poles does the Office DTC have")
    assert "Several" in r["answer"] or "several" in r["answer"]


def test_marathi_question_gets_marathi_answer():
    r = assistant.answer("किती फीडर 33KV PANNALALNAGAR उपकेंद्र अंतर्गत आहेत")
    assert r["language"] == "mr" and "फीडर" in r["answer"] and "7" in r["answer"]
