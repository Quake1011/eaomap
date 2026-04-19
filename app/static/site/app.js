import {
  fetchMapSvg,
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
  { key: "districtLabels", label: "Подписи районов", targets: ["layer-district-labels"] },
  { key: "objectsCharts", label: "Объекты и диаграммы", targets: ["layer-district-charts", "layer-object-clusters"] },
  { key: "roads", label: "Дороги", targets: ["layer-roads"] },
  { key: "railways", label: "Железная дорога", targets: ["layer-railways"] },
  { key: "settlements", label: "Населённые пункты", targets: ["layer-settlement-points", "layer-settlement-labels"] },
];

const NORMALIZED_TEXT_CACHE = new Map();
const NGRAM_CACHE = new Map();

const state = {
  objects: [],
  availableCategories: Array.isArray(window.EAO_SITE_CONFIG?.categories) ? window.EAO_SITE_CONFIG.categories : [],
  chartMode: "category",
  objectsVersion: 0,
  detailCache: new Map(),
  activeDistrict: null,
  activeObjectId: null,
  activeCategory: "Все",
  activeStatus: "Все",
  search: "",
  sort: "asc",
  visibleCollectionsKey: "",
  visibleCollections: { cards: [], charts: [] },
  districtChartCountsKey: "",
  districtChartCounts: new Map(),
  legend: Object.fromEntries(LEGEND_ITEMS.map((item) => [item.key, true])),
  svgRoot: null,
  baseViewBox: null,
  homeViewBox: null,
  mapBounds: null,
  mapCamera: null,
  objectLayer: null,
  districtSlotMap: new Map(),
  districtNodes: new Map(),
  districtLabelNodes: [],
  settlementLabelNodes: [],
  settlementPointNodes: [],
  objectMarkerVisualNodes: [],
  objectMarkerHitNodes: [],
  transform: { x: 0, y: 0, width: 1920, height: 1080, scale: 1 },
  transformFrame: 0,
  lastInverseScale: null,
  lastHitScale: null,
  cardsRenderKey: "",
  markersRenderKey: "",
  panelSyncTimer: 0,
  layoutSyncFrame: 0,
  resizeSyncFrame: 0,
  mapPanX: 0,
  mapPanY: 0,
  mapViewportRect: null,
  mapSafeInsets: { left: 0, right: 0, top: 0, bottom: 0 },
  mapPanBounds: { minX: 0, maxX: 0, minY: 0, maxY: 0 },
  lastMapResetVisible: null,
  lastMapResetLabel: "",
  mapDragActive: false,
  mapDragPointerId: -1,
  mapDragStartX: 0,
  mapDragStartY: 0,
  mapDragStartPanX: 0,
  mapDragStartPanY: 0,
  mapDragMoved: false,
  mapDragSuppressUntil: 0,
  cardsDragActive: false,
  cardsDragPointerId: -1,
  cardsDragStartX: 0,
  cardsDragStartY: 0,
  cardsDragStartScrollTop: 0,
  cardsDragStartScrollLeft: 0,
  cardsDragMoved: false,
  cardsDragSuppressUntil: 0,
  searchInputTimer: 0,
  modalObjectId: null,
  modalPhotoIndex: 0,
  feedbackBusy: false,
  previewObjectId: null,
  previewRect: null,
  previewMoveFrame: 0,
  previewClientX: 0,
  previewClientY: 0,
  initialDistrict: new URLSearchParams(window.location.search).get("district") || "",
  initialObjectId: Number(new URLSearchParams(window.location.search).get("object") || 0),
};

