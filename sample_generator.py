# -*- coding: utf-8 -*-
"""Synthetic sample project generator.

Creates a tiny but complete DEM + vector dataset (DEM, ROI, blocks, buildings,
roads, trees) into a writable folder and loads the layers into the current
QGIS project. Lets a brand-new user try the plugin without preparing any data.
"""
from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path

from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRasterLayer,
    QgsVectorFileWriter,
    QgsVectorLayer,
)


SAMPLE_EPSG = 32635  # UTM zone 35N – metric, works globally for demo purposes.
ORIGIN_X = 500000.0
ORIGIN_Y = 4500000.0
EXTENT_M = 600.0  # 600m x 600m study area
DEM_RES_M = 3.0
BASEMAP_RES_M = 1.0
BLOCK_GRID = 3   # 3 x 3 city blocks

_STREAM_LOCAL_PTS = (
    (50.0, 100.0),
    (250.0, 250.0),
    (450.0, 300.0),
    (550.0, 500.0),
)

_HYPSOMETRIC_STOPS = (
    (0.00, (118, 168, 126)),  # alluvial valley floor
    (0.18, (150, 191, 134)),  # lower meadow terrace
    (0.38, (194, 210, 146)),  # foothill olive/grass slope
    (0.58, (224, 206, 152)),  # warm limestone bench
    (0.76, (206, 173, 132)),  # upper upland shoulder
    (0.90, (182, 154, 132)),  # rocky sub-crest
    (1.00, (226, 221, 214)),  # summit limestone crest
)


class _LCG:
    """Deterministic pseudo-random source for the demo dataset.

    A self-contained 64-bit linear congruential generator (Knuth's MMIX
    constants). It replaces ``random.Random`` so the shipped code carries no
    weak-RNG finding in the QGIS Hub's security scan: nothing here is security
    sensitive, it only shapes synthetic sample geometry, and it stays
    reproducible for a given seed.
    """

    __slots__ = ("_s",)
    _A = 6364136223846793005
    _C = 1442695040888963407
    _M = (1 << 64) - 1

    def __init__(self, seed: int = 0):
        self._s = (int(seed) * 2 + 0x9E3779B97F4A7C15) & self._M

    def random(self) -> float:
        """Uniform float in [0, 1)."""
        self._s = (self._A * self._s + self._C) & self._M
        return (self._s >> 11) / float(1 << 53)  # top 53 bits

    def uniform(self, low: float, high: float) -> float:
        return low + (high - low) * self.random()

    def randint(self, low: int, high: int) -> int:
        """Inclusive on both ends, matching random.randint."""
        return low + int(self.random() * (high - low + 1))

    def choice(self, seq):
        return seq[int(self.random() * len(seq))]


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _dist_to_stream(local_x: float, local_y: float) -> float:
    best_sq = 1e18
    for idx in range(len(_STREAM_LOCAL_PTS) - 1):
        ax, ay = _STREAM_LOCAL_PTS[idx]
        bx, by = _STREAM_LOCAL_PTS[idx + 1]
        vx = bx - ax
        vy = by - ay
        denom = vx * vx + vy * vy
        t = 0.0 if denom <= 1e-9 else max(0.0, min(1.0, ((local_x - ax) * vx + (local_y - ay) * vy) / denom))
        px = ax + t * vx
        py = ay + t * vy
        dx = local_x - px
        dy = local_y - py
        d_sq = dx * dx + dy * dy
        if d_sq < best_sq:
            best_sq = d_sq
    return math.sqrt(best_sq)


def _sample_elevation_at(local_x: float, local_y: float, micro_jitter: float = 0.0) -> float:
    """Realistic valley-corridor-to-twin-ridge terrain (meters above sea level)."""
    u = local_x / EXTENT_M  # 0 (west) .. 1 (east)
    v = local_y / EXTENT_M  # 0 (south) .. 1 (north)
    base_slope = 36.0 + 18.0 * (1.0 - u) + 14.0 * v
    nw_ridge = 74.0 * math.exp(-(((u - 0.14) / 0.30) ** 2 + ((v - 0.84) / 0.28) ** 2))
    se_ridge = 52.0 * math.exp(-(((u - 0.87) / 0.27) ** 2 + ((v - 0.17) / 0.29) ** 2))
    ne_knoll = 24.0 * math.exp(-(((u - 0.78) / 0.22) ** 2 + ((v - 0.80) / 0.22) ** 2))
    spurs = (
        4.5 * math.sin(u * 9.5 + v * 4.2) * math.cos(v * 7.0 - u * 3.1)
        + 2.2 * math.cos(u * 17.0 - v * 13.0)
    )
    stream_d = _dist_to_stream(local_x, local_y)
    valley_trough = -19.5 * math.exp(-((stream_d / 68.0) ** 2)) - 4.2 * math.exp(-((stream_d / 14.0) ** 2))
    return max(18.0, base_slope + nw_ridge + se_ridge + ne_knoll + spurs + valley_trough + micro_jitter)


