"""Exercise toolbox hooks and ArcPy renderer API calls with substitutes."""

from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from utils import result_symbology as gui


def test_overlap_renderer_colors_actual_output_categories():
    values = {name: SimpleNamespace(values=[[name]], label=name, symbol=SimpleNamespace())
              for name in ("DUPLICATE", "CONTAINED", "PARTIAL", "SLIVER")}
    group = SimpleNamespace(heading="", items=list(values.values()))
    renderer = SimpleNamespace(groups=[group])
    symbology = SimpleNamespace(renderer=renderer, updateRenderer=Mock())
    layer = SimpleNamespace(symbology=symbology)

    gui.style_result_layer(layer, "overlap")

    symbology.updateRenderer.assert_called_once_with("UniqueValueRenderer")
    assert symbology.renderer.fields == ["OVERLAP_TYPE"]
    assert group.heading == "Overlap type"
    assert all(item.symbol.color["RGB"][-1] == gui.POLYGON_OPACITY for item in values.values())
    assert len({tuple(item.symbol.outlineColor["RGB"]) for item in values.values()}) == 4
    assert values["CONTAINED"].label == "Contained footprint"


@pytest.mark.parametrize("result_type, geometry, expected_size", [
    ("CONFLICT", "polygon", None), ("DANGLE", "point", 9),
    ("DISCONNECTED", "polyline", 3), ("SELF_INTERSECTION", "point", 9),
])
def test_result_renderers_use_matching_geometry(result_type, geometry, expected_size):
    renderer = SimpleNamespace(symbol=SimpleNamespace())
    symbology = SimpleNamespace(renderer=renderer, updateRenderer=Mock())
    layer = SimpleNamespace(symbology=symbology)

    gui.style_result_layer(layer, result_type, geometry)

    symbology.updateRenderer.assert_called_once_with("SimpleRenderer")
    assert renderer.label == gui.RESULT_STYLES[result_type][0]
    assert getattr(renderer.symbol, "size", None) == expected_size
    if geometry != "polyline":
        assert renderer.symbol.outlineWidth > 1


def test_only_exact_result_is_reused_and_source_not_restyled(monkeypatch):
    output = "/results/results.gdb/building_overlaps"
    exact = SimpleNamespace(dataSource=output, isFeatureLayer=True, supports=Mock(return_value=True))
    false_match = SimpleNamespace(
        dataSource="/other/other.gdb/building_overlaps", isFeatureLayer=True,
        supports=Mock(return_value=True),
    )
    arc = MagicMock()
    arc.Describe.return_value.catalogPath = output
    active_map = arc.mp.ArcGISProject.return_value.activeMap
    active_map.listLayers.return_value = [false_match, exact]
    style = Mock()
    monkeypatch.setattr(gui, "arcpy", arc)
    monkeypatch.setattr(gui, "style_result_layer", style)

    gui.show_result(output, "overlap")
    active_map.addDataFromPath.assert_not_called()
    style.assert_called_once_with(exact, "overlap", "polygon")

    style.reset_mock()
    active_map.listLayers.return_value = [false_match]
    gui.show_result(output, "overlap")
    active_map.addDataFromPath.assert_called_once_with(output)
    style.assert_called_once_with(active_map.addDataFromPath.return_value, "overlap", "polygon")


def test_no_active_map_leaves_result_untouched(monkeypatch):
    arc = MagicMock()
    arc.mp.ArcGISProject.return_value.activeMap = None
    monkeypatch.setattr(gui, "arcpy", arc)
    gui.show_result("/results.gdb/output", "overlap")
    arc.Describe.assert_not_called()
    arc.AddWarning.assert_not_called()


@pytest.mark.parametrize("tool, path_index, choice_index, kind", [
    ("BuildingOverlapChecker", 5, 7, "overlap"),
    ("BuildingRoadConflictChecker", 4, 6, "CONFLICT"),
])
def test_building_tools_expose_highlight_and_respect_opt_out(
    monkeypatch, tool, path_index, choice_index, kind,
):
    path = Path(__file__).resolve().parents[1] / "OVCToolbox.pyt"
    loader = SourceFileLoader("test_arc_toolbox", str(path))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    output = "/results.gdb/out"
    checker = getattr(module, tool)()
    params = checker.getParameterInfo()
    assert params[choice_index].value is True
    fake_params = [SimpleNamespace(value=None, valueAsText=output)
                   for _ in range(len(params))]
    style = Mock()
    monkeypatch.setattr(module, "show_result", style)
    fake_params[choice_index].value = False
    checker.postExecute(fake_params)
    style.assert_not_called()
    fake_params[choice_index].value = True
    fake_params[path_index].valueAsText = output
    checker.postExecute(fake_params)
    style.assert_called_once_with(output, kind)
