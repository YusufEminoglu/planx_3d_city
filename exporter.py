# -*- coding: utf-8 -*-
from __future__ import annotations

import contextlib
import json
import os
import shutil
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from qgis.PyQt.QtCore import QEventLoop, QSize, QTimer
from qgis.PyQt.QtGui import QColor, QImage
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsMapRendererParallelJob,
    QgsMapSettings,
    QgsPointXY,
    QgsProject,
    QgsRasterFileWriter,
    QgsRasterPipe,
    QgsRasterProjector,
    QgsRectangle,
    QgsVectorFileWriter,
)

from .export_utils import (
    ExportCache,
    basemap_pixel_size,
    coordinate_precision,
    dem_clip_window,
    dem_creation_options,
    file_signature,
    georeference_control_xy,
    georeference_record,
    is_local_metric_bounds,
    PUBLISHING_README,
    raw_argb_is_blank,
    raw_argb_is_transparent,
    static_hosting_files,
    union_bounds,
    utm_epsg_for_lonlat,
)


MODE_VECTOR = "vector"
MODE_RASTER_TEXTURE = "raster_texture"
PLUGIN_VERSION_FALLBACK = "0.8.28"
VECTOR_REQUIRED_INPUTS = ()
VECTOR_RECOMMENDED_INPUTS = ("dem", "plan_texture", "roi", "roads", "buildings", "blocks", "parcels")
RASTER_TEXTURE_REQUIRED_INPUTS = ()
REQUIRED_INPUTS = VECTOR_REQUIRED_INPUTS
OPTIONAL_INPUTS = ("trees", "hardscape", "sidewalks", "pedestrian_paths", "bike_lanes", "lights", "benches", "trashbins", "busstops", "fences", "waterlines", "mosques", "tumulus")
VECTOR_OPTIONAL_INPUTS = VECTOR_RECOMMENDED_INPUTS + OPTIONAL_INPUTS
ASSET_THEME_DEFAULT = "Modern Urban"
ASSET_CATEGORIES = ("pedestrians", "cars", "trees", "lights", "benches", "bins", "busstops", "facades", "roofs", "paving")
TREE_VARIANT_CATALOG = (
    "Street Linden",
    "Plane",
    "Compact Maple",
    "Columnar",
    "Olive",
    "Cypress",
    "Palm",
    "Jacaranda",
    "Pine",
    "Broadleaf",
)
TOPOGRAPHY_VIEW_MODES = (
    "Auto",
    "Texture",
    "Natural Hypsometric",
    "Mediterranean Relief",
    "Anatolian Steppe",
    "Alpine Relief",
    "Topographic Contours",
    "Elevation tint",
    "Slope tint",
    "Aspect",
    "Hillshade",
)
TOPO_CONTOUR_MODES = ("Auto", "Always on", "Off")
ASSET_THEME_PRESETS = {
    "Modern Urban": {
        "pedestrians": ["Commuter", "Urban Casual", "Office", "Student", "Evening"],
        "cars": ["Graphite", "Slate", "Teal", "White", "Navy", "Silver"],
        "trees": ["Street Linden", "Plane", "Compact Maple", "Columnar", "Broadleaf", "Pine", "Olive", "Cypress"],
        "lights": ["Modern Arc", "Dual Head", "Slim Post", "Bollard Path", "Classic Post"],
        "benches": ["Wood Plank", "Concrete Slab", "Curved Metal", "Slim Urban", "Stone Seat"],
        "bins": ["Square Box", "Dual Recycle", "Cylinder", "Compact", "Solar Compactor"],
        "busstops": ["Glass Shelter", "Minimal Canopy", "Steel Canopy", "Wood Cabin", "Compact Marker"],
        "facades": ["ApartmentTextureA", "ApartmentTextureB", "ApartmentTextureC", "ApartmentTextureD", "ApartmentTextureE", "ApartmentTextureF", "Apartment", "Brick", "ModernTextureA", "ModernTextureB", "MixedUse", "Modern", "Office"],
        "roofs": ["ClayTile", "Slate", "Shingle", "MetalSeam", "Gravel"],
        "paving": ["Asphalt", "GraniteSlab", "Cobblestone", "ConcreteSlab"],
    },
    "Modern Turkish": {
        "pedestrians": ["Commuter", "Urban Casual", "Student", "Visitor", "Warm Neutral"],
        "cars": ["White", "Silver", "Graphite", "Slate", "Navy"],
        "trees": ["Plane", "Olive", "Cypress", "Street Linden", "Compact Maple", "Pine", "Broadleaf"],
        "lights": ["Modern Arc", "Slim Post", "Dual Head", "Classic Post"],
        "benches": ["Wood Plank", "Concrete Slab", "Curved Metal", "Slim Urban"],
        "bins": ["Square Box", "Dual Recycle", "Cylinder", "Compact"],
        "busstops": ["Glass Shelter", "Minimal Canopy", "Steel Canopy"],
        "facades": ["ApartmentTextureA", "ApartmentTextureB", "ApartmentTextureC", "ApartmentTextureD", "ApartmentTextureE", "ApartmentTextureF", "Brick", "Modern"],
        "roofs": ["ClayTile", "MetalSeam"],
        "paving": ["Asphalt", "GraniteSlab", "ConcreteSlab"],
    },
    "Mediterranean": {
        "pedestrians": ["Casual Linen", "Warm Neutral", "Student", "Visitor"],
        "cars": ["Ivory", "Terracotta", "Olive", "Slate", "Sand"],
        "trees": ["Olive", "Cypress", "Plane", "Palm", "Jacaranda", "Broadleaf", "Compact Maple", "Street Linden"],
        "lights": ["Classic Post", "Slim Post", "Heritage Lantern", "Modern Arc"],
        "benches": ["Wood Plank", "Curved Metal", "Stone Seat", "Classic Iron"],
        "bins": ["Cylinder", "Square Box", "Dual Recycle", "Compact"],
        "busstops": ["Minimal Canopy", "Wood Cabin", "Glass Shelter", "Compact Marker"],
        "facades": ["Apartment", "ApartmentTextureA", "ApartmentTextureC", "ApartmentTextureE", "Brick", "ModernTextureB", "Villa"],
        "roofs": ["ClayTile", "Slate"],
        "paving": ["GraniteSlab", "Cobblestone", "ConcreteSlab"],
    },
    "Campus": {
        "pedestrians": ["Student", "Academic", "Sport", "Visitor"],
        "cars": ["Slate", "Navy", "White", "Graphite", "Silver"],
        "trees": ["Plane", "Pine", "Compact Maple", "Street Linden", "Broadleaf", "Columnar", "Olive", "Cypress"],
        "lights": ["Slim Post", "Campus Twin", "Modern Arc", "Dual Head"],
        "benches": ["Wood Plank", "Concrete Slab", "Slim Urban", "Eco Timber"],
        "bins": ["Dual Recycle", "Square Box", "Compact", "Solar Compactor"],
        "busstops": ["Glass Shelter", "Minimal Canopy", "Steel Canopy"],
        "facades": ["Office", "ModernTextureA", "Apartment", "Brick"],
        "roofs": ["ClayTile", "Shingle", "Solar", "Gravel"],
        "paving": ["ConcreteSlab", "ConcretePaver", "GraniteSlab", "Asphalt"],
    },
    "Eco": {
        "pedestrians": ["Outdoor", "Casual Green", "Student", "Visitor"],
        "cars": ["Teal", "Olive", "White", "Slate", "Moss"],
        "trees": ["Broadleaf", "Pine", "Street Linden", "Compact Maple", "Olive", "Jacaranda", "Cypress", "Plane"],
        "lights": ["Slim Post", "Bollard Path", "Modern Arc", "Classic Post"],
        "benches": ["Eco Timber", "Wood Plank", "Stone Seat", "Concrete Slab"],
        "bins": ["Dual Recycle", "Compact", "Cylinder", "Solar Compactor"],
        "busstops": ["Wood Cabin", "Minimal Canopy", "Glass Shelter"],
        "facades": ["Modern", "ModernTextureB", "Brick", "Apartment"],
        "roofs": ["Green", "Solar", "ClayTile", "Copper"],
        "paving": ["GrassPaver", "Cobblestone", "GraniteSlab", "ConcreteSlab"],
    },
    "Dense Urban": {
        "pedestrians": ["Commuter", "Office", "Evening", "Urban Casual", "Visitor"],
        "cars": ["Graphite", "Black", "Navy", "White", "Slate", "Burgundy"],
        "trees": ["Columnar", "Compact Maple", "Street Linden", "Plane", "Broadleaf", "Pine", "Olive", "Cypress"],
        "lights": ["Dual Head", "Modern Arc", "Slim Post", "Bollard Path"],
        "benches": ["Concrete Slab", "Curved Metal", "Slim Urban", "Stone Seat"],
        "bins": ["Square Box", "Compact", "Dual Recycle", "Solar Compactor"],
        "busstops": ["Glass Shelter", "Steel Canopy", "Minimal Canopy", "Compact Marker"],
        "facades": ["ApartmentTextureB", "ApartmentTextureD", "ApartmentTextureF", "Brick", "Industrial", "Office", "Apartment", "ModernTextureA", "ModernTextureB", "Modern"],
        "roofs": ["MetalSeam", "ClayTile", "Slate", "Shingle", "Gravel"],
        "paving": ["Asphalt", "ConcreteSlab", "ConcretePaver", "GraniteSlab"],
    },
    "Civic Heritage": {
        "pedestrians": ["Visitor", "Academic", "Warm Neutral", "Commuter"],
        "cars": ["Graphite", "Ivory", "Slate", "Burgundy", "Black"],
        "trees": ["Plane", "Cypress", "Street Linden", "Columnar", "Olive", "Broadleaf", "Jacaranda", "Pine"],
        "lights": ["Heritage Lantern", "Classic Post", "Slim Post", "Bollard Path"],
        "benches": ["Classic Iron", "Stone Seat", "Wood Plank", "Concrete Slab"],
        "bins": ["Cylinder", "Square Box", "Dual Recycle", "Compact"],
        "busstops": ["Steel Canopy", "Glass Shelter", "Minimal Canopy"],
        "facades": ["Civic", "Heritage", "Apartment", "Brick", "ModernTextureA"],
        "roofs": ["Copper", "Lead", "Slate", "ClayTile", "MetalSeam"],
        "paving": ["GraniteSlab", "Cobblestone"],
    },
    "Coastal Light": {
        "pedestrians": ["Casual Linen", "Visitor", "Student", "Outdoor"],
        "cars": ["White", "Ivory", "Teal", "Sand", "Slate"],
        "trees": ["Palm", "Plane", "Olive", "Broadleaf", "Jacaranda", "Street Linden", "Compact Maple", "Cypress"],
        "lights": ["Slim Post", "Modern Arc", "Bollard Path", "Classic Post"],
        "benches": ["Wood Plank", "Eco Timber", "Stone Seat", "Slim Urban"],
        "bins": ["Cylinder", "Dual Recycle", "Compact", "Square Box"],
        "busstops": ["Minimal Canopy", "Glass Shelter", "Wood Cabin"],
        "facades": ["Villa", "Apartment", "Modern", "ModernTextureB", "Office"],
        "roofs": ["ClayTile", "Solar"],
        "paving": ["GraniteSlab", "GrassPaver", "ConcreteSlab"],
    },
}