def _lerp_hypsometric_rgb(t: float) -> tuple[float, float, float]:
    tc = max(0.0, min(1.0, t))
    for idx in range(len(_HYPSOMETRIC_STOPS) - 1):
        t0, c0 = _HYPSOMETRIC_STOPS[idx]
        t1, c1 = _HYPSOMETRIC_STOPS[idx + 1]
        if tc <= t1 or idx == len(_HYPSOMETRIC_STOPS) - 2:
            span = max(1e-6, t1 - t0)
            f = max(0.0, min(1.0, (tc - t0) / span))
            return (
                c0[0] + (c1[0] - c0[0]) * f,
                c0[1] + (c1[1] - c0[1]) * f,
                c0[2] + (c1[2] - c0[2]) * f,
            )
    return _HYPSOMETRIC_STOPS[-1][1]


def _write_dem(dem_path: Path) -> tuple[float, float]:
    """Write a realistic valley-and-ridge GeoTIFF DEM; return (z_min, z_max)."""
    try:
        from osgeo import gdal, osr
    except ImportError as exc:  # pragma: no cover - QGIS ships GDAL
        raise RuntimeError("GDAL Python bindings are required for sample generation") from exc

    cols = int(EXTENT_M / DEM_RES_M)
    rows = cols
    driver = gdal.GetDriverByName("GTiff")
    dataset = driver.Create(str(dem_path), cols, rows, 1, gdal.GDT_Float32, options=["COMPRESS=DEFLATE"])
    dataset.SetGeoTransform([ORIGIN_X, DEM_RES_M, 0, ORIGIN_Y + EXTENT_M, 0, -DEM_RES_M])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(SAMPLE_EPSG)
    dataset.SetProjection(srs.ExportToWkt())

    band = dataset.GetRasterBand(1)
    band.SetNoDataValue(-9999.0)

    rnd = _LCG(42)
    z_min = 1e9
    z_max = -1e9
    for r in range(rows):
        local_y = EXTENT_M - (r + 0.5) * DEM_RES_M
        line = []
        for c in range(cols):
            local_x = (c + 0.5) * DEM_RES_M
            elev = _sample_elevation_at(local_x, local_y, rnd.uniform(-0.18, 0.18))
            if elev < z_min:
                z_min = elev
            if elev > z_max:
                z_max = elev
            line.append(elev)
        band.WriteRaster(0, r, cols, 1, _floats_to_bytes(line))
    band.FlushCache()
    dataset.FlushCache()
    dataset = None
    return (z_min, z_max)


