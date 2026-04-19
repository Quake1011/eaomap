import OlMap from "https://esm.sh/ol@10.6.1/Map.js";
import View from "https://esm.sh/ol@10.6.1/View.js";
import Overlay from "https://esm.sh/ol@10.6.1/Overlay.js";
import GeoJSON from "https://esm.sh/ol@10.6.1/format/GeoJSON.js";
import TileLayer from "https://esm.sh/ol@10.6.1/layer/Tile.js";
import VectorLayer from "https://esm.sh/ol@10.6.1/layer/Vector.js";
import OSM from "https://esm.sh/ol@10.6.1/source/OSM.js";
import VectorSource from "https://esm.sh/ol@10.6.1/source/Vector.js";
import { defaults as defaultControls } from "https://esm.sh/ol@10.6.1/control/defaults.js";
import { Fill, Stroke, Style, Text } from "https://esm.sh/ol@10.6.1/style.js";
import { fromLonLat, toLonLat, transformExtent } from "https://esm.sh/ol@10.6.1/proj.js";
import {
  fetchMapBundle,
  fetchObjectDetail,
  fetchObjectSummaries,
  submitObjectFeedback,
} from "./api.js";

const DEFAULT_CATEGORY_PALETTES = {
  Образование: { accent: "#2d63c8", soft: "#e8f0ff", text: "#1f4ca8" },
  Здравоохранение: { accent: "#13937b", soft: "#dbf6ee", text: "#0e6f5d" },
  ЖКХ: { accent: "#d97a2b", soft: "#fff1df", text: "#9f541a" },
  Культура: { accent: "#b44f7f", soft: "#fde6f1", text: "#8f345f" },
};

const STATUS_COLORS = {
  "В работе": "#d97706",
  План: "#2563eb",
  Завершен: "#15803d",
  Пауза: "#b42318",
};

const LEGEND_ITEMS = [
  { key: "districts", label: "Границы районов" },
  { key: "districtCharts", label: "Районные диаграммы" },
  { key: "objectMarkers", label: "Метки объектов" },
];

const DISTRICT_LAYOUTS = {
  "Биробиджанский район": {
    label: "Биробиджанский\nрайон",
    labelOffset: [-34, -18],
    labelAlign: "right",
    chartOffset: [-24, 22],
  },
  "Ленинский район": {
    label: "Ленинский\nрайон",
    labelOffset: [18, -18],
    labelAlign: "left",
    chartOffset: [12, 22],
  },
  "Облученский район": {
    label: "Облученский\nрайон",
    labelOffset: [-24, -18],
    labelAlign: "right",
    chartOffset: [-16, 22],
  },
  "Октябрьский район": {
    label: "Октябрьский\nрайон",
    labelOffset: [0, -18],
    labelAlign: "center",
    chartOffset: [0, 22],
  },
  "Смидовичский район": {
    label: "Смидовичский\nрайон",
    labelOffset: [24, -18],
    labelAlign: "left",
    chartOffset: [18, 22],
  },
  "городской округ Биробиджан": {
    label: "Биробиджан",
    labelOffset: [28, -12],
    labelAlign: "left",
    chartOffset: [20, 18],
  },
};

const MASK_LAYER_STYLE = new Style({
  fill: new Fill({ color: "rgba(255,255,255,0.78)" }),
});

const NORMALIZED_TEXT_CACHE = new globalThis.Map();
const NGRAM_CACHE = new globalThis.Map();

const state = {
  objects: [],
  objectsVersion: 0,
  availableCategories: Array.isArray(window.EAO_SITE_CONFIG?.categories) ? window.EAO_SITE_CONFIG.categories : [],
  mapBundle: null,
  activeDistrict: null,
  hoverDistrict: null,
  activeObjectId: null,
  activeCategory: "Все",
  activeStatus: "Все",
  chartMode: "category",
  search: "",
  sort: "asc",
  visibleCollectionsKey: "",
  visibleCollections: { cards: [], charts: [] },
  detailCache: new globalThis.Map(),
  legend: Object.fromEntries(LEGEND_ITEMS.map((item) => [item.key, true])),
  map: null,
  view: null,
  districtLayer: null,
  maskLayer: null,
  chartOverlays: new globalThis.Map(),
  markerOverlays: new globalThis.Map(),
  hoverPreviewElement: null,
  hoverPreviewObjectId: 0,
  cardsRenderToken: 0,
  cardsRenderFrame: 0,
  filterInputTimer: 0,
  modalObjectId: null,
  modalPhotoIndex: 0,
  feedbackBusy: false,
  homeExtent: null,
  homeCenter: null,
  homeZoom: 0,
  resizeFrame: 0,
  currentFitTarget: "home",
  initialDistrict: new URLSearchParams(window.location.search).get("district") || "",
  initialObjectId: Number(new URLSearchParams(window.location.search).get("object") || 0),
};

const refs = {
  mapContainer: document.getElementById("map-container"),
  mapState: document.getElementById("map-state"),
  mapResetButton: document.getElementById("map-reset-button"),
  filtersPanel: document.getElementById("filters-panel"),
  legendPanel: document.getElementById("legend-panel"),
  filtersToggle: document.getElementById("filters-toggle"),
  legendToggle: document.getElementById("legend-toggle"),
  filtersRestore: document.getElementById("filters-restore"),
  legendRestore: document.getElementById("legend-restore"),
  searchInput: document.getElementById("search-input"),
  categorySelect: document.getElementById("category-select"),
  statusSelect: document.getElementById("status-select"),
  sortSelect: document.getElementById("sort-select"),
  cardsList: document.getElementById("cards-list"),
  objectsCounter: document.getElementById("objects-counter"),
  legendList: document.getElementById("legend-list"),
  legendKeyTitle: document.getElementById("legend-key-title"),
  legendCategoryGrid: document.getElementById("legend-category-grid"),
  legendModeCategory: document.getElementById("legend-mode-category"),
  legendModeStatus: document.getElementById("legend-mode-status"),
  cardTemplate: document.getElementById("object-card-template"),
  modal: document.getElementById("object-modal"),
  modalClose: document.getElementById("modal-close"),
  modalContent: document.getElementById("object-modal-content"),
};

function getObjectId(item) {
  return Number(item?.db_id || String(item?.id || "").replace("db-", ""));
}

function getObjectById(objectId) {
  return state.objects.find((item) => getObjectId(item) === Number(objectId)) || null;
}

function getActiveObject() {
  return state.activeObjectId ? getObjectById(state.activeObjectId) : null;
}

function getObjectPosition(item) {
  const longitude = Number(item?.longitude);
  const latitude = Number(item?.latitude);
  if (!Number.isFinite(longitude) || !Number.isFinite(latitude)) {
    return null;
  }
  return [longitude, latitude];
}

function createElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function hashString(value) {
  return Array.from(String(value || "")).reduce((hash, symbol) => ((hash * 31) + symbol.charCodeAt(0)) >>> 0, 0);
}

function getCategoryPalette(category) {
  if (DEFAULT_CATEGORY_PALETTES[category]) {
    return DEFAULT_CATEGORY_PALETTES[category];
  }
  const hue = hashString(category) % 360;
  return {
    accent: `hsl(${hue} 62% 46%)`,
    soft: `hsl(${hue} 72% 94%)`,
    text: `hsl(${hue} 54% 28%)`,
  };
}

function getStatusPalette(status) {
  const accent = STATUS_COLORS[status];
  if (accent) {
    const hue = hashString(status) % 360;
    return {
      accent,
      soft: `hsl(${hue} 38% 95%)`,
      text: `hsl(${hue} 36% 28%)`,
    };
  }
  const hue = (hashString(status) + 120) % 360;
  return {
    accent: `hsl(${hue} 48% 44%)`,
    soft: `hsl(${hue} 52% 94%)`,
    text: `hsl(${hue} 34% 28%)`,
  };
}

function getCategoryEntries() {
  return [...new Set([
    ...state.availableCategories,
    ...state.objects.map((item) => String(item.category || "").trim()).filter(Boolean),
  ])];
}

function getStatusEntries() {
  return [...new Set(state.objects.map((item) => String(item.status || "").trim()).filter(Boolean))];
}

function getLegendModeEntries() {
  if (state.chartMode === "status") {
    return getStatusEntries().map((status) => ({
      key: status,
      label: status,
      palette: getStatusPalette(status),
    }));
  }
  return getCategoryEntries().map((category) => ({
    key: category,
    label: category,
    palette: getCategoryPalette(category),
  }));
}

