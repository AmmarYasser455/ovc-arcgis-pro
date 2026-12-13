"""Exercise building-road metric outputs with synthetic ArcPy substitutes."""

from contextlib import nullcontext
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


@pytest.mark.parametrize("building_unit, road_unit", [(1, 1), (0.3048, 0.3048),
                                                     (1, 0.3048), (0.3048, 1)])
def test_checker_aligns_road_coordinates_before_buffering(monkeypatch, building_unit, road_unit):
    """Simulate cursor projection between two grid definitions with the same origin and GCS."""
    from utils import cursor_helpers

    gcs = SimpleNamespace(type="Geographic", factoryCode=4269)

    def spatial_ref(unit):
        # Custom definitions both have factoryCode=0, but are not necessarily equal.
        return SimpleNamespace(type="Projected", factoryCode=0, metersPerUnit=unit, GCS=gcs)

    building_sr, road_sr = spatial_ref(building_unit), spatial_ref(road_unit)
    spatial_refs = {"buildings": building_sr, "roads": road_sr}

    def road_in(unit):
        def buffer(distance):
            return rectangle(300000 / unit, 60000 / unit - distance,
                             300040 / unit, 60000 / unit + distance)
        return SimpleNamespace(type="polyline", pointCount=2, length=40 / unit, buffer=buffer)

    def search_cursor(feature_class, fields, *, where_clause=None, spatial_reference=None):
        assert fields == ["OBJECTID", "SHAPE@"]
        if feature_class == "buildings":
            assert spatial_reference is None
            return [
                (17, rectangle(*(v / building_unit for v in (300010, 60002, 300012, 60004)))),
                (23, rectangle(*(v / building_unit for v in (300020, 60007, 300022, 60009)))),
            ]
        assert spatial_reference is None or spatial_reference == building_sr
        unit = spatial_reference.metersPerUnit if spatial_reference else road_unit
        return [(99, road_in(unit)), (101, None)]

    reader = MagicMock(side_effect=search_cursor)
    insert_cursor = MagicMock()
    monkeypatch.setattr(cursor_helpers, "get_oid_field", lambda _: "OBJECTID")
    monkeypatch.setattr(cursor_helpers, "arcpy", SimpleNamespace(
        da=SimpleNamespace(SearchCursor=lambda *a, **kw: nullcontext(reader(*a, **kw)))))
    monkeypatch.setattr(module, "validate_feature_class", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(module, "get_spatial_reference", spatial_refs.__getitem__)
    monkeypatch.setattr(module, "arcpy", SimpleNamespace(
        da=SimpleNamespace(InsertCursor=insert_cursor)))

    checker = module.BuildingRoadConflictChecker()
    checker.messenger = MagicMock()
    schema = MagicMock()
    monkeypatch.setattr(checker, "_create_output_schema", schema)

    count, _ = checker.check_conflicts("buildings", "roads", "out", 5.0, 0.5)

    assert count == 1
    schema.assert_called_once_with("out", building_sr)
    cursor = insert_cursor.return_value.__enter__.return_value
    fields = insert_cursor.call_args.args[1]
    [row] = [dict(zip(fields, call.args[0])) for call in cursor.insertRow.call_args_list]
    assert (row["BUILDING_FID"], row["ROAD_FID"]) == (17, 99)
    assert row["CONFLICT_AREA_M2"] == pytest.approx(4)
    assert row["BUFFER_DIST_M"] == 5
    assert reader.call_args.kwargs.get("spatial_reference") == (
        building_sr if building_unit != road_unit else None
    )


@pytest.mark.parametrize("road_type,gcs_code,message", [
    ("Projected", 4326, "same geographic coordinate system"),
    ("Unknown", 0, "known coordinate systems"),
])
def test_checker_rejects_unaligned_inputs_before_reading_or_writing(
        monkeypatch, road_type, gcs_code, message):
    building_sr = SimpleNamespace(type="Projected", factoryCode=0,
                                  GCS=SimpleNamespace(type="Geographic", factoryCode=4269))
    road_sr = SimpleNamespace(type=road_type, factoryCode=0,
                              GCS=SimpleNamespace(type="Geographic", factoryCode=gcs_code))
    monkeypatch.setattr(module, "validate_feature_class", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(module, "get_spatial_reference",
                        {"buildings": building_sr, "roads": road_sr}.__getitem__)
    reader = MagicMock()
    monkeypatch.setattr(module, "read_geometries_to_dict", reader)
    checker = module.BuildingRoadConflictChecker()
    checker.messenger = MagicMock()
    schema = MagicMock()
    monkeypatch.setattr(checker, "_create_output_schema", schema)

    with pytest.raises(ValueError, match=message):
        checker.check_conflicts("buildings", "roads", "out")
    reader.assert_not_called()
    schema.assert_not_called()