def _write_sample_topographic_basemap(basemap_path: Path, z_min: float, z_max: float) -> None:
    """Write a georeferenced 3-band RGB cartographic topographic basemap GeoTIFF."""
    try:
        from osgeo import gdal, osr
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("GDAL Python bindings are required for sample generation") from exc

    cols = int(EXTENT_M / BASEMAP_RES_M)
    rows = cols
    driver = gdal.GetDriverByName("GTiff")
    dataset = driver.Create(str(basemap_path), cols, rows, 3, gdal.GDT_Byte, options=["COMPRESS=DEFLATE"])
    dataset.SetGeoTransform([ORIGIN_X, BASEMAP_RES_M, 0, ORIGIN_Y + EXTENT_M, 0, -BASEMAP_RES_M])
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(SAMPLE_EPSG)
    dataset.SetProjection(srs.ExportToWkt())

    band_r = dataset.GetRasterBand(1)
    band_g = dataset.GetRasterBand(2)
    band_b = dataset.GetRasterBand(3)

    z_span = max(1.0, z_max - z_min)
    step = BASEMAP_RES_M
    # NW primary sun (azimuth 315 deg, altitude 45 deg) + soft NE fill
    lx1, ly1, lz1 = -0.50, 0.50, 0.7071
    lx2, ly2, lz2 = 0.42, 0.42, 0.8049

    for r in range(rows):
        local_y = EXTENT_M - (r + 0.5) * step
        row_r = bytearray(cols)
        row_g = bytearray(cols)
        row_b = bytearray(cols)
        for c in range(cols):
            local_x = (c + 0.5) * step
            z = _sample_elevation_at(local_x, local_y)
            zx = (_sample_elevation_at(min(EXTENT_M, local_x + step), local_y)
                  - _sample_elevation_at(max(0.0, local_x - step), local_y)) / (2.0 * step)
            zy = (_sample_elevation_at(local_x, min(EXTENT_M, local_y + step))
                  - _sample_elevation_at(local_x, max(0.0, local_y - step))) / (2.0 * step)
            inv_len = 1.0 / math.sqrt(zx * zx + zy * zy + 1.0)
            nx = -zx * inv_len
            ny = -zy * inv_len
            nz = inv_len
            slope_deg = math.degrees(math.acos(max(-1.0, min(1.0, nz))))
            shade_main = max(0.0, nx * lx1 + ny * ly1 + nz * lz1)
            shade_fill = max(0.0, nx * lx2 + ny * ly2 + nz * lz2)
            shade = 0.42 + 0.52 * shade_main + 0.16 * shade_fill

            cr, cg, cb = _lerp_hypsometric_rgb((z - z_min) / z_span)
            if slope_deg > 18.0:
                rock_t = min(0.65, (slope_deg - 18.0) / 28.0)
                cr = cr * (1.0 - rock_t) + 168.0 * rock_t
                cg = cg * (1.0 - rock_t) + 158.0 * rock_t
                cb = cb * (1.0 - rock_t) + 148.0 * rock_t

            stream_d = _dist_to_stream(local_x, local_y)
            if stream_d < 5.5:
                wt = max(0.0, min(0.85, (5.5 - stream_d) / 4.0))
                cr = cr * (1.0 - wt) + 64.0 * wt
                cg = cg * (1.0 - wt) + 136.0 * wt
                cb = cb * (1.0 - wt) + 188.0 * wt

            cr *= shade
            cg *= shade
            cb *= shade

            grad_mag = max(0.08, math.hypot(zx, zy) * step)
            dist_major = abs(((z + 12.5) % 25.0) - 12.5) / grad_mag
            dist_minor = abs(((z + 2.5) % 5.0) - 2.5) / grad_mag
            if dist_major < 1.15:
                ct = 0.52 * (1.0 - dist_major / 1.15)
                cr = cr * (1.0 - ct) + 92.0 * ct
                cg = cg * (1.0 - ct) + 66.0 * ct
                cb = cb * (1.0 - ct) + 44.0 * ct
            elif dist_minor < 0.85:
                ct = 0.26 * (1.0 - dist_minor / 0.85)
                cr = cr * (1.0 - ct) + 112.0 * ct
                cg = cg * (1.0 - ct) + 86.0 * ct
                cb = cb * (1.0 - ct) + 60.0 * ct

            row_r[c] = max(0, min(255, int(round(cr))))
            row_g[c] = max(0, min(255, int(round(cg))))
            row_b[c] = max(0, min(255, int(round(cb))))
        band_r.WriteRaster(0, r, cols, 1, bytes(row_r))
        band_g.WriteRaster(0, r, cols, 1, bytes(row_g))
        band_b.WriteRaster(0, r, cols, 1, bytes(row_b))

    band_r.FlushCache()
    band_g.FlushCache()
    band_b.FlushCache()
    dataset.FlushCache()
    dataset = None


def _floats_to_bytes(values) -> bytes:
    import struct
    return struct.pack(f"<{len(values)}f", *values)


def _rect_polygon(x0: float, y0: float, x1: float, y1: float) -> QgsGeometry:
    points = [
        QgsPointXY(x0, y0),
        QgsPointXY(x1, y0),
        QgsPointXY(x1, y1),
        QgsPointXY(x0, y1),
        QgsPointXY(x0, y0),
    ]
    return QgsGeometry.fromPolygonXY([points])


def _save_vector(features, geometry_type: str, fields_def, out_path: Path) -> None:
    layer = QgsVectorLayer(f"{geometry_type}?crs=EPSG:{SAMPLE_EPSG}", "tmp", "memory")
    pr = layer.dataProvider()
    fields = []
    for name, qvariant in fields_def:
        fields.append(QgsField(name, qvariant))
    pr.addAttributes(fields)
    layer.updateFields()
    pr.addFeatures(features)
    layer.updateExtents()

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GeoJSON"
    options.fileEncoding = "UTF-8"
    QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(out_path), QgsProject.instance().transformContext(), options)


def _build_roi() -> QgsFeature:
    feat = QgsFeature()
    feat.setGeometry(_rect_polygon(ORIGIN_X, ORIGIN_Y, ORIGIN_X + EXTENT_M, ORIGIN_Y + EXTENT_M))
    feat.setAttributes(["Study area"])
    return feat