def plugin_version() -> str:
    try:
        metadata = Path(__file__).with_name("metadata.txt").read_text(encoding="utf-8-sig")
    except Exception:
        return PLUGIN_VERSION_FALLBACK
    for line in metadata.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "version":
            return value.strip() or PLUGIN_VERSION_FALLBACK
    return PLUGIN_VERSION_FALLBACK


VECTOR_TARGETS = {
    "roi": "roi.geojson",
    "roads": "myroads.geojson",
    "buildings": "mybuildings.geojson",
    "blocks": "myblocks.geojson",
    "parcels": "myparcels.geojson",
    "trees": "mytrees.geojson",
    "hardscape": "myhardscape.geojson",
    "sidewalks": "mysidewalks.geojson",
    "pedestrian_paths": "mypedestrian_paths.geojson",
    "bike_lanes": "mybikelanes.geojson",
    "lights": "mylights.geojson",
    "benches": "mybenches.geojson",
    "trashbins": "mytrashbins.geojson",
    "busstops": "mybusstops.geojson",
    "fences": "myfences.geojson",
    "waterlines": "mywaterlines.geojson",
    "mosques": "mymosques.geojson",
    "tumulus": "mytumulus.geojson",
}

LABELS = {
    "dem": "DEM",
    "plan_texture": "Plan texture GeoTIFF",
    "basemap": "QGIS basemap texture",
    "roi": "ROI",
    "roads": "Roads",
    "buildings": "Buildings",
    "blocks": "Blocks",
    "parcels": "Parcels",
    "trees": "Trees",
    "hardscape": "Hardscape",
    "sidewalks": "Sidewalks",
    "pedestrian_paths": "Pedestrian paths",
    "bike_lanes": "Bike lanes",
    "lights": "Lights",
    "benches": "Benches",
    "trashbins": "Trash bins",
    "busstops": "Bus stops",
    "fences": "Fences / Borders",
    "waterlines": "Water lines / Streams",
    "mosques": "Mosques",
    "tumulus": "Tumulus",
}


class ExportError(RuntimeError):
    pass


def copy_portable_viewer(web_root: str, output_dir: str, tour_json_path: Optional[str] = None) -> list[str]:
    """Copy the self-contained browser viewer payload for classroom handoff."""
    web_path = Path(web_root)
    data_path = web_path / "data"
    if not data_path.exists():
        raise ExportError("No exported web/data folder found. Export project data first, then create a portable viewer.")

    output_path = Path(output_dir)
    if output_path.exists():
        raise ExportError(f"Portable viewer folder already exists: {output_path}")
    output_path.mkdir(parents=True, exist_ok=False)

    copied: list[str] = []

    def copy_dir(source: Path, target: Path) -> None:
        if not source.exists():
            raise ExportError(f"Required viewer folder is missing: {source}")
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", ".idea", ".DS_Store")
        shutil.copytree(source, target, ignore=ignore)
        for path in target.rglob("*"):
            if path.is_file():
                copied.append(str(path))

    copy_dir(web_path / "src", output_path / "src")
    copy_dir(web_path / "assets", output_path / "assets")
    copy_dir(data_path, output_path / "data")

    if tour_json_path:
        tour_source = Path(tour_json_path)
        if not tour_source.exists():
            raise ExportError(f"Tour JSON file does not exist: {tour_source}")
        tour_target = output_path / "data" / "planx_tour.json"
        shutil.copy2(tour_source, tour_target)
        copied.append(str(tour_target))

    # Self-contained launcher: binds a FREE port (so several portable builds run
    # side by side without colliding on 8080), sends no-cache headers (so each
    # build always shows its own frozen scene instead of a cached older one), and
    # opens the browser only after the server is actually listening.
    serve_path = output_path / "serve.py"
    serve_path.write_text(
        '''# -*- coding: utf-8 -*-
"""PlanX 3D City portable viewer launcher.

Serves this folder on a free local port, disables HTTP caching, and opens the
browser once the server is ready. Using a free port (instead of a fixed 8080)
lets multiple portable builds run at the same time, each showing its own
frozen scene.
"""
import functools
import http.server
import mimetypes
import socketserver
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
mimetypes.add_type("image/webp", ".webp")  # viewer textures; missing from older Python tables


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def log_message(self, *args):
        pass


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    handler = functools.partial(Handler, directory=str(ROOT))
    httpd = Server(("127.0.0.1", 0), handler)  # 0 -> OS assigns a free port
    port = httpd.server_address[1]
    url = "http://127.0.0.1:{0}/src/?portable=1".format(port)
    print("PlanX 3D City portable viewer running at:")
    print("    " + url)
    print("Keep this window open while viewing. Close it to stop the server.")
    threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
''',
        encoding="utf-8",
    )
    copied.append(str(serve_path))

    # Static-hosting entry points (GitHub/GitLab Pages, Netlify): the folder
    # can be published as it is.
    for name, content in static_hosting_files().items():
        hosting_path = output_path / name
        hosting_path.write_text(content, encoding="utf-8")
        copied.append(str(hosting_path))

    readme_path = output_path / "README_PORTABLE_VIEWER.txt"
    readme_path.write_text(
        "\n".join(
            [
                "PlanX 3D City Portable Viewer",
                "",
                "This folder contains the exported viewer app, bundled vendor libraries, and the current project data.",
                "",
                "How to open:",
                "Option A: double-click Start-PlanX-Viewer.bat (Windows).",
                "Option B: run 'py -3 serve.py' (or 'python serve.py') in this folder, then open the URL it prints.",
                "",
                "The launcher picks a FREE port automatically and disables caching, so you can open",
                "several portable builds side by side and each one shows its own frozen scene.",
                "Do NOT use 'py -m http.server 8080': a fixed port makes every build collide on the",
                "same server, so they all show whichever build (or leftover server) grabbed 8080 first.",
                "",
                "Notes:",
                "- Do not open src/index.html directly from the file system; GeoTIFF and GeoJSON loading needs a local HTTP server.",
                "- This package freezes your scene: data/planx_scene_state.json carries the GUI settings, styles and Model Studio models you last tuned in the viewer, and the portable build applies them automatically (it is opened with ?portable=1).",
                "- To refresh the frozen look, open the viewer from QGIS, adjust the scene (it auto-saves), then export a fresh portable folder/ZIP.",
                "- Narrative Studio JSON files store camera/tour/viewer state only. They do not embed DEM, GeoJSON, imagery, or the viewer app.",
                "- If this package includes data/planx_tour.json, the viewer can auto-load it on another computer.",
                "- If you export a newer project from QGIS, create a fresh portable folder so the copied data stays in sync.",
                "",
                *PUBLISHING_README,
            ]
        ),
        encoding="utf-8",
    )
    copied.append(str(readme_path))

    bat_path = output_path / "Start-PlanX-Viewer.bat"
    bat_path.write_text(
        "\n".join(
            [
                "@echo off",
                "cd /d \"%~dp0\"",
                "py -3 serve.py || python serve.py",
                "pause",
            ]
        ),
        encoding="utf-8",
    )
    copied.append(str(bat_path))

    ps1_path = output_path / "Start-PlanX-Viewer.ps1"
    ps1_path.write_text(
        "\n".join(
            [
                "Set-Location -LiteralPath $PSScriptRoot",
                "try { py -3 serve.py } catch { python serve.py }",
            ]
        ),
        encoding="utf-8",
    )
    copied.append(str(ps1_path))
    return copied


