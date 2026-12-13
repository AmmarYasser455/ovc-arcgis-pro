"""Highlight generated QC geometries without changing any source layer."""

import os

import arcpy


# Labels, fill/marker RGB, and darker outline RGB.
RESULT_STYLES = {
    "DUPLICATE": ("Duplicate", (236, 68, 83), (154, 20, 45)),
    "CONTAINED": ("Contained footprint", (171, 102, 224), (93, 41, 150)),
    "PARTIAL": ("Partial overlap", (250, 153, 45), (148, 72, 0)),
    "SLIVER": ("Sliver overlap", (234, 206, 62), (119, 94, 0)),
    "CONFLICT": ("Building–road conflict", (28, 179, 188), (0, 99, 107)),
    "DANGLE": ("Dangling endpoint", (237, 101, 93), (158, 45, 40)),
    "DISCONNECTED": ("Disconnected road", (242, 124, 54), (153, 63, 22)),
    "SELF_INTERSECTION": ("Road self-intersection", (174, 109, 220), (96, 49, 137)),
}

POLYGON_OPACITY = 60


def _apply_symbol(symbol, style, geometry):
    _, fill, outline = style
    if geometry == "polygon":
        # ArcPy RGB alpha uses percent opacity, 100 means opaque.
        symbol.color = {"RGB": [*fill, POLYGON_OPACITY]}
        symbol.outlineColor = {"RGB": [*outline, 100]}
        symbol.outlineWidth = 1.6
    elif geometry == "point":
        symbol.color = {"RGB": [*fill, 100]}
        symbol.outlineColor = {"RGB": [*outline, 100]}
        symbol.outlineWidth = 1.4
        symbol.size = 9
    else:
        symbol.color = {"RGB": [*outline, 100]}
        symbol.size = 3


def style_result_layer(layer, result_type, geometry="polygon"):
    """Set a classification legend or a single symbol on a result layer."""
    symbology = layer.symbology
    if result_type == "overlap":
        symbology.updateRenderer("UniqueValueRenderer")
        renderer = symbology.renderer
        renderer.fields = ["OVERLAP_TYPE"]
        renderer.useDefaultSymbol = False
        for group in renderer.groups:
            group.heading = "Overlap type"
            for item in group.items:
                style = RESULT_STYLES.get(item.values[0][0])
                if style:
                    item.label = style[0]
                    _apply_symbol(item.symbol, style, geometry)
    else:
        symbology.updateRenderer("SimpleRenderer")
        style = RESULT_STYLES[result_type]
        symbology.renderer.label = style[0]
        _apply_symbol(symbology.renderer.symbol, style, geometry)
    layer.symbology = symbology


def _path_key(path):
    return os.path.normcase(os.path.normpath(path))


def show_result(output, result_type, geometry="polygon"):
    """Add/reuse only the exact result path, then style it in the active map."""
    if not output or not arcpy.Exists(output):
        return
    try:
        active_map = arcpy.mp.ArcGISProject("CURRENT").activeMap
    except (OSError, RuntimeError):
        # No ArcGIS Pro UI (script, Python outside Pro, etc.).
        return
    if active_map is None:
        return

    try:
        catalog_path = arcpy.Describe(output).catalogPath
        wanted = _path_key(catalog_path)
        layer = next((
            lyr for lyr in active_map.listLayers()
            if lyr.isFeatureLayer and lyr.supports("DATASOURCE")
            and _path_key(lyr.dataSource) == wanted
        ), None)
        if layer is None:
            layer = active_map.addDataFromPath(catalog_path)
        style_result_layer(layer, result_type, geometry)
    except Exception as exc:
        # A styling error must not invalidate a completed QC run.
        arcpy.AddWarning(f"QC output was saved but could not be highlighted: {exc}")