const refs = {
  mapShell: document.querySelector(".map-shell"),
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

function serializeNode(node) {
  return node ? new XMLSerializer().serializeToString(node) : "";
}

function getObjectId(item) {
  return Number(item?.db_id || String(item?.id || "").replace("db-", ""));
}

function getObjectById(objectId) {
  return state.objects.find((item) => getObjectId(item) === Number(objectId)) || null;
}

function getActiveObject() {
  return state.activeObjectId ? getObjectById(state.activeObjectId) : null;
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

function createElement(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (typeof text === "string") {
    node.textContent = text;
  }
  return node;
}

function ensureHoverPreview() {
  if (refs.objectPreview) {
    return refs.objectPreview;
  }
  const preview = createElement("div", "object-hover-preview");
  preview.setAttribute("aria-hidden", "true");
  document.body.appendChild(preview);
  refs.objectPreview = preview;
  return preview;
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
    if (NGRAM_CACHE.size > 3000) {
      NGRAM_CACHE.clear();
    }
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
  const candidates = values
    .map((value) => normalizeText(value))
    .filter(Boolean);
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

function invalidateObjectCaches() {
  state.visibleCollectionsKey = "";
  state.visibleCollections = { cards: [], charts: [] };
  state.districtChartCountsKey = "";
  state.districtChartCounts = new Map();
  state.cardsRenderKey = "";
  state.markersRenderKey = "";
}

function buildVisibleCollectionsKey() {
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
  const cacheKey = buildVisibleCollectionsKey();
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
  const collections = {
    cards: cards.map(({ item }) => item),
    charts,
  };
  state.visibleCollectionsKey = cacheKey;
  state.visibleCollections = collections;
  return collections;
}

function getDistrictChartCounts(items = getVisibleCollections().charts) {
  const cacheKey = `${state.visibleCollectionsKey}|${state.chartMode}`;
  if (state.districtChartCountsKey === cacheKey) {
    return state.districtChartCounts;
  }
  const countsByDistrict = new Map();
  items.forEach((item) => {
    if (!countsByDistrict.has(item.district)) {
      countsByDistrict.set(item.district, {});
    }
    const current = countsByDistrict.get(item.district);
    const key = state.chartMode === "status" ? item.status : item.category;
    current[key] = (current[key] || 0) + 1;
  });
  state.districtChartCountsKey = cacheKey;
  state.districtChartCounts = countsByDistrict;
  return countsByDistrict;
}

function setMapState(message) {
  refs.mapState.textContent = message;
}

function mapQuery(selector) {
  return state.svgRoot ? state.svgRoot.querySelector(selector) : null;
}

function mapQueryAll(selector) {
  return state.svgRoot ? Array.from(state.svgRoot.querySelectorAll(selector)) : [];
}

function refreshScaleNodeCaches() {
  state.districtLabelNodes = mapQueryAll(".district-label");
  state.settlementLabelNodes = mapQueryAll(".settlement-label");
  state.settlementPointNodes = mapQueryAll(".settlement-city, .settlement-town, .settlement-village, .settlement-hamlet, .settlement-default");
}

function refreshMarkerScaleCaches() {
  if (!state.objectLayer) {
    state.objectMarkerVisualNodes = [];
    state.objectMarkerHitNodes = [];
    return;
  }
  state.objectMarkerVisualNodes = Array.from(state.objectLayer.querySelectorAll(".map-object-marker-visual"));
  state.objectMarkerHitNodes = Array.from(state.objectLayer.querySelectorAll(".map-object-marker-hit"));
}

async function injectMapSvg() {
  const svgText = await fetchMapSvg();
  const parsed = new DOMParser().parseFromString(svgText, "image/svg+xml");
  const parsedRoot = parsed.documentElement;
  parsedRoot.classList.add("map-inline-svg");
  parsedRoot.removeAttribute("width");
  parsedRoot.removeAttribute("height");
  parsedRoot.setAttribute("preserveAspectRatio", "xMidYMid meet");
  const background = parsedRoot.querySelector("#page-background");
  if (background) {
    background.setAttribute("fill", "transparent");
  }

  refs.mapContainer.innerHTML = `
    <div class="map-viewport" id="map-viewport">
      <div class="map-visual-shell" id="map-visual-shell"></div>
    </div>
  `;
  refs.mapViewport = document.getElementById("map-viewport");
  refs.mapVisual = document.getElementById("map-visual-shell");
  refs.mapVisual.replaceChildren(parsedRoot);
  applyMapPan();
  state.svgRoot = parsedRoot;
  state.mapCamera = state.svgRoot.querySelector("#map-camera");
  const { x, y, width, height } = state.svgRoot.viewBox.baseVal;
  state.baseViewBox = { x, y, width, height };
  const regionPath = state.svgRoot.querySelector("#layer-region path");
  if (regionPath) {
    const bounds = regionPath.getBBox();
    state.mapBounds = {
      x: bounds.x,
      y: bounds.y,
      width: bounds.width,
      height: bounds.height,
    };
  } else {
    state.mapBounds = { x, y, width, height };
  }
  state.homeViewBox = buildHomeViewBox();
  state.transform = { ...(state.homeViewBox || { x, y, width, height }), scale: 1 };
  state.objectLayer = mapQuery("#layer-object-clusters");
  bindSvgDistrictNodes();
  refreshScaleNodeCaches();
  syncMapViewport(false);
}

function getViewportAspect() {
  if (refs.mapViewport?.clientWidth && refs.mapViewport?.clientHeight) {
    return refs.mapViewport.clientWidth / Math.max(1, refs.mapViewport.clientHeight);
  }
  if (state.baseViewBox) {
    return state.baseViewBox.width / Math.max(1, state.baseViewBox.height);
  }
  return 16 / 9;
}

function readViewportRenderRect() {
  const viewportRect = refs.mapViewport?.getBoundingClientRect();
  if (viewportRect?.width && viewportRect.height) {
    return {
      left: viewportRect.left,
      top: viewportRect.top,
      right: viewportRect.right,
      bottom: viewportRect.bottom,
      width: viewportRect.width,
      height: viewportRect.height,
    };
  }
  const containerRect = refs.mapContainer?.getBoundingClientRect();
  if (containerRect?.width && containerRect.height) {
    return {
      left: containerRect.left,
      top: containerRect.top,
      right: containerRect.right,
      bottom: containerRect.bottom,
      width: containerRect.width,
      height: containerRect.height,
    };
  }
  return null;
}

function getViewportRenderRect() {
  return state.mapViewportRect?.width && state.mapViewportRect.height ? state.mapViewportRect : readViewportRenderRect();
}

function computeViewportSafeInsets(viewportRect) {
  if (window.innerWidth <= 960 || !refs.legendPanel?.classList.contains("is-open")) {
    return { left: 0, right: 0, top: 0, bottom: 0 };
  }
  const legendRect = refs.legendPanel.getBoundingClientRect();
  if (!viewportRect || !legendRect.width || !legendRect.height) {
    return { left: 0, right: 0, top: 0, bottom: 0 };
  }
  const overlapWidth = Math.max(
    0,
    Math.min(viewportRect.right, legendRect.right) - Math.max(viewportRect.left, legendRect.left),
  );
  if (!overlapWidth) {
    return { left: 0, right: 0, top: 0, bottom: 0 };
  }
  return { left: 0, right: overlapWidth + 12, top: 0, bottom: 0 };
}

function refreshViewportMetrics() {
  const viewportRect = readViewportRenderRect();
  state.mapViewportRect = viewportRect;
  state.mapSafeInsets = computeViewportSafeInsets(viewportRect);
  if (!viewportRect) {
    state.mapPanBounds = { minX: 0, maxX: 0, minY: 0, maxY: 0 };
    return null;
  }
  state.mapPanBounds = {
    minX: -Math.min(viewportRect.width * 0.38, Math.max(96, state.mapSafeInsets.right + 64)),
    maxX: Math.min(viewportRect.width * 0.18, Math.max(64, state.mapSafeInsets.left + 64)),
    minY: -Math.min(
      viewportRect.height * 0.24,
      Math.max(72, Math.max(state.mapSafeInsets.top, state.mapSafeInsets.bottom) + viewportRect.height * 0.08),
    ),
    maxY: Math.min(
      viewportRect.height * 0.24,
      Math.max(72, Math.max(state.mapSafeInsets.top, state.mapSafeInsets.bottom) + viewportRect.height * 0.08),
    ),
  };
  return viewportRect;
}

function getViewportSafeInsets() {
  if (!state.mapViewportRect) {
    refreshViewportMetrics();
  }
  return state.mapSafeInsets;
}

function applyViewportSafeInsets(transform) {
  const viewportRect = state.mapViewportRect || refreshViewportMetrics();
  if (!transform || !viewportRect) {
    return transform;
  }
  const insets = getViewportSafeInsets();
  if (!insets.left && !insets.right && !insets.top && !insets.bottom) {
    return transform;
  }
  const shiftX = ((insets.right - insets.left) * transform.width) / Math.max(1, viewportRect.width * 2);
  const shiftY = ((insets.bottom - insets.top) * transform.height) / Math.max(1, viewportRect.height * 2);
  return {
    ...transform,
    x: transform.x + shiftX,
    y: transform.y + shiftY,
  };
}

function buildHomeViewBox() {
  if (!state.baseViewBox || !state.mapBounds) {
    return state.baseViewBox;
  }
  const base = state.baseViewBox;
  const bounds = state.mapBounds;
  const aspect = getViewportAspect();
  const marginX = 20;
  const marginY = 18;
  let width = Math.min(base.width, bounds.width + marginX * 2);
  let height = Math.min(base.height, bounds.height + marginY * 2);
  if (width / Math.max(1, height) > aspect) {
    height = Math.min(base.height, width / aspect);
  } else {
    width = Math.min(base.width, height * aspect);
  }
  const centerX = bounds.x + bounds.width / 2;
  const centerY = bounds.y + bounds.height / 2;
  const x = Math.min(base.x + base.width - width, Math.max(base.x, centerX - width / 2));
  const y = Math.min(base.y + base.height - height, Math.max(base.y, centerY - height / 2));
  return clampTransform(applyViewportSafeInsets({ x, y, width, height, scale: base.width / Math.max(1, width) }));
}

function bindSvgDistrictNodes() {
  state.districtSlotMap.clear();
  state.districtNodes.clear();
  const registerDistrictNode = (node, district) => {
    if (!district) {
      return;
    }
    if (!state.districtNodes.has(district)) {
      state.districtNodes.set(district, []);
    }
    state.districtNodes.get(district).push(node);
    node.addEventListener("click", (event) => {
      event.preventDefault();
      toggleDistrict(district);
    });
  };

  mapQueryAll(".district-zone").forEach((node) => {
    registerDistrictNode(node, node.getAttribute("data-name") || "");
  });
  mapQueryAll(".district-fill, .district-border, .district-label").forEach((node) => {
    registerDistrictNode(node, node.getAttribute("data-district") || "");
  });
  mapQueryAll(".district-chart-slot").forEach((node) => {
    const district = node.getAttribute("data-district") || "";
    node.setAttribute("pointer-events", "none");
    state.districtSlotMap.set(district, node);
  });
}

function populateFilterControls() {
  const categories = ["Все", ...getCategoryEntries()];
  const statuses = ["Все", ...new Set(state.objects.map((item) => item.status))];
  refs.categorySelect.innerHTML = categories.map((value) => `<option value="${value}">${value}</option>`).join("");
  refs.statusSelect.innerHTML = statuses.map((value) => `<option value="${value}">${value}</option>`).join("");
  if (!categories.includes(state.activeCategory)) {
    state.activeCategory = "Все";
  }
  refs.categorySelect.value = state.activeCategory;
  refs.statusSelect.value = state.activeStatus;
  refs.sortSelect.value = state.sort;
}

function renderCategoryLegendKey() {
  if (!refs.legendCategoryGrid) {
    return;
  }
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
      applyLegendVisibility();
      renderFilteredState({ cards: false });
    });
    const text = document.createElement("span");
    text.textContent = item.label;
    label.append(checkbox, text);
    refs.legendList.appendChild(label);
  });
  renderCategoryLegendKey();
}