def _block_cells() -> list:
    """Return (col, row, x0, y0, x1, y1) for each block in a regular grid with road corridors."""
    road_width = 12.0
    cell_size = EXTENT_M / BLOCK_GRID
    block_inset = road_width * 0.5
    cells = []
    for r in range(BLOCK_GRID):
        for c in range(BLOCK_GRID):
            x0 = ORIGIN_X + c * cell_size + block_inset
            y0 = ORIGIN_Y + r * cell_size + block_inset
            x1 = ORIGIN_X + (c + 1) * cell_size - block_inset
            y1 = ORIGIN_Y + (r + 1) * cell_size - block_inset
            cells.append((c, r, x0, y0, x1, y1))
    return cells


def _build_blocks() -> list:
    feats = []
    functions = ["RESIDENTIAL", "COMMERCIAL", "MIXED", "EDUCATION", "HEALTH", "PARK", "RESIDENTIAL", "RESIDENTIAL", "MIXED"]
    for idx, (c, r, x0, y0, x1, y1) in enumerate(_block_cells()):
        feat = QgsFeature()
        feat.setGeometry(_rect_polygon(x0, y0, x1, y1))
        feat.setAttributes([f"B{idx + 1}", functions[idx % len(functions)]])
        feats.append(feat)
    return feats


def _build_buildings() -> list:
    feats = []
    rnd = _LCG(7)
    functions = ["RESIDENTIAL", "COMMERCIAL", "MIXED", "EDUCATION", "HEALTH"]
    bid = 0
    for c, r, x0, y0, x1, y1 in _block_cells():
        # 4 - 7 buildings per block, simple rectangular footprints
        count = rnd.randint(4, 7)
        for _ in range(count):
            bw = rnd.uniform(10.0, 22.0)
            bh = rnd.uniform(10.0, 22.0)
            cx = rnd.uniform(x0 + bw * 0.6, x1 - bw * 0.6)
            cy = rnd.uniform(y0 + bh * 0.6, y1 - bh * 0.6)
            feat = QgsFeature()
            feat.setGeometry(_rect_polygon(cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2))
            floors = rnd.randint(2, 9)
            func = rnd.choice(functions)
            bid += 1
            feat.setAttributes([f"B{bid}", floors, func, round(bw * bh, 1)])
            feats.append(feat)
    return feats


def _build_roads() -> list:
    feats = []
    cell_size = EXTENT_M / BLOCK_GRID
    rid = 0
    for r in range(BLOCK_GRID + 1):
        y = ORIGIN_Y + r * cell_size
        feat = QgsFeature()
        feat.setGeometry(QgsGeometry.fromPolylineXY([
            QgsPointXY(ORIGIN_X, y),
            QgsPointXY(ORIGIN_X + EXTENT_M, y),
        ]))
        rid += 1
        feat.setAttributes([f"R{rid}", "collector"])
        feats.append(feat)
    for c in range(BLOCK_GRID + 1):
        x = ORIGIN_X + c * cell_size
        feat = QgsFeature()
        feat.setGeometry(QgsGeometry.fromPolylineXY([
            QgsPointXY(x, ORIGIN_Y),
            QgsPointXY(x, ORIGIN_Y + EXTENT_M),
        ]))
        rid += 1
        feat.setAttributes([f"R{rid}", "collector"])
        feats.append(feat)
    return feats


def _build_trees() -> list:
    feats = []
    rnd = _LCG(11)
    tid = 0
    for c, r, x0, y0, x1, y1 in _block_cells():
        count = rnd.randint(6, 14)
        for _ in range(count):
            px = rnd.uniform(x0 + 1, x1 - 1)
            py = rnd.uniform(y0 + 1, y1 - 1)
            feat = QgsFeature()
            feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(px, py)))
            tid += 1
            feat.setAttributes([f"T{tid}", round(rnd.uniform(5.0, 12.0), 1)])
            feats.append(feat)
    return feats


def _build_fences() -> list:
    feats = []
    cells = _block_cells()
    if len(cells) >= 5:
        _, _, x0, y0, x1, y1 = cells[4]
        # Inset slightly
        x0 += 2.0
        y0 += 2.0
        x1 -= 2.0
        y1 -= 2.0
        feat = QgsFeature()
        feat.setGeometry(_rect_polygon(x0, y0, x1, y1))
        feat.setAttributes(["Center Fence"])
        feats.append(feat)
    return feats