def zip_portable_viewer(web_root: str, zip_path: str, tour_json_path: Optional[str] = None) -> list[str]:
    zip_target = Path(zip_path)
    zip_target.parent.mkdir(parents=True, exist_ok=True)
    if zip_target.exists():
        zip_target.unlink()

    root_name = zip_target.stem or "planx_3d_city_portable"
    with tempfile.TemporaryDirectory(prefix="planx_3d_city_portable_") as tmp:
        portable_root = Path(tmp) / root_name
        copied = copy_portable_viewer(web_root, str(portable_root), tour_json_path=tour_json_path)
        with zipfile.ZipFile(zip_target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in portable_root.rglob("*"):
                if path.is_file():
                    zf.write(path, path.relative_to(portable_root.parent).as_posix())
    return copied + [str(zip_target)]


def empty_feature_collection() -> dict:
    return {"type": "FeatureCollection", "name": "empty", "features": []}


def write_empty_geojson(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(empty_feature_collection(), ensure_ascii=False, indent=2), encoding="utf-8")


def web_data_paths(web_root: str) -> tuple[Path, Path]:
    data_root = Path(web_root) / "data"
    dem_dir = data_root / "dem"
    vector_dir = data_root / "vector"
    dem_dir.mkdir(parents=True, exist_ok=True)
    vector_dir.mkdir(parents=True, exist_ok=True)
    return dem_dir, vector_dir


def target_files(web_root: str) -> list[Path]:
    dem_dir, vector_dir = web_data_paths(web_root)
    texture_dir = Path(web_root) / "data" / "texture"
    texture_dir.mkdir(parents=True, exist_ok=True)
    files = [dem_dir / "mydem.tif", texture_dir / "siteplan.tif"]
    files.append(texture_dir / "basemap.png")
    files.extend(vector_dir / filename for filename in VECTOR_TARGETS.values())
    files.append(Path(web_root) / "data" / "planx_manifest.json")
    return files


def existing_target_files(web_root: str) -> list[Path]:
    return [path for path in target_files(web_root) if path.exists()]


def export_mode(layer_map: dict) -> str:
    return layer_map.get("mode") or MODE_VECTOR


def required_inputs_for_mode(mode: str) -> tuple[str, ...]:
    return ()


def optional_inputs_for_mode(mode: str) -> tuple[str, ...]:
    return VECTOR_OPTIONAL_INPUTS


def recommended_inputs_for_mode(mode: str) -> tuple[str, ...]:
    return VECTOR_RECOMMENDED_INPUTS


def validate_inputs(layer_map: dict) -> list[str]:
    all_layer_keys = ("dem", "plan_texture", "basemap") + tuple(VECTOR_TARGETS.keys())
    if not any(layer_map.get(key) is not None for key in all_layer_keys):
        return ["At least one raster or vector layer"]
    return []


def export_all(layer_map: dict, web_root: str, feedback=None) -> list[str]:
    mode = export_mode(layer_map)
    required_inputs = required_inputs_for_mode(mode)
    optional_inputs = optional_inputs_for_mode(mode)
    missing = validate_inputs(layer_map)
    if missing:
        raise ExportError("Missing required inputs: " + ", ".join(missing))

    dem_dir, vector_dir = web_data_paths(web_root)
    texture_dir = Path(web_root) / "data" / "texture"
    texture_dir.mkdir(parents=True, exist_ok=True)
    written = []
    manifest_inputs = []
    export_crs = _target_export_crs(layer_map)
    if feedback and export_crs is not None:
        feedback(f"Export CRS -> {export_crs.authid() or export_crs.description()}")
    scene_bounds = _viewer_bounds(layer_map, export_crs)
    cache = ExportCache(Path(web_root) / "data")

    dem_path = dem_dir / "mydem.tif"
    dem_layer = layer_map.get("dem")
    if dem_layer is None:
        if dem_path.exists():
            dem_path.unlink()
        cache.forget(dem_path)
        manifest_inputs.append(_layer_manifest("dem", None, "dem/mydem.tif", True, required_inputs))
    else:
        try:
            note = _export_dem(
                dem_layer,
                dem_path,
                target_crs=export_crs,
                view_bounds=scene_bounds,
                cache=cache,
                optimize=True,
                is_elevation=True,
            )
            if feedback and note:
                feedback(f"DEM -> {dem_path.name}: {note}")
        except ExportError as exc:
            cache.forget(dem_path)
            # DEM is optional in all modes; keep export alive and let the viewer
            # fall back to its flat-terrain mode.
            if dem_path.exists():
                dem_path.unlink()
            manifest_inputs.append(_layer_manifest("dem", None, "dem/mydem.tif", True, required_inputs))
            if feedback:
                feedback(f"DEM export skipped ({dem_layer.name()}): {exc}")
        else:
            written.append(str(dem_path))
            manifest_inputs.append(_layer_manifest("dem", dem_layer, "dem/mydem.tif", False, required_inputs))

    terrain_texture = None
    base_map_texture = None
    texture_path = texture_dir / "siteplan.tif"
    plan_texture_layer = layer_map.get("plan_texture")
    if plan_texture_layer is not None:
        _export_dem(
            plan_texture_layer,
            texture_path,
            target_crs=export_crs,
            view_bounds=scene_bounds,
            cache=None,
            optimize=False,
            is_elevation=False,
        )
        plan_bounds = _geotiff_bounds(texture_path) or _layer_bounds_in_crs(plan_texture_layer, export_crs)
        terrain_texture = {
            "key": "plan_texture",
            "target": "texture/siteplan.tif",
            "label": LABELS["plan_texture"],
            "sourceLayer": plan_texture_layer.name(),
            "bounds": plan_bounds,
        }
        written.append(str(texture_path))
        manifest_inputs.append(_layer_manifest("plan_texture", plan_texture_layer, "texture/siteplan.tif", False, required_inputs))
    else:
        if texture_path.exists():
            texture_path.unlink()

    basemap_path = texture_dir / "basemap.png"
    basemap_layer = layer_map.get("basemap")
    if basemap_layer is not None:
        basemap_meta, basemap_warning = _export_basemap(
            layer_map,
            basemap_path,
            export_crs=export_crs,
            scene_bounds=scene_bounds,
            feedback=feedback,
        )
        if basemap_meta is not None:
            base_map_texture = {
                "key": "basemap",
                "target": "texture/basemap.png",
                "label": LABELS["basemap"],
                "sourceLayer": basemap_layer.name(),
                "size": int(layer_map.get("basemap_export_size") or 4096),
                "width": int(basemap_meta["width"]),
                "height": int(basemap_meta["height"]),
                "bounds": basemap_meta["bounds"],
            }
            written.append(str(basemap_path))
            manifest_inputs.append(_layer_manifest("basemap", basemap_layer, "texture/basemap.png", False, required_inputs))
            if feedback:
                feedback(
                    f"Basemap -> {basemap_path.name} "
                    f"({basemap_meta['width']}x{basemap_meta['height']} px)"
                )
        else:
            if basemap_path.exists():
                basemap_path.unlink()
            manifest_inputs.append(_layer_manifest("basemap", basemap_layer, "texture/basemap.png", True, required_inputs))
            if feedback and basemap_warning:
                feedback(f"Basemap skipped ({basemap_layer.name()}): {basemap_warning}")
    else:
        if basemap_path.exists():
            basemap_path.unlink()

    for key, filename in VECTOR_TARGETS.items():
        out_path = vector_dir / filename
        layer = layer_map.get(key)
        empty = layer is None
        if layer is None:
            write_empty_geojson(out_path)
            cache.forget(out_path)
        else:
            signature = _vector_signature(layer, export_crs)
            if cache.is_fresh(out_path, signature):
                if feedback:
                    feedback(f"{LABELS[key]} unchanged -> kept {out_path.name}")
                written.append(str(out_path))
                manifest_inputs.append(_layer_manifest(key, layer, f"vector/{filename}", empty, required_inputs))
                continue
            _export_vector(layer, out_path, export_crs)
            cache.record(out_path, signature)
        written.append(str(out_path))
        manifest_inputs.append(_layer_manifest(key, layer, f"vector/{filename}", empty, required_inputs))
        if feedback:
            feedback(f"{LABELS[key]} -> {out_path.name}")
    cache.save()

    road_access = _road_access_manifest(layer_map)
    field_mappings = _field_mappings_manifest(layer_map)
    analysis_defaults = _analysis_defaults_manifest(layer_map)
    viewer_defaults = _viewer_defaults_manifest(layer_map, has_exported_basemap=base_map_texture is not None)
    asset_theme, asset_pools, pedestrian_style = _asset_theme_manifest(layer_map)
    georeference = _georeference(layer_map, export_crs)
    manifest_path = write_manifest(
        web_root,
        manifest_inputs,
        mode,
        required_inputs,
        optional_inputs,
        terrain_texture,
        base_map_texture,
        road_access,
        field_mappings,
        analysis_defaults,
        viewer_defaults,
        asset_theme,
        asset_pools,
        pedestrian_style,
        georeference,
    )
    written.append(str(manifest_path))
    return written


def write_manifest(
    web_root: str,
    inputs: list[dict],
    mode: str,
    required_inputs: tuple[str, ...],
    optional_inputs: tuple[str, ...],
    terrain_texture: Optional[dict],
    base_map_texture: Optional[dict],
    road_access: Optional[dict],
    field_mappings: dict,
    analysis_defaults: dict,
    viewer_defaults: dict,
    asset_theme: str,
    asset_pools: dict,
    pedestrian_style: dict,
    georeference: Optional[dict] = None,
) -> Path:
    data_root = Path(web_root) / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    project = QgsProject.instance()
    project_title = project.title() or Path(project.fileName()).stem or "PlanX 3D City Project"
    manifest = {
        "schema": "planx-3d-city-manifest/v1",
        "plugin": "planx_3d_city",
        "version": plugin_version(),
        "mode": mode,
        "flexibleInputs": True,
        "exportedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "project": {
            "title": project_title,
            "fileName": project.fileName() or "",
        },
        "requiredInputs": list(required_inputs),
        "optionalInputs": list(optional_inputs),
        "terrainTexture": terrain_texture,
        "baseMapTexture": base_map_texture,
        "roadAccess": road_access,
        "fieldMappings": field_mappings,
        "analysisDefaults": analysis_defaults,
        "viewerDefaults": viewer_defaults,
        "assetLibraryVersion": "2026.05-procedural-v2",
        "assetTheme": asset_theme,
        "assetPools": asset_pools,
        "pedestrianStyle": pedestrian_style,
        "inputs": inputs,
        "georeference": georeference,
        "summary": {
            "emptyOptionalInputs": [item["key"] for item in inputs if item.get("optional") and item.get("empty")],
            "crs": sorted({item.get("crs") for item in inputs if item.get("crs")}),
        },
    }
    manifest_path = data_root / "planx_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_path