function applyLegendVisibility() {
  if (!state.svgRoot) {
    return;
  }
  LEGEND_ITEMS.forEach((item) => {
    const visible = state.legend[item.key] !== false;
    item.targets.forEach((targetId) => {
      const node = mapQuery(`#${targetId}`);
      if (node) {
        node.style.display = visible ? "" : "none";
      }
    });
  });
}

function isMapAtHomePosition() {
  const home = state.homeViewBox || state.baseViewBox;
  if (!home || !state.transform) {
    return true;
  }
  const tolerance = 0.5;
  return Math.abs(state.transform.x - home.x) <= tolerance
    && Math.abs(state.transform.y - home.y) <= tolerance
    && Math.abs(state.transform.width - home.width) <= tolerance
    && Math.abs(state.transform.height - home.height) <= tolerance;
}

function syncMapResetButton() {
  if (!refs.mapResetButton) {
    return;
  }
  const hasPanOffset = Math.abs(state.mapPanX) > 1 || Math.abs(state.mapPanY) > 1;
  const showButton = Boolean(state.activeDistrict) || hasPanOffset || !isMapAtHomePosition();
  const label = state.activeDistrict ? "Вернуться к общей карте" : "Сбросить ракурс";
  if (state.lastMapResetVisible !== showButton) {
    refs.mapResetButton.classList.toggle("is-hidden", !showButton);
    state.lastMapResetVisible = showButton;
  }
  if (state.lastMapResetLabel !== label) {
    refs.mapResetButton.textContent = label;
    state.lastMapResetLabel = label;
  }
}

function describeCurrentScope() {
  syncMapResetButton();
}

function shouldSuppressCardClick() {
  return state.cardsDragSuppressUntil > performance.now();
}

function shouldSuppressMapClick() {
  return state.mapDragSuppressUntil > performance.now();
}

function clampMapPan(x = state.mapPanX, y = state.mapPanY) {
  if (!state.mapViewportRect) {
    refreshViewportMetrics();
  }
  if (!state.mapViewportRect) {
    return { x: 0, y: 0 };
  }
  const { minX, maxX, minY, maxY } = state.mapPanBounds;
  return {
    x: Math.min(maxX, Math.max(minX, x)),
    y: Math.min(maxY, Math.max(minY, y)),
  };
}

function applyMapPan() {
  const clamped = clampMapPan();
  state.mapPanX = clamped.x;
  state.mapPanY = clamped.y;
  if (!refs.mapVisual) {
    syncMapResetButton();
    return;
  }
  refs.mapVisual.style.transform = `translate(${state.mapPanX}px, ${state.mapPanY}px)`;
  syncMapResetButton();
}

function resetMapPan() {
  state.mapPanX = 0;
  state.mapPanY = 0;
  applyMapPan();
}

function releaseMapDrag() {
  if (!state.mapDragActive) {
    return;
  }
  state.mapDragActive = false;
  state.mapDragPointerId = -1;
  state.mapDragStartPanX = 0;
  state.mapDragStartPanY = 0;
  refs.mapContainer?.classList.remove("is-dragging");
  if (state.mapDragMoved) {
    state.mapDragSuppressUntil = performance.now() + 180;
  }
  state.mapDragMoved = false;
}

function bindMapDragPan() {
  const DRAG_THRESHOLD = 4;
  refs.mapContainer.addEventListener("pointerdown", (event) => {
    if (!state.svgRoot || event.button !== 0 || event.pointerType === "touch") {
      return;
    }
    state.mapDragActive = true;
    state.mapDragPointerId = event.pointerId;
    state.mapDragStartX = event.clientX;
    state.mapDragStartY = event.clientY;
    state.mapDragStartPanX = state.mapPanX;
    state.mapDragStartPanY = state.mapPanY;
    state.mapDragMoved = false;
    if (state.transformFrame) {
      cancelAnimationFrame(state.transformFrame);
      state.transformFrame = 0;
    }
  });
  refs.mapContainer.addEventListener("pointermove", (event) => {
    if (!state.mapDragActive || event.pointerId !== state.mapDragPointerId) {
      return;
    }
    const deltaX = event.clientX - state.mapDragStartX;
    const deltaY = event.clientY - state.mapDragStartY;
    if (!state.mapDragMoved && Math.hypot(deltaX, deltaY) >= DRAG_THRESHOLD) {
      state.mapDragMoved = true;
      hideMarkerPreview();
      refs.mapContainer.classList.add("is-dragging");
      refs.mapContainer.setPointerCapture?.(event.pointerId);
    }
    if (!state.mapDragMoved) {
      return;
    }
    const clamped = clampMapPan(
      state.mapDragStartPanX + deltaX,
      state.mapDragStartPanY + deltaY,
    );
    state.mapPanX = clamped.x;
    state.mapPanY = clamped.y;
    applyMapPan();
    event.preventDefault();
  });
  refs.mapContainer.addEventListener("pointerup", (event) => {
    if (event.pointerId === state.mapDragPointerId) {
      if (refs.mapContainer.hasPointerCapture?.(event.pointerId)) {
        refs.mapContainer.releasePointerCapture?.(event.pointerId);
      }
      releaseMapDrag();
    }
  });
  refs.mapContainer.addEventListener("pointercancel", releaseMapDrag);
  refs.mapContainer.addEventListener("lostpointercapture", releaseMapDrag);
  refs.mapContainer.addEventListener("click", (event) => {
    if (!shouldSuppressMapClick()) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    state.mapDragSuppressUntil = 0;
  }, true);
}

function releaseCardsDrag() {
  if (!state.cardsDragActive) {
    return;
  }
  state.cardsDragActive = false;
  state.cardsDragPointerId = -1;
  refs.cardsList.classList.remove("is-dragging");
  if (state.cardsDragMoved) {
    state.cardsDragSuppressUntil = performance.now() + 180;
  }
  state.cardsDragMoved = false;
}

function bindCardsDragScroll() {
  const DRAG_THRESHOLD = 6;
  refs.cardsList.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "touch") {
      return;
    }
    if (event.button !== 0) {
      return;
    }
    state.cardsDragActive = true;
    state.cardsDragPointerId = event.pointerId;
    state.cardsDragStartX = event.clientX;
    state.cardsDragStartY = event.clientY;
    state.cardsDragStartScrollTop = refs.cardsList.scrollTop;
    state.cardsDragStartScrollLeft = refs.cardsList.scrollLeft;
    state.cardsDragMoved = false;
  });
  refs.cardsList.addEventListener("pointermove", (event) => {
    if (!state.cardsDragActive || event.pointerId !== state.cardsDragPointerId) {
      return;
    }
    const deltaX = event.clientX - state.cardsDragStartX;
    const deltaY = event.clientY - state.cardsDragStartY;
    if (!state.cardsDragMoved && Math.hypot(deltaX, deltaY) >= DRAG_THRESHOLD) {
      state.cardsDragMoved = true;
      refs.cardsList.classList.add("is-dragging");
      refs.cardsList.setPointerCapture?.(event.pointerId);
    }
    if (!state.cardsDragMoved) {
      return;
    }
    refs.cardsList.scrollTop = state.cardsDragStartScrollTop - deltaY;
    refs.cardsList.scrollLeft = state.cardsDragStartScrollLeft - deltaX;
    event.preventDefault();
  });
  refs.cardsList.addEventListener("pointerup", (event) => {
    if (event.pointerId === state.cardsDragPointerId) {
      if (refs.cardsList.hasPointerCapture?.(event.pointerId)) {
        refs.cardsList.releasePointerCapture?.(event.pointerId);
      }
      releaseCardsDrag();
    }
  });
  refs.cardsList.addEventListener("pointercancel", releaseCardsDrag);
  refs.cardsList.addEventListener("lostpointercapture", releaseCardsDrag);
  refs.cardsList.addEventListener("click", (event) => {
    if (!shouldSuppressCardClick()) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    state.cardsDragSuppressUntil = 0;
  }, true);
}