function normalizeText(value) {
  const source = String(value || "");
  const cached = NORMALIZED_TEXT_CACHE.get(source);
  if (cached !== undefined) {
    return cached;
  }
  const normalized = source
    .toLowerCase()
    .replace(/ё/g, "е")
    .replace(/[^0-9a-zа-я]+/gi, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (NORMALIZED_TEXT_CACHE.size > 3000) {
    NORMALIZED_TEXT_CACHE.clear();
  }
  NORMALIZED_TEXT_CACHE.set(source, normalized);
  return normalized;
}

function buildSearchNgrams(value) {
  const compact = normalizeText(value).replace(/\s+/g, "");
  const cached = NGRAM_CACHE.get(compact);
  if (cached) {
    return cached;
  }
  if (!compact) {
    return new Set();
  }
  const size = compact.length <= 5 ? 2 : 3;
  if (compact.length <= size) {
    const grams = new Set([compact]);
    NGRAM_CACHE.set(compact, grams);
    return grams;
  }
  const grams = new Set();
  for (let index = 0; index <= compact.length - size; index += 1) {
    grams.add(compact.slice(index, index + size));
  }
  if (NGRAM_CACHE.size > 3000) {
    NGRAM_CACHE.clear();
  }
  NGRAM_CACHE.set(compact, grams);
  return grams;
}

function diceSimilarity(left, right) {
  const leftGrams = buildSearchNgrams(left);
  const rightGrams = buildSearchNgrams(right);
  if (!leftGrams.size || !rightGrams.size) {
    return 0;
  }
  let shared = 0;
  leftGrams.forEach((gram) => {
    if (rightGrams.has(gram)) {
      shared += 1;
    }
  });
  return (2 * shared) / (leftGrams.size + rightGrams.size);
}

function scoreSearchTerm(term, candidate) {
  const normalizedTerm = normalizeText(term);
  const normalizedCandidate = normalizeText(candidate);
  if (!normalizedTerm || !normalizedCandidate) {
    return 0;
  }
  const candidateWords = normalizedCandidate.split(" ");
  if (normalizedTerm === normalizedCandidate) {
    return 1.6;
  }
  if (normalizedCandidate.includes(normalizedTerm)) {
    const starts = normalizedCandidate.startsWith(normalizedTerm)
      || candidateWords.some((word) => word.startsWith(normalizedTerm));
    const coverage = Math.min(1, normalizedTerm.length / Math.max(1, normalizedCandidate.length));
    return 1.05 + (starts ? 0.18 : 0) + (0.22 * coverage);
  }
  let similarity = diceSimilarity(normalizedTerm, normalizedCandidate);
  candidateWords.forEach((word) => {
    similarity = Math.max(similarity, diceSimilarity(normalizedTerm, word));
  });
  return similarity;
}

function getSearchScore(query, values) {
  const normalizedQuery = normalizeText(query);
  if (!normalizedQuery) {
    return 1;
  }
  const candidates = values.map((value) => normalizeText(value)).filter(Boolean);
  if (!candidates.length) {
    return 0;
  }
  const aggregate = candidates.join(" ");
  const searchSpaces = [...new Set([aggregate, ...candidates, ...aggregate.split(" ")])];
  const phraseScore = Math.max(...searchSpaces.map((candidate) => scoreSearchTerm(normalizedQuery, candidate)));
  const terms = normalizedQuery.split(" ").filter(Boolean);
  let termScore = 0;
  if (terms.length) {
    termScore = terms.reduce(
      (sum, term) => sum + Math.max(...searchSpaces.map((candidate) => scoreSearchTerm(term, candidate))),
      0,
    ) / terms.length;
    if (terms.length > 1 && terms.every((term) => aggregate.includes(term))) {
      termScore = Math.max(termScore, 1.12);
    }
  }
  return Math.max(phraseScore, termScore);
}

function getSearchThreshold(query) {
  const compact = normalizeText(query).replace(/\s+/g, "");
  if (compact.length <= 2) {
    return 1.01;
  }
  if (compact.length <= 4) {
    return 0.58;
  }
  if (compact.length <= 7) {
    return 0.46;
  }
  return 0.34;
}

function getSearchMatchInfo(query, values) {
  const normalizedQuery = normalizeText(query);
  if (!normalizedQuery) {
    return { matched: true, score: 1 };
  }
  const score = getSearchScore(normalizedQuery, values);
  return {
    matched: score >= getSearchThreshold(normalizedQuery),
    score,
  };
}

function getObjectSearchValues(item) {
  return [
    item.name,
    item.locality,
    item.district,
    item.category,
    item.status,
    item.year,
    item.stage,
    item.description_preview,
  ];
}

function buildCollectionsKey() {
  return JSON.stringify([
    state.objectsVersion,
    state.activeCategory,
    state.activeStatus,
    state.activeDistrict,
    normalizeText(state.search),
    state.sort,
  ]);
}

function getVisibleCollections() {
  const cacheKey = buildCollectionsKey();
  if (state.visibleCollectionsKey === cacheKey) {
    return state.visibleCollections;
  }
  const token = normalizeText(state.search);
  const cards = [];
  const charts = [];
  for (const item of state.objects) {
    if (state.activeCategory !== "Все" && item.category !== state.activeCategory) {
      continue;
    }
    if (state.activeStatus !== "Все" && item.status !== state.activeStatus) {
      continue;
    }
    const search = getSearchMatchInfo(token, getObjectSearchValues(item));
    if (!search.matched) {
      continue;
    }
    charts.push(item);
    if (!state.activeDistrict || item.district === state.activeDistrict) {
      cards.push({ item, score: search.score });
    }
  }
  cards.sort((left, right) => {
    if (token && Math.abs(right.score - left.score) > 0.0001) {
      return right.score - left.score;
    }
    const direction = state.sort === "desc" ? -1 : 1;
    return direction * String(left.item.name || "").localeCompare(String(right.item.name || ""), "ru", { sensitivity: "base" });
  });
  state.visibleCollectionsKey = cacheKey;
  state.visibleCollections = {
    cards: cards.map(({ item }) => item),
    charts,
  };
  return state.visibleCollections;
}

function invalidateCollections() {
  state.visibleCollectionsKey = "";
  state.visibleCollections = { cards: [], charts: [] };
}

function populateFilterControls() {
  const categories = ["Все", ...getCategoryEntries()];
  const statuses = ["Все", ...getStatusEntries()];
  refs.categorySelect.innerHTML = categories.map((value) => `<option value="${value}">${value}</option>`).join("");
  refs.statusSelect.innerHTML = statuses.map((value) => `<option value="${value}">${value}</option>`).join("");
  if (!categories.includes(state.activeCategory)) {
    state.activeCategory = "Все";
  }
  if (!statuses.includes(state.activeStatus)) {
    state.activeStatus = "Все";
  }
  refs.categorySelect.value = state.activeCategory;
  refs.statusSelect.value = state.activeStatus;
  refs.sortSelect.value = state.sort;
}

function renderCategoryLegendKey() {
  if (refs.legendKeyTitle) {
    refs.legendKeyTitle.textContent = state.chartMode === "status" ? "Статусы объектов" : "Категории объектов";
  }
  refs.legendModeCategory?.classList.toggle("is-active", state.chartMode === "category");
  refs.legendModeStatus?.classList.toggle("is-active", state.chartMode === "status");
  refs.legendCategoryGrid.replaceChildren();
  getLegendModeEntries().forEach((entry) => {
    const item = createElement("span");
    const swatch = document.createElement("i");
    swatch.style.background = entry.palette.accent;
    item.append(swatch, document.createTextNode(entry.label));
    refs.legendCategoryGrid.appendChild(item);
  });
}

function renderLegend() {
  refs.legendList.innerHTML = "";
  LEGEND_ITEMS.forEach((item) => {
    const label = createElement("label", "legend-item");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = state.legend[item.key] !== false;
    checkbox.addEventListener("change", () => {
      state.legend[item.key] = checkbox.checked;
      applyMapStyles();
      renderFilteredState({ cards: false });
    });
    const text = document.createElement("span");
    text.textContent = item.label;
    label.append(checkbox, text);
    refs.legendList.appendChild(label);
  });
  renderCategoryLegendKey();
}

function setMapState(message) {
  refs.mapState.textContent = message;
}

function getDistrictFeature(name) {
  if (!state.districtLayer) {
    return null;
  }
  return state.districtLayer.getSource().getFeatures().find((feature) => feature.get("name") === name) || null;
}

function getDistrictLayout(name) {
  return DISTRICT_LAYOUTS[String(name || "").trim()] || {
    label: String(name || ""),
    labelOffset: [0, -18],
    labelAlign: "center",
    chartOffset: [0, 22],
  };
}

function getDistrictAnchorCoordinate(feature) {
  const geometry = feature?.getGeometry?.();
  if (!geometry) {
    return null;
  }
  const type = geometry.getType?.();
  if (type === "Polygon" && typeof geometry.getInteriorPoint === "function") {
    return geometry.getInteriorPoint().getCoordinates();
  }
  if (type === "MultiPolygon" && typeof geometry.getInteriorPoints === "function") {
    const points = geometry.getInteriorPoints().getCoordinates();
    return Array.isArray(points) && points.length ? points[0] : null;
  }
  const extent = typeof geometry.getExtent === "function" ? geometry.getExtent() : null;
  if (!extent) {
    return null;
  }
  return [
    (Number(extent[0]) + Number(extent[2])) / 2,
    (Number(extent[1]) + Number(extent[3])) / 2,
  ];
}

function getDistrictNameAtPixel(pixel) {
  const districtHits = [];
  state.map.forEachFeatureAtPixel(
    pixel,
    (feature, layer) => {
      if (layer === state.districtLayer) {
        districtHits.push(feature);
      }
      return false;
    },
    { hitTolerance: 4 },
  );
  if (!districtHits.length) {
    return "";
  }
  districtHits.sort((left, right) => {
    const leftArea = Number(left?.getGeometry?.()?.getArea?.() || 0);
    const rightArea = Number(right?.getGeometry?.()?.getArea?.() || 0);
    return leftArea - rightArea;
  });
  return String(districtHits[0]?.get("name") || "");
}

function doesDistrictOverlapActive(feature) {
  if (!state.activeDistrict) {
    return false;
  }
  const activeFeature = getDistrictFeature(state.activeDistrict);
  if (!activeFeature || activeFeature === feature) {
    return false;
  }
  const activeGeometry = activeFeature.getGeometry?.();
  const featureGeometry = feature?.getGeometry?.();
  if (!activeGeometry || !featureGeometry) {
    return false;
  }
  const activeAnchor = getDistrictAnchorCoordinate(activeFeature);
  if (
    activeAnchor
    && typeof featureGeometry.intersectsCoordinate === "function"
    && featureGeometry.intersectsCoordinate(activeAnchor)
  ) {
    return true;
  }
  const featureAnchor = getDistrictAnchorCoordinate(feature);
  if (
    featureAnchor
    && typeof activeGeometry.intersectsCoordinate === "function"
    && activeGeometry.intersectsCoordinate(featureAnchor)
  ) {
    return true;
  }
  return false;
}

function districtStyle(feature) {
  if (state.legend.districts === false) {
    return new Style({
      fill: new Fill({ color: "rgba(255,255,255,0.01)" }),
      stroke: new Stroke({ color: "rgba(24,59,86,0.04)", width: 1 }),
      zIndex: 1,
    });
  }
  const name = feature.get("name");
  const layout = getDistrictLayout(name);
  const isActive = state.activeDistrict === name;
  const isHovered = state.hoverDistrict === name && !isActive;
  const isMuted = Boolean(state.activeDistrict && name !== state.activeDistrict);
  const overlapsActive = isMuted && doesDistrictOverlapActive(feature);
  return new Style({
    fill: new Fill({
      color: isActive
        ? "rgba(255,255,255,0.001)"
        : isHovered
          ? "rgba(199,138,44,0.08)"
        : isMuted
          ? overlapsActive
            ? "rgba(214,218,225,0.001)"
            : "rgba(214,218,225,0.56)"
          : "rgba(255,255,255,0.03)",
    }),
    stroke: new Stroke({
      color: isActive
        ? "#17344b"
        : isHovered
          ? "rgba(199,138,44,0.96)"
          : isMuted
            ? "rgba(141,151,161,0.72)"
            : "rgba(24,59,86,0.45)",
      width: isActive ? 2.4 : isHovered ? 3 : 1.5,
    }),
    text: new Text({
      text: layout.label,
      font: `${isActive ? 820 : 760} 13px Onest, 'Segoe UI', Arial, sans-serif`,
      fill: new Fill({
        color: isActive
          ? "#173a56"
          : isHovered
            ? "#a16524"
            : isMuted
              ? "rgba(23, 58, 86, 0.58)"
              : "#244863",
      }),
      stroke: new Stroke({ color: "rgba(255,255,255,0.96)", width: isActive ? 5 : 4 }),
      textAlign: layout.labelAlign,
      offsetX: layout.labelOffset[0],
      offsetY: layout.labelOffset[1],
      overflow: true,
    }),
    zIndex: isActive ? 30 : isHovered ? 20 : 10,
  });
}

function applyMapStyles() {
  state.districtLayer?.changed();
  renderResetButton();
}

function setHoverDistrict(name) {
  const nextDistrict = String(name || "").trim() || null;
  if (state.hoverDistrict === nextDistrict) {
    return;
  }
  state.hoverDistrict = nextDistrict;
  state.districtLayer?.changed();
}

function buildMaskFeature(regionFeature) {
  const geometry = regionFeature?.geometry || {};
  const type = geometry.type || "";
  const outerWorld = [[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]];
  const holes = [];
  if (type === "Polygon") {
    const [outerRing] = geometry.coordinates || [];
    if (outerRing?.length) {
      holes.push([...outerRing].reverse());
    }
  }
  if (type === "MultiPolygon") {
    (geometry.coordinates || []).forEach((polygon) => {
      const [outerRing] = polygon || [];
      if (outerRing?.length) {
        holes.push([...outerRing].reverse());
      }
    });
  }
  return new GeoJSON().readFeature(
    {
      type: "Feature",
      geometry: {
        type: "Polygon",
        coordinates: [outerWorld, ...holes],
      },
      properties: {},
    },
    { featureProjection: "EPSG:3857" },
  );
}

function fitHome(animate = false) {
  if (!state.map || !state.homeExtent) {
    return;
  }
  state.currentFitTarget = "home";
  state.view.fit(state.homeExtent, {
    padding: [22, 22, 22, 22],
    duration: animate ? 220 : 0,
    maxZoom: 9.7,
  });
  window.setTimeout(() => {
    rememberHomeView();
    renderResetButton();
  }, animate ? 240 : 0);
}

function getDistrictFitOptions(feature) {
  const mapSize = state.map?.getSize?.() || [
    refs.mapContainer?.clientWidth || 0,
    refs.mapContainer?.clientHeight || 0,
  ];
  const viewportWidth = Math.max(320, Number(mapSize[0]) || 0);
  const viewportHeight = Math.max(240, Number(mapSize[1]) || 0);
  const verticalPadding = Math.max(8, Math.min(16, Math.round(viewportHeight * 0.018)));
  const horizontalPadding = Math.max(12, Math.min(26, Math.round(viewportWidth * 0.022)));
  const geometry = feature?.getGeometry?.();
  const extent = geometry?.getExtent?.();
  if (!extent) {
    return {
      padding: [verticalPadding, horizontalPadding, verticalPadding, horizontalPadding],
      maxZoom: 11.4,
    };
  }

  const extentWidth = Math.max(1, Math.abs(extent[2] - extent[0]));
  const extentHeight = Math.max(1, Math.abs(extent[3] - extent[1]));
  const dominantSpan = Math.max(extentWidth, extentHeight);

  let maxZoom = 11.4;
  if (dominantSpan < 28000) {
    maxZoom = 13.6;
  } else if (dominantSpan < 48000) {
    maxZoom = 13.1;
  } else if (dominantSpan < 76000) {
    maxZoom = 12.5;
  } else if (dominantSpan < 110000) {
    maxZoom = 11.9;
  }

  return {
    padding: [verticalPadding, horizontalPadding, verticalPadding, horizontalPadding],
    maxZoom,
  };
}

function fitDistrict(district, animate = true) {
  const feature = getDistrictFeature(district);
  if (!feature) {
    fitHome(animate);
    return;
  }
  state.currentFitTarget = `district:${district}`;
  state.map?.updateSize?.();
  const fitOptions = getDistrictFitOptions(feature);
  state.view.fit(feature.getGeometry(), {
    padding: fitOptions.padding,
    duration: animate ? 220 : 0,
    maxZoom: fitOptions.maxZoom,
  });
  window.setTimeout(renderResetButton, animate ? 240 : 0);
}

function fitObject(item, animate = true) {
  const position = getObjectPosition(item);
  if (!position) {
    return false;
  }
  state.currentFitTarget = `object:${getObjectId(item)}`;
  state.view.animate({
    center: fromLonLat(position),
    zoom: 12.6,
    duration: animate ? 220 : 0,
  });
  window.setTimeout(renderResetButton, animate ? 240 : 0);
  return true;
}

function renderResetButton() {
  if (!refs.mapResetButton || !state.view || !state.homeCenter) {
    return;
  }
  const center = state.view.getCenter();
  const zoom = state.view.getZoom() || 0;
  const distance = center ? Math.hypot(center[0] - state.homeCenter[0], center[1] - state.homeCenter[1]) : 0;
  const movedFromHome = distance > 1400 || Math.abs(zoom - state.homeZoom) > 0.35;
  const visible = Boolean(state.activeDistrict || state.activeObjectId || movedFromHome);
  refs.mapResetButton.classList.toggle("is-hidden", !visible);
  refs.mapResetButton.textContent = state.activeDistrict || state.activeObjectId ? "Вернуться к общей карте" : "Сбросить ракурс";
}

function updateUrlState() {
  const url = new URL(window.location.href);
  if (state.activeDistrict) {
    url.searchParams.set("district", state.activeDistrict);
  } else {
    url.searchParams.delete("district");
  }
  if (state.modalObjectId) {
    url.searchParams.set("object", String(state.modalObjectId));
  } else {
    url.searchParams.delete("object");
  }
  window.history.replaceState({}, "", url);
}

function syncPanelButtons() {
  const filtersOpen = refs.filtersPanel.classList.contains("is-open");
  const legendOpen = refs.legendPanel.classList.contains("is-open");
  const desktopRailMode = window.innerWidth > 960;
  refs.filtersToggle?.setAttribute("aria-expanded", String(filtersOpen));
  refs.legendToggle?.setAttribute("aria-expanded", String(legendOpen));
  refs.filtersRestore?.classList.toggle("is-hidden", desktopRailMode || filtersOpen);
  refs.legendRestore?.classList.toggle("is-hidden", desktopRailMode || legendOpen);
}

function setPanelState(panel, open) {
  if (panel === "filters") {
    refs.filtersPanel.classList.toggle("is-open", open);
    document.body.classList.toggle("filters-collapsed", !open && window.innerWidth > 960);
  }
  if (panel === "legend") {
    refs.legendPanel.classList.toggle("is-open", open);
    document.body.classList.toggle("legend-collapsed", !open && window.innerWidth > 960);
  }
  syncPanelButtons();
  window.setTimeout(scheduleMapResizeSync, 220);
}

function rememberHomeView() {
  const center = state.view?.getCenter();
  if (!center) {
    return;
  }
  state.homeCenter = [...center];
  state.homeZoom = state.view?.getZoom() || 0;
}

function scheduleMapResizeSync() {
  if (state.resizeFrame) {
    return;
  }
  state.resizeFrame = requestAnimationFrame(() => {
    state.resizeFrame = 0;
    if (window.innerWidth <= 960) {
      document.body.classList.remove("filters-collapsed", "legend-collapsed");
      refs.filtersPanel.classList.add("is-open");
      refs.legendPanel.classList.add("is-open");
    }
    state.map?.updateSize();
    syncPanelButtons();
    syncViewToSelection(false);
  });
}

function bindMapResizeObserver() {
  if (!refs.mapContainer || typeof ResizeObserver === "undefined") {
    return;
  }
  const observer = new ResizeObserver(() => {
    scheduleMapResizeSync();
  });
  observer.observe(refs.mapContainer);
}

function syncViewToSelection(animate = false) {
  const activeObject = getActiveObject();
  if (activeObject && fitObject(activeObject, animate)) {
    return;
  }
  if (state.activeDistrict) {
    fitDistrict(state.activeDistrict, animate);
    return;
  }
  fitHome(animate);
}

function updateCardSelection() {
  refs.cardsList.querySelectorAll(".object-card[data-object-id]").forEach((card) => {
    card.classList.toggle("is-active", Number(card.dataset.objectId) === Number(state.activeObjectId || 0));
  });
}

function buildObjectCardFragment(item) {
  const cardFragment = refs.cardTemplate.content.cloneNode(true);
  const card = cardFragment.querySelector(".object-card");
  const media = cardFragment.querySelector(".object-card-media");
  const type = cardFragment.querySelector(".object-type");
  const title = cardFragment.querySelector(".object-card-title");
  const copy = cardFragment.querySelector(".object-card-copy");
  const palette = getCategoryPalette(item.category);
  card.dataset.objectId = String(getObjectId(item));
  card.classList.toggle("is-active", Number(card.dataset.objectId) === Number(state.activeObjectId || 0));
  type.textContent = item.category;
  type.style.background = palette.soft;
  type.style.color = palette.text;
  title.textContent = item.name;
  copy.textContent = item.description_preview || item.stage || "Описание уточняется.";
  if (item.cover_photo?.src) {
    const image = document.createElement("img");
    image.src = item.cover_photo.src;
    image.alt = item.cover_photo.alt || item.name;
    image.loading = "lazy";
    image.decoding = "async";
    image.fetchPriority = "low";
    media.appendChild(image);
  } else {
    media.style.background = `linear-gradient(135deg, ${palette.soft} 0%, #eef3f8 100%)`;
  }
  return cardFragment;
}

function renderCards(items = getVisibleCollections().cards) {
  if (state.cardsRenderFrame) {
    cancelAnimationFrame(state.cardsRenderFrame);
    state.cardsRenderFrame = 0;
  }
  state.cardsRenderToken += 1;
  const renderToken = state.cardsRenderToken;
  refs.objectsCounter.textContent = String(items.length);
  refs.cardsList.replaceChildren();
  if (!items.length) {
    refs.cardsList.appendChild(createElement("div", "empty-state", "По текущим фильтрам объекты не найдены."));
    return;
  }

  const chunkSize = items.length > 180 ? 36 : 72;
  const appendChunk = (startIndex) => {
    if (renderToken !== state.cardsRenderToken) {
      return;
    }
    const fragment = document.createDocumentFragment();
    const finishIndex = Math.min(items.length, startIndex + chunkSize);
    for (let index = startIndex; index < finishIndex; index += 1) {
      fragment.appendChild(buildObjectCardFragment(items[index]));
    }
    refs.cardsList.appendChild(fragment);
    if (finishIndex < items.length) {
      state.cardsRenderFrame = requestAnimationFrame(() => appendChunk(finishIndex));
    } else {
      state.cardsRenderFrame = 0;
    }
  };

  appendChunk(0);
}

function ensureObjectHoverPreview() {
  if (state.hoverPreviewElement?.isConnected) {
    return state.hoverPreviewElement;
  }
  const preview = createElement("div", "object-hover-preview");
  preview.setAttribute("aria-hidden", "true");
  document.body.appendChild(preview);
  state.hoverPreviewElement = preview;
  return preview;
}

function buildObjectHoverPreview(item) {
  const palette = getCategoryPalette(item.category);
  const fragment = document.createDocumentFragment();
  const media = createElement("div", "object-hover-preview-media");
  if (item.cover_photo?.src) {
    const image = document.createElement("img");
    image.src = item.cover_photo.src;
    image.alt = item.cover_photo.alt || item.name;
    image.loading = "lazy";
    image.decoding = "async";
    image.fetchPriority = "low";
    media.appendChild(image);
  } else {
    media.style.background = `linear-gradient(135deg, ${palette.soft} 0%, #eef3f8 100%)`;
    media.appendChild(createElement("div", "object-hover-preview-placeholder", item.locality || item.category || "Объект"));
  }

  const body = createElement("div", "object-hover-preview-body");
  const type = createElement("div", "object-hover-preview-type", item.category || "Объект");
  type.style.background = palette.soft;
  type.style.color = palette.text;
  const title = createElement("div", "object-hover-preview-title", item.name || "Без названия");
  const copy = createElement(
    "div",
    "object-hover-preview-copy",
    item.description_preview || item.stage || item.locality || "Описание уточняется.",
  );
  body.append(type, title, copy);
  fragment.append(media, body);
  return fragment;
}

function positionObjectHoverPreview(clientX, clientY) {
  const preview = state.hoverPreviewElement;
  if (!preview) {
    return;
  }
  const margin = 14;
  const offset = 18;
  const rect = preview.getBoundingClientRect();
  let left = clientX + offset;
  let top = clientY - rect.height - offset;

  if (left + rect.width + margin > window.innerWidth) {
    left = clientX - rect.width - offset;
  }
  if (top < margin) {
    top = clientY + offset;
  }
  left = Math.max(margin, Math.min(left, window.innerWidth - rect.width - margin));
  top = Math.max(margin, Math.min(top, window.innerHeight - rect.height - margin));

  preview.style.left = `${Math.round(left)}px`;
  preview.style.top = `${Math.round(top)}px`;
}

function showObjectHoverPreview(item, clientX, clientY) {
  const preview = ensureObjectHoverPreview();
  preview.replaceChildren(buildObjectHoverPreview(item));
  preview.classList.add("is-visible");
  state.hoverPreviewObjectId = getObjectId(item);
  positionObjectHoverPreview(clientX, clientY);
}

function showObjectHoverPreviewNearButton(item, button) {
  const rect = button.getBoundingClientRect();
  showObjectHoverPreview(item, rect.left + (rect.width / 2), rect.top + 8);
}

function hideObjectHoverPreview() {
  if (!state.hoverPreviewElement) {
    return;
  }
  state.hoverPreviewElement.classList.remove("is-visible");
  state.hoverPreviewObjectId = 0;
}

function polarPoint(radius, angleDegrees) {
  const radians = ((angleDegrees - 90) * Math.PI) / 180;
  return {
    x: Number((Math.cos(radians) * radius).toFixed(2)),
    y: Number((Math.sin(radians) * radius).toFixed(2)),
  };
}

function donutSlicePath(outerRadius, innerRadius, startAngle, endAngle) {
  const sweep = Math.max(0, endAngle - startAngle);
  if (sweep <= 0) {
    return "";
  }
  if (sweep >= 359.999) {
    const outerStart = polarPoint(outerRadius, startAngle);
    const outerMid = polarPoint(outerRadius, startAngle + 180);
    const innerStart = polarPoint(innerRadius, startAngle);
    const innerMid = polarPoint(innerRadius, startAngle + 180);
    return [
      `M ${outerStart.x} ${outerStart.y}`,
      `A ${outerRadius} ${outerRadius} 0 1 1 ${outerMid.x} ${outerMid.y}`,
      `A ${outerRadius} ${outerRadius} 0 1 1 ${outerStart.x} ${outerStart.y}`,
      `L ${innerStart.x} ${innerStart.y}`,
      `A ${innerRadius} ${innerRadius} 0 1 0 ${innerMid.x} ${innerMid.y}`,
      `A ${innerRadius} ${innerRadius} 0 1 0 ${innerStart.x} ${innerStart.y}`,
      "Z",
    ].join(" ");
  }
  const largeArc = sweep > 180 ? 1 : 0;
  const outerStart = polarPoint(outerRadius, startAngle);
  const outerEnd = polarPoint(outerRadius, endAngle);
  const innerEnd = polarPoint(innerRadius, endAngle);
  const innerStart = polarPoint(innerRadius, startAngle);
  return [
    `M ${outerStart.x} ${outerStart.y}`,
    `A ${outerRadius} ${outerRadius} 0 ${largeArc} 1 ${outerEnd.x} ${outerEnd.y}`,
    `L ${innerEnd.x} ${innerEnd.y}`,
    `A ${innerRadius} ${innerRadius} 0 ${largeArc} 0 ${innerStart.x} ${innerStart.y}`,
    "Z",
  ].join(" ");
}

function buildDistrictCounts(items) {
  const countsByDistrict = new globalThis.Map();
  items.forEach((item) => {
    if (!countsByDistrict.has(item.district)) {
      countsByDistrict.set(item.district, {});
    }
    const bucket = countsByDistrict.get(item.district);
    const key = state.chartMode === "status" ? item.status : item.category;
    bucket[key] = (bucket[key] || 0) + 1;
  });
  return countsByDistrict;
}

function buildChartElement(counts) {
  const entries = getLegendModeEntries();
  const total = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
  const element = createElement("div", "osm-chart-marker");
  element.setAttribute("aria-hidden", "true");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "osm-chart-svg");
  svg.setAttribute("viewBox", "-26 -26 52 52");
  const base = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  base.setAttribute("cx", "0");
  base.setAttribute("cy", "0");
  base.setAttribute("r", "22");
  base.setAttribute("class", "osm-chart-base");
  svg.appendChild(base);
  let startAngle = 0;
  entries.forEach((entry) => {
    const count = counts[entry.key] || 0;
    if (!count || !total) {
      return;
    }
    const endAngle = startAngle + (count / total) * 360;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", donutSlicePath(22, 12, startAngle, endAngle));
    path.setAttribute("fill", entry.palette.accent);
    svg.appendChild(path);
    startAngle = endAngle;
  });
  const core = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  core.setAttribute("cx", "0");
  core.setAttribute("cy", "0");
  core.setAttribute("r", "11");
  core.setAttribute("class", "osm-chart-core");
  svg.appendChild(core);
  const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
  text.setAttribute("x", "0");
  text.setAttribute("y", "3");
  text.setAttribute("class", "osm-chart-total");
  text.textContent = String(total);
  svg.appendChild(text);
  element.appendChild(svg);
  return element;
}

