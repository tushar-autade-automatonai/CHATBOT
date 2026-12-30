import pytest

from backend import commands, edits


@pytest.mark.parametrize("bearing", range(0, 360, 45))
def test_directional_move(bearing):
    origin = (19.874077, 75.331429)
    point = edits.destination(*origin, 5, bearing)
    assert edits.haversine_m(*origin, *point) == pytest.approx(5)
    if bearing == 90:
        assert point[1] > origin[1]
    if bearing == 180:
        assert point[0] < origin[0]


def test_open_move_and_shift(monkeypatch):
    pole = dict(asset_id=68, lat=19.87, lon=75.33, substation_id=1)
    monkeypatch.setattr(edits, "find_poles", lambda ident: [pole] if ident == "asset 68" else [])
    out = {}
    commands.handle("Move pole asset 68 on map", {}, {}, out)
    assert out["map"]["move_pole"] and out["map"]["focus_asset_id"] == 68
    assert "pending" not in out
    def preview(aid, lat, lon, **kw):
        assert aid == 68 and lon < 75.33 and lat > 19.87
        return {"map": {"before": [19.87, 75.33]}, "pending_id": "test"}
    monkeypatch.setattr(edits, "plan_move", preview)
    monkeypatch.setattr(commands, "_preview", lambda out, session, plan, user: plan["pending_id"])
    assert commands.handle("Shift pole asset 68 by 8 metres north-west", {}, {}, {}) == "test"
    assert "greater than zero" in commands.handle("Move pole asset 68 0 m east", {}, {}, {})
    pole["lat"] = None
    assert "no recorded position" in commands.handle("Shift pole asset 68 4m west", {}, {}, {})


@pytest.mark.parametrize("axis", ["latitude", "longitude"])
def test_single_axis_restore(axis):
    original = dict(latitude=19, longitude=75)
    change = dict(asset_id=68, row_before=original, old_values={axis: str(original[axis])},
                  new_values={axis: str(original[axis] + .01)})
    undo = edits._restored_map(change, "undo")
    redo = edits._restored_map(change, "redo")
    assert undo["after"] == redo["before"] == [19, 75]
    assert redo["after"] == undo["before"] != [19, 75]
