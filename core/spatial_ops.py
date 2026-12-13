# -*- coding: utf-8 -*-
"""
OVC ArcGIS Pro - Core Spatial Operations

This module provides high-level spatial analysis operations used by
the QC checks. These operations handle the core overlap detection
and spatial relationship analysis.
"""

import arcpy
from typing import List, Dict, Tuple, Optional, Generator
from dataclasses import dataclass

from core.config import DEFAULT_OVERLAP_CONFIG
from core.geometry import (
    get_geometry_area,
    get_intersection_geometry,
    geometries_intersect,
    get_geometry_extent,
    validate_polygon_geometry,
    is_geometry_null
)


@dataclass
class OverlapResult:
    """Result of an overlap detection between two features."""
    fid_a: int
    fid_b: int
    overlap_geometry: arcpy.Geometry
    overlap_area: float
    overlap_ratio: float
    overlap_type: str


class SpatialIndex:
    """
    Grid-based spatial index for ArcPy geometries.
    
    Partitions space into fixed-size grid cells and assigns each
    feature to the cells its bounding box overlaps.  Candidate
    queries then only return features sharing at least one cell,
    dramatically reducing the number of full geometry comparisons.
    
    For best performance the *cell_size* should be ~2-3× the average
    feature extent.  Use :meth:`compute_optimal_cell_size` to
    auto-calculate a good value from a dict of geometries.
    """
    
    def __init__(self, cell_size: float = 100.0):
        """
        Initialize spatial index.
        
        Args:
            cell_size: Grid cell size in map units
        """
        if (isinstance(cell_size, bool)
                or not isinstance(cell_size, (int, float))
                or not cell_size > 0
                or cell_size == float("inf")):
            raise ValueError(
                "cell_size must be a finite number > 0, got %r" % (cell_size,)
            )
        self.cell_size = cell_size
        self.grid: Dict[Tuple[int, int], List[int]] = {}
        self.geometries: Dict[int, arcpy.Geometry] = {}
        self.extents: Dict[int, Tuple[float, float, float, float]] = {}
    
    @staticmethod
    def compute_optimal_cell_size(
        geometries: Dict[int, "arcpy.Geometry"],
        multiplier: float = 2.0,
        min_size: float = 10.0
    ) -> float:
        """
        Compute a cell size suitable for the supplied features.
        
        Args:
            geometries: Mapping of feature-id → ArcPy geometry.
            multiplier: Factor applied to the average extent (default 2×).
            min_size: Minimum returned cell size.
        
        Returns:
            Recommended cell size in the geometry's map units.
        """
        total_w = 0.0
        total_h = 0.0
        count = 0
        for geom in geometries.values():
            ext = get_geometry_extent(geom)
            if ext:
                total_w += ext[2] - ext[0]
                total_h += ext[3] - ext[1]
                count += 1
        if count == 0:
            return min_size
        avg = (total_w + total_h) / (2 * count)
        return max(avg * multiplier, min_size)
    
    def insert(self, fid: int, geometry) -> None:
        """
        Insert a feature into the spatial index.
        
        Args:
            fid: Feature ID
            geometry: Feature geometry
        """
        if is_geometry_null(geometry):
            return
        
        extent = get_geometry_extent(geometry)
        if extent is None:
            return
        
        # Re-inserting an existing fid replaces it: drop stale grid entries
        if fid in self.extents:
            self.remove(fid)

        self.geometries[fid] = geometry
        self.extents[fid] = extent
        
        # Calculate grid cells that this extent overlaps
        xmin, ymin, xmax, ymax = extent
        col_min = int(xmin // self.cell_size)
        col_max = int(xmax // self.cell_size)
        row_min = int(ymin // self.cell_size)
        row_max = int(ymax // self.cell_size)
        
        for col in range(col_min, col_max + 1):
            for row in range(row_min, row_max + 1):
                key = (col, row)
                if key not in self.grid:
                    self.grid[key] = []
                self.grid[key].append(fid)
    
    def remove(self, fid: int) -> None:
        """Remove a feature from the index (no-op if it is not indexed)."""
        extent = self.extents.pop(fid, None)
        self.geometries.pop(fid, None)
        if extent is None:
            return
        xmin, ymin, xmax, ymax = extent
        for col in range(int(xmin // self.cell_size), int(xmax // self.cell_size) + 1):
            for row in range(int(ymin // self.cell_size), int(ymax // self.cell_size) + 1):
                ids = self.grid.get((col, row))
                if ids is None:
                    continue
                ids = [i for i in ids if i != fid]
                if ids:
                    self.grid[(col, row)] = ids
                else:
                    del self.grid[(col, row)]

    def query_candidates(self, fid: int) -> List[int]:
        """
        Find candidate features that may intersect with the given feature.
        
        Args:
            fid: Feature ID to query
            
        Returns:
            List of candidate feature IDs
        """
        if fid not in self.extents:
            return []
        
        extent = self.extents[fid]
        xmin, ymin, xmax, ymax = extent
        
        col_min = int(xmin // self.cell_size)
        col_max = int(xmax // self.cell_size)
        row_min = int(ymin // self.cell_size)
        row_max = int(ymax // self.cell_size)
        
        candidates = set()
        for col in range(col_min, col_max + 1):
            for row in range(row_min, row_max + 1):
                key = (col, row)
                if key in self.grid:
                    candidates.update(self.grid[key])
        
        # Remove self from candidates
        candidates.discard(fid)
        
        return list(candidates)
    
    def query_by_extent(self, extent: Tuple[float, float, float, float]) -> List[int]:
        """
        Find candidate features that may intersect with the given extent.
        
        Args:
            extent: Tuple of (xmin, ymin, xmax, ymax)
            
        Returns:
            List of candidate feature IDs
        """
        xmin, ymin, xmax, ymax = extent
        
        col_min = int(xmin // self.cell_size)
        col_max = int(xmax // self.cell_size)
        row_min = int(ymin // self.cell_size)
        row_max = int(ymax // self.cell_size)
        
        candidates = set()
        for col in range(col_min, col_max + 1):
            for row in range(row_min, row_max + 1):
                key = (col, row)
                if key in self.grid:
                    candidates.update(self.grid[key])
        
        return list(candidates)


def extents_intersect(
    extent_a: Tuple[float, float, float, float],
    extent_b: Tuple[float, float, float, float]
) -> bool:
    """
    Quick check if two bounding box extents intersect.
    
    Args:
        extent_a: (xmin, ymin, xmax, ymax) of first feature
        extent_b: (xmin, ymin, xmax, ymax) of second feature
        
    Returns:
        True if extents overlap
    """
    return not (
        extent_a[2] < extent_b[0] or  # a.xmax < b.xmin
        extent_a[0] > extent_b[2] or  # a.xmin > b.xmax
        extent_a[3] < extent_b[1] or  # a.ymax < b.ymin
        extent_a[1] > extent_b[3]     # a.ymin > b.ymax
    )


def classify_overlap(
    overlap_ratio: float,
    duplicate_threshold: float = DEFAULT_OVERLAP_CONFIG.duplicate_ratio_min,
    partial_threshold: float = DEFAULT_OVERLAP_CONFIG.partial_ratio_min,
    *,
    larger_ratio: Optional[float] = None,
) -> str:
    """Classify the intersection share of each footprint like standalone OVC.

    The first ratio is the share of the smaller footprint. For compatibility,
    calls without the larger ratio assume equal shares.
    """
    if overlap_ratio >= duplicate_threshold:
        share_large = overlap_ratio if larger_ratio is None else larger_ratio
        return "DUPLICATE" if share_large >= duplicate_threshold else "CONTAINED"
    if overlap_ratio >= partial_threshold:
        return "PARTIAL"
    return "SLIVER"


def find_pairwise_overlaps(
    features: Dict[int, arcpy.Geometry],
    min_overlap_area: float = DEFAULT_OVERLAP_CONFIG.min_overlap_area_m2,
    duplicate_threshold: float = DEFAULT_OVERLAP_CONFIG.duplicate_ratio_min,
    partial_threshold: float = DEFAULT_OVERLAP_CONFIG.partial_ratio_min,
    progress_callback: Optional[callable] = None
) -> Generator[OverlapResult, None, None]:
    """
    Find all pairwise overlaps between polygon features.
    
    Uses spatial indexing to minimize geometry comparisons.
    
    Args:
        features: Dictionary mapping FID to geometry
        min_overlap_area: Minimum overlap area to report (sq map units)
        duplicate_threshold: Ratio threshold for duplicate classification
        partial_threshold: Ratio threshold for partial classification
        progress_callback: Optional callback(current, total) for progress
        
    Yields:
        OverlapResult objects for each detected overlap
    """
    if not features:
        return
    
    # Build spatial index
    # Estimate cell size based on average feature extent
    extents = {}
    total_width = 0
    total_height = 0
    
    for fid, geom in features.items():
        extent = get_geometry_extent(geom)
        if extent:
            extents[fid] = extent
            total_width += extent[2] - extent[0]
            total_height += extent[3] - extent[1]
    
    if not extents:
        return
    
    avg_size = max((total_width + total_height) / (2 * len(extents)), 10.0)
    cell_size = avg_size * 2  # Use 2x average feature size as cell size
    
    sindex = SpatialIndex(cell_size=cell_size)
    for fid, geom in features.items():
        sindex.insert(fid, geom)
    
    # Track processed pairs to avoid duplicates
    processed_pairs = set()
    fids = list(features.keys())
    total = len(fids)
    
    for idx, fid_a in enumerate(fids):
        if progress_callback:
            progress_callback(idx, total)
        
        geom_a = features[fid_a]
        if not validate_polygon_geometry(geom_a):
            continue
        
        area_a = get_geometry_area(geom_a)
        if area_a <= 0:
            continue
        
        extent_a = extents.get(fid_a)
        if extent_a is None:
            continue
        
        # Get candidates from spatial index
        candidates = sindex.query_candidates(fid_a)
        
        for fid_b in candidates:
            # Skip if already processed this pair
            pair_key = (min(fid_a, fid_b), max(fid_a, fid_b))
            if pair_key in processed_pairs:
                continue
            processed_pairs.add(pair_key)
            
            geom_b = features[fid_b]
            if not validate_polygon_geometry(geom_b):
                continue
            
            area_b = get_geometry_area(geom_b)
            if area_b <= 0:
                continue
            
            extent_b = extents.get(fid_b)
            if extent_b is None:
                continue
            
            # Quick extent check
            if not extents_intersect(extent_a, extent_b):
                continue
            
            # Detailed geometry intersection
            intersection = get_intersection_geometry(geom_a, geom_b, dimension=4)
            if intersection is None:
                continue
            
            overlap_area = get_geometry_area(intersection)
            if overlap_area <= 0 or overlap_area < min_overlap_area:
                continue
            
            # Calculate ratio based on smaller feature
            min_area = min(area_a, area_b)
            overlap_ratio = overlap_area / min_area if min_area > 0 else 0
            
            overlap_type = classify_overlap(
                overlap_ratio,
                duplicate_threshold,
                partial_threshold,
                larger_ratio=overlap_area / max(area_a, area_b),
            )
            
            yield OverlapResult(
                fid_a=fid_a,
                fid_b=fid_b,
                overlap_geometry=intersection,
                overlap_area=overlap_area,
                overlap_ratio=overlap_ratio,
                overlap_type=overlap_type
            )


def find_features_intersecting_buffer(
    features: Dict[int, arcpy.Geometry],
    buffer_geometry,
    min_intersection_area: float = 0.5
) -> List[Tuple[int, arcpy.Geometry, float]]:
    """
    Find features that intersect with a buffered geometry.
    
    Args:
        features: Dictionary mapping FID to polygon geometry
        buffer_geometry: The buffer geometry to test against
        min_intersection_area: Minimum intersection area to report
        
    Returns:
        List of (fid, intersection_geometry, intersection_area) tuples
    """
    results = []
    
    if is_geometry_null(buffer_geometry):
        return results
    
    buffer_extent = get_geometry_extent(buffer_geometry)
    if buffer_extent is None:
        return results
    
    for fid, geom in features.items():
        if not validate_polygon_geometry(geom):
            continue
        
        feat_extent = get_geometry_extent(geom)
        if feat_extent is None:
            continue
        
        # Quick extent check
        if not extents_intersect(buffer_extent, feat_extent):
            continue
        
        # Detailed intersection
        intersection = get_intersection_geometry(geom, buffer_geometry, dimension=4)
        if intersection is None:
            continue
        
        inter_area = get_geometry_area(intersection)
        if inter_area >= min_intersection_area:
            results.append((fid, intersection, inter_area))
    
    return results