function clearChartOverlays() {
  if (!state.map) {
    return;
  }
  state.chartOverlays.forEach((overlay) => state.map.removeOverlay(overlay));
  state.chartOverlays.clear();
}

function renderDistrictCharts(items = getVisibleCollections().charts) {
  clearChartOverlays();
  if (!state.map || state.legend.districtCharts === false || state.activeDistrict || state.activeObjectId) {
    return;
  }
  const countsByDistrict = buildDistrictCounts(items);
  Object.keys(state.mapBundle?.district_centers || {}).forEach((district) => {
    const counts = countsByDistrict.get(district) || {};
    const total = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
    if (!total) {
      return;
    }
    const feature = getDistrictFeature(district);
    const anchor = getDistrictAnchorCoordinate(feature);
    if (!anchor) {
      return;
    }
    const layout = getDistrictLayout(district);
    const overlay = new Overlay({
      element: buildChartElement(counts),
      position: anchor,
      positioning: "center-center",
      stopEvent: false,
      offset: layout.chartOffset,
    });
    state.map.addOverlay(overlay);
    state.chartOverlays.set(district, overlay);
  });
}

function trimMarkerLabel(value, limit = 28) {
  const normalized = String(value || "").trim();
  if (normalized.length <= limit) {
    return normalized;
  }
  return `${normalized.slice(0, Math.max(0, limit - 3)).trim()}...`;
}

