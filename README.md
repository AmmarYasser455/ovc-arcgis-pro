<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark.svg">
    <img src="assets/brand/logo.svg" alt="ovc-arcgis-pro logo" width="200">
  </picture>
</p>

# OVC – Overlap Violation Checker for ArcGIS Pro

A production-ready ArcGIS Pro Python Toolbox for detecting spatial conflicts and topology issues in vector datasets.

[![ArcGIS Pro](https://img.shields.io/badge/ArcGIS%20Pro-3.x-blue)](https://www.esri.com/en-us/arcgis/products/arcgis-pro)
[![Python](https://img.shields.io/badge/Python-3.9+-green)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

## Overview

OVC (Overlap Violation Checker) is a native ArcGIS Pro quality control toolbox designed to detect spatial conflicts in building and road datasets. It operates entirely within ArcGIS Pro using only ArcPy—no external dependencies or data downloads required.

**Target Audience:** GIS professionals in government, utilities, and consulting who need reliable spatial QC workflows.

## Key Features

- **Building Overlap Detection** – Identifies overlapping polygons with classification (duplicate, contained, partial, sliver)
- **Building-Road Conflict Detection** – Finds buildings that encroach on road buffers
- **Road Dangle Detection** – O(n) spatial-hash endpoint matching (seconds, not hours)
- **Road Disconnected Segment Detection** – Finds completely isolated road segments
- **Road Self-Intersection Detection** – Finds roads that cross themselves
- **Automatic Coordinate System Handling** – Auto-projects geographic data to UTM for accurate calculations
- **Spatial Indexing** – Grid-based optimization for performance with large datasets
- **Native ArcGIS Pro Integration** – Runs in background, supports selections, auto-adds results to map
- **GeoQA Pre-Check Integration** – Automatic data quality profiling before each check (requires [geoqa](https://github.com/AmmarYasser455/geoqa) installed; gracefully skips if unavailable)

## Supported Versions

| Component | Version |
|-----------|---------|
| ArcGIS Pro | 3.0+ |
| Python | 3.9+ (ArcGIS Pro's bundled environment) |
| License Level | Basic, Standard, or Advanced |

## Installation

1. **Download** or clone this repository:
   ```
   git clone https://github.com/AmmarYasser455/ovc-arcgis-pro.git
   ```

2. **Add the toolbox** to ArcGIS Pro:
   - Open ArcGIS Pro
   - In the Catalog pane, right-click **Toolboxes**
   - Select **Add Toolbox**
   - Navigate to `OVCToolbox.pyt` and click **OK**

3. **Run tools** from the Geoprocessing pane under **Overlap Violation Checker**

## Toolbox Contents

![OVC Toolbox Structure](docs/images/ovc_toolbox.png)

| Tool | Category | Description |
|------|----------|-------------|
| Building Overlap Checker | Building QC | Detects overlapping polygons and classifies by severity |
| Building-Road Conflict Checker | Building QC | Finds buildings within road buffer zones |
| Road Dangle Checker | Road QC | Detects dangling endpoints in road networks (O(n) spatial hash) |
| Road Disconnected Segment Checker | Road QC | Finds completely isolated road segments |
| Road Self-Intersection Checker | Road QC | Finds roads that cross themselves |

### Cross-Repo Parity

The Building Overlap Checker uses the same default area floor and four
classes as the [standalone OVC Python building QC pipeline](https://github.com/AmmarYasser455/ovc):
0.5 m², 98% of both footprints for duplicates, 98% of the smaller footprint
for containment, and 30% of the smaller footprint for partial overlaps.
ArcGIS retains uppercase output labels and adds `CONTAINED`. In the
[shared walkthrough](https://github.com/AmmarYasser455/ovc/blob/main/examples/geoqa-to-ovc/README.md),
B5/B6 is a partial overlap, not a sliver.

The road-conflict check also defaults to the pipeline's 1 m road buffer
and 0.5 m² area floor. Use an explicit 5 m buffer to reproduce the previous
ArcGIS default.

This parity applies to those defaults and the building-overlap classes. ArcPy and
Shapely use different geometry engines and preprocessing; the ArcGIS
toolbox is not a port of every OVC desktop topology or gap check.

### GeoQA Integration

Every tool now runs a **GeoQA pre-check** before starting the main QC
pipeline.  This catches fundamental data issues early:

- ❌ **Blockers** (abort the tool): Missing CRS, empty dataset, >10% invalid geometries, quality score < 50
- ⚠️ **Warnings** (continue with notice): Small number of invalid/empty/null/duplicate geometries

The pre-check uses [GeoQA](https://github.com/AmmarYasser455/geoqa)
(`pip install geoqa`).  If geoqa is not installed, the tools run
normally without the pre-check — **no extra dependency is required**.

To install geoqa into ArcGIS Pro's Python environment:
```
# In ArcGIS Pro's Python Command Prompt:
pip install geoqa
# or, from the repository root:
pip install -r requirements.txt
```

`arcpy` is provided by ArcGIS Pro and is intentionally not listed in
`requirements.txt`. To run the test suite (which stubs `arcpy`), use
`pip install -r requirements-dev.txt` and then `python -m pytest`.

## Basic Usage

### Building Overlap Checker

1. Open the tool from the Geoprocessing pane
2. Select your **building polygon layer** as input
3. Set **minimum overlap area** threshold (default: 0.5 m²)
4. Specify an **output feature class** location
5. Run the tool

**Output:** Polygon features representing overlap areas with attributes:
- `SOURCE_FID_A`, `SOURCE_FID_B` – Original feature IDs
- `OVERLAP_AREA_M2` – Overlap area in square meters
- `OVERLAP_RATIO` – Proportion of smaller feature covered
- `OVERLAP_TYPE` – Classification (DUPLICATE, CONTAINED, PARTIAL, SLIVER)

![Building Overlap Checker Result](docs/images/build_ov.png)

### Building-Road Conflict Checker

1. Select your **building layer** (polygons)
2. Select your **road layer** (polylines)
3. Set **buffer distance** around roads (default: 1.0 m)
4. Specify an **output feature class** location
5. Run the tool

**Output:** Polygon features representing conflict areas with attributes:
- `BUILDING_FID`, `ROAD_FID` – Original feature IDs
- `CONFLICT_AREA_M2` – Conflict area in square meters
- `BUFFER_DIST_M` – Buffer distance used

![Building-Road Conflict Checker Result](docs/images/road_build_ov.png)

## Repository Structure

```
ovc-arcgis-pro/
├── OVCToolbox.pyt          # Main Python Toolbox file (5 tools)
├── README.md               # This file
├── TOOL_USAGE.md           # Detailed usage guide
├── ARCHITECTURE.md         # Technical documentation
├── LICENSE                 # License file
├── core/                   # Core processing modules
│   ├── config.py           # Configuration and thresholds
│   ├── geometry.py         # Geometry utilities
│   └── spatial_ops.py      # Spatial index and operations
├── checks/                 # QC check implementations
│   ├── building_overlap.py
│   ├── building_road_conflict.py
│   └── road_qc/
│       ├── __init__.py
│       └── engine.py       # O(n) spatial-hash road QC algorithms
└── utils/                  # Helper utilities
    ├── cursor_helpers.py   # Data access functions
    └── messaging.py        # Progress and logging
```

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for version history.

## Performance

| Dataset Size | Building Overlap | Building-Road Conflict | Road QC (all 3 checks) |
|--------------|------------------|------------------------|------------------------|
| 5,000 features | ~20 seconds | ~40 seconds | ~2 seconds |
| 10,000 features | ~45 seconds | ~90 seconds | ~5 seconds |
| 50,000 features | ~4 minutes | ~8 minutes | ~20 seconds |

**Road QC v3.0.0 speedup:** Dangle detection was rewritten from O(n²) nested
loop to O(n) spatial-hash indexing.  The same Giza dataset (8,981 roads)
went from **48 minutes → ~3 seconds** — a ~1,000× improvement.

## Known Limitations

- **Topology rules not replaced** – This tool detects violations but does not enforce topology; use ArcGIS topology for enforcement
- **Memory constraints** – Very large datasets (500k+ features) may require chunking
- **Projection accuracy** – Auto-projection uses UTM zones; for polar regions, manual projection may be more appropriate
- **Road types** – All roads are buffered equally; custom buffering by road class requires preprocessing

## Requirements

- ArcGIS Pro 3.0 or later
- No additional Python packages required (uses only ArcPy)
- **Optional:** [geoqa](https://github.com/AmmarYasser455/geoqa) for automatic data quality pre-checks
- No external data downloads

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

## Author

**Ammar Yasser Abdalazim**  
GIS Developer / Spatial Data Engineer

Focus Areas:
- GIS quality control tools
- Spatial data validation
- Python-based GIS automation
- ArcGIS Pro and open-source GIS workflows

## Repository

This project is maintained on GitHub at:  
**https://github.com/AmmarYasser455/ovc-arcgis-pro**

---

*OVC – Overlap Violation Checker is developed to support professional GIS quality control workflows.*
