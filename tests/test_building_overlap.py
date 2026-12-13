"""Exercise the overlap checker with synthetic polygons and an ArcPy stub."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from checks import building_overlap


def polygon(xmin, xmax, area):
    return SimpleNamespace(
        type="polygon",
        pointCount=4,
        area=area,
        extent=SimpleNamespace(XMin=xmin, XMax=xmax, YMin=0, YMax=10),
    )


@pytest.mark.parametrize(
    "meters_per_unit, native_area, threshold, expected_area",
    [
        (0.3048, 10.0, 1.0, None),  # 10 ft² is less than 1 m².
        (0.3048, 20.0, 1.0, 1.8580608),
        (1.0, 2.0, 1.0, 2.0),
    ],
)
def test_overlap_threshold_and_output_are_square_meters(
    monkeypatch, meters_per_unit, native_area, threshold, expected_area
):
    sr = SimpleNamespace(type="Projected", metersPerUnit=meters_per_unit)
    a, b = polygon(0, 10, 40), polygon(5, 15, 50)
    intersection = polygon(5, 10, native_area)
    a.intersect = b.intersect = lambda other, dimension: intersection

    monkeypatch.setattr(building_overlap, "validate_feature_class", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(building_overlap, "get_spatial_reference", lambda _: sr)
    monkeypatch.setattr(building_overlap, "read_geometries_to_dict", lambda _: {1: a, 2: b})
    insert_cursor = MagicMock()
    cursor = insert_cursor.return_value.__enter__.return_value
    fake_arcpy = SimpleNamespace(da=SimpleNamespace(InsertCursor=insert_cursor))
    monkeypatch.setattr(building_overlap, "arcpy", fake_arcpy)

    checker = building_overlap.BuildingOverlapChecker()
    monkeypatch.setattr(checker, "_create_output_schema", MagicMock())
    checker.messenger = MagicMock()
    count, stats = checker.check_overlaps("input", "output", min_overlap_area=threshold)

    if expected_area is None:
        assert count == 0
        assert stats["total_area"] == 0
        cursor.insertRow.assert_not_called()
    else:
        assert count == 1
        assert stats["total_area"] == pytest.approx(expected_area)
        summary = checker.messenger.report_summary.call_args.kwargs["additional_stats"]
        assert summary["Total overlap area"] == building_overlap.format_area(expected_area)
        fields = insert_cursor.call_args.args[1]
        row = cursor.insertRow.call_args.args[0]
        assert row[fields.index(checker.output_config.field_overlap_area)] == pytest.approx(
            expected_area
        )
        assert row[fields.index(checker.output_config.field_overlap_ratio)] == pytest.approx(
            native_area / 40
        )


@pytest.mark.parametrize("size_a,size_b,area,threshold,expected", [
    (120, 120, 40, None, "PARTIAL"),  # OVC walkthrough B5/B6.
    (4, 100, 4, None, "CONTAINED"),
    (100, 4, 4, None, "CONTAINED"),
    (100, 100, 98, None, "DUPLICATE"),
    (4, 4, 0.5, None, "SLIVER"),
    (4, 4, 0.49, None, None),
    (4, 4, 0, 0, None),  # Shared boundary is not an area overlap.
])
def test_ovc_parity_through_checker(size_a, size_b, area, threshold, expected):
    checker = building_overlap.BuildingOverlapChecker()
    a, b = polygon(0, 10, size_a), polygon(5, 15, size_b)
    a.intersect = b.intersect = lambda other, dimension: polygon(5, 10, area)
    floor = checker.config.min_overlap_area_m2 if threshold is None else threshold
    results = checker._find_overlaps({1: a, 2: b}, floor, 1.0)
    if expected is None:
        assert not results
    else:
        [result] = results
        assert result.overlap_type == expected
        assert result.overlap_ratio == pytest.approx(area / min(size_a, size_b))
        if expected == "CONTAINED":
            assert checker._calculate_stats(results)["contained"] == 1