function buildMarkerElement(item, selected) {
  const palette = getCategoryPalette(item.category);
  const root = createElement("div", `osm-object-marker${selected ? " is-selected" : ""}`);
  const button = createElement("button", "osm-object-button");
  button.type = "button";
  button.setAttribute("aria-label", `Открыть объект ${item.name}`);
  const shadow = createElement("span", "osm-object-shadow");
  const pin = createElement("span", "osm-object-pin");
  pin.style.setProperty("--marker-accent", palette.accent);
  pin.appendChild(createElement("span", "osm-object-pin-head"));
  pin.appendChild(createElement("span", "osm-object-pin-tail"));
  pin.appendChild(createElement("span", "osm-object-pin-core"));
  pin.appendChild(createElement("span", "osm-object-pin-glint"));
  button.append(shadow, pin);
  if (selected) {
    button.appendChild(createElement("span", "osm-object-label", trimMarkerLabel(item.name)));
  }
  button.addEventListener("mouseenter", (event) => {
    showObjectHoverPreview(item, event.clientX, event.clientY);
  });
  button.addEventListener("mousemove", (event) => {
    if (state.hoverPreviewObjectId === getObjectId(item)) {
      positionObjectHoverPreview(event.clientX, event.clientY);
    }
  });
  button.addEventListener("mouseleave", hideObjectHoverPreview);
  button.addEventListener("focus", () => {
    showObjectHoverPreviewNearButton(item, button);
  });
  button.addEventListener("blur", hideObjectHoverPreview);
  button.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    hideObjectHoverPreview();
    focusObject(item, true);
    openModal(item);
  });
  root.appendChild(button);
  return root;
}