def _road_access_manifest(layer_map: dict) -> Optional[dict]:
    field = (layer_map.get("road_access_field") or "").strip()
    if not field:
        return None
    no_car_values = str(layer_map.get("road_no_car_values") or "pedestrian,foot,walk,path")
    vehicle_values = str(layer_map.get("road_vehicle_values") or "vehicle,car,motor_vehicle")
    return {
        "field": field,
        "noCarKeywords": [v.strip() for v in no_car_values.split(",") if v.strip()],
        "vehicleKeywords": [v.strip() for v in vehicle_values.split(",") if v.strip()],
    }


def _field_mappings_manifest(layer_map: dict) -> dict:
    keys = (
        "road_hierarchy_field",
        "road_width_field",
        "building_population_field",
        "building_dwelling_field",
        "building_vehicle_field",
        "building_floors_field",
        "building_floor_area_field",
        "landuse_function_field",
        "odor_source_field",
        "tree_height_field",
        "light_angle_field",
        "bench_angle_field",
        "trashbin_angle_field",
        "busstop_angle_field",
        "block_category_field",
        "waterline_width_field",
    )
    return {key: (layer_map.get(key) or "").strip() or None for key in keys}


def _analysis_defaults_manifest(layer_map: dict) -> dict:
    return {
        "roadColorMode": "Default",
        "windDirectionDeg": 315,
        "windPlumeDistance": 180,
        "screeningLabel": "Planning screening / design review",
    }