function renderCards(items = getVisibleCollections().cards) {
  const renderKey = `${state.visibleCollectionsKey}|cards|${items.length}`;
  if (state.cardsRenderKey === renderKey) {
    refs.objectsCounter.textContent = String(items.length);
    return;
  }
  state.cardsRenderKey = renderKey;
  refs.objectsCounter.textContent = String(items.length);
  refs.cardsList.replaceChildren();
  if (!items.length) {
    refs.cardsList.appendChild(createElement("div", "empty-state", "По текущим фильтрам объекты не найдены."));
    return;
  }
  const listFragment = document.createDocumentFragment();
  items.forEach((item) => {
    const fragment = refs.cardTemplate.content.cloneNode(true);
    const card = fragment.querySelector(".object-card");
    const media = fragment.querySelector(".object-card-media");
    const type = fragment.querySelector(".object-type");
    const title = fragment.querySelector(".object-card-title");
    const copy = fragment.querySelector(".object-card-copy");
    const palette = getCategoryPalette(item.category);
    card.dataset.objectId = String(getObjectId(item));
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
    listFragment.appendChild(fragment);
  });
  refs.cardsList.appendChild(listFragment);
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

function renderDistrictCharts(items = getVisibleCollections().charts) {
  if (!state.svgRoot) {
    return;
  }
  const chartsVisible = state.legend.objectsCharts !== false;
  const chartEntries = getLegendModeEntries();
  const countsByDistrict = getDistrictChartCounts(items);

  state.districtSlotMap.forEach((slot, district) => {
    slot.setAttribute("pointer-events", "none");
    const isHidden = Boolean(state.activeDistrict || state.activeObjectId) || !chartsVisible;
    const isMuted = Boolean(state.activeDistrict && state.activeDistrict !== district);
    slot.classList.toggle("is-hidden", isHidden);
    slot.classList.toggle("is-muted", isMuted);
    const counts = countsByDistrict.get(district) || {};
    const signature = isHidden
      ? `hidden|${Number(isMuted)}`
      : `visible|${state.chartMode}|${chartEntries.map((entry) => counts[entry.key] || 0).join(",")}`;
    if (slot.dataset.chartSignature === signature) {
      return;
    }
    slot.dataset.chartSignature = signature;
    slot.replaceChildren();
    if (isHidden) {
      return;
    }
    const radius = Number(slot.getAttribute("data-radius") || "24");
    const innerRadius = Math.max(8, radius * 0.52);
    const total = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
    const chartFragment = document.createDocumentFragment();
    const base = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    base.setAttribute("cx", "0");
    base.setAttribute("cy", "0");
    base.setAttribute("r", String(radius));
    base.setAttribute("class", "district-chart-base");
    base.setAttribute("pointer-events", "none");
    chartFragment.appendChild(base);
    let startAngle = 0;
    chartEntries.forEach((entry) => {
      const count = counts[entry.key] || 0;
      if (!count || !total) {
        return;
      }
      const endAngle = startAngle + (count / total) * 360;
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", donutSlicePath(radius, innerRadius, startAngle, endAngle));
      path.setAttribute("fill", entry.palette.accent);
      path.setAttribute("class", "district-chart-segment");
      path.setAttribute("pointer-events", "none");
      chartFragment.appendChild(path);
      startAngle = endAngle;
    });
    const core = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    core.setAttribute("cx", "0");
    core.setAttribute("cy", "0");
    core.setAttribute("r", String(Math.max(6, innerRadius - 1.2)));
    core.setAttribute("class", "district-chart-core");
    core.setAttribute("pointer-events", "none");
    chartFragment.appendChild(core);
    const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
    label.setAttribute("x", "0");
    label.setAttribute("y", "2");
    label.setAttribute("class", "district-chart-total");
    label.setAttribute("pointer-events", "none");
    label.textContent = String(total);
    chartFragment.appendChild(label);
    slot.appendChild(chartFragment);
  });
}

function applyScaleAroundAnchor(node, inverseScale, anchorX = 0, anchorY = 0) {
  if (!node) {
    return;
  }
  const baseTransform = node.dataset.baseTransform ?? node.getAttribute("transform") ?? "";
  if (node.dataset.baseTransform === undefined) {
    node.dataset.baseTransform = baseTransform;
  }
  if (Math.abs(inverseScale - 1) < 0.001) {
    if (baseTransform) {
      node.setAttribute("transform", baseTransform);
    } else {
      node.removeAttribute("transform");
    }
    return;
  }
  const compensation = anchorX || anchorY
    ? `translate(${anchorX} ${anchorY}) scale(${inverseScale}) translate(${-anchorX} ${-anchorY})`
    : `scale(${inverseScale})`;
  node.setAttribute("transform", baseTransform ? `${baseTransform} ${compensation}` : compensation);
}

function syncMarkerScale(force = false) {
  const scale = Math.max(1, state.transform.scale || 1);
  const inverseScale = 1 / scale;
  const markerVisualScale = 1 / Math.pow(scale, 0.82);
  const hitScale = 1 / Math.pow(scale, 0.7);
  if (
    !force
    && state.lastInverseScale !== null
    && state.lastHitScale !== null
    && Math.abs(state.lastInverseScale - markerVisualScale) < 0.0005
    && Math.abs(state.lastHitScale - hitScale) < 0.0005
  ) {
    return;
  }
  state.lastInverseScale = markerVisualScale;
  state.lastHitScale = hitScale;
  state.districtLabelNodes.forEach((node) => {
    applyScaleAroundAnchor(
      node,
      inverseScale,
      Number(node.getAttribute("x") || "0"),
      Number(node.getAttribute("y") || "0"),
    );
  });
  state.settlementLabelNodes.forEach((node) => {
    applyScaleAroundAnchor(
      node,
      inverseScale,
      Number(node.getAttribute("x") || "0"),
      Number(node.getAttribute("y") || "0"),
    );
  });
  state.settlementPointNodes.forEach((node) => {
    applyScaleAroundAnchor(
      node,
      inverseScale,
      Number(node.getAttribute("cx") || "0"),
      Number(node.getAttribute("cy") || "0"),
    );
  });
  state.districtSlotMap.forEach((slot) => {
    applyScaleAroundAnchor(slot, inverseScale, 0, 0);
  });
  state.objectMarkerVisualNodes.forEach((node) => {
    node.setAttribute("transform", `scale(${markerVisualScale})`);
  });
  state.objectMarkerHitNodes.forEach((node) => {
    node.setAttribute("transform", `scale(${hitScale})`);
  });
}

function trimMarkerLabel(value, limit = 28) {
  const normalized = String(value || "").trim();
  if (normalized.length <= limit) {
    return normalized;
  }
  return `${normalized.slice(0, Math.max(0, limit - 3)).trim()}...`;
}

function renderMarkers(items = getVisibleCollections().cards) {
  if (!state.objectLayer) {
    return;
  }
  const activeObjectId = Number(state.activeObjectId || 0);
  const visibleMarkerIds = [];
  items.forEach((item) => {
    const objectId = getObjectId(item);
    if (!Number.isFinite(Number(item.map_x)) || !Number.isFinite(Number(item.map_y))) {
      return;
    }
    if (activeObjectId && objectId !== activeObjectId) {
      return;
    }
    visibleMarkerIds.push(objectId);
  });
  const renderKey = [
    state.visibleCollectionsKey,
    state.legend.objectsCharts !== false ? 1 : 0,
    state.activeDistrict || "",
    activeObjectId,
    visibleMarkerIds.join(","),
  ].join("|");
  if (state.markersRenderKey === renderKey) {
    return;
  }
  state.markersRenderKey = renderKey;
  state.objectLayer.replaceChildren();
  refreshMarkerScaleCaches();
  if ((!state.activeDistrict && !state.activeObjectId) || state.legend.objectsCharts === false || !visibleMarkerIds.length) {
    return;
  }
  const markerFragment = document.createDocumentFragment();
  items.forEach((item) => {
    if (!Number.isFinite(Number(item.map_x)) || !Number.isFinite(Number(item.map_y))) {
      return;
    }
    const objectId = getObjectId(item);
    if (activeObjectId && objectId !== activeObjectId) {
      return;
    }
    const palette = getCategoryPalette(item.category);
    const marker = document.createElementNS("http://www.w3.org/2000/svg", "g");
    marker.setAttribute("class", "map-object-marker");
    marker.classList.toggle("is-selected", activeObjectId === objectId);
    marker.dataset.objectId = String(objectId);
    marker.setAttribute("transform", `translate(${Number(item.map_x)} ${Number(item.map_y)})`);
    marker.setAttribute("pointer-events", "all");
    const hit = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    hit.setAttribute("cx", "0");
    hit.setAttribute("cy", "-10");
    hit.setAttribute("r", activeObjectId === objectId ? "28" : "24");
    hit.setAttribute("class", "map-object-marker-hit");
    hit.setAttribute("pointer-events", "all");
    const visual = document.createElementNS("http://www.w3.org/2000/svg", "g");
    visual.setAttribute("class", "map-object-marker-visual");
    visual.setAttribute("pointer-events", "none");
    const shadow = document.createElementNS("http://www.w3.org/2000/svg", "ellipse");
    shadow.setAttribute("cx", "0");
    shadow.setAttribute("cy", "4");
    shadow.setAttribute("rx", activeObjectId === objectId ? "11" : "9");
    shadow.setAttribute("ry", activeObjectId === objectId ? "4.2" : "3.4");
    shadow.setAttribute("class", "map-object-marker-shadow");
    const halo = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    halo.setAttribute("cx", "0");
    halo.setAttribute("cy", "-17");
    halo.setAttribute("r", activeObjectId === objectId ? "15" : "13");
    halo.setAttribute("class", "map-object-marker-halo");
    const body = document.createElementNS("http://www.w3.org/2000/svg", "path");
    body.setAttribute("d", "M 0 0 C -7 -5 -11 -11 -11 -17 C -11 -25 -6 -30 0 -30 C 6 -30 11 -25 11 -17 C 11 -11 7 -5 0 0 Z");
    body.setAttribute("class", "map-object-marker-body");
    const core = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    core.setAttribute("cx", "0");
    core.setAttribute("cy", "-17");
    core.setAttribute("r", activeObjectId === objectId ? "6.6" : "5.6");
    core.setAttribute("class", "map-object-marker-core");
    core.setAttribute("fill", palette.accent);
    const coreDot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    coreDot.setAttribute("cx", "0");
    coreDot.setAttribute("cy", "-17");
    coreDot.setAttribute("r", activeObjectId === objectId ? "2.1" : "1.8");
    coreDot.setAttribute("class", "map-object-marker-dot");
    visual.append(shadow, halo, body, core, coreDot);
    if (activeObjectId === objectId) {
      const labelText = trimMarkerLabel(item.name);
      const labelWidth = Math.min(220, Math.max(104, labelText.length * 6.6 + 22));
      const labelBox = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      labelBox.setAttribute("x", String(-labelWidth / 2));
      labelBox.setAttribute("y", "-56");
      labelBox.setAttribute("width", String(labelWidth));
      labelBox.setAttribute("height", "22");
      labelBox.setAttribute("rx", "11");
      labelBox.setAttribute("class", "map-object-marker-label-box");
      const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
      label.setAttribute("x", "0");
      label.setAttribute("y", "-41");
      label.setAttribute("class", "map-object-marker-label");
      label.textContent = labelText;
      visual.append(labelBox, label);
    }
    marker.append(hit, visual);
    marker.addEventListener("pointerover", (event) => showMarkerPreview(item, event));
    marker.addEventListener("pointermove", moveMarkerPreview);
    marker.addEventListener("pointerout", (event) => {
      const nextTarget = event.relatedTarget instanceof Element ? event.relatedTarget.closest(".map-object-marker") : null;
      if (nextTarget !== marker) {
        hideMarkerPreview();
      }
    });
    marker.addEventListener("click", (event) => {
      event.stopPropagation();
      hideMarkerPreview();
      openModal(item);
    });
    markerFragment.appendChild(marker);
  });
  state.objectLayer.appendChild(markerFragment);
  refreshMarkerScaleCaches();
  syncMarkerScale(true);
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
  return collections;
}

function clearActiveObjectSelection() {
  state.activeObjectId = null;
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

function setActiveDistrictVisualState() {
  if (!state.svgRoot) {
    return;
  }
  state.districtNodes.forEach((nodes, district) => {
    const muted = Boolean(state.activeDistrict && state.activeDistrict !== district);
    nodes.forEach((node) => {
      if (node.classList.contains("district-fill") || node.classList.contains("district-border") || node.classList.contains("district-label")) {
        node.classList.toggle("is-muted", muted);
      }
      if (node.classList.contains("district-zone")) {
        node.classList.toggle("is-active", state.activeDistrict === district);
      }
      if (node.classList.contains("district-label")) {
        node.classList.toggle("is-active", state.activeDistrict === district);
      }
    });
  });
  mapQueryAll(".inactive-district-overlay").forEach((node) => {
    const district = node.getAttribute("data-district") || "";
    node.classList.toggle("is-visible", Boolean(state.activeDistrict && state.activeDistrict !== district));
  });
}

function animateTransform(target) {
  if (state.transformFrame) {
    cancelAnimationFrame(state.transformFrame);
    state.transformFrame = 0;
  }
  const start = { ...state.transform };
  const startedAt = performance.now();
  const duration = 260;
  const tick = (now) => {
    const progress = Math.min(1, (now - startedAt) / duration);
    const eased = progress < 0.5
      ? 4 * progress * progress * progress
      : 1 - Math.pow(-2 * progress + 2, 3) / 2;
    state.transform = clampTransform({
      x: start.x + (target.x - start.x) * eased,
      y: start.y + (target.y - start.y) * eased,
      width: start.width + (target.width - start.width) * eased,
      height: start.height + (target.height - start.height) * eased,
      scale: start.scale + (target.scale - start.scale) * eased,
    });
    applyTransform();
    if (progress < 1) {
      state.transformFrame = requestAnimationFrame(tick);
      return;
    }
    state.transformFrame = 0;
  };
  state.transformFrame = requestAnimationFrame(tick);
}

function clampTransform(transform) {
  if (!state.baseViewBox) {
    return transform;
  }
  const base = state.baseViewBox;
  const width = Math.min(base.width, Math.max(1, transform.width));
  const height = Math.min(base.height, Math.max(1, transform.height));
  const focusBounds = state.mapBounds
    && width <= state.mapBounds.width
    && height <= state.mapBounds.height
    ? state.mapBounds
    : base;
  const maxX = focusBounds.x + focusBounds.width - width;
  const maxY = focusBounds.y + focusBounds.height - height;
  const x = Math.min(maxX, Math.max(focusBounds.x, transform.x));
  const y = Math.min(maxY, Math.max(focusBounds.y, transform.y));
  return {
    x,
    y,
    width,
    height,
    scale: base.width / Math.max(1, width),
  };
}

function applyTransform() {
  if (!state.svgRoot) {
    syncMapResetButton();
    return;
  }
  state.transform = clampTransform(state.transform);
  state.svgRoot.setAttribute(
    "viewBox",
    `${state.transform.x} ${state.transform.y} ${state.transform.width} ${state.transform.height}`,
  );
  syncMarkerScale();
  applyMapPan();
}

function getMapMetrics() {
  if (!state.svgRoot || !state.baseViewBox) {
    return null;
  }
  const home = state.homeViewBox || state.baseViewBox;
  const renderedWidth = refs.mapViewport?.clientWidth || refs.mapContainer?.clientWidth || Number(home.width) || 1920;
  const renderedHeight = refs.mapViewport?.clientHeight || refs.mapContainer?.clientHeight || Number(home.height) || 1080;
  const viewWidth = Number(home.width) || 1920;
  const viewHeight = Number(home.height) || 1080;
  return {
    viewWidth,
    viewHeight,
    renderedWidth,
    renderedHeight,
    unitX: renderedWidth / Math.max(1, viewWidth),
    unitY: renderedHeight / Math.max(1, viewHeight),
  };
}

function updateMapViewportSize() {
  if (!refs.mapContainer || !refs.mapViewport) {
    return;
  }
  const rect = refs.mapContainer.getBoundingClientRect();
  if (!rect.width || !rect.height) {
    return;
  }
  const metrics = getMapMetrics();
  const aspect = metrics ? metrics.viewWidth / Math.max(1, metrics.viewHeight) : 16 / 9;
  const availableWidth = Math.max(0, rect.width);
  const availableHeight = Math.max(0, rect.height);
  let width = availableWidth;
  let height = width / aspect;
  if (height > availableHeight) {
    height = availableHeight;
    width = height * aspect;
  }
  refs.mapViewport.style.width = `${Math.max(0, width)}px`;
  refs.mapViewport.style.height = `${Math.max(0, height)}px`;
  refreshViewportMetrics();
}

function scheduleLayoutSync() {
  if (state.layoutSyncFrame) {
    return;
  }
  state.layoutSyncFrame = requestAnimationFrame(() => {
    state.layoutSyncFrame = 0;
    if (!state.svgRoot) {
      return;
    }
    updateMapViewportSize();
  });
}

function bindMapLayoutObserver() {
  if (!refs.mapContainer || typeof ResizeObserver === "undefined") {
    return;
  }
  const observer = new ResizeObserver(() => {
    scheduleLayoutSync();
  });
  observer.observe(refs.mapContainer);
}

function scheduleViewportSync() {
  if (state.resizeSyncFrame) {
    return;
  }
  state.resizeSyncFrame = requestAnimationFrame(() => {
    state.resizeSyncFrame = 0;
    if (window.innerWidth <= 960) {
      document.body.classList.remove("filters-collapsed", "legend-collapsed");
      refs.filtersPanel.classList.add("is-open");
      refs.legendPanel.classList.add("is-open");
    }
    syncPanelButtons();
    syncMapViewport(false);
  });
}

function syncMapViewport(animate = false) {
  updateMapViewportSize();
  const activeObject = getActiveObject();
  if (activeObject) {
    focusObject(activeObject, animate);
    return;
  }
  if (state.activeDistrict) {
    focusDistrict(state.activeDistrict, animate);
    return;
  }
  if (!state.baseViewBox) {
    return;
  }
  state.homeViewBox = buildHomeViewBox() || state.baseViewBox;
  const target = clampTransform({ ...state.homeViewBox, scale: 1 });
  if (animate) {
    animateTransform(target);
    return;
  }
  if (state.transformFrame) {
    cancelAnimationFrame(state.transformFrame);
    state.transformFrame = 0;
  }
  state.transform = target;
  applyTransform();
}

function focusDistrict(district, animate = true) {
  if (!state.svgRoot || !state.baseViewBox) {
    return;
  }
  const zone = mapQuery(`.district-zone[data-name="${CSS.escape(district)}"]`);
  if (!zone) {
    state.transform = { ...state.baseViewBox, scale: 1 };
    applyTransform();
    return;
  }
  const bbox = zone.getBBox();
  const viewBox = state.baseViewBox;
  const bboxRatio = Math.max(bbox.width / Math.max(1, viewBox.width), bbox.height / Math.max(1, viewBox.height));
  const compactDistrict = bboxRatio < 0.12;
  const paddingX = Math.max(18, bbox.width * (compactDistrict ? 0.1 : 0.075));
  const paddingY = Math.max(18, bbox.height * (compactDistrict ? 0.12 : 0.085));
  const maxScale = compactDistrict ? 10.5 : 8.6;
  const aspect = getViewportAspect();
  let targetWidth = bbox.width + paddingX * 2;
  let targetHeight = bbox.height + paddingY * 2;
  if (targetWidth / Math.max(1, targetHeight) > aspect) {
    targetHeight = targetWidth / aspect;
  } else {
    targetWidth = targetHeight * aspect;
  }
  const minWidth = viewBox.width / maxScale;
  const minHeight = viewBox.height / maxScale;
  targetWidth = Math.min(viewBox.width, Math.max(minWidth, targetWidth));
  targetHeight = Math.min(viewBox.height, Math.max(minHeight, targetHeight));
  const centerX = bbox.x + bbox.width / 2;
  const centerY = bbox.y + bbox.height / 2;
  const maxX = viewBox.x + viewBox.width - targetWidth;
  const maxY = viewBox.y + viewBox.height - targetHeight;
  const target = {
    x: Math.min(maxX, Math.max(viewBox.x, centerX - targetWidth / 2)),
    y: Math.min(maxY, Math.max(viewBox.y, centerY - targetHeight / 2)),
    width: targetWidth,
    height: targetHeight,
    scale: viewBox.width / Math.max(1, targetWidth),
  };
  const adjustedTarget = clampTransform(applyViewportSafeInsets(target));
  resetMapPan();
  if (animate) {
    animateTransform(adjustedTarget);
    return;
  }
  if (state.transformFrame) {
    cancelAnimationFrame(state.transformFrame);
    state.transformFrame = 0;
  }
  state.transform = adjustedTarget;
  applyTransform();
}

function focusObject(item, animate = true) {
  if (!item || !state.baseViewBox) {
    return false;
  }
  const objectId = getObjectId(item);
  const pointX = Number(item.map_x);
  const pointY = Number(item.map_y);
  if (!objectId || !Number.isFinite(pointX) || !Number.isFinite(pointY)) {
    return false;
  }
  state.activeObjectId = objectId;
  describeCurrentScope();
  renderFilteredState({ cards: false });
  const viewBox = state.baseViewBox;
  const aspect = getViewportAspect();
  const maxScale = 12.5;
  let targetWidth = Math.max(viewBox.width / maxScale, 140);
  let targetHeight = targetWidth / Math.max(0.01, aspect);
  if (targetHeight < 84) {
    targetHeight = 84;
    targetWidth = targetHeight * aspect;
  }
  if (targetWidth > viewBox.width) {
    targetWidth = viewBox.width;
    targetHeight = targetWidth / Math.max(0.01, aspect);
  }
  if (targetHeight > viewBox.height) {
    targetHeight = viewBox.height;
    targetWidth = targetHeight * aspect;
  }
  const target = {
    x: pointX - targetWidth / 2,
    y: pointY - targetHeight / 2,
    width: targetWidth,
    height: targetHeight,
    scale: viewBox.width / Math.max(1, targetWidth),
  };
  const adjustedTarget = clampTransform(applyViewportSafeInsets(target));
  resetMapPan();
  if (animate) {
    animateTransform(adjustedTarget);
  } else {
    if (state.transformFrame) {
      cancelAnimationFrame(state.transformFrame);
      state.transformFrame = 0;
    }
    state.transform = adjustedTarget;
    applyTransform();
  }
  setMapState(`Выбран объект: ${item.name}`);
  return true;
}

function resetMapFocus() {
  if (!state.baseViewBox) {
    return;
  }
  if (state.transformFrame) {
    cancelAnimationFrame(state.transformFrame);
    state.transformFrame = 0;
  }
  state.homeViewBox = buildHomeViewBox() || state.baseViewBox;
  resetMapPan();
  animateTransform({ ...state.homeViewBox, scale: 1 });
}

function clearDistrictSelection() {
  state.activeDistrict = null;
  clearActiveObjectSelection();
  describeCurrentScope();
  setActiveDistrictVisualState();
  renderFilteredState();
  hideMarkerPreview();
  updateUrlState();
  resetMapFocus();
  setMapState("Показана общая карта области");
}

function toggleDistrict(district) {
  state.activeDistrict = state.activeDistrict === district ? null : district;
  clearActiveObjectSelection();
  describeCurrentScope();
  setActiveDistrictVisualState();
  renderFilteredState();
  updateUrlState();
  if (state.activeDistrict) {
    focusDistrict(state.activeDistrict);
    setMapState(`Выбран район: ${state.activeDistrict}`);
  } else {
    clearDistrictSelection();
  }
}

function applyFilters() {
  const activeObjectChanged = syncActiveObjectSelection();
  describeCurrentScope();
  renderFilteredState();
  hideMarkerPreview();
  if (activeObjectChanged && state.activeDistrict) {
    focusDistrict(state.activeDistrict, false);
  } else if (activeObjectChanged) {
    syncMapViewport(false);
  }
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

function renderMarkerPreview(item) {
  const preview = ensureHoverPreview();
  if (state.previewObjectId === getObjectId(item) && state.previewRect) {
    return preview;
  }
  const palette = getCategoryPalette(item.category);
  preview.replaceChildren();
  const media = createElement("div", "object-hover-preview-media");
  if (item.cover_photo?.src) {
    const image = document.createElement("img");
    image.src = item.cover_photo.src;
    image.alt = item.cover_photo.alt || item.name;
    image.decoding = "async";
    media.appendChild(image);
  }
  const body = createElement("div", "object-hover-preview-body");
  const type = createElement("div", "object-hover-preview-type", item.category);
  type.style.background = palette.soft;
  type.style.color = palette.text;
  body.appendChild(type);
  body.appendChild(createElement("div", "object-hover-preview-title", item.name));
  body.appendChild(createElement("div", "object-hover-preview-copy", item.description_preview || item.stage || item.locality || ""));
  preview.append(media, body);
  state.previewObjectId = getObjectId(item);
  state.previewRect = null;
  return preview;
}

function positionMarkerPreview(clientX, clientY) {
  const preview = ensureHoverPreview();
  const offset = 18;
  const rect = state.previewRect || preview.getBoundingClientRect();
  state.previewRect = rect;
  let left = clientX + offset;
  let top = clientY + offset;
  if (left + rect.width > window.innerWidth - 12) {
    left = clientX - rect.width - offset;
  }
  if (top + rect.height > window.innerHeight - 12) {
    top = clientY - rect.height - offset;
  }
  preview.style.left = `${Math.max(12, left)}px`;
  preview.style.top = `${Math.max(12, top)}px`;
}

function showMarkerPreview(item, event) {
  const preview = renderMarkerPreview(item);
  preview.classList.add("is-visible");
  state.previewClientX = event.clientX;
  state.previewClientY = event.clientY;
  if (!state.previewMoveFrame) {
    state.previewMoveFrame = requestAnimationFrame(() => {
      state.previewMoveFrame = 0;
      positionMarkerPreview(state.previewClientX, state.previewClientY);
    });
  }
}

function moveMarkerPreview(event) {
  if (!refs.objectPreview || !refs.objectPreview.classList.contains("is-visible")) {
    return;
  }
  state.previewClientX = event.clientX;
  state.previewClientY = event.clientY;
  if (state.previewMoveFrame) {
    return;
  }
  state.previewMoveFrame = requestAnimationFrame(() => {
    state.previewMoveFrame = 0;
    positionMarkerPreview(state.previewClientX, state.previewClientY);
  });
}

function hideMarkerPreview() {
  if (!refs.objectPreview) {
    return;
  }
  if (state.previewMoveFrame) {
    cancelAnimationFrame(state.previewMoveFrame);
    state.previewMoveFrame = 0;
  }
  refs.objectPreview.classList.remove("is-visible");
  state.previewObjectId = null;
  state.previewRect = null;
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
  const placeholder = createElement("div", "empty-state", fallbackText);
  return placeholder;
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
  copy.appendChild(createElement("div", "modal-photo-caption", photo.caption || detail.locality));
  meta.appendChild(copy);
  meta.appendChild(
    createElement("div", "modal-photo-updated", photo.updated_at ? `Обновлено: ${photo.updated_at}` : "Дата не указана"),
  );
  return meta;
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
    caption.textContent = photo.caption || detail.locality;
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
  state.modalPhotoIndex = Math.min(state.modalPhotoIndex, photos.length - 1);
  const photo = photos[state.modalPhotoIndex];
  refs.modalContent.innerHTML = "";

  const head = createElement("div", "modal-head");
  const headCopy = createElement("div", "modal-head-copy");
  headCopy.appendChild(createElement("div", "modal-kicker", `${detail.category} · ${detail.year}`));
  headCopy.appendChild(createElement("h2", "modal-title", detail.name));
  headCopy.appendChild(createElement("p", "modal-subtitle", `${detail.locality} · ${detail.district}`));
  const status = createElement("div", "modal-status", detail.status);
  status.style.background = `${statusColor}18`;
  status.style.color = statusColor;
  status.style.border = `1px solid ${statusColor}55`;
  head.append(headCopy, status);
  refs.modalContent.appendChild(head);

  const columns = createElement("div", "modal-columns");
  const leftColumn = createElement("div", "modal-column");
  const rightColumn = createElement("div", "modal-column");
  const media = createElement("section", "modal-media");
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
  media.appendChild(frame);
  media.appendChild(buildModalPhotoMeta(detail, photo));
  if (photos.length > 1) {
    const dots = createElement("div", "modal-slider-dots");
    photos.forEach((_, index) => {
      const dot = createElement("button", `modal-slider-dot${index === state.modalPhotoIndex ? " is-active" : ""}`);
      dot.type = "button";
      dot.setAttribute("aria-label", `Показать фото ${index + 1}`);
      dot.addEventListener("click", () => setModalPhotoIndex(detail, index));
      dots.appendChild(dot);
    });
    media.appendChild(dots);
  }
  const voteRow = createElement("div", "vote-row");
  const likeButton = buildVoteButton("like", feedback.likes, feedback.user_vote === "like", state.feedbackBusy || feedback.can_vote === false);
  const dislikeButton = buildVoteButton("dislike", feedback.dislikes, feedback.user_vote === "dislike", state.feedbackBusy || feedback.can_vote === false);
  likeButton.addEventListener("click", () => handleFeedback(detail, "like"));
  dislikeButton.addEventListener("click", () => handleFeedback(detail, "dislike"));
  voteRow.append(likeButton, dislikeButton);
  media.appendChild(voteRow);
  media.appendChild(createElement("div", "vote-note", feedback.can_vote === false ? "Ваш голос уже учтён" : "Проголосовать можно только один раз"));
  leftColumn.appendChild(media);

  const facts = createElement("section", "modal-facts");
  facts.appendChild(createElement("div", "modal-section-title", "Статус и прогресс"));
  facts.appendChild(createElement("div", "modal-body", detail.stage || "Этап уточняется"));
  const track = createElement("div", "modal-progress-track");
  const fill = createElement("div", "modal-progress-fill");
  fill.style.width = `${detail.progress || 0}%`;
  track.appendChild(fill);
  facts.appendChild(track);
  const progressMeta = createElement("div", "modal-progress-meta");
  progressMeta.appendChild(createElement("div", "modal-progress-copy", `${detail.start_date || "—"} → ${detail.deadline || "—"}`));
  progressMeta.appendChild(createElement("div", "modal-progress-value", `${detail.progress || 0}%`));
  facts.appendChild(progressMeta);
  const factsGrid = createElement("div", "modal-facts-grid");
  [
    ["Заказчик", detail.customer || "—"],
    ["Подрядчик", detail.contractor || "—"],
    ["Ответственный", detail.responsible || "—"],
    ["Куратор", detail.supervisor || "—"],
    ["Обновлено", detail.updated_at || "—"],
    ["Бюджет", detail.budget || "—"],
  ].forEach(([label, value]) => {
    const fact = createElement("article", "modal-fact");
    fact.appendChild(createElement("div", "modal-fact-label", label));
    fact.appendChild(createElement("div", "modal-fact-value", value));
    factsGrid.appendChild(fact);
  });
  facts.appendChild(factsGrid);
  rightColumn.appendChild(facts);

  const summary = createElement("section", "modal-summary");
  summary.appendChild(createElement("div", "modal-section-title", "Описание объекта"));
  summary.appendChild(createElement("div", "modal-body", detail.description || "Описание будет добавлено позже."));
  leftColumn.appendChild(summary);

  const note = createElement("section", "modal-note");
  note.appendChild(createElement("div", "modal-section-title", "Риски"));
  note.appendChild(createElement("div", "modal-note-body", detail.risk || "Существенные риски не выделены."));
  const tagsList = Array.isArray(detail.tags) ? detail.tags.filter(Boolean) : [];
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
  rightColumn.appendChild(note);

  columns.append(leftColumn, rightColumn);
  refs.modalContent.appendChild(columns);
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
  requestAnimationFrame(() => syncMapViewport(true));
  if (state.panelSyncTimer) {
    window.clearTimeout(state.panelSyncTimer);
  }
  state.panelSyncTimer = window.setTimeout(() => {
    syncMapViewport(false);
    state.panelSyncTimer = 0;
  }, 260);
}

function syncSummaryFeedback(objectId, feedback) {
  state.objects = state.objects.map((item) => (
    getObjectId(item) === objectId
      ? { ...item, likes: feedback.likes, dislikes: feedback.dislikes }
      : item
  ));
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
  if (!result.ok && result.status !== 409) {
    detail.feedback = current;
    renderModal(detail);
    return;
  }
  detail.feedback = result.payload;
  detail.likes = result.payload.likes;
  detail.dislikes = result.payload.dislikes;
  state.detailCache.set(objectId, detail);
  syncSummaryFeedback(objectId, result.payload);
  renderModal(detail);
}

function bindGlobalUi() {
  refs.searchInput.addEventListener("input", (event) => {
    const nextValue = event.target.value;
    if (state.searchInputTimer) {
      window.clearTimeout(state.searchInputTimer);
    }
    state.searchInputTimer = window.setTimeout(() => {
      state.search = nextValue;
      state.searchInputTimer = 0;
      applyFilters();
    }, 110);
  });
  refs.categorySelect.addEventListener("change", (event) => {
    state.activeCategory = event.target.value;
    applyFilters();
  });
  refs.statusSelect.addEventListener("change", (event) => {
    state.activeStatus = event.target.value;
    applyFilters();
  });
  refs.sortSelect.addEventListener("change", (event) => {
    state.sort = event.target.value;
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
  refs.filtersToggle.addEventListener("click", () => setPanelState("filters", !refs.filtersPanel.classList.contains("is-open")));
  refs.legendToggle.addEventListener("click", () => setPanelState("legend", !refs.legendPanel.classList.contains("is-open")));
  refs.filtersRestore?.addEventListener("click", () => setPanelState("filters", true));
  refs.legendRestore?.addEventListener("click", () => setPanelState("legend", true));
  refs.mapResetButton?.addEventListener("click", () => {
    if (state.activeDistrict) {
      clearDistrictSelection();
      return;
    }
    clearActiveObjectSelection();
    renderFilteredState({ cards: false });
    resetMapPan();
    syncMapViewport(false);
    hideMarkerPreview();
    setMapState("Показана общая карта области");
  });
  refs.cardsList.addEventListener("click", (event) => {
    if (shouldSuppressCardClick()) {
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    const card = event.target instanceof Element ? event.target.closest(".object-card[data-object-id]") : null;
    if (!card) {
      return;
    }
    const item = getObjectById(card.dataset.objectId);
    if (item) {
      focusObject(item);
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
  window.addEventListener("resize", () => {
    scheduleViewportSync();
  });
  refs.mapContainer.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element) || (!state.activeDistrict && !state.activeObjectId)) {
      return;
    }
    if (target.closest(".district-zone, .district-fill, .district-border, .district-label, .district-chart-slot, .map-object-marker")) {
      return;
    }
    if (state.activeDistrict) {
      clearDistrictSelection();
      return;
    }
    clearActiveObjectSelection();
    renderFilteredState({ cards: false });
    hideMarkerPreview();
    syncMapViewport(true);
    setMapState("Показана общая карта области");
  });
}

async function init() {
  setMapState("Загрузка карты…");
  bindGlobalUi();
  bindMapDragPan();
  bindCardsDragScroll();
  bindMapLayoutObserver();
  try {
    const [payload] = await Promise.all([fetchObjectSummaries(), injectMapSvg()]);
    state.objects = Array.isArray(payload?.objects) ? payload.objects : [];
    if (Array.isArray(payload?.categories)) {
      state.availableCategories = payload.categories;
    }
    state.objectsVersion += 1;
    invalidateObjectCaches();
    populateFilterControls();
    renderLegend();
    describeCurrentScope();
    applyLegendVisibility();
    renderFilteredState();
    setActiveDistrictVisualState();
    syncMapViewport(false);
    syncPanelButtons();
    setMapState("Показана общая карта области");
    const initialDistrict = state.initialDistrict.trim();
    if (initialDistrict && state.districtNodes.has(initialDistrict)) {
      toggleDistrict(initialDistrict);
    }
    if (state.initialObjectId > 0) {
      const initialObject = state.objects.find((item) => getObjectId(item) === state.initialObjectId);
      if (initialObject) {
        if ((!state.activeDistrict || initialObject.district !== state.activeDistrict) && state.districtNodes.has(initialObject.district)) {
          toggleDistrict(initialObject.district);
        }
        focusObject(initialObject, false);
        await openModal(initialObject);
      }
    }
  } catch (error) {
    console.error(error);
    setMapState("Не удалось загрузить карту и данные.");
    refs.cardsList.innerHTML = `<div class="empty-state">Проверьте, что Flask-сервер запущен и база данных доступна.</div>`;
  }
}

void init();