function clearMarkerOverlays() {
  hideObjectHoverPreview();
  if (!state.map) {
    return;
  }
  state.markerOverlays.forEach((overlay) => state.map.removeOverlay(overlay));
  state.markerOverlays.clear();
}

function renderMarkers(items = getVisibleCollections().cards) {
  clearMarkerOverlays();
  if (!state.map || state.legend.objectMarkers === false) {
    return;
  }
  const activeObjectId = Number(state.activeObjectId || 0);
  if (!activeObjectId && !state.activeDistrict) {
    return;
  }
  items.forEach((item) => {
    const position = getObjectPosition(item);
    const objectId = getObjectId(item);
    if (!position) {
      return;
    }
    if (activeObjectId && objectId !== activeObjectId) {
      return;
    }
    const overlay = new Overlay({
      element: buildMarkerElement(item, activeObjectId === objectId),
      position: fromLonLat(position),
      positioning: "bottom-center",
      stopEvent: true,
      offset: [0, 6],
    });
    state.map.addOverlay(overlay);
    state.markerOverlays.set(objectId, overlay);
  });
}

function renderFilteredState(options = {}) {
  const settings = {
    cards: true,
    charts: true,
    markers: true,
    ...options,
  };
  const collections = getVisibleCollections();
  if (settings.cards) {
    renderCards(collections.cards);
  }
  if (settings.charts) {
    renderDistrictCharts(collections.charts);
  }
  if (settings.markers) {
    renderMarkers(collections.cards);
  }
  updateCardSelection();
  renderResetButton();
  return collections;
}

