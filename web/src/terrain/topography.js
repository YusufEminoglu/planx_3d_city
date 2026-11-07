// @ts-check
// Cartographic terrain relief coloring, slope/aspect/hillshade analysis,
// contour interval selection, and HUD legend metadata. Pure math (no DOM) so
// every ramp and orientation rule is directly unit-tested in Node.

export const TOPOGRAPHY_MODES = [
  'Texture',
  'Natural Hypsometric',
  'Mediterranean Relief',
  'Anatolian Steppe',
  'Alpine Relief',
  'Topographic Contours',
  'Elevation tint',
  'Slope tint',
  'Aspect',
  'Hillshade'
];

export const TOPO_CONTOUR_OPTIONS = ['Auto', 'Always on', 'Off'];

/** @type {Record<string, string>} */
export const TOPOGRAPHY_MODE_LABELS = {
  'Texture': 'Texture (Basemap / Siteplan / Surface)',
  'Natural Hypsometric': 'Natural Hypsometric Relief',
  'Mediterranean Relief': 'Mediterranean Coastal Relief',
  'Anatolian Steppe': 'Anatolian Plateau Relief',
  'Alpine Relief': 'Alpine Valley-to-Crest Relief',
  'Topographic Contours': 'Topographic Sheet + Contours',
  'Elevation tint': 'Elevation Tint (Hypsometric)',
  'Slope tint': 'Slope Steepness (Degrees)',
  'Aspect': 'Aspect Compass (8-Way)',
  'Hillshade': 'Analytical Multi-Sun Hillshade'
};

export const TOPOGRAPHY_QUICK_PRESETS = [
  { id: 'basemap', label: 'Basemap / Surface', mode: 'Texture', contours: 'Off' },
  { id: 'natural', label: 'Natural Relief', mode: 'Natural Hypsometric', contours: 'Auto' },
  { id: 'mediterranean', label: 'Mediterranean', mode: 'Mediterranean Relief', contours: 'Auto' },
  { id: 'anatolian', label: 'Anatolian', mode: 'Anatolian Steppe', contours: 'Auto' },
  { id: 'alpine', label: 'Alpine', mode: 'Alpine Relief', contours: 'Auto' },
  { id: 'contours', label: 'Topo Contours', mode: 'Topographic Contours', contours: 'Always on' },
  { id: 'slope', label: 'Slope (°)', mode: 'Slope tint', contours: 'Auto' },
  { id: 'hillshade', label: 'Hillshade', mode: 'Hillshade', contours: 'Auto' }
];

/** @typedef {[number, [number, number, number]]} ColorStop */

/** @type {Record<string, ColorStop[]>} */
const HYPSOMETRIC_RAMPS = {
  'Natural Hypsometric': [
    [0.00, [0.43, 0.64, 0.47]], // alluvial valley green
    [0.18, [0.56, 0.73, 0.50]], // lower meadow terrace
    [0.36, [0.74, 0.80, 0.55]], // warm foothill grass
    [0.54, [0.87, 0.80, 0.58]], // limestone bench ochre
    [0.72, [0.80, 0.67, 0.50]], // upland warm tan
    [0.88, [0.69, 0.58, 0.50]], // sub-alpine rocky shoulder
    [1.00, [0.90, 0.89, 0.87]]  // high limestone crest
  ],
  'Mediterranean Relief': [
    [0.00, [0.46, 0.67, 0.53]], // coastal plain & citrus terrace
    [0.20, [0.61, 0.73, 0.49]], // olive grove slope
    [0.42, [0.78, 0.78, 0.54]], // garrigue / maquis scrub
    [0.64, [0.85, 0.72, 0.54]], // warm terracotta / karst slope
    [0.84, [0.78, 0.68, 0.62]], // pale karst limestone
    [1.00, [0.92, 0.90, 0.86]]  // sun-bleached summit ridge
  ],
  'Anatolian Steppe': [
    [0.00, [0.58, 0.69, 0.49]], // irrigated valley corridor
    [0.22, [0.75, 0.76, 0.53]], // steppe grassland
    [0.46, [0.86, 0.77, 0.55]], // dry wheat plateau
    [0.68, [0.81, 0.65, 0.47]], // ochre marl hills
    [0.86, [0.68, 0.53, 0.43]], // basalt / andesite upland
    [1.00, [0.86, 0.83, 0.79]]  // high plateau crest
  ],
  'Alpine Relief': [
    [0.00, [0.33, 0.56, 0.38]], // lush valley floor
    [0.22, [0.46, 0.67, 0.44]], // montane forest belt
    [0.45, [0.66, 0.74, 0.52]], // alpine pasture
    [0.66, [0.72, 0.66, 0.56]], // scree & talus slope
    [0.84, [0.62, 0.60, 0.60]], // granite ridge
    [1.00, [0.95, 0.96, 0.98]]  // snow / firn crest
  ],
  'Topographic Contours': [
    [0.00, [0.89, 0.92, 0.85]], // low valley tint on topo sheet
    [0.35, [0.94, 0.93, 0.86]], // warm cartographic paper
    [0.70, [0.93, 0.89, 0.81]], // gentle upland buff
    [1.00, [0.89, 0.84, 0.77]]  // summit buff
  ],
  'Elevation tint': [
    [0.00, [0.22, 0.55, 0.52]], // low elevation teal-green
    [0.25, [0.46, 0.73, 0.47]], // low-mid green
    [0.50, [0.86, 0.82, 0.49]], // mid yellow-ochre
    [0.75, [0.82, 0.56, 0.38]], // upper-mid terracotta
    [1.00, [0.91, 0.88, 0.86]]  // peak pale stone
  ]
};