def _viewer_defaults_manifest(layer_map: dict, has_exported_basemap: bool = False) -> dict:
    latitude = layer_map.get("latitude")
    if latitude is None:
        for lat_key in ("dem", "plan_texture", "roi", "buildings", "roads", "blocks"):
            latitude = _derive_latitude_from_dem(layer_map.get(lat_key))
            if latitude is not None:
                break
    tree_count_raw = layer_map.get("tree_random_variant_count", (layer_map.get("asset_pool_counts") or {}).get("trees", 8))
    try:
        tree_variant_count = int(tree_count_raw)
    except (TypeError, ValueError):
        tree_variant_count = 8
    tree_variant_count = max(1, min(len(TREE_VARIANT_CATALOG), tree_variant_count))
    tree_expr = str(layer_map.get("tree_height_random_expr") or "").strip()
    tree_render_mode = str(layer_map.get("tree_render_mode") or "Stylized").strip() or "Stylized"
    if tree_render_mode not in ("Stylized", "Realistic", "Model-based"):
        tree_render_mode = "Stylized"
    atmo_name = str(layer_map.get("atmosphere_preset") or "Midday Sunlight Clean").strip()
    has_dem = layer_map.get("dem") is not None
    has_plan_texture = layer_map.get("plan_texture") is not None
    has_blocks = layer_map.get("blocks") is not None
    raw_topo_mode = str(layer_map.get("topography_mode") or layer_map.get("terrain_analysis_mode") or "Auto").strip() or "Auto"
    if raw_topo_mode not in TOPOGRAPHY_VIEW_MODES:
        raw_topo_mode = "Auto"
    if raw_topo_mode == "Auto":
        if has_plan_texture or has_exported_basemap or not has_dem:
            topo_mode = "Texture"
        else:
            topo_mode = "Natural Hypsometric"
    else:
        topo_mode = raw_topo_mode
    topo_contours = str(layer_map.get("topo_contours") or "Auto").strip() or "Auto"
    if topo_contours not in TOPO_CONTOUR_MODES:
        topo_contours = "Auto"
    if (has_plan_texture or has_exported_basemap) and has_blocks:
        default_island_transparency = 0.55
    elif topo_mode != "Texture" and has_blocks:
        default_island_transparency = 0.45
    else:
        default_island_transparency = 0.0
    return {
        "atmospherePreset": atmo_name,
        "buildingMode": "Auto Smart Massing",
        "terrainAnalysisMode": topo_mode,
        "topoContours": topo_contours,
        "showTerrainTexture": has_plan_texture,
        "showTerrainSides": True,
        "terrainSideDrop": 5.0,
        "terrainSideColor": "#d9fbf5",
        "demMeshQuality": 160,
        "terrainEdgeFeatherMeters": float(layer_map.get("terrain_edge_feather_meters") or 15.0),
        "demZScale": float(layer_map.get("dem_z_scale") or 1.0),
        "rasterAlphaBlending": bool(layer_map.get("raster_alpha_blending", True)),
        "showOutsideRoiTerrain": True,
        "terrainOutsideColor": "#edf2ef",
        "terrainSmoothingPasses": 2,
        "terrainSmoothingStrength": 0.45,
        "terrainMaxSlope": 0.75,
        "facadeTextureScale": float(layer_map.get("facade_texture_scale") or 4.85),
        "showXyzTiles": bool(has_exported_basemap),
        "assetTheme": (layer_map.get("asset_theme") or ASSET_THEME_DEFAULT),
        "flattenIslands": bool(layer_map.get("flatten_islands", True)),
        "islandPlateauTransition": float(layer_map.get("island_plateau_transition") or 6.0),
        "showIslands": True,
        "islandTransparency": default_island_transparency,
        "latitude": float(latitude) if latitude is not None else 39.0,
        "dayOfYear": int(layer_map.get("day_of_year") or 172),
        "treeRenderMode": tree_render_mode,
        "treeRandomize": bool(layer_map.get("tree_randomize_enabled", True)),
        "treeVariantCount": tree_variant_count,
        "treeHeightRandomExpr": tree_expr,
        "showRoadMarkings": True,
        "showLedges": True,
        "showStorefronts": True,
        "buildingSetback": 1.2,
        "ledgeProjection": 0.15,
        "showZoningEnvelopes": False,
        "highlightViolations": True,
        "zoningSetback": 3.0,
        "zoningMaxHeight": 40.0,
    }


def _derive_latitude_from_dem(dem_layer) -> float | None:
    """Best-effort: reproject the DEM bbox centroid to WGS84 and return its latitude."""
    if dem_layer is None:
        return None
    try:
        from qgis.core import (
            QgsCoordinateReferenceSystem,
            QgsCoordinateTransform,
            QgsProject,
        )
        src_crs = dem_layer.crs()
        if not src_crs.isValid():
            return None
        extent = dem_layer.extent()
        cx = (extent.xMinimum() + extent.xMaximum()) / 2.0
        cy = (extent.yMinimum() + extent.yMaximum()) / 2.0
        wgs = QgsCoordinateReferenceSystem.fromEpsgId(4326)
        if src_crs.authid() == "EPSG:4326":
            return cy
        transform = QgsCoordinateTransform(src_crs, wgs, QgsProject.instance())
        pt = transform.transform(cx, cy)
        return float(pt.y())
    except Exception:
        return None


def _asset_theme_manifest(layer_map: dict) -> tuple[str, dict, dict]:
    theme = (layer_map.get("asset_theme") or ASSET_THEME_DEFAULT).strip() or ASSET_THEME_DEFAULT
    if theme not in ASSET_THEME_PRESETS:
        theme = ASSET_THEME_DEFAULT
    counts = layer_map.get("asset_pool_counts") or {}
    preset = ASSET_THEME_PRESETS[theme]
    tree_override = []
    for value in layer_map.get("tree_variants") or []:
        name = str(value or "").strip()
        if name and name in TREE_VARIANT_CATALOG and name not in tree_override:
            tree_override.append(name)
    tree_default = list(TREE_VARIANT_CATALOG[:8])
    tree_requested_count_raw = layer_map.get("tree_random_variant_count", counts.get("trees", 8))
    try:
        tree_requested_count = int(tree_requested_count_raw)
    except (TypeError, ValueError):
        tree_requested_count = 8
    tree_requested_count = max(1, min(len(TREE_VARIANT_CATALOG), tree_requested_count))
    pools = {}
    for category in ASSET_CATEGORIES:
        if category == "trees":
            variants = list(tree_override or preset.get(category) or ASSET_THEME_PRESETS[ASSET_THEME_DEFAULT].get(category) or tree_default)
            if not variants:
                variants = tree_default
            count = min(tree_requested_count, len(variants))
            pools[category] = {
                "count": count,
                "variants": variants,
            }
        else:
            try:
                count = int(counts.get(category, 4))
            except (TypeError, ValueError):
                count = 4
            count = max(3, min(5, count))
            variants = list(preset.get(category) or ASSET_THEME_PRESETS[ASSET_THEME_DEFAULT].get(category) or [])
            pools[category] = {
                "count": count,
                "variants": variants[:count],
            }
    pedestrian_style = {
        "model": "procedural-low-poly",
        "limbs": True,
        "walkCycle": True,
        "palette": pools["pedestrians"]["variants"],
    }
    return theme, pools, pedestrian_style


def _layer_manifest(key: str, layer, target: str, empty: bool, required_inputs: tuple[str, ...]) -> dict:
    item = {
        "key": key,
        "label": LABELS[key],
        "target": target,
        "required": key in required_inputs,
        "optional": key not in required_inputs,
        "empty": bool(empty),
        "sourceLayer": None,
        "crs": None,
    }
    if layer is None:
        return item

    item["sourceLayer"] = layer.name()
    if hasattr(layer, "crs") and layer.crs().isValid():
        item["crs"] = layer.crs().authid()
    if hasattr(layer, "featureCount"):
        item["featureCount"] = int(layer.featureCount())
        if hasattr(layer, "wkbType"):
            item["wkbType"] = int(layer.wkbType())
    else:
        item["width"] = int(layer.width()) if hasattr(layer, "width") else None
        item["height"] = int(layer.height()) if hasattr(layer, "height") else None
        item["source"] = _local_raster_source(layer) or layer.source()
    return item


LOCAL_STUDY_KEYS = (
    "roi",
    "buildings",
    "roads",
    "blocks",
    "parcels",
    "plan_texture",
    "dem",
) + OPTIONAL_INPUTS

VECTOR_BOUNDS_KEYS = (
    "blocks",
    "roads",
    "buildings",
    "parcels",
    "sidewalks",
    "pedestrian_paths",
    "trees",
    "hardscape",
    "bike_lanes",
    "fences",
    "waterlines",
    "mosques",
    "tumulus",
    "lights",
    "benches",
    "trashbins",
    "busstops",
)

# Kept for backward compatibility; intentionally excludes global basemaps.
VIEWER_BOUNDS_KEYS = VECTOR_BOUNDS_KEYS


def _crs_same(crs_a, crs_b) -> bool:
    if crs_a is None or crs_b is None:
        return False
    if not (crs_a.isValid() and crs_b.isValid()):
        return False
    auth_a = (crs_a.authid() or "").strip()
    auth_b = (crs_b.authid() or "").strip()
    if auth_a and auth_b:
        return auth_a == auth_b
    return crs_a == crs_b


def _layer_centroid_lonlat(layer) -> Optional[tuple[float, float]]:
    if layer is None or not hasattr(layer, "extent") or not hasattr(layer, "crs"):
        return None
    try:
        src_crs = layer.crs()
        if not src_crs.isValid():
            return None
        if hasattr(layer, "featureCount") and int(layer.featureCount()) == 0:
            return None
        if hasattr(layer, "updateExtents"):
            layer.updateExtents()
        extent = layer.extent()
        if extent.isNull():
            return None
        cx = (extent.xMinimum() + extent.xMaximum()) / 2.0
        cy = (extent.yMinimum() + extent.yMaximum()) / 2.0
        if src_crs.authid() == "EPSG:4326":
            lon, lat = float(cx), float(cy)
        else:
            wgs = QgsCoordinateReferenceSystem.fromEpsgId(4326)
            pt = QgsCoordinateTransform(src_crs, wgs, QgsProject.instance()).transform(QgsPointXY(cx, cy))
            lon, lat = float(pt.x()), float(pt.y())
        if -180.0 <= lon <= 180.0 and -85.0 <= lat <= 85.0:
            return (lon, lat)
    except Exception:  # noqa: BLE001
        return None
    return None


