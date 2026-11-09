import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as THREE from '../../web/assets/vendor/three/build/three.module.js';
import {
  TOPOGRAPHY_MODES,
  TOPOGRAPHY_QUICK_PRESETS,
  analyticalHillshade,
  aspectDegreesFromNormal,
  autoContourInterval,
  describeTopographyLegend,
  isDemValueValid,
  isLocalMetricBounds,
  sampleTopographicVertexColor,
  slopeDegreesFromNormalZ
} from '../../web/src/terrain/topography.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const geoSrc = fs.readFileSync(path.resolve(here, '../../web/src/geo.js'), 'utf8');
const signMatch = geoSrc.match(/export\s+const\s+LOCAL_X_SIGN\s*=\s*(-?\d+)/);
const LOCAL_X_SIGN = signMatch ? Number(signMatch[1]) : 0;

test('PlaneGeometry + LOCAL_X_SIGN=-1 maps NE/NW/SE/SW corners consistently to flipY=true canvas UVs', () => {
  assert.equal(LOCAL_X_SIGN, -1);
  const W = 1200;
  const D = 800;
  const centerX = 500000;
  const centerY = 4500000;
  const geo = new THREE.PlaneGeometry(W, D, 1, 1);
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;

  // PlaneGeometry rotated -PI/2 around X: world (localX, localZ) = (pos.x, -pos.y)
  // Projected meters (matching data.js metersToLocal/localToMeters):
  //   localX = (wx - centerX) * LOCAL_X_SIGN, localZ = wy - centerY
  const toCanvasFrac = (wx, wy) => {
    const lx = (wx - centerX) * LOCAL_X_SIGN;
    const lz = wy - centerY;
    return {
      cx: (lx + W * 0.5) / W,
      cy: (lz + D * 0.5) / D
    };
  };

  for (let i = 0; i < pos.count; i++) {
    const v3 = new THREE.Vector3(pos.getX(i), pos.getY(i), 0).applyAxisAngle(new THREE.Vector3(1, 0, 0), -Math.PI / 2);
    const localX = v3.x;
    const localZ = v3.z;
    const wx = centerX + localX * LOCAL_X_SIGN;
    const wy = centerY + localZ;
    const { cx, cy } = toCanvasFrac(wx, wy);
    const u = uv.getX(i);
    const v = uv.getY(i);
    // With WebGL UNPACK_FLIP_Y_WEBGL=true (tex.flipY = true), canvas (cx, cy) samples at UV (u = cx, v = 1 - cy)
    assert.ok(Math.abs(u - cx) < 1e-6, `vertex ${i}: u=${u} != cx=${cx}`);
    assert.ok(Math.abs((1 - v) - cy) < 1e-6, `vertex ${i}: 1-v=${1 - v} != cy=${cy}`);
  }

  // Verify North-up image corners after translate(W, H) + scale(-1, -1):
  // NW=(minX, maxY) -> cx=1, cy=1 -> UV=(1, 0); NE=(maxX, maxY) -> cx=0, cy=1 -> UV=(0, 0);
  // SE=(maxX, minY) -> cx=0, cy=0 -> UV=(0, 1); SW=(minX, minY) -> cx=1, cy=0 -> UV=(1, 1).
  assert.deepEqual(toCanvasFrac(centerX - W / 2, centerY + D / 2), { cx: 1, cy: 1 }); // NW
  assert.deepEqual(toCanvasFrac(centerX + W / 2, centerY + D / 2), { cx: 0, cy: 1 }); // NE
  assert.deepEqual(toCanvasFrac(centerX + W / 2, centerY - D / 2), { cx: 0, cy: 0 }); // SE
  assert.deepEqual(toCanvasFrac(centerX - W / 2, centerY - D / 2), { cx: 1, cy: 0 }); // SW
  geo.dispose();
});

test('isDemValueValid filters float32 nodata sentinels, -9999, NaN, and custom GDAL_NODATA', () => {
  assert.equal(isDemValueValid(0), true);
  assert.equal(isDemValueValid(-415.2), true); // Dead Sea depression
  assert.equal(isDemValueValid(3916.5), true); // Erciyes / high crest
  assert.equal(isDemValueValid(Number.NaN), false);
  assert.equal(isDemValueValid(Number.POSITIVE_INFINITY), false);
  assert.equal(isDemValueValid(-3.4028234663852886e+38), false);
  assert.equal(isDemValueValid(-9999), false);
  assert.equal(isDemValueValid(-32768), false);
  assert.equal(isDemValueValid(-999.0, -999), false);
  assert.equal(isDemValueValid(-999.0002, '-999'), false);
  assert.equal(isDemValueValid(42.5, -9999), true);
});

test('isLocalMetricBounds rejects global XYZ WebMercator extents and accepts local scenes', () => {
  assert.equal(
    isLocalMetricBounds({ minX: -20037508.34, maxX: 20037508.34, minY: -20037508.34, maxY: 20037508.34 }),
    false
  );
  assert.equal(isLocalMetricBounds({ minX: 10, maxX: 10, minY: 0, maxY: 50 }), false);
  assert.equal(isLocalMetricBounds(null), false);
  assert.equal(
    isLocalMetricBounds({ minX: 499400, maxX: 500900, minY: 4499300, maxY: 4500800 }),
    true
  );
});