/** @type {ColorStop[]} */
const SLOPE_DEG_RAMP = [
  [0.0, [0.34, 0.69, 0.45]],  // 0 deg: flat buildable (< 3 deg)
  [5.0, [0.58, 0.78, 0.43]],  // 5 deg: gentle walk/road grade
  [12.0, [0.90, 0.82, 0.36]], // 12 deg: moderate slope
  [22.0, [0.92, 0.56, 0.25]], // 22 deg: steep earthwork threshold
  [35.0, [0.82, 0.27, 0.22]], // 35 deg: scarp / retaining wall needed
  [50.0, [0.48, 0.16, 0.28]]  // 50+ deg: cliff face
];

/** @type {[number, number, number][]} */
const ASPECT_OCTANT_COLORS = [
  [0.28, 0.54, 0.84], // N  (cool sky blue)
  [0.30, 0.70, 0.74], // NE (teal)
  [0.48, 0.76, 0.45], // E  (morning green)
  [0.86, 0.80, 0.36], // SE (warm yellow)
  [0.90, 0.47, 0.28], // S  (solar orange-red)
  [0.82, 0.38, 0.48], // SW (warm rose)
  [0.59, 0.43, 0.74], // W  (violet)
  [0.37, 0.46, 0.80]  // NW (indigo)
];

/**
 * @param {number} v
 * @param {number} lo
 * @param {number} hi
 */