function clearActiveObjectSelection() {
  state.activeObjectId = null;
  updateCardSelection();
}

function syncActiveObjectSelection() {
  if (!state.activeObjectId) {
    return false;
  }
  const selectedObjectId = Number(state.activeObjectId);
  const selectedObjectVisible = getVisibleCollections().cards.some((item) => getObjectId(item) === selectedObjectId);
  if (selectedObjectVisible) {
    return false;
  }
  clearActiveObjectSelection();
  return true;
}

function clearDistrictSelection() {
  state.activeDistrict = null;
  clearActiveObjectSelection();
  applyMapStyles();
  renderFilteredState();
  updateUrlState();
  fitHome(true);
  setMapState("Показана общая карта области");
}

function toggleDistrict(district) {
  state.activeDistrict = state.activeDistrict === district ? null : district;
  clearActiveObjectSelection();
  applyMapStyles();
  renderFilteredState();
  updateUrlState();
  if (state.activeDistrict) {
    fitDistrict(state.activeDistrict);
    setMapState(`Выбран район: ${state.activeDistrict}`);
    return;
  }
  fitHome(true);
  setMapState("Показана общая карта области");
}

function focusObject(item, animate = true) {
  const objectId = getObjectId(item);
  if (!objectId) {
    return false;
  }
  state.activeObjectId = objectId;
  renderFilteredState({ cards: false });
  updateCardSelection();
  const focused = fitObject(item, animate);
  if (focused) {
    setMapState(`Выбран объект: ${item.name}`);
  }
  return focused;
}

function applyFilters() {
  const activeObjectChanged = syncActiveObjectSelection();
  renderFilteredState();
  if (activeObjectChanged) {
    syncViewToSelection(false);
    return;
  }
  if (state.activeObjectId) {
    const activeObject = getActiveObject();
    if (activeObject) {
      fitObject(activeObject, false);
      return;
    }
  }
  if (state.activeDistrict) {
    fitDistrict(state.activeDistrict, false);
  }
}

function makePhotoElement(photo, fallbackText) {
  if (photo?.src) {
    const image = document.createElement("img");
    image.src = photo.src;
    image.alt = photo.alt || fallbackText;
    image.loading = "eager";
    image.decoding = "async";
    image.fetchPriority = "high";
    return image;
  }
  return createElement("div", "empty-state", fallbackText);
}

function buildVoteButton(kind, count, active, disabled) {
  const button = createElement("button", `vote-button ${kind}${active ? " is-active" : ""}`);
  button.type = "button";
  button.disabled = disabled;
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("fill", "currentColor");
  path.setAttribute(
    "d",
    kind === "like"
      ? "M8 9l3-5c.4-.7 1.6-.4 1.6.6V8h4.1c1.2 0 2 .9 1.8 2l-.9 5.4c-.2.9-1 1.6-1.9 1.6H8V9zm-5 0h3v8H3V9z"
      : "M8 15l3 5c.4.7 1.6.4 1.6-.6V16h4.1c1.2 0 2-.9 1.8-2l-.9-5.4c-.2-.9-1-1.6-1.9-1.6H8v8zm-5 0h3V7H3v8z",
  );
  icon.appendChild(path);
  const bubble = createElement("span", "", String(count));
  button.append(icon, bubble);
  return button;
}

function buildSliderButton(direction, disabled, onClick) {
  const button = createElement("button", `modal-slider-button is-${direction}`);
  button.type = "button";
  button.disabled = disabled;
  button.setAttribute("aria-label", direction === "prev" ? "Предыдущее фото" : "Следующее фото");
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 20 20");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2.2");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");
  path.setAttribute("d", direction === "prev" ? "M11.75 4.75 6.5 10l5.25 5.25" : "M8.25 4.75 13.5 10l-5.25 5.25");
  icon.appendChild(path);
  button.appendChild(icon);
  button.addEventListener("click", onClick);
  return button;
}

function getDetailPhotos(detail) {
  return Array.isArray(detail?.photos) && detail.photos.length ? detail.photos : [{}];
}

function buildModalPhotoMeta(detail, photo) {
  const meta = createElement("div", "modal-photo-meta");
  const copy = createElement("div", "modal-photo-copy");
  copy.appendChild(createElement("div", "modal-photo-caption", photo.caption || detail.locality || detail.name));
  meta.appendChild(copy);
  meta.appendChild(
    createElement("div", "modal-photo-updated", photo.updated_at ? `Обновлено: ${photo.updated_at}` : "Дата не указана"),
  );
  return meta;
}

function buildModalChip(text, className = "") {
  return createElement("span", `modal-chip${className ? ` ${className}` : ""}`, text);
}

function buildModalHighlight(label, value) {
  const item = createElement("article", "modal-highlight");
  item.appendChild(createElement("div", "modal-highlight-label", label));
  item.appendChild(createElement("div", "modal-highlight-value", value));
  return item;
}

function buildModalDetailRow(label, value) {
  const row = createElement("div", "modal-detail-row");
  row.appendChild(createElement("div", "modal-detail-label", label));
  row.appendChild(createElement("div", "modal-detail-value", value));
  return row;
}

function updateModalPhoto(detail) {
  const photos = getDetailPhotos(detail);
  state.modalPhotoIndex = Math.max(0, Math.min(state.modalPhotoIndex, photos.length - 1));
  const photo = photos[state.modalPhotoIndex];
  const frame = refs.modalContent.querySelector(".modal-media-frame");
  if (!frame) {
    renderModal(detail);
    return;
  }
  const mediaNode = frame.querySelector("img, .empty-state");
  const replacement = makePhotoElement(photo, detail.name);
  const overlay = frame.querySelector(".modal-slider-overlay");
  if (overlay) {
    frame.insertBefore(replacement, overlay);
  } else {
    frame.appendChild(replacement);
  }
  mediaNode?.remove();
  const caption = refs.modalContent.querySelector(".modal-photo-caption");
  if (caption) {
    caption.textContent = photo.caption || detail.locality || detail.name;
  }
  const updated = refs.modalContent.querySelector(".modal-photo-updated");
  if (updated) {
    updated.textContent = photo.updated_at ? `Обновлено: ${photo.updated_at}` : "Дата не указана";
  }
  const counter = refs.modalContent.querySelector(".modal-slider-counter");
  if (counter) {
    counter.textContent = `${state.modalPhotoIndex + 1} / ${photos.length}`;
  }
  const prev = frame.querySelector(".modal-slider-button.is-prev");
  const next = frame.querySelector(".modal-slider-button.is-next");
  if (prev) {
    prev.disabled = state.modalPhotoIndex <= 0;
  }
  if (next) {
    next.disabled = state.modalPhotoIndex >= photos.length - 1;
  }
  refs.modalContent.querySelectorAll(".modal-slider-dot").forEach((dot, index) => {
    dot.classList.toggle("is-active", index === state.modalPhotoIndex);
  });
}

function setModalPhotoIndex(detail, nextIndex) {
  const photos = getDetailPhotos(detail);
  const normalized = Math.max(0, Math.min(nextIndex, photos.length - 1));
  if (normalized === state.modalPhotoIndex) {
    return;
  }
  state.modalPhotoIndex = normalized;
  updateModalPhoto(detail);
}