def _target_export_crs(layer_map: dict):
    """Choose one metric projected CRS so vectors, DEM, siteplan, and basemap align in meters."""
    # Pass 1: prefer an existing local metric CRS (UTM, national grid, local TM)
    # from study layers; skip geographic degrees and global Web Mercator.
    for key in LOCAL_STUDY_KEYS:
        layer = layer_map.get(key)
        if layer is None or not hasattr(layer, "crs"):
            continue
        crs = layer.crs()
        if not (crs and crs.isValid()):
            continue
        if crs.isGeographic():
            continue
        if (crs.authid() or "").upper() in ("EPSG:3857", "EPSG:900913"):
            continue
        return crs

    # Pass 2: derive an automatic WGS84 UTM zone from the study area's centroid
    # so EPSG:4326 / EPSG:3857 layers never collapse to sub-metre degree meshes.
    lonlat = None
    for key in LOCAL_STUDY_KEYS:
        lonlat = _layer_centroid_lonlat(layer_map.get(key))
        if lonlat is not None:
            break
    if lonlat is None:
        canvas_wgs = layer_map.get("canvas_extent_wgs84")
        if isinstance(canvas_wgs, (list, tuple)) and len(canvas_wgs) == 4:
            lonlat = (
                (float(canvas_wgs[0]) + float(canvas_wgs[2])) / 2.0,
                (float(canvas_wgs[1]) + float(canvas_wgs[3])) / 2.0,
            )
    if lonlat is None:
        basemap = layer_map.get("basemap")
        if basemap is not None and _local_raster_source(basemap):
            lonlat = _layer_centroid_lonlat(basemap)
    if lonlat is not None:
        epsg = utm_epsg_for_lonlat(lonlat[0], lonlat[1])
        if epsg is not None:
            utm_crs = QgsCoordinateReferenceSystem.fromEpsgId(epsg)
            if utm_crs.isValid():
                return utm_crs

    # Pass 3: last-resort fallback to any valid CRS present on the inputs.
    for key in LOCAL_STUDY_KEYS + ("basemap",):
        layer = layer_map.get(key)
        if layer is not None and hasattr(layer, "crs") and layer.crs() and layer.crs().isValid():
            return layer.crs()
    return None


