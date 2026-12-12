"""Exercise building-road metric outputs with synthetic ArcPy substitutes."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from checks import building_road_conflict as module


def rectangle(xmin, ymin, xmax, ymax):
    extent = SimpleNamespace(XMin=xmin, YMin=ymin, XMax=xmax, YMax=ymax)

    def intersect(other, dimension):
        assert dimension == 4
        bounds = other.extent
        left, right = max(xmin, bounds.XMin), min(xmax, bounds.XMax)
        bottom, top = max(ymin, bounds.YMin), min(ymax, bounds.YMax)
        if left >= right or bottom >= top:
            return None
        return rectangle(left, bottom, right, top)

    return SimpleNamespace(
        type="polygon",
        pointCount=4,
        area=(xmax - xmin) * (ymax - ymin),
        extent=extent,
        intersect=intersect,
    )


@pytest.mark.parametrize("meters_per_unit", [0.3048, 1.0])
def test_building_road_conflicts_use_meters_and_square_meters(monkeypatch, meters_per_unit):
    coordinate_scale = 0.3048 / meters_per_unit
    building_bounds_ft = {1: (20, 10, 30, 12), 2: (40, 4.5, 42, 6.5), 3: (50, 1, 60, 4)}
    buildings = {
        fid: rectangle(*(x * coordinate_scale for x in bounds))
        for fid, bounds in building_bounds_ft.items()
    }
    # The buildings lie alongside the straight section, away from the rounded ends.
    length = 100 * coordinate_scale
    buffer = MagicMock(side_effect=lambda distance: rectangle(0, -distance, length, distance))
    road = SimpleNamespace(type="polyline", pointCount=2, length=length, buffer=buffer)
    sr = SimpleNamespace(type="Projected", factoryCode=1, metersPerUnit=meters_per_unit)
    datasets = {"buildings": buildings, "roads": {99: road}}

    monkeypatch.setattr(module, "validate_feature_class", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(module, "get_spatial_reference", lambda _: sr)
    monkeypatch.setattr(module, "read_geometries_to_dict", datasets.__getitem__)
    insert_cursor = MagicMock()
    cursor = insert_cursor.return_value.__enter__.return_value
    fake_arcpy = SimpleNamespace(da=SimpleNamespace(InsertCursor=insert_cursor))
    monkeypatch.setattr(module, "arcpy", fake_arcpy)

    checker = module.BuildingRoadConflictChecker()
    checker.messenger = MagicMock()
    monkeypatch.setattr(checker, "_create_output_schema", MagicMock())
    count, stats = checker.check_conflicts("buildings", "roads", "out", 5.0, 0.5)

    assert count == 2
    fields = insert_cursor.call_args.args[1]
    rows = [dict(zip(fields, call.args[0])) for call in cursor.insertRow.call_args_list]
    areas = {row["BUILDING_FID"]: row["CONFLICT_AREA_M2"] for row in rows}
    assert areas == pytest.approx({1: 1.8580608, 3: 2.7870912})
    assert all(row["BUFFER_DIST_M"] == 5.0 for row in rows)
    assert stats["buffer_distance"] == 5.0
    assert buffer.call_args.args[0] == pytest.approx(5.0 / meters_per_unit)