function renderModal(detail) {
  const palette = getCategoryPalette(detail.category);
  const statusColor = STATUS_COLORS[detail.status] || "#64748b";
  const feedback = detail.feedback || { likes: detail.likes || 0, dislikes: detail.dislikes || 0, can_vote: true, user_vote: null };
  const photos = getDetailPhotos(detail);
  const tagsList = Array.isArray(detail.tags) ? detail.tags.filter(Boolean) : [];
  const locationParts = [detail.locality, detail.district].filter(Boolean);
  state.modalPhotoIndex = Math.min(state.modalPhotoIndex, photos.length - 1);
  const photo = photos[state.modalPhotoIndex];
  refs.modalContent.innerHTML = "";

  const layout = createElement("div", "modal-layout");

  const hero = createElement("section", "modal-panel modal-hero");
  const frame = createElement("div", "modal-media-frame");
  frame.appendChild(makePhotoElement(photo, detail.name));
  if (photos.length > 1) {
    const sliderOverlay = createElement("div", "modal-slider-overlay");
    const prev = buildSliderButton("prev", state.modalPhotoIndex <= 0, () => setModalPhotoIndex(detail, state.modalPhotoIndex - 1));
    const next = buildSliderButton("next", state.modalPhotoIndex >= photos.length - 1, () => setModalPhotoIndex(detail, state.modalPhotoIndex + 1));
    const counter = createElement("div", "modal-slider-counter", `${state.modalPhotoIndex + 1} / ${photos.length}`);
    sliderOverlay.append(prev, counter, next);
    frame.appendChild(sliderOverlay);
  }
  hero.appendChild(frame);
  hero.appendChild(buildModalPhotoMeta(detail, photo));
  if (photos.length > 1) {
    const dots = createElement("div", "modal-slider-dots");
    photos.forEach((_, index) => {
      const dot = createElement("button", `modal-slider-dot${index === state.modalPhotoIndex ? " is-active" : ""}`);
      dot.type = "button";
      dot.setAttribute("aria-label", `Показать фото ${index + 1}`);
      dot.addEventListener("click", () => setModalPhotoIndex(detail, index));
      dots.appendChild(dot);
    });
    hero.appendChild(dots);
  }
  const feedbackPanel = createElement("div", "modal-feedback");
  feedbackPanel.appendChild(createElement("div", "modal-section-title", "Оценка объекта"));
  const voteRow = createElement("div", "vote-row");
  const likeButton = buildVoteButton("like", feedback.likes, feedback.user_vote === "like", state.feedbackBusy || feedback.can_vote === false);
  const dislikeButton = buildVoteButton("dislike", feedback.dislikes, feedback.user_vote === "dislike", state.feedbackBusy || feedback.can_vote === false);
  likeButton.addEventListener("click", () => handleFeedback(detail, "like"));
  dislikeButton.addEventListener("click", () => handleFeedback(detail, "dislike"));
  voteRow.append(likeButton, dislikeButton);
  const voteNoteText = feedback.note || (feedback.can_vote === false ? "Ваш голос уже учтен" : "Проголосовать можно только один раз");
  feedbackPanel.append(voteRow, createElement("div", "vote-note", voteNoteText));
  hero.appendChild(feedbackPanel);

  const overview = createElement("section", "modal-panel modal-overview");
  const overviewTop = createElement("div", "modal-overview-top");
  const badges = createElement("div", "modal-badges");
  const categoryChip = buildModalChip(detail.category || "Объект");
  categoryChip.style.background = palette.soft;
  categoryChip.style.color = palette.text;
  categoryChip.style.borderColor = `${palette.accent}22`;
  badges.appendChild(categoryChip);
  badges.appendChild(buildModalChip(detail.year || "Год не указан", "modal-chip-neutral"));
  const status = createElement("div", "modal-status", detail.status || "Статус не указан");
  status.style.background = `${statusColor}18`;
  status.style.color = statusColor;
  status.style.border = `1px solid ${statusColor}55`;
  overviewTop.append(badges, status);
  overview.appendChild(overviewTop);
  overview.appendChild(createElement("div", "modal-kicker", "Карточка объекта"));
  const title = createElement("h2", "modal-title", detail.name || "Без названия");
  title.id = "object-modal-title";
  overview.appendChild(title);
  overview.appendChild(createElement("p", "modal-subtitle", locationParts.join(" · ") || "Муниципалитет и населённый пункт не указаны"));
  const highlightGrid = createElement("div", "modal-highlight-grid");
  [
    ["Этап", detail.stage || "Уточняется"],
    ["Обновлено", detail.updated_at || "—"],
    ["Бюджет", detail.budget || "—"],
    ["Срок", `${detail.start_date || "—"} → ${detail.deadline || "—"}`],
  ].forEach(([label, value]) => {
    highlightGrid.appendChild(buildModalHighlight(label, value));
  });
  overview.appendChild(highlightGrid);

  const description = createElement("section", "modal-panel modal-description");
  description.appendChild(createElement("div", "modal-section-title", "Описание объекта"));
  description.appendChild(createElement("div", "modal-body", detail.description || "Описание будет добавлено позже."));

  const details = createElement("section", "modal-panel modal-details");
  details.appendChild(createElement("div", "modal-section-title", "Статус и участники"));
  const progressIntro = createElement("div", "modal-progress-intro");
  progressIntro.appendChild(createElement("div", "modal-progress-stage", detail.stage || "Этап уточняется"));
  progressIntro.appendChild(createElement("div", "modal-progress-value", `${detail.progress || 0}%`));
  details.appendChild(progressIntro);
  const track = createElement("div", "modal-progress-track");
  const fill = createElement("div", "modal-progress-fill");
  fill.style.width = `${detail.progress || 0}%`;
  track.appendChild(fill);
  details.appendChild(track);
  const progressMeta = createElement("div", "modal-progress-meta");
  progressMeta.appendChild(createElement("div", "modal-progress-copy", `${detail.start_date || "—"} → ${detail.deadline || "—"}`));
  progressMeta.appendChild(createElement("div", "modal-progress-side-note", detail.status || "Без статуса"));
  details.appendChild(progressMeta);
  const detailList = createElement("div", "modal-detail-list");
  [
    ["Заказчик", detail.customer || "—"],
    ["Подрядчик", detail.contractor || "—"],
    ["Ответственный", detail.responsible || "—"],
    ["Куратор", detail.supervisor || "—"],
  ].forEach(([label, value]) => {
    detailList.appendChild(buildModalDetailRow(label, value));
  });
  details.appendChild(detailList);

  const note = createElement("section", "modal-panel modal-risk");
  note.appendChild(createElement("div", "modal-section-title", "Риски и примечания"));
  note.appendChild(createElement("div", "modal-note-body", detail.risk || "Существенные риски не выделены."));
  if (tagsList.length) {
    const tagsBlock = createElement("div", "modal-tags-block");
    tagsBlock.appendChild(createElement("div", "modal-section-title", "Теги"));
    const tags = createElement("div", "modal-tags");
    tagsList.forEach((tag) => {
      const chip = createElement("span", "modal-tag", tag);
      chip.style.background = palette.soft;
      chip.style.color = palette.text;
      tags.appendChild(chip);
    });
    tagsBlock.appendChild(tags);
    note.appendChild(tagsBlock);
  }

  layout.append(hero, overview, description, details, note);
  refs.modalContent.appendChild(layout);
}

function resetModalScroll() {
  if (!refs.modalContent) {
    return;
  }
  refs.modalContent.scrollTop = 0;
  refs.modalContent.scrollLeft = 0;
}

async function openModal(item) {
  const objectId = getObjectId(item);
  if (!objectId) {
    return;
  }
  state.modalObjectId = objectId;
  state.modalPhotoIndex = 0;
  updateUrlState();
  refs.modal.classList.remove("is-hidden");
  refs.modal.setAttribute("aria-hidden", "false");
  resetModalScroll();
  const cachedDetail = state.detailCache.get(objectId);
  if (cachedDetail) {
    renderModal(cachedDetail);
    resetModalScroll();
    return;
  }
  refs.modalContent.innerHTML = `<div class="empty-state">Загрузка карточки объекта…</div>`;
  try {
    const detail = await fetchObjectDetail(objectId);
    state.detailCache.set(objectId, detail);
    renderModal(detail);
    resetModalScroll();
  } catch (_error) {
    refs.modalContent.innerHTML = `<div class="empty-state">Не удалось загрузить данные объекта.</div>`;
    resetModalScroll();
  }
}

function closeModal() {
  state.modalObjectId = null;
  updateUrlState();
  refs.modal.classList.add("is-hidden");
  refs.modal.setAttribute("aria-hidden", "true");
  resetModalScroll();
}

function syncSummaryFeedback(objectId, feedback) {
  state.objects = state.objects.map((item) => (
    getObjectId(item) === objectId
      ? { ...item, likes: feedback.likes, dislikes: feedback.dislikes }
      : item
  ));
  state.objectsVersion += 1;
  invalidateCollections();
}

async function handleFeedback(detail, vote) {
  if (state.feedbackBusy) {
    return;
  }
  const objectId = getObjectId(detail);
  const current = detail.feedback || { likes: detail.likes || 0, dislikes: detail.dislikes || 0, can_vote: true, user_vote: null };
  if (current.can_vote === false) {
    return;
  }
  state.feedbackBusy = true;
  const optimistic = {
    ...current,
    likes: current.likes + (vote === "like" ? 1 : 0),
    dislikes: current.dislikes + (vote === "dislike" ? 1 : 0),
    can_vote: false,
    user_vote: vote,
  };
  detail.feedback = optimistic;
  renderModal(detail);
  const result = await submitObjectFeedback(objectId, vote).catch(() => null);
  state.feedbackBusy = false;
  if (!result) {
    detail.feedback = current;
    renderModal(detail);
    return;
  }
  if (!result.ok && ![409, 429].includes(result.status)) {
    detail.feedback = current;
    renderModal(detail);
    return;
  }
  detail.feedback = {
    ...current,
    ...result.payload,
  };
  detail.likes = result.payload.likes;
  detail.dislikes = result.payload.dislikes;
  state.detailCache.set(objectId, detail);
  syncSummaryFeedback(objectId, result.payload);
  renderModal(detail);
}