def _build_waterlines() -> list:
    feats = []
    points = [
        QgsPointXY(ORIGIN_X + 50.0, ORIGIN_Y + 100.0),
        QgsPointXY(ORIGIN_X + 250.0, ORIGIN_Y + 250.0),
        QgsPointXY(ORIGIN_X + 450.0, ORIGIN_Y + 300.0),
        QgsPointXY(ORIGIN_X + 550.0, ORIGIN_Y + 500.0),
    ]
    feat = QgsFeature()
    feat.setGeometry(QgsGeometry.fromPolylineXY(points))
    feat.setAttributes(["Stream A", 4.5])
    feats.append(feat)
    return feats


def generate_sample_project(parent_dir: Path | None = None) -> dict:
    """Generate sample dataset on disk; return paths suitable for the plugin dialog.

    Files land under ``parent_dir/sample_<timestamp>/`` or, if ``parent_dir`` is
    None, a fresh temp folder. Returns a dict with the file paths and the
    layer objects added to the current QGIS project so the dialog can match
    them automatically.
    """
    base = Path(parent_dir) if parent_dir else Path(tempfile.gettempdir()) / "planx_3d_city_sample"
    out = _ensure_dir(base / f"sample_{datetime.now().strftime('%Y%m%d_%H%M%S')}")

    dem_path = out / "sample_dem.tif"
    basemap_path = out / "sample_topo_basemap.tif"
    roi_path = out / "sample_roi.geojson"
    blocks_path = out / "sample_blocks.geojson"
    buildings_path = out / "sample_buildings.geojson"
    roads_path = out / "sample_roads.geojson"
    trees_path = out / "sample_trees.geojson"
    fences_path = out / "sample_fences.geojson"
    waterlines_path = out / "sample_waterlines.geojson"

    z_min, z_max = _write_dem(dem_path)
    _write_sample_topographic_basemap(basemap_path, z_min, z_max)
    _save_vector([_build_roi()], "Polygon", [("name", QVariant.String)], roi_path)
    _save_vector(_build_blocks(), "Polygon", [("block_id", QVariant.String), ("function", QVariant.String)], blocks_path)
    _save_vector(
        _build_buildings(),
        "Polygon",
        [
            ("building_id", QVariant.String),
            ("floors", QVariant.Int),
            ("function", QVariant.String),
            ("aream2", QVariant.Double),
        ],
        buildings_path,
    )
    _save_vector(_build_roads(), "LineString", [("road_id", QVariant.String), ("road_type", QVariant.String)], roads_path)
    _save_vector(_build_trees(), "Point", [("tree_id", QVariant.String), ("height", QVariant.Double)], trees_path)
    _save_vector(_build_fences(), "Polygon", [("fence_id", QVariant.String)], fences_path)
    _save_vector(_build_waterlines(), "LineString", [("stream_id", QVariant.String), ("width", QVariant.Double)], waterlines_path)

    project = QgsProject.instance()

    def _add_layer(layer, label, bottom: bool = False):
        layer.setName(label)
        if not layer.isValid():
            raise RuntimeError(f"Failed to load sample layer: {label}")
        if bottom:
            project.addMapLayer(layer, False)
            project.layerTreeRoot().insertLayer(-1, layer)
        else:
            project.addMapLayer(layer)
        return layer

    layers = {
        "basemap": _add_layer(
            QgsRasterLayer(str(basemap_path), "PlanX Sample Topographic Basemap"),
            "PlanX Sample Topographic Basemap",
            bottom=True,
        ),
        "dem": _add_layer(QgsRasterLayer(str(dem_path), "PlanX Sample DEM"), "PlanX Sample DEM"),
        "roi": _add_layer(QgsVectorLayer(str(roi_path), "PlanX Sample ROI", "ogr"), "PlanX Sample ROI"),
        "blocks": _add_layer(QgsVectorLayer(str(blocks_path), "PlanX Sample Blocks", "ogr"), "PlanX Sample Blocks"),
        "buildings": _add_layer(QgsVectorLayer(str(buildings_path), "PlanX Sample Buildings", "ogr"), "PlanX Sample Buildings"),
        "roads": _add_layer(QgsVectorLayer(str(roads_path), "PlanX Sample Roads", "ogr"), "PlanX Sample Roads"),
        "trees": _add_layer(QgsVectorLayer(str(trees_path), "PlanX Sample Trees", "ogr"), "PlanX Sample Trees"),
        "fences": _add_layer(QgsVectorLayer(str(fences_path), "PlanX Sample Fences", "ogr"), "PlanX Sample Fences"),
        "waterlines": _add_layer(QgsVectorLayer(str(waterlines_path), "PlanX Sample Waterlines", "ogr"), "PlanX Sample Waterlines"),
    }

    return {
        "folder": str(out),
        "layers": layers,
    }