function clamp(v, lo, hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

/**
 * @param {ColorStop[]} stops
 * @param {number} value
 * @returns {[number, number, number]}
 */
function sampleRamp(stops, value) {
  if (!stops.length) return [0.8, 0.8, 0.8];
  if (value <= stops[0][0]) return [...stops[0][1]];
  const last = stops[stops.length - 1];
  if (value >= last[0]) return [...last[1]];
  for (let i = 0; i < stops.length - 1; i++) {
    const [t0, c0] = stops[i];
    const [t1, c1] = stops[i + 1];
    if (value <= t1) {
      const f = clamp((value - t0) / Math.max(1e-6, t1 - t0), 0, 1);
      return [
        c0[0] + (c1[0] - c0[0]) * f,
        c0[1] + (c1[1] - c0[1]) * f,
        c0[2] + (c1[2] - c0[2]) * f
      ];
    }
  }
  return [...last[1]];
}

/**
 * Validate a DEM sample, catching NaN, float32 +-3.4e38 nodata sentinels,
 * -9999 / -32768 nodata conventions, and GeoTIFF GDAL_NODATA with float tolerance.
 *
 * @param {number} v
 * @param {number | string | null | undefined} noData
 * @returns {boolean}
 */
export function isDemValueValid(v, noData = null) {
  const num = Number(v);
  if (!Number.isFinite(num)) return false;
  if (Math.abs(num) > 1e20) return false;
  if (num <= -9000 || num >= 100000) return false;
  if (noData !== null && noData !== undefined && noData !== '') {
    const nd = Number(noData);
    if (Number.isFinite(nd)) {
      const tol = Math.max(1e-3, Math.abs(nd) * 1e-5);
      if (Math.abs(num - nd) <= tol) return false;
    }
  }
  return true;
}

/**
 * Reject empty, non-finite, or planetary XYZ tile extents (> 250 km) from
 * sizing or misaligning a neighbourhood 3D terrain mesh.
 *
 * @param {{minX?: number, maxX?: number, minY?: number, maxY?: number} | null | undefined} bounds
 * @param {number} [maxSpanM=250000]
 * @returns {boolean}
 */
export function isLocalMetricBounds(bounds, maxSpanM = 250000) {
  if (!bounds || typeof bounds !== 'object') return false;
  const minX = Number(bounds.minX);
  const maxX = Number(bounds.maxX);
  const minY = Number(bounds.minY);
  const maxY = Number(bounds.maxY);
  if (![minX, maxX, minY, maxY].every(Number.isFinite)) return false;
  const w = maxX - minX;
  const h = maxY - minY;
  return w > 0 && h > 0 && w <= maxSpanM && h <= maxSpanM;
}

/**
 * Convert PlaneGeometry vertex normal Z component into slope steepness in degrees.
 *
 * @param {number} nz
 * @returns {number}
 */
export function slopeDegreesFromNormalZ(nz) {
  const clamped = clamp(Math.abs(Number(nz) || 0), 0, 1);
  return Math.acos(clamped) * (180 / Math.PI);
}

/**
 * Compute compass aspect azimuth in degrees [0, 360) clockwise from North
 * (0 = N, 90 = E, 180 = S, 270 = W), or -1 on nearly flat ground (< 1.5 deg).
 *
 * In PlaneGeometry before -PI/2 X rotation:
 * - -Y corresponds to +North (localZ = -ly, wy = centerY + localZ)
 * - +X corresponds to -East when LOCAL_X_SIGN = -1 (wx = centerX - lx)
 *
 * @param {number} nx
 * @param {number} ny
 * @param {number} [localXSign=-1]
 * @returns {number}
 */
export function aspectDegreesFromNormal(nx, ny, localXSign = -1) {
  const east = (localXSign < 0 ? -1 : 1) * (Number(nx) || 0);
  const north = -(Number(ny) || 0);
  const horiz = Math.hypot(east, north);
  if (horiz < 0.026) return -1; // < ~1.5 deg slope -> flat
  const deg = (Math.atan2(east, north) * (180 / Math.PI) + 360) % 360;
  return deg === 360 ? 0 : deg;
}

/**
 * Pick cartographic minor and index contour intervals (in meters) for an elevation span.
 *
 * @param {number} elevSpanMeters
 * @returns {{ minor: number, major: number }}
 */
export function autoContourInterval(elevSpanMeters) {
  const span = Math.max(0, Number(elevSpanMeters) || 0);
  let minor = 5;
  if (span <= 12) minor = 1;
  else if (span <= 30) minor = 2;
  else if (span <= 120) minor = 5;
  else if (span <= 280) minor = 10;
  else if (span <= 650) minor = 20;
  else if (span <= 1500) minor = 50;
  else minor = 100;
  return { minor, major: minor * 5 };
}

/**
 * Compute analytical multi-directional hillshade in [0, 1] with NW primary sun
 * (azimuth 315 deg, altitude 45 deg) and soft NE fill so ridges read clearly
 * from every viewing angle.
 *
 * @param {number} nx
 * @param {number} ny
 * @param {number} nz
 * @param {number} [localXSign=-1]
 * @returns {number}
 */
export function analyticalHillshade(nx, ny, nz, localXSign = -1) {
  const east = (localXSign < 0 ? -1 : 1) * (Number(nx) || 0);
  const north = -(Number(ny) || 0);
  const up = clamp(Number(nz) || 1, -1, 1);
  // Primary sun: 315 deg (NW), 45 deg altitude -> (-0.5, +0.5, 0.7071)
  const main = Math.max(0, east * -0.5 + north * 0.5 + up * 0.70710678);
  // Secondary sky fill: 60 deg (ENE), 55 deg altitude -> (+0.4967, +0.2868, 0.8192)
  const fill = Math.max(0, east * 0.4967 + north * 0.2868 + up * 0.8192);
  return clamp(0.18 + 0.64 * main + 0.24 * fill, 0.08, 1.0);
}

/**
 * Compute linear RGB [0..1] vertex color for any topographic or terrain analysis mode.
 *
 * @param {{
 *   mode: string,
 *   z: number,
 *   zMin: number,
 *   zMax: number,
 *   nx: number,
 *   ny: number,
 *   nz: number,
 *   localXSign?: number
 * }} params
 * @returns {[number, number, number]}
 */
export function sampleTopographicVertexColor({
  mode,
  z,
  zMin,
  zMax,
  nx,
  ny,
  nz,
  localXSign = -1
}) {
  const span = Math.max(1e-3, (Number(zMax) || 0) - (Number(zMin) || 0));
  const tElev = clamp(((Number(z) || 0) - (Number(zMin) || 0)) / span, 0, 1);
  const slopeDeg = slopeDegreesFromNormalZ(nz);
  const shade = analyticalHillshade(nx, ny, nz, localXSign);

  if (mode === 'Hillshade') {
    const warm = clamp(0.14 + shade * 0.84, 0.08, 0.98);
    return [warm * 1.01, warm * 1.0, warm * 0.97];
  }

  if (mode === 'Slope tint') {
    const base = sampleRamp(SLOPE_DEG_RAMP, slopeDeg);
    const relief = 0.74 + 0.30 * shade;
    return [
      clamp(base[0] * relief, 0, 1),
      clamp(base[1] * relief, 0, 1),
      clamp(base[2] * relief, 0, 1)
    ];
  }

  if (mode === 'Aspect') {
    const az = aspectDegreesFromNormal(nx, ny, localXSign);
    if (az < 0) {
      const neutral = 0.74 + 0.12 * shade;
      return [neutral * 0.95, neutral * 0.96, neutral * 0.94];
    }
    const pos = (az / 45) % 8;
    const i0 = Math.floor(pos) % 8;
    const i1 = (i0 + 1) % 8;
    const f = pos - Math.floor(pos);
    const c0 = ASPECT_OCTANT_COLORS[i0];
    const c1 = ASPECT_OCTANT_COLORS[i1];
    const steepWeight = clamp((slopeDeg - 1.5) / 8.0, 0.25, 1.0);
    const neutral = 0.78;
    const r = (c0[0] + (c1[0] - c0[0]) * f) * steepWeight + neutral * (1 - steepWeight);
    const g = (c0[1] + (c1[1] - c0[1]) * f) * steepWeight + neutral * (1 - steepWeight);
    const b = (c0[2] + (c1[2] - c0[2]) * f) * steepWeight + neutral * (1 - steepWeight);
    const mod = 0.80 + 0.24 * shade;
    return [clamp(r * mod, 0, 1), clamp(g * mod, 0, 1), clamp(b * mod, 0, 1)];
  }

  const ramp = HYPSOMETRIC_RAMPS[mode] || HYPSOMETRIC_RAMPS['Natural Hypsometric'];
  let [r, g, b] = sampleRamp(ramp, tElev);

  // Blend exposed limestone / scree rock tone onto steep scarps (> 20 deg)
  if (mode !== 'Topographic Contours' && slopeDeg > 20) {
    const rockBlend = clamp((slopeDeg - 20) / 28, 0, 0.68);
    const rockR = 0.65;
    const rockG = 0.62;
    const rockB = 0.59;
    r = r * (1 - rockBlend) + rockR * rockBlend;
    g = g * (1 - rockBlend) + rockG * rockBlend;
    b = b * (1 - rockBlend) + rockB * rockBlend;
  }

  // Cartographic relief shading keeps ridges crisp even under soft midday ambient light
  const shadeStrength = mode === 'Topographic Contours' ? 0.28 : 0.42;
  const shadeFactor = (1 - shadeStrength * 0.65) + shadeStrength * shade;
  return [
    clamp(r * shadeFactor, 0, 1),
    clamp(g * shadeFactor, 0, 1),
    clamp(b * shadeFactor, 0, 1)
  ];
}

/**
 * @param {[number, number, number]} rgb
 * @returns {string}
 */
function rgbToCss(rgb) {
  const r = Math.round(clamp(rgb[0], 0, 1) * 255);
  const g = Math.round(clamp(rgb[1], 0, 1) * 255);
  const b = Math.round(clamp(rgb[2], 0, 1) * 255);
  return `rgb(${r}, ${g}, ${b})`;
}

/**
 * Return structured legend metadata for the viewer HUD, or null when in plain
 * 'Texture' mode with contours disabled.
 *
 * @param {string} mode
 * @param {number} zMin
 * @param {number} zMax
 * @param {string} [contourMode='Auto']
 */
export function describeTopographyLegend(mode, zMin, zMax, contourMode = 'Auto') {
  const lo = Number.isFinite(zMin) ? zMin : 0;
  const hi = Number.isFinite(zMax) ? zMax : lo;
  const span = Math.max(0, hi - lo);
  const intervals = autoContourInterval(span);
  const contoursActive =
    span >= 0.5 &&
    (contourMode === 'Always on' ||
      (contourMode !== 'Off' && mode !== 'Texture' && mode !== 'Aspect'));

  if (mode === 'Texture' && !contoursActive) return null;

  const contourNote = contoursActive
    ? `Contours: ${intervals.minor} m minor · ${intervals.major} m index`
    : '';

  if (mode === 'Texture') {
    return {
      title: 'Topographic Contours',
      gradientCss: '',
      minLabel: `${lo.toFixed(0)} m`,
      midLabel: `${((lo + hi) * 0.5).toFixed(0)} m`,
      maxLabel: `${hi.toFixed(0)} m`,
      swatches: [],
      contourNote
    };
  }

  if (mode === 'Slope tint') {
    const stops = SLOPE_DEG_RAMP.map(([deg, c]) => `${rgbToCss(c)} ${Math.round((deg / 50) * 100)}%`);
    return {
      title: 'Slope Steepness',
      gradientCss: `linear-gradient(90deg, ${stops.join(', ')})`,
      minLabel: '0° flat',
      midLabel: '22° steep',
      maxLabel: '45°+ cliff',
      swatches: [],
      contourNote
    };
  }

  if (mode === 'Aspect') {
    const labels = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
    return {
      title: 'Slope Aspect',
      gradientCss: '',
      minLabel: '',
      midLabel: '',
      maxLabel: '',
      swatches: labels.map((lbl, idx) => ({
        label: lbl,
        color: rgbToCss(ASPECT_OCTANT_COLORS[idx])
      })),
      contourNote
    };
  }

  if (mode === 'Hillshade') {
    return {
      title: 'Analytical Hillshade (NW 315°)',
      gradientCss: 'linear-gradient(90deg, rgb(42,42,40) 0%, rgb(148,147,142) 55%, rgb(246,244,238) 100%)',
      minLabel: 'Shadow',
      midLabel: `${lo.toFixed(0)}–${hi.toFixed(0)} m`,
      maxLabel: 'Sunlit crest',
      swatches: [],
      contourNote
    };
  }

  const ramp = HYPSOMETRIC_RAMPS[mode] || HYPSOMETRIC_RAMPS['Natural Hypsometric'];
  const cssStops = ramp.map(([t, c]) => `${rgbToCss(c)} ${Math.round(t * 100)}%`);
  return {
    title: TOPOGRAPHY_MODE_LABELS[mode] || mode,
    gradientCss: `linear-gradient(90deg, ${cssStops.join(', ')})`,
    minLabel: `${lo.toFixed(1)} m`,
    midLabel: `${((lo + hi) * 0.5).toFixed(1)} m`,
    maxLabel: `${hi.toFixed(1)} m`,
    swatches: [],
    contourNote
  };
}
