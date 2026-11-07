// Dock controls mirror the settings: select options and current values.
import { ROOF_SHAPE_OPTIONS, BUILDING_MODE_OPTIONS, textureSets, assetThemePresets, TREE_VARIANT_CATALOG, roofTextureLabel } from '../catalog.js';
import { uniqueAssetVariants, settings, blockCategoryStylesActive } from '../core/settings.js';
import { FACADE_MODE_OPTIONS } from '../facade_dynamic.js';
import {
  TOPOGRAPHY_MODES,
  TOPOGRAPHY_MODE_LABELS,
  TOPO_CONTOUR_OPTIONS,
  TOPOGRAPHY_QUICK_PRESETS
} from '../terrain/topography.js';

export function updateBlockStyleModeUi() {
  const categoryMode = blockCategoryStylesActive();
  document.querySelectorAll('[data-setting="islandColor"], [data-setting="islandTexture"]').forEach((control) => {
    control.disabled = categoryMode;
    control.closest('label')?.classList.toggle('control-disabled', categoryMode);
    control.title = categoryMode ? 'Block Categories active' : '';
  });
}

export function populateTopographyPresetChips() {
  document.querySelectorAll('[data-topo-presets]').forEach((bar) => {
    bar.replaceChildren();
    for (const preset of TOPOGRAPHY_QUICK_PRESETS) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'topo-preset-chip';
      btn.dataset.topoPreset = preset.id;
      btn.dataset.topoMode = preset.mode;
      btn.dataset.topoContours = preset.contours;
      btn.textContent = preset.label;
      btn.title = TOPOGRAPHY_MODE_LABELS[preset.mode] || preset.mode;
      bar.appendChild(btn);
    }
  });
}

export function populateDockSelects() {
  const selectOptions = {
    islandTexture: Object.keys(textureSets.island),
    roofShape: ROOF_SHAPE_OPTIONS,
    roofTexture: Object.keys(textureSets.roof),
    pavementStyle: Object.keys(textureSets.pavement),
    terrainAnalysisMode: TOPOGRAPHY_MODES,
    topoContours: TOPO_CONTOUR_OPTIONS,
    buildingMode: BUILDING_MODE_OPTIONS,
    facadeMode: FACADE_MODE_OPTIONS,
    hardscapeStyle: Object.keys(textureSets.hardscape),
    roadStyle: Object.keys(textureSets.road),
    roadColorMode: ['Default', 'Amenity distance', 'Access / traffic'],
    assetTheme: Object.keys(assetThemePresets),
    treeRenderMode: ['Stylized', 'Realistic'],
    treeVariantCount: Array.from({ length: TREE_VARIANT_CATALOG.length }, (_item, idx) => String(idx + 1)),
    lightStyle: uniqueAssetVariants('lights', ['Modern Arc', 'Classic Post', 'Dual Head', 'Slim Post']),
    benchStyle: uniqueAssetVariants('benches', ['Wood Plank', 'Concrete Slab', 'Curved Metal']),
    binStyle: uniqueAssetVariants('bins', ['Square Box', 'Cylinder', 'Dual Recycle']),
    stopStyle: uniqueAssetVariants('busstops', ['Glass Shelter', 'Minimal Canopy', 'Wood Cabin']),
    weather: ['Clear', 'Rain', 'Snow']
  };
  const selectLabelFn = {
    roofTexture: roofTextureLabel,
    terrainAnalysisMode: (v) => TOPOGRAPHY_MODE_LABELS[v] || v
  };
  document.querySelectorAll('.dock-panel select[data-setting]').forEach((select) => {
    const key = select.dataset.setting;
    if (!selectOptions[key]) return;
    const labelFn = selectLabelFn[key] || ((v) => v);
    select.innerHTML = selectOptions[key].map((value) => `<option value="${value}">${labelFn(value)}</option>`).join('');
  });
  populateTopographyPresetChips();
}

export function updateDockControls() {
  document.querySelectorAll('.dock-panel [data-setting]').forEach((el) => {
    const key = el.dataset.setting;
    if (!(key in settings)) return;
    if (el.type === 'checkbox') el.checked = !!settings[key];
    else el.value = settings[key];
  });
  document.querySelectorAll('[data-topo-preset]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.topoMode === settings.terrainAnalysisMode);
  });
  updateBlockStyleModeUi();
}
export const reflectDockSettings = updateDockControls;