function bindMapClickHandler() {
  state.map.on("singleclick", (event) => {
    hideObjectHoverPreview();
    const districtName = getDistrictNameAtPixel(event.pixel);
    if (districtName) {
      toggleDistrict(districtName);
      return;
    }
    if (state.activeDistrict) {
      clearDistrictSelection();
      return;
    }
    if (state.activeObjectId) {
      clearActiveObjectSelection();
      renderFilteredState({ cards: false });
      fitHome(true);
      setMapState("Показана общая карта области");
    }
  });
}

function bindMapHoverHandler() {
  state.map.on("pointermove", (event) => {
    if (event.dragging) {
      hideObjectHoverPreview();
      setHoverDistrict(null);
      refs.mapContainer.style.cursor = "";
      return;
    }
    const districtName = getDistrictNameAtPixel(event.pixel);
    setHoverDistrict(districtName);
    refs.mapContainer.style.cursor = districtName ? "pointer" : "";
  });
  state.map.getViewport().addEventListener("pointerleave", () => {
    setHoverDistrict(null);
    refs.mapContainer.style.cursor = "";
  });
}

function initMap(bundle) {
  const geoJson = new GeoJSON();
  const regionFeature = geoJson.readFeature(bundle.region, { featureProjection: "EPSG:3857" });
  const districtFeatures = geoJson.readFeatures(bundle.districts, { featureProjection: "EPSG:3857" });
  districtFeatures.forEach((feature) => {
    feature.set("name", feature.get("name") || feature.getProperties().name);
  });
  const regionExtent = transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857");
  const paddedExtent = [
    regionExtent[0] - 18000,
    regionExtent[1] - 18000,
    regionExtent[2] + 18000,
    regionExtent[3] + 18000,
  ];

  state.homeExtent = regionFeature.getGeometry().getExtent().slice();
  state.maskLayer = new VectorLayer({
    source: new VectorSource({ features: [buildMaskFeature(bundle.region)] }),
    style: MASK_LAYER_STYLE,
    zIndex: 10,
    renderBuffer: 256,
    updateWhileAnimating: true,
    updateWhileInteracting: true,
  });
  state.districtLayer = new VectorLayer({
    source: new VectorSource({ features: districtFeatures }),
    style: districtStyle,
    zIndex: 20,
    renderOrder: (left, right) => {
      const leftName = String(left.get("name") || "");
      const rightName = String(right.get("name") || "");
      const leftActive = leftName === state.activeDistrict ? 1 : 0;
      const rightActive = rightName === state.activeDistrict ? 1 : 0;
      if (leftActive !== rightActive) {
        return leftActive - rightActive;
      }
      return leftName.localeCompare(rightName, "ru", { sensitivity: "base" });
    },
    renderBuffer: 256,
    updateWhileAnimating: true,
    updateWhileInteracting: true,
  });

  state.view = new View({
    center: fromLonLat([(bundle.bounds[0] + bundle.bounds[2]) / 2, (bundle.bounds[1] + bundle.bounds[3]) / 2]),
    zoom: 8.15,
    minZoom: 7.45,
    maxZoom: 18,
    extent: paddedExtent,
    constrainOnlyCenter: true,
    smoothExtentConstraint: true,
  });

  state.map = new OlMap({
    target: refs.mapContainer,
    layers: [
      new TileLayer({
        source: new OSM({ wrapX: false }),
        zIndex: 0,
      }),
      state.maskLayer,
      state.districtLayer,
    ],
    view: state.view,
    controls: defaultControls({ zoom: false, rotate: false }),
  });

  fitHome(false);
  rememberHomeView();
  state.map.on("movestart", hideObjectHoverPreview);
  state.map.on("moveend", renderResetButton);
  bindMapClickHandler();
  bindMapHoverHandler();
  bindMapResizeObserver();
}

function bindGlobalUi() {
  window.addEventListener("scroll", hideObjectHoverPreview, { passive: true });
  window.addEventListener("resize", hideObjectHoverPreview);
  refs.searchInput.addEventListener("input", (event) => {
    const nextValue = event.target.value;
    if (state.filterInputTimer) {
      window.clearTimeout(state.filterInputTimer);
    }
    state.filterInputTimer = window.setTimeout(() => {
      state.search = nextValue;
      state.filterInputTimer = 0;
      applyFilters();
    }, 110);
  });
  refs.categorySelect.addEventListener("change", (event) => {
    state.activeCategory = event.target.value;
    invalidateCollections();
    applyFilters();
  });
  refs.statusSelect.addEventListener("change", (event) => {
    state.activeStatus = event.target.value;
    invalidateCollections();
    applyFilters();
  });
  refs.sortSelect.addEventListener("change", (event) => {
    state.sort = event.target.value;
    invalidateCollections();
    renderFilteredState({ charts: false, markers: false });
  });
  refs.legendModeCategory?.addEventListener("click", () => {
    if (state.chartMode === "category") {
      return;
    }
    state.chartMode = "category";
    renderCategoryLegendKey();
    renderFilteredState({ cards: false, markers: false });
  });
  refs.legendModeStatus?.addEventListener("click", () => {
    if (state.chartMode === "status") {
      return;
    }
    state.chartMode = "status";
    renderCategoryLegendKey();
    renderFilteredState({ cards: false, markers: false });
  });
  refs.filtersToggle?.addEventListener("click", () => setPanelState("filters", !refs.filtersPanel.classList.contains("is-open")));
  refs.legendToggle?.addEventListener("click", () => setPanelState("legend", !refs.legendPanel.classList.contains("is-open")));
  refs.filtersRestore?.addEventListener("click", () => setPanelState("filters", true));
  refs.legendRestore?.addEventListener("click", () => setPanelState("legend", true));
  refs.mapResetButton?.addEventListener("click", () => {
    clearDistrictSelection();
  });
  refs.cardsList.addEventListener("click", (event) => {
    const card = event.target instanceof Element ? event.target.closest(".object-card[data-object-id]") : null;
    if (!card) {
      return;
    }
    const item = getObjectById(card.dataset.objectId);
    if (item) {
      focusObject(item, true);
      openModal(item);
    }
  });
  refs.modal.addEventListener("click", (event) => {
    if (event.target instanceof HTMLElement && event.target.dataset.closeModal === "true") {
      closeModal();
    }
  });
  refs.modalClose.addEventListener("click", closeModal);
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.modalObjectId) {
      closeModal();
    }
  });
  window.addEventListener("resize", scheduleMapResizeSync);
}

async function init() {
  setMapState("Загрузка карты…");
  bindGlobalUi();
  refs.cardsList.innerHTML = `<div class="empty-state">Загрузка объектов…</div>`;
  try {
    const objectsPromise = fetchObjectSummaries()
      .then((payload) => ({ payload, error: null }))
      .catch((error) => ({ payload: null, error }));
    const bundle = await fetchMapBundle();
    state.mapBundle = bundle;
    renderLegend();
    initMap(bundle);
    populateFilterControls();
    syncPanelButtons();
    setMapState("Карта загружена, подготавливаем объекты…");

    const { payload, error } = await objectsPromise;
    if (error) {
      throw error;
    }
    state.objects = Array.isArray(payload?.objects) ? payload.objects : [];
    if (Array.isArray(payload?.categories)) {
      state.availableCategories = payload.categories;
    }
    state.objectsVersion += 1;
    invalidateCollections();
    populateFilterControls();
    renderFilteredState();
    setMapState("Показана общая карта области");

    const initialDistrict = state.initialDistrict.trim();
    if (initialDistrict && getDistrictFeature(initialDistrict)) {
      toggleDistrict(initialDistrict);
    }
    if (state.initialObjectId > 0) {
      const initialObject = state.objects.find((item) => getObjectId(item) === state.initialObjectId);
      if (initialObject) {
        if ((!state.activeDistrict || initialObject.district !== state.activeDistrict) && getDistrictFeature(initialObject.district)) {
          state.activeDistrict = initialObject.district;
          applyMapStyles();
          renderFilteredState();
        }
        focusObject(initialObject, false);
        await openModal(initialObject);
      }
    }
  } catch (error) {
    console.error(error);
    setMapState("Не удалось загрузить карту и данные.");
    refs.cardsList.innerHTML = `<div class="empty-state">Проверьте, что Flask-сервер запущен и данные доступны.</div>`;
  }
}

void init();