test('slope, aspect, hillshade, and contour interval helpers match physical cartographic orientation', () => {
  assert.ok(Math.abs(slopeDegreesFromNormalZ(1) - 0) < 1e-6);
  assert.ok(Math.abs(slopeDegreesFromNormalZ(Math.cos(Math.PI / 6)) - 30) < 1e-4);
  assert.ok(Math.abs(slopeDegreesFromNormalZ(0) - 90) < 1e-6);

  // Build real tilted PlaneGeometry surfaces using buildTerrain's exact localToMeters(lx, -ly)
  const normalForHeightFn = (fnWxWy) => {
    const g = new THREE.PlaneGeometry(100, 100, 2, 2);
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const lx = p.getX(i);
      const ly = p.getY(i);
      const wx = lx * LOCAL_X_SIGN;
      const wy = -ly;
      p.setZ(i, fnWxWy(wx, wy));
    }
    g.computeVertexNormals();
    const n = g.attributes.normal;
    const centerIdx = 4;
    const out = [n.getX(centerIdx), n.getY(centerIdx), n.getZ(centerIdx)];
    g.dispose();
    return out;
  };

  // Flat ground -> -1
  assert.equal(aspectDegreesFromNormal(0, 0, -1), -1);
  // Higher in South (-wy), lower in North (+wy) -> faces North (0 deg)
  const nNorth = normalForHeightFn((_wx, wy) => -0.35 * wy);
  assert.ok(Math.abs(aspectDegreesFromNormal(nNorth[0], nNorth[1], -1) - 0) < 1e-4);
  // Higher in West (-wx), lower in East (+wx) -> faces East (90 deg)
  const nEast = normalForHeightFn((wx, _wy) => -0.35 * wx);
  assert.ok(Math.abs(aspectDegreesFromNormal(nEast[0], nEast[1], -1) - 90) < 1e-4);
  // Higher in North (+wy), lower in South (-wy) -> faces South (180 deg)
  const nSouth = normalForHeightFn((_wx, wy) => 0.35 * wy);
  assert.ok(Math.abs(aspectDegreesFromNormal(nSouth[0], nSouth[1], -1) - 180) < 1e-4);
  // Higher in East (+wx), lower in West (-wx) -> faces West (270 deg)
  const nWest = normalForHeightFn((wx, _wy) => 0.35 * wx);
  assert.ok(Math.abs(aspectDegreesFromNormal(nWest[0], nWest[1], -1) - 270) < 1e-4);

  // NW-facing slope (higher in SE: +wx, -wy) receives more NW sun than SE-facing slope
  const nNW = normalForHeightFn((wx, wy) => 0.30 * wx - 0.30 * wy);
  const nSE = normalForHeightFn((wx, wy) => -0.30 * wx + 0.30 * wy);
  const nwShade = analyticalHillshade(nNW[0], nNW[1], nNW[2], -1);
  const seShade = analyticalHillshade(nSE[0], nSE[1], nSE[2], -1);
  assert.ok(nwShade > seShade + 0.25, `expected NW shade (${nwShade}) > SE shade (${seShade})`);

  assert.deepEqual(autoContourInterval(8), { minor: 1, major: 5 });
  assert.deepEqual(autoContourInterval(95), { minor: 5, major: 25 });
  assert.deepEqual(autoContourInterval(1100), { minor: 50, major: 250 });
});

test('sampleTopographicVertexColor & describeTopographyLegend cover all topographic relief modes', () => {
  assert.equal(TOPOGRAPHY_MODES.length, 10);
  assert.ok(TOPOGRAPHY_QUICK_PRESETS.length >= 7);

  for (const mode of TOPOGRAPHY_MODES) {
    if (mode === 'Texture') continue;
    const low = sampleTopographicVertexColor({
      mode, z: 22, zMin: 20, zMax: 140, nx: 0, ny: 0.08, nz: 0.9968, localXSign: -1
    });
    const high = sampleTopographicVertexColor({
      mode, z: 138, zMin: 20, zMax: 140, nx: -0.35, ny: 0.25, nz: 0.9028, localXSign: -1
    });
    for (const c of [...low, ...high]) {
      assert.ok(Number.isFinite(c) && c >= 0 && c <= 1, `${mode} channel out of [0,1]: ${c}`);
    }
    const diff = Math.hypot(high[0] - low[0], high[1] - low[1], high[2] - low[2]);
    assert.ok(diff > 0.03, `${mode} should vary across relief/slope (diff=${diff})`);

    const legend = describeTopographyLegend(mode, 20, 140, 'Auto');
    assert.ok(legend && legend.title.length > 0, `missing legend for ${mode}`);
  }

  assert.equal(describeTopographyLegend('Texture', 20, 140, 'Auto'), null);
  const drapedContours = describeTopographyLegend('Texture', 20, 140, 'Always on');
  assert.ok(drapedContours && drapedContours.contourNote.includes('5 m minor'));
});
