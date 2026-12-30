import pytest
from fastapi import HTTPException
from backend import commands, db, edits, graph, pole_conditions, topology, writedb


@pytest.mark.parametrize("request_text,key", [
    ("Add DTC as an asset", "nested_dtc"),
    ("Add pole as asset in DTC", "nested_pole"),
    ("Connect HT pole 1 to LT pole 2", "ht_lt_poles"),
    ("Connect DTC 123 to HT pole 456", "dtc_ht"),
    ("Connect LT busbar to HT line", "ht_lt_lines"),
    ("Connect LT line to HT busbar", "ht_lt_lines"),
])
def test_blocked_chat(request_text, key):
    out = {}
    assert topology.LABELS[key] in commands.handle(request_text, {}, {}, out)
    assert not out


def test_direction_and_child_rules():
    ht = dict(type="POLE", kind="HT", parent_asset_id=3)
    lt = dict(type="POLE", kind="LT")
    dtc = dict(type="DISTRIBUTION_TRANSFORMER", parent_asset_id=1)
    nodes = {1: ht, 2: lt, 3: dtc, 4: dict(type="BUSBAR", kv="415 V"), 5: dict(type="LINE_FEEDER", kv="11 kV")}
    g = graph.Graph(nodes, [(i, a, b, None, None) for i, (a, b) in enumerate([(1, 2), (3, 1), (4, 5)])])
    assert {k for k, *_ in topology.violations(g, set(nodes))} == set(topology.LABELS)
    assert not topology.connection(ht, dtc)
    assert not topology.connection(dtc, lt)
    assert not topology.connection(ht, dict(type="POLE", kind="HT+LT"))
    assert not topology.connection(nodes[4], dict(type="BUSBAR", kv=None))
    assert not topology.command_error("Assign pole asset 123 to DTC #2")
    assert not topology.command_error("Connect HT pole to DTC")


def test_edit_guard(monkeypatch):
    monkeypatch.setattr(writedb, "records", lambda *a, **kw: [
        dict(id=17, src=1, dst=2, src_kind="HT", dst_kind="LT", src_type="POLE", dst_type="POLE")])
    monkeypatch.setattr(graph, "get", lambda **kw: graph.Graph({}, []))
    for edit in [("pole_asset", 1, {"pole_category": "HT"}), ("asset_connections", 17, {"isDelete": False})]:
        with pytest.raises(HTTPException) as error:
            edits._check_wiring(None, [edit])
        assert error.value.status_code == 409
    edits._check_wiring(None, [("asset_connections", 17, {"isDelete": "true"})])


def test_images(monkeypatch):
    def query(sql, params):
        assert params == {"id": 2}
        assert "EXISTS" in sql and "site_images" in sql and "m.feeder_id = :id" in sql
        return ["asset_id", "total", "missing", "no_reference"], [[19, 703, 7, 4]], True
    monkeypatch.setattr(db, "query", query)
    out = {}
    result = pole_conditions.image_answer("HOW MANY POLES ARE NOT HAVING IMAGES IN CHETNA FEEDER",
        {"ctx": {}}, out, lambda *a: ("feeder", [dict(id=2, name="11KV CHETNA")], False))
    assert "7 of 703" in result and "**4**" in result
    assert out["table"]["rows"] == [[19]] and out["table"]["truncated"]


def test_preflight_uses_recorded_types(monkeypatch):
    from backend.api_edit import check_topology
    g = graph.Graph({1: dict(type="DISTRIBUTION_TRANSFORMER"), 2: dict(type="POLE", kind="HT")}, [])
    monkeypatch.setattr(graph, "get", lambda **kw: g)
    assert check_topology(1, 2, "connection")["reason"] == topology.LABELS["dtc_ht"]
    assert check_topology(1, 2, "parent")["reason"] == topology.LABELS["nested_pole"]
    assert check_topology(2, 1, "parent")["reason"] == topology.LABELS["nested_dtc"]
    assert not check_topology(2, 1, "connection")["blocked"]
    assert check_topology(1, 99, "connection")["blocked"]
