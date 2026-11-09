"""Unit tests for export_utils (pure Python, no QGIS).

    python -m unittest tests.test_export_utils   # from the plugin folder
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location("export_utils", Path(__file__).resolve().parents[1] / "export_utils.py")
eu = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(eu)


class DemClipWindowTest(unittest.TestCase):
    DEM = (0.0, 0.0, 10000.0, 10000.0)  # 10 km square, 5 m pixels

    def test_no_view_keeps_whole_dem(self):
        self.assertIsNone(eu.dem_clip_window(None, self.DEM, 5, -5))

    def test_small_view_is_cropped_with_margin_and_snapped(self):
        w = eu.dem_clip_window((4000.0, 4000.0, 5000.0, 5000.0), self.DEM, 5, -5)
        self.assertIsNotNone(w)
        margin = 5 * eu.DEM_MARGIN_PX + 1000 * eu.DEM_MARGIN_FRACTION  # 180 m
        self.assertLessEqual(w[0], 4000 - margin)
        self.assertGreaterEqual(w[2], 5000 + margin)
        for v in w:
            self.assertAlmostEqual(v / 5, round(v / 5))  # on the pixel grid

    def test_window_contains_viewer_read_window(self):
        # The viewer reads bounds +/- 20 px; the crop must cover that.
        view = (1234.5, 2345.6, 3456.7, 4567.8)
        w = eu.dem_clip_window(view, self.DEM, 5, -5)
        self.assertLessEqual(w[0], view[0] - 20 * 5)
        self.assertLessEqual(w[1], view[1] - 20 * 5)
        self.assertGreaterEqual(w[2], view[2] + 20 * 5)
        self.assertGreaterEqual(w[3], view[3] + 20 * 5)

    def test_view_covering_most_of_dem_keeps_it(self):
        self.assertIsNone(eu.dem_clip_window((100.0, 100.0, 9900.0, 9900.0), self.DEM, 5, -5))

    def test_view_outside_dem_keeps_it(self):
        self.assertIsNone(eu.dem_clip_window((20000.0, 20000.0, 21000.0, 21000.0), self.DEM, 5, -5))

    def test_window_is_clamped_to_dem(self):
        w = eu.dem_clip_window((-500.0, -500.0, 1000.0, 1000.0), self.DEM, 5, -5)
        self.assertEqual((w[0], w[1]), (0.0, 0.0))


class MiscTest(unittest.TestCase):
    def test_union_bounds_skips_invalid(self):
        self.assertEqual(eu.union_bounds([None, (0, 0, 1, 1), (2, -1, 3, 0.5), (5, 5, 4, 4)]), (0, -1, 3, 1))
        self.assertIsNone(eu.union_bounds([None]))

    def test_creation_options(self):
        self.assertIn("PREDICTOR=3", eu.dem_creation_options(True))
        self.assertIn("PREDICTOR=2", eu.dem_creation_options(False))

    def test_precision(self):
        self.assertEqual(eu.coordinate_precision(False), 3)
        self.assertEqual(eu.coordinate_precision(True), 7)

    def test_cache_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "a.geojson"
            out.write_text("{}")
            cache = eu.ExportCache(Path(d))
            self.assertFalse(cache.is_fresh(out, ["sig"]))
            cache.record(out, ["sig"])
            cache.save()
            cache2 = eu.ExportCache(Path(d))
            self.assertTrue(cache2.is_fresh(out, ["sig"]))
            self.assertFalse(cache2.is_fresh(out, ["other"]))
            self.assertFalse(cache2.is_fresh(out, None))
            out.unlink()
            self.assertFalse(cache2.is_fresh(out, ["sig"]))


class GeoreferenceTests(unittest.TestCase):
    def test_control_points(self):
        self.assertEqual(eu.georeference_control_xy((500.0, 200.0)), [(500.0, 200.0), (1500.0, 200.0), (500.0, 1200.0)])

    def test_record(self):
        xy = eu.georeference_control_xy((475000.0, 4420000.0))
        lonlat = [(32.7, 39.92), (32.7117, 39.9201), (32.7001, 39.929)]
        rec = eu.georeference_record("EPSG:32636", xy, lonlat)
        self.assertEqual(rec["crs"], "EPSG:32636")
        self.assertEqual(len(rec["controlPoints"]), 3)
        self.assertEqual(rec["controlPoints"][1]["xy"], [476000.0, 4420000.0])

    def test_rejects_bad_points(self):
        xy = eu.georeference_control_xy((0.0, 0.0))
        self.assertIsNone(eu.georeference_record("X", xy, [(0, 0), (0, 0)]))
        self.assertIsNone(eu.georeference_record("X", xy, [(0, 0), (200, 0), (0, 1)]))
        self.assertIsNone(eu.georeference_record("X", [(0, 0), (1, 1), (2, 2)], [(0, 0), (1, 0), (0, 1)]))
        self.assertIsNone(eu.georeference_record("X", xy, [(0, 0), (float("nan"), 0), (0, 1)]))


class StaticHostingTests(unittest.TestCase):
    def test_files(self):
        files = eu.static_hosting_files()
        self.assertEqual(set(files), {"index.html", ".nojekyll", ".gitlab-ci.yml"})
        self.assertIn('location.replace("src/?portable=1" + location.hash)', files["index.html"])
        self.assertIn("public", files[".gitlab-ci.yml"])
        self.assertTrue(any("GitHub Pages" in line for line in eu.PUBLISHING_README))


class BasemapAndBoundsSafetyTests(unittest.TestCase):
    def test_is_local_metric_bounds_rejects_global_xyz_extents(self):
        web_mercator_world = (-20037508.34, -20037508.34, 20037508.34, 20037508.34)
        self.assertFalse(eu.is_local_metric_bounds(web_mercator_world))
        self.assertFalse(eu.is_local_metric_bounds(None))
        self.assertFalse(eu.is_local_metric_bounds((100.0, 100.0, 100.0, 200.0)))
        self.assertFalse(eu.is_local_metric_bounds((0.0, 0.0, float("nan"), 500.0)))
        self.assertTrue(eu.is_local_metric_bounds((499500.0, 4499500.0, 501200.0, 4501100.0)))

    def test_utm_epsg_for_lonlat(self):
        # Istanbul (~28.97E, 41.01N) -> UTM Zone 35N (EPSG:32635)
        self.assertEqual(eu.utm_epsg_for_lonlat(28.9784, 41.0082), 32635)
        # Ankara (~32.85E, 39.92N) -> UTM Zone 36N (EPSG:32636)
        self.assertEqual(eu.utm_epsg_for_lonlat(32.8597, 39.9334), 32636)
        # Southern hemisphere (Sydney ~151.21E, -33.87S) -> UTM Zone 56S (EPSG:32756)
        self.assertEqual(eu.utm_epsg_for_lonlat(151.2093, -33.8688), 32756)
        # Out-of-range / polar / NaN rejected
        self.assertIsNone(eu.utm_epsg_for_lonlat(200.0, 40.0))
        self.assertIsNone(eu.utm_epsg_for_lonlat(29.0, 89.0))
        self.assertIsNone(eu.utm_epsg_for_lonlat(float("nan"), 41.0))

    def test_basemap_pixel_size_preserves_aspect_ratio(self):
        self.assertEqual(eu.basemap_pixel_size(2000.0, 1000.0, max_px=4096), (4096, 2048))
        self.assertEqual(eu.basemap_pixel_size(800.0, 1600.0, max_px=2048), (1024, 2048))
        self.assertEqual(eu.basemap_pixel_size(0.0, 1000.0, max_px=2048), (2048, 2048))

    def test_raw_argb_blank_and_transparent_detection(self):
        self.assertTrue(eu.raw_argb_is_transparent(b"\x00" * 64))
        self.assertTrue(eu.raw_argb_is_blank(b"\x00" * 64))
        # Solid white tile canvas (all pixels identical) -> blank
        self.assertFalse(eu.raw_argb_is_transparent(b"\xff\xff\xff\xff" * 16))
        self.assertTrue(eu.raw_argb_is_blank(b"\xff\xff\xff\xff" * 16))
        # Two distinct opaque pixels -> valid rendered basemap
        varied = b"\x40\x80\x50\xff" * 8 + b"\x90\xa0\x70\xff" * 8
        self.assertFalse(eu.raw_argb_is_transparent(varied))
        self.assertFalse(eu.raw_argb_is_blank(varied))


if __name__ == "__main__":
    unittest.main()