def _layer_bounds_tuple(layer, crs) -> Optional[tuple[float, float, float, float]]:
    if layer is None or not hasattr(layer, "extent"):
        return None
    try:
        if hasattr(layer, "featureCount") and int(layer.featureCount()) == 0:
            return None
        if hasattr(layer, "updateExtents"):
            layer.updateExtents()
        extent = layer.extent()
        if extent.isNull():
            return None
        if crs is not None and crs.isValid() and hasattr(layer, "crs") and layer.crs().isValid() and not _crs_same(layer.crs(), crs):
            extent = QgsCoordinateTransform(layer.crs(), crs, QgsProject.instance()).transformBoundingBox(extent)
        box = (
            float(extent.xMinimum()),
            float(extent.yMinimum()),
            float(extent.xMaximum()),
            float(extent.yMaximum()),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            return None
        return box
    except Exception:  # noqa: BLE001
        return None


def _bounds_dict(box: Optional[tuple[float, float, float, float]]) -> Optional[dict]:
    if box is None:
        return None
    return {
        "minX": float(box[0]),
        "minY": float(box[1]),
        "maxX": float(box[2]),
        "maxY": float(box[3]),
    }


def _layer_bounds_in_crs(layer, crs) -> Optional[dict]:
    """Return {minX, minY, maxX, maxY} of `layer` transformed to `crs`, or None."""
    return _bounds_dict(_layer_bounds_tuple(layer, crs))


def _geotiff_bounds(path: Path) -> Optional[dict]:
    """Read exact north-up GeoTIFF bounds written on disk when GDAL is available."""
    try:
        from osgeo import gdal
    except ImportError:
        return None
    ds = None
    try:
        ds = gdal.Open(str(path))
        if ds is None or ds.RasterXSize <= 0 or ds.RasterYSize <= 0:
            return None
        gt = ds.GetGeoTransform()
        if not gt:
            return None
        xs = [
            gt[0],
            gt[0] + gt[1] * ds.RasterXSize,
            gt[0] + gt[2] * ds.RasterYSize,
            gt[0] + gt[1] * ds.RasterXSize + gt[2] * ds.RasterYSize,
        ]
        ys = [
            gt[3],
            gt[3] + gt[4] * ds.RasterXSize,
            gt[3] + gt[5] * ds.RasterYSize,
            gt[3] + gt[4] * ds.RasterXSize + gt[5] * ds.RasterYSize,
        ]
        return {
            "minX": float(min(xs)),
            "minY": float(min(ys)),
            "maxX": float(max(xs)),
            "maxY": float(max(ys)),
        }
    except Exception:  # noqa: BLE001
        return None
    finally:
        ds = None


def _export_vector(layer, out_path: Path, target_crs=None) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GeoJSON"
    options.fileEncoding = "UTF-8"
    options.layerName = out_path.stem
    output_crs = layer.crs() if hasattr(layer, "crs") else None
    if target_crs is not None and target_crs.isValid() and hasattr(layer, "crs") and layer.crs().isValid():
        if not _crs_same(layer.crs(), target_crs):
            options.ct = QgsCoordinateTransform(layer.crs(), target_crs, QgsProject.instance())
            output_crs = target_crs
    # The GeoJSON driver writes 15 decimals by default; millimetres (or ~1 cm
    # in degrees) are plenty for the viewer and cut file size substantially.
    is_geographic = bool(output_crs is not None and output_crs.isValid() and output_crs.isGeographic())
    options.layerOptions = [f"COORDINATE_PRECISION={coordinate_precision(is_geographic)}"]
    transform_context = QgsProject.instance().transformContext()
    result = QgsVectorFileWriter.writeAsVectorFormatV3(layer, str(out_path), transform_context, options)

    error_code = result[0] if isinstance(result, tuple) else result
    no_vec_error = getattr(getattr(QgsVectorFileWriter, "WriterError", QgsVectorFileWriter), "NoError")
    if error_code != no_vec_error:
        message = result[1] if isinstance(result, tuple) and len(result) > 1 else "unknown writer error"
        raise ExportError(f"Could not export {layer.name()} to {out_path}: {message}")


def _export_dem(
    layer,
    out_path: Path,
    target_crs=None,
    view_bounds=None,
    cache=None,
    optimize: bool = False,
    is_elevation: bool = True,
) -> Optional[str]:
    """Write a raster to out_path in `target_crs`; returns a short export log note."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    source_path = _local_raster_source(layer)
    src_crs = layer.crs() if hasattr(layer, "crs") else None
    needs_reproject = bool(
        target_crs is not None
        and target_crs.isValid()
        and src_crs is not None
        and src_crs.isValid()
        and not _crs_same(src_crs, target_crs)
    )
    target_authid = target_crs.authid() if (target_crs is not None and target_crs.isValid()) else ""
    signature = None
    if optimize and source_path:
        signature = [
            "dem-v2",
            source_path,
            file_signature(source_path),
            target_authid,
            list(view_bounds) if view_bounds else None,
        ]
        if cache is not None and cache.is_fresh(out_path, signature):
            return "unchanged, kept"
    if out_path.exists():
        out_path.unlink()

    if source_path and os.path.exists(source_path):
        if needs_reproject:
            layer_target_bounds = _layer_bounds_tuple(layer, target_crs)
            note = _gdal_warped_raster(
                source_path,
                out_path,
                src_crs=src_crs,
                target_crs=target_crs,
                layer_target_bounds=layer_target_bounds,
                view_bounds=view_bounds if optimize else None,
                is_elevation=is_elevation,
            )
            if note:
                if cache is not None:
                    cache.record(out_path, signature)
                return note
            if out_path.exists():
                out_path.unlink()
        elif optimize:
            note = _gdal_optimized_dem(source_path, out_path, view_bounds)
            if note:
                if cache is not None:
                    cache.record(out_path, signature)
                return note
            if out_path.exists():
                out_path.unlink()
        if not needs_reproject:
            shutil.copy2(source_path, out_path)
            if cache is not None:
                cache.record(out_path, signature)
            return "copied"

    if cache is not None:
        cache.forget(out_path)
    provider = layer.dataProvider()
    pipe = QgsRasterPipe()
    if not pipe.set(provider.clone()):
        raise ExportError(f"Could not create raster pipe for {layer.name()}")

    out_crs = layer.crs()
    out_extent = layer.extent()
    out_w = max(1, int(layer.width()))
    out_h = max(1, int(layer.height()))
    transform_ctx = QgsProject.instance().transformContext()
    if needs_reproject:
        target_box = _layer_bounds_tuple(layer, target_crs)
        if target_box is not None:
            projector = QgsRasterProjector()
            projector.setCrs(layer.crs(), target_crs, transform_ctx)
            pipe.insert(2, projector)
            out_crs = target_crs
            out_extent = QgsRectangle(*target_box)

    writer = QgsRasterFileWriter(str(out_path))
    result = writer.writeRaster(
        pipe,
        out_w,
        out_h,
        out_extent,
        out_crs,
        transform_ctx,
    )
    no_ras_error = getattr(getattr(QgsRasterFileWriter, "WriterError", QgsRasterFileWriter), "NoError")
    if result != no_ras_error:
        raise ExportError(f"Could not export raster {layer.name()} to {out_path}")
    return f"reprojected to {out_crs.authid()}" if needs_reproject else "written"


def _gdal_warped_raster(
    source_path: str,
    out_path: Path,
    src_crs,
    target_crs,
    layer_target_bounds,
    view_bounds,
    is_elevation: bool = True,
) -> Optional[str]:
    """Warp a GeoTIFF into `target_crs` (and optionally crop to `view_bounds`)."""
    try:
        from osgeo import gdal
    except ImportError:
        return None
    src = None
    dst = None
    try:
        src = gdal.Open(source_path)
        if src is None or src.RasterCount < 1:
            return None
        band1 = src.GetRasterBand(1)
        is_float = band1.DataType in (gdal.GDT_Float32, gdal.GDT_Float64)
        src_nodata = band1.GetNoDataValue()
        warp_kwargs = {
            "format": "GTiff",
            "dstSRS": target_crs.toWkt(),
            "resampleAlg": gdal.GRA_Bilinear,
            "creationOptions": dem_creation_options(is_float),
        }
        if not (src.GetProjection() or "").strip() and src_crs is not None and src_crs.isValid():
            warp_kwargs["srcSRS"] = src_crs.toWkt()
        if is_elevation:
            warp_kwargs["dstNodata"] = float(src_nodata) if src_nodata is not None else -9999.0
        cropped = False
        if view_bounds is not None and layer_target_bounds is not None:
            span = max(view_bounds[2] - view_bounds[0], view_bounds[3] - view_bounds[1], 0.0)
            margin = max(span * 0.08, 120.0)
            min_x = max(layer_target_bounds[0], view_bounds[0] - margin)
            min_y = max(layer_target_bounds[1], view_bounds[1] - margin)
            max_x = min(layer_target_bounds[2], view_bounds[2] + margin)
            max_y = min(layer_target_bounds[3], view_bounds[3] + margin)
            full_area = max(0.0, (layer_target_bounds[2] - layer_target_bounds[0]) * (layer_target_bounds[3] - layer_target_bounds[1]))
            clip_area = max(0.0, (max_x - min_x) * (max_y - min_y))
            if max_x > min_x and max_y > min_y and full_area > 0.0 and clip_area < full_area * 0.85:
                warp_kwargs["outputBounds"] = (min_x, min_y, max_x, max_y)
                cropped = True
        dst = gdal.Warp(str(out_path), src, **warp_kwargs)
        if dst is None:
            return None
        crs_label = target_crs.authid() or "target CRS"
        if cropped:
            return f"reprojected to {crs_label}, cropped to scene ({dst.RasterXSize}x{dst.RasterYSize} px)"
        return f"reprojected to {crs_label} ({dst.RasterXSize}x{dst.RasterYSize} px)"
    except Exception:  # noqa: BLE001
        return None
    finally:
        dst = None
        src = None


def _gdal_optimized_dem(source_path: str, out_path: Path, view_bounds) -> Optional[str]:
    """Crop/compress with GDAL; returns a note, or None to fall back to a copy."""
    try:
        from osgeo import gdal
    except ImportError:
        return None
    src = None
    dst = None
    try:
        src = gdal.Open(source_path)
        if src is None or src.RasterCount < 1:
            return None
        gt = src.GetGeoTransform()
        width, height = src.RasterXSize, src.RasterYSize
        window = None
        # Only north-up rasters can be cropped by a simple projected window.
        if gt and gt[2] == 0 and gt[4] == 0 and gt[5] < 0:
            dem_bounds = (gt[0], gt[3] + gt[5] * height, gt[0] + gt[1] * width, gt[3])
            window = dem_clip_window(view_bounds, dem_bounds, gt[1], gt[5])
        is_float = src.GetRasterBand(1).DataType in (gdal.GDT_Float32, gdal.GDT_Float64)
        options = {"format": "GTiff", "creationOptions": dem_creation_options(is_float)}
        if window:
            options["projWin"] = [window[0], window[3], window[2], window[1]]
        dst = gdal.Translate(str(out_path), src, **options)
        if dst is None:
            return None
        if window:
            return f"cropped to scene ({dst.RasterXSize}x{dst.RasterYSize} of {width}x{height} px), compressed"
        return "compressed"
    except Exception:  # noqa: BLE001 - any GDAL failure falls back to a plain copy
        return None
    finally:
        dst = None
        src = None


def _georeference(layer_map: dict, crs) -> Optional[dict]:
    """WGS84 control points around the scene centre (for 3D Tiles), or None."""
    try:
        if crs is None or not crs.isValid() or crs.isGeographic():
            return None
        bounds = _viewer_bounds(layer_map, crs)
        if bounds is None:
            return None
        centre = ((bounds[0] + bounds[2]) / 2.0, (bounds[1] + bounds[3]) / 2.0)
        xy = georeference_control_xy(centre)
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        transform = QgsCoordinateTransform(crs, wgs84, QgsProject.instance())
        lonlat = []
        for x, y in xy:
            p = transform.transform(QgsPointXY(x, y))
            lonlat.append((p.x(), p.y()))
        return georeference_record(crs.authid(), xy, lonlat)
    except Exception:  # noqa: BLE001 - georeferencing is optional metadata
        return None


def _valid_scene_box(box: Optional[tuple[float, float, float, float]], crs) -> bool:
    if box is None:
        return False
    if crs is not None and crs.isValid() and crs.isGeographic():
        return 0.0 < (box[2] - box[0]) <= 5.0 and 0.0 < (box[3] - box[1]) <= 5.0
    return is_local_metric_bounds(box)


def _viewer_bounds(layer_map: dict, crs):
    """Viewer scene bounds in `crs`, mirroring `deriveVectorBounds()` in terrain.js.

    Never unions global basemap or regional DEM extents with local vector study
    layers; otherwise XYZ tiles blow the 3D terrain up to planetary coordinates.
    """
    roi_box = _layer_bounds_tuple(layer_map.get("roi"), crs)
    if _valid_scene_box(roi_box, crs):
        return roi_box

    vec_boxes = []
    for key in VECTOR_BOUNDS_KEYS:
        box = _layer_bounds_tuple(layer_map.get(key), crs)
        if _valid_scene_box(box, crs):
            vec_boxes.append(box)
    vec_union = union_bounds(vec_boxes)
    if _valid_scene_box(vec_union, crs):
        return vec_union

    plan_box = _layer_bounds_tuple(layer_map.get("plan_texture"), crs)
    if _valid_scene_box(plan_box, crs):
        return plan_box

    dem_box = _layer_bounds_tuple(layer_map.get("dem"), crs)
    if _valid_scene_box(dem_box, crs):
        return dem_box

    canvas_wgs = layer_map.get("canvas_extent_wgs84")
    if isinstance(canvas_wgs, (list, tuple)) and len(canvas_wgs) == 4 and crs is not None and crs.isValid():
        try:
            wgs_crs = QgsCoordinateReferenceSystem.fromEpsgId(4326)
            rect = QgsRectangle(
                float(canvas_wgs[0]),
                float(canvas_wgs[1]),
                float(canvas_wgs[2]),
                float(canvas_wgs[3]),
            )
            if not _crs_same(wgs_crs, crs):
                rect = QgsCoordinateTransform(wgs_crs, crs, QgsProject.instance()).transformBoundingBox(rect)
            canvas_box = (
                float(rect.xMinimum()),
                float(rect.yMinimum()),
                float(rect.xMaximum()),
                float(rect.yMaximum()),
            )
            if _valid_scene_box(canvas_box, crs):
                return canvas_box
        except Exception:  # noqa: BLE001
            canvas_box = None

    basemap = layer_map.get("basemap")
    if basemap is not None and _local_raster_source(basemap):
        bm_box = _layer_bounds_tuple(basemap, crs)
        if _valid_scene_box(bm_box, crs):
            return bm_box
    return None


def _vector_signature(layer, target_crs):
    """What a GeoJSON export depends on, or None when it cannot be trusted.

    Only file-backed OGR layers without pending edits get a signature; the
    data file and its usual sidecars (shapefile .dbf/.shx/.prj, GeoPackage
    -wal) are fingerprinted by size and mtime.
    """
    try:
        if layer.providerType() != "ogr" or layer.isModified():
            return None
    except AttributeError:
        return None
    path = _local_raster_source(layer)
    main = file_signature(path)
    if main is None:
        return None
    base = os.path.splitext(path)[0]
    sidecars = [file_signature(base + ext) for ext in (".dbf", ".shx", ".prj", ".cpg")]
    sidecars.append(file_signature(path + "-wal"))
    target = target_crs.authid() if target_crs is not None and target_crs.isValid() else ""
    return [
        "vector-v1", layer.source(), main, sidecars, layer.subsetString(),
        layer.crs().authid(), target, layer.featureCount(),
    ]


def _run_map_render_job(settings: QgsMapSettings, timeout_ms: int) -> tuple[Optional[QImage], Optional[str]]:
    """Run QgsMapRendererParallelJob without freezing the QGIS UI or hanging offline."""
    job = QgsMapRendererParallelJob(settings)
    loop = QEventLoop()
    timed_out = [False]
    timer = QTimer()
    timer.setSingleShot(True)

    def _on_timeout() -> None:
        timed_out[0] = True
        with contextlib.suppress(Exception):
            job.cancelWithoutBlocking()
        loop.quit()

    timer.timeout.connect(_on_timeout)
    job.finished.connect(loop.quit)
    job.start()
    timer.start(max(1000, int(timeout_ms)))
    exclude_input = getattr(getattr(QEventLoop, "ProcessEventsFlag", QEventLoop), "ExcludeUserInputEvents")
    loop.exec(exclude_input)
    timer.stop()

    if timed_out[0]:
        deadline = time.monotonic() + 0.5
        while job.isActive() and time.monotonic() < deadline:
            loop.processEvents(exclude_input, 50)
        return None, f"timed out after {timeout_ms / 1000.0:.0f} s"

    img = job.renderedImage()
    if img is None or img.isNull():
        return None, "renderer returned an empty image"
    return img, None


def _qimage_raw_argb(image: QImage) -> bytes:
    fmt = getattr(getattr(QImage, "Format", QImage), "Format_ARGB32_Premultiplied")
    converted = image.convertToFormat(fmt)
    bits = converted.constBits()
    if bits is None:
        return b""
    bits.setsize(converted.sizeInBytes())
    return bytes(bits)


def _is_remote_tile_layer(layer) -> bool:
    try:
        provider = (layer.providerType() or "").lower()
    except AttributeError:
        provider = ""
    if provider in ("wms", "wmts", "xyz", "arcgismapserver", "vectortile"):
        return True
    src = (layer.source() or "").lower()
    return "http://" in src or "https://" in src


def _export_basemap(
    layer_map: dict,
    out_path: Path,
    export_crs=None,
    scene_bounds=None,
    feedback=None,
) -> tuple[Optional[dict], Optional[str]]:
    """Render the selected QGIS basemap over `scene_bounds` in `export_crs`.

    Returns `(metadata_dict, None)` on success or `(None, warning_reason)` when
    the basemap has no local study bounds, times out offline, or renders blank.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    basemap = layer_map.get("basemap")
    if basemap is None:
        return None, None
    if hasattr(basemap, "isValid") and not basemap.isValid():
        return None, "layer is invalid in QGIS"

    destination_crs = export_crs if (export_crs is not None and export_crs.isValid()) else basemap.crs()
    bounds = scene_bounds if _valid_scene_box(scene_bounds, destination_crs) else _viewer_bounds(layer_map, destination_crs)
    if bounds is None:
        return (
            None,
            "no local study bounds found (select an ROI, vector layer, DEM, or zoom the map canvas to a local neighbourhood)",
        )

    rect = QgsRectangle(float(bounds[0]), float(bounds[1]), float(bounds[2]), float(bounds[3]))
    if rect.isEmpty() or rect.width() <= 0.0 or rect.height() <= 0.0:
        return None, "study area extent is empty"

    max_px = max(1024, min(8192, int(layer_map.get("basemap_export_size") or 4096)))
    width, height = basemap_pixel_size(rect.width(), rect.height(), max_px=max_px, min_px=256)

    transform_ctx = QgsProject.instance().transformContext()
    if _is_remote_tile_layer(basemap):
        probe_w, probe_h = basemap_pixel_size(rect.width(), rect.height(), max_px=128, min_px=64)
        probe_settings = QgsMapSettings()
        probe_settings.setLayers([basemap])
        probe_settings.setDestinationCrs(destination_crs)
        probe_settings.setTransformContext(transform_ctx)
        probe_settings.setOutputSize(QSize(probe_w, probe_h))
        probe_settings.setExtent(rect)
        probe_settings.setBackgroundColor(QColor(0, 0, 0, 0))
        probe_img, probe_err = _run_map_render_job(probe_settings, timeout_ms=6000)
        if probe_img is None:
            return None, f"tile server unreachable ({probe_err})"
        if raw_argb_is_transparent(_qimage_raw_argb(probe_img)):
            return None, "tile server returned an empty transparent tile over the study area"

    settings = QgsMapSettings()
    settings.setLayers([basemap])
    settings.setDestinationCrs(destination_crs)
    settings.setTransformContext(transform_ctx)
    settings.setOutputSize(QSize(width, height))
    settings.setExtent(rect)
    settings.setBackgroundColor(QColor(0, 0, 0, 0))

    rendered, err = _run_map_render_job(settings, timeout_ms=25000)
    if rendered is None:
        return None, err or "basemap render failed"

    raw = _qimage_raw_argb(rendered)
    if raw_argb_is_blank(raw):
        return None, "rendered image is blank or uniform (check tile server connectivity or zoom bounds)"

    vis = settings.visibleExtent()
    vis_bounds = (
        {
            "minX": float(vis.xMinimum()),
            "minY": float(vis.yMinimum()),
            "maxX": float(vis.xMaximum()),
            "maxY": float(vis.yMaximum()),
        }
        if not vis.isNull() and vis.width() > 0.0 and vis.height() > 0.0
        else _bounds_dict(bounds)
    )

    tmp_path = out_path.with_name(out_path.stem + ".tmp.png")
    with contextlib.suppress(OSError):
        if tmp_path.exists():
            tmp_path.unlink()
    if not rendered.save(str(tmp_path), "PNG"):
        with contextlib.suppress(OSError):
            if tmp_path.exists():
                tmp_path.unlink()
        raise ExportError(f"Could not save rendered basemap to {out_path}")
    os.replace(tmp_path, out_path)
    return {
        "width": int(rendered.width()),
        "height": int(rendered.height()),
        "bounds": vis_bounds,
    }, None


def _local_raster_source(layer) -> Optional[str]:
    source = layer.source() or ""
    source = source.split("|", 1)[0]
    if source.lower().startswith("file:///"):
        source = source[8:]
    return source if source and os.path.exists(source) else None
