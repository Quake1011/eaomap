import {
  buildAssetUrl,
  fetchMapBundle,
  fetchObjectDetail,
  fetchObjectSummaries,
  submitObjectFeedback,
} from "./api.js";

const ol = globalThis.ol;

if (!ol) {
  throw new Error("OpenLayers bundle is not available.");
}

const defaultControls =
  typeof ol.control?.defaults === "function"
    ? ol.control.defaults
    : ol.control?.defaults?.defaults;

const defaultInteractions =
  typeof ol.interaction?.defaults === "function"
    ? ol.interaction.defaults
    : ol.interaction?.defaults?.defaults;

const {
  Map: OlMap,
  View,
  Overlay,
  format: { GeoJSON },
  layer: { Tile: TileLayer, Vector: VectorLayer },
  proj: { fromLonLat, toLonLat, transformExtent },
  source: { OSM, Vector: VectorSource },
  style: { Fill, Stroke, Style, Text },
} = ol;

const DEFAULT_CATEGORY_PALETTES = {
  Образование: { accent: "#2563eb", soft: "#eff6ff", text: "#1d4ed8" },
  Здравоохранение: { accent: "#059669", soft: "#ecfdf5", text: "#047857" },
  ЖКХ: { accent: "#d97706", soft: "#fffbeb", text: "#b45309" },
  Культура: { accent: "#7c3aed", soft: "#f5f3ff", text: "#6d28d9" },
};

const STATUS_COLORS = {
  "В работе": "#d97706",
  План: "#2563eb",
  Завершен: "#059669",
  Пауза: "#dc2626",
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

const APP_LOADING_MESSAGES = [
  "Собираем карту районов",
  "Поднимаем слой объектов",
  "Сверяем адреса и координаты",
  "Готовим легенду и фильтры",
  "Раскладываем карточки по районам",
  "Почти открываем интерфейс",
];

const APP_LOADING_STEPS = [
  { id: "bundle", label: "Запрашиваем карту и геометрию районов" },
  { id: "map", label: "Поднимаем базовую карту и слои" },
  { id: "objects", label: "Загружаем объекты и сводные данные" },
  { id: "ui", label: "Собираем фильтры и начальный экран" },
];

const APP_LOADING_PALETTES = [
  {
    primary: "#175f86",
    secondary: "#da8d37",
    primarySoft: "rgba(23, 95, 134, 0.16)",
    secondarySoft: "rgba(218, 141, 55, 0.18)",
    grid: "rgba(23, 95, 134, 0.12)",
    beam: "rgba(23, 95, 134, 0.22)",
    surface: "rgba(243, 247, 250, 0.94)",
    surfaceStrong: "rgba(255, 255, 255, 0.98)",
    panelGlow: "rgba(23, 95, 134, 0.12)",
  },
  {
    primary: "#186964",
    secondary: "#cb6848",
    primarySoft: "rgba(24, 105, 100, 0.16)",
    secondarySoft: "rgba(203, 104, 72, 0.18)",
    grid: "rgba(24, 105, 100, 0.12)",
    beam: "rgba(24, 105, 100, 0.22)",
    surface: "rgba(241, 248, 246, 0.94)",
    surfaceStrong: "rgba(255, 255, 255, 0.98)",
    panelGlow: "rgba(24, 105, 100, 0.12)",
  },
  {
    primary: "#375ab9",
    secondary: "#d89634",
    primarySoft: "rgba(55, 90, 185, 0.16)",
    secondarySoft: "rgba(216, 150, 52, 0.18)",
    grid: "rgba(55, 90, 185, 0.12)",
    beam: "rgba(55, 90, 185, 0.2)",
    surface: "rgba(242, 245, 252, 0.94)",
    surfaceStrong: "rgba(255, 255, 255, 0.98)",
    panelGlow: "rgba(55, 90, 185, 0.12)",
  },
  {
    primary: "#8c527f",
    secondary: "#2f7e8c",
    primarySoft: "rgba(140, 82, 127, 0.16)",
    secondarySoft: "rgba(47, 126, 140, 0.18)",
    grid: "rgba(140, 82, 127, 0.12)",
    beam: "rgba(140, 82, 127, 0.2)",
    surface: "rgba(249, 243, 248, 0.94)",
    surfaceStrong: "rgba(255, 255, 255, 0.98)",
    panelGlow: "rgba(140, 82, 127, 0.12)",
  },
  {
    primary: "#976228",
    secondary: "#2a6f9d",
    primarySoft: "rgba(151, 98, 40, 0.16)",
    secondarySoft: "rgba(42, 111, 157, 0.18)",
    grid: "rgba(151, 98, 40, 0.12)",
    beam: "rgba(151, 98, 40, 0.2)",
    surface: "rgba(251, 246, 240, 0.94)",
    surfaceStrong: "rgba(255, 255, 255, 0.98)",
    panelGlow: "rgba(151, 98, 40, 0.12)",
  },
];

const APP_LOADING_CYCLE_MS = 2200;
const COMPACT_DISTRICT_CHARTS = new Set(["городской округ Биробиджан"]);

const appLoadingState = {
  timeline: null,
  phraseIndex: 0,
  paletteIndex: 0,
  stepId: APP_LOADING_STEPS[0].id,
  detail: "",
  active: false,
};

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
  modalLightboxOpen: false,
  modalLightboxScrollFrame: 0,
  modalLightboxWheelTick: 0,
  lastFocusedElement: null,
  feedbackBusy: false,
  homeExtent: null,
  homeCenter: null,
  homeZoom: 0,
  resizeFrame: 0,
  resizeRetryTimer: 0,
  currentFitTarget: "home",
  isMobileViewport: null,
  initialDistrict: new URLSearchParams(window.location.search).get("district") || "",
  initialObjectId: Number(new URLSearchParams(window.location.search).get("object") || 0),
};

const refs = {
  appLoadingOverlay: document.getElementById("app-loading-overlay"),
  appLoadingVisual: document.getElementById("app-loading-visual"),
  appLoadingBeam: document.getElementById("app-loading-beam"),
  appLoadingRingOuter: document.getElementById("app-loading-ring-outer"),
  appLoadingRingMid: document.getElementById("app-loading-ring-mid"),
  appLoadingRingInner: document.getElementById("app-loading-ring-inner"),
  appLoadingOrbit: document.getElementById("app-loading-orbit"),
  appLoadingCore: document.getElementById("app-loading-core"),
  appLoadingNodeA: document.getElementById("app-loading-node-a"),
  appLoadingNodeB: document.getElementById("app-loading-node-b"),
  appLoadingNodeC: document.getElementById("app-loading-node-c"),
  appLoadingTitle: document.getElementById("app-loading-title"),
  appLoadingCopy: document.getElementById("app-loading-copy"),
  appLoadingHint: document.getElementById("app-loading-hint"),
  appLoadingProgressLabel: document.getElementById("app-loading-progress-label"),
  appLoadingProgressStage: document.getElementById("app-loading-progress-stage"),
  appLoadingProgressPercent: document.getElementById("app-loading-progress-percent"),
  appLoadingProgressBar: document.getElementById("app-loading-progress-bar"),
  appLoadingSteps: document.getElementById("app-loading-steps"),
  mapContainer: document.getElementById("map-container"),
  mapState: document.getElementById("map-state"),
  mapResetButton: document.getElementById("map-reset-button"),
  filtersPanel: document.getElementById("filters-panel"),
  legendPanel: document.getElementById("legend-panel"),
  filtersToggle: document.getElementById("filters-toggle"),
  legendToggle: document.getElementById("legend-toggle"),
  filtersRestore: document.getElementById("filters-restore"),
  legendRestore: document.getElementById("legend-restore"),
  mobilePanelMenu: document.getElementById("mobile-panel-menu"),
  searchInput: document.getElementById("search-input"),
  districtSelect: document.getElementById("district-select"),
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
  modalLightbox: document.getElementById("modal-lightbox"),
  modalLightboxClose: document.getElementById("modal-lightbox-close"),
  modalLightboxTrack: document.getElementById("modal-lightbox-track"),
  modalLightboxCounter: document.getElementById("modal-lightbox-counter"),
  modalLightboxPrev: document.getElementById("modal-lightbox-prev"),
  modalLightboxNext: document.getElementById("modal-lightbox-next"),
  clearFiltersButton: document.getElementById("clear-filters-button"),
  statTotal: document.getElementById("stat-total"),
  statActive: document.getElementById("stat-active"),
  statDone: document.getElementById("stat-done"),
  statPlan: document.getElementById("stat-plan"),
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

function getActiveModalDetail() {
  const objectId = Number(state.modalObjectId || 0);
  return objectId ? state.detailCache.get(objectId) || null : null;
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

function getDistrictEntries() {
  return [...new Set(state.objects.map((item) => String(item.district || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ru"));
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
    item.approximate_address,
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
  const districts = ["Все", ...getDistrictEntries()];
  const categories = ["Все", ...getCategoryEntries()];
  const statuses = ["Все", ...getStatusEntries()];
  refs.districtSelect.innerHTML = districts.map((value) => `<option value="${value}">${value}</option>`).join("");
  refs.categorySelect.innerHTML = categories.map((value) => `<option value="${value}">${value}</option>`).join("");
  refs.statusSelect.innerHTML = statuses.map((value) => `<option value="${value}">${value}</option>`).join("");
  if (!districts.includes(state.activeDistrict || "Все")) {
    state.activeDistrict = null;
  }
  if (!categories.includes(state.activeCategory)) {
    state.activeCategory = "Все";
  }
  if (!statuses.includes(state.activeStatus)) {
    state.activeStatus = "Все";
  }
  refs.districtSelect.value = state.activeDistrict || "Все";
  refs.categorySelect.value = state.activeCategory;
  refs.statusSelect.value = state.activeStatus;
  refs.sortSelect.value = state.sort;
  renderStatsBar();
}

function renderStatsBar() {
  const items = state.objects;
  if (refs.statTotal) refs.statTotal.textContent = items.length;
  if (refs.statActive) refs.statActive.textContent = items.filter(i => i.status === "В работе").length;
  if (refs.statDone) refs.statDone.textContent = items.filter(i => i.status === "Завершен").length;
  if (refs.statPlan) refs.statPlan.textContent = items.filter(i => i.status === "План").length;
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
  const entries = getLegendModeEntries();
  if (!entries.length) {
    refs.legendCategoryGrid.appendChild(
      createElement("span", "legend-key-placeholder", "Цветовые обозначения появятся после загрузки объектов."),
    );
    return;
  }
  entries.forEach((entry) => {
    const item = createElement("span");
    const swatch = document.createElement("i");
    swatch.style.background = entry.palette.accent;
    const count = state.objects.filter(obj => (state.chartMode === "status" ? obj.status : obj.category) === entry.key).length;
    const countSpan = createElement("span", "legend-key-count", String(count));
    item.append(swatch, document.createTextNode(entry.label), countSpan);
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

function getAppLoadingStepIndex(stepId) {
  const index = APP_LOADING_STEPS.findIndex((step) => step.id === stepId);
  return index >= 0 ? index : 0;
}

function renderAppLoadingProgress(stepId = appLoadingState.stepId, isError = false) {
  const currentIndex = getAppLoadingStepIndex(stepId);
  const currentStep = APP_LOADING_STEPS[currentIndex];
  const totalSteps = APP_LOADING_STEPS.length;
  const percent = Math.round(((currentIndex + 1) / totalSteps) * 100);

  if (refs.appLoadingProgressLabel) {
    refs.appLoadingProgressLabel.textContent = isError
      ? `Сбой на этапе ${currentIndex + 1} из ${totalSteps}`
      : `Этап ${currentIndex + 1} из ${totalSteps}`;
  }
  if (refs.appLoadingProgressStage) {
    refs.appLoadingProgressStage.textContent = currentStep.label;
  }
  if (refs.appLoadingProgressPercent) {
    refs.appLoadingProgressPercent.textContent = `${percent}%`;
  }
  if (refs.appLoadingProgressBar) {
    refs.appLoadingProgressBar.style.width = `${percent}%`;
  }
  if (!refs.appLoadingSteps) {
    return;
  }

  refs.appLoadingSteps.innerHTML = "";
  APP_LOADING_STEPS.forEach((step, index) => {
    const item = createElement("div", "app-loading-step");
    if (index < currentIndex) {
      item.classList.add("is-done");
    } else if (index === currentIndex) {
      item.classList.add(isError ? "is-error" : "is-active");
    }

    const badge = createElement("div", "app-loading-step-index", index < currentIndex ? "✓" : String(index + 1));
    const text = createElement("div", "app-loading-step-text", step.label);
    item.append(badge, text);
    refs.appLoadingSteps.appendChild(item);
  });
  animateAppLoadingProgressUi();
}

function animateAppLoadingProgressUi() {
  const headerTargets = [
    refs.appLoadingProgressLabel,
    refs.appLoadingProgressStage,
    refs.appLoadingProgressPercent,
  ].filter(Boolean);
  if (headerTargets.length) {
    anime.remove(headerTargets);
    anime({
      targets: headerTargets,
      opacity: [0.38, 1],
      translateY: [6, 0],
      duration: 280,
      easing: "easeOutQuad",
      delay: anime.stagger(45),
    });
  }
  if (refs.appLoadingProgressBar) {
    anime.remove(refs.appLoadingProgressBar);
    anime({
      targets: refs.appLoadingProgressBar,
      opacity: [0.62, 1],
      duration: 260,
      easing: "easeOutQuad",
    });
  }
  if (refs.appLoadingSteps?.children?.length) {
    const stepTargets = Array.from(refs.appLoadingSteps.children);
    anime.remove(stepTargets);
    anime({
      targets: stepTargets,
      opacity: [0.42, 1],
      translateY: [8, 0],
      duration: 320,
      delay: anime.stagger(40),
      easing: "easeOutQuad",
    });
  }
}

function applyAppLoadingPalette(index) {
  if (!refs.appLoadingOverlay) {
    return;
  }
  const palette = APP_LOADING_PALETTES[index % APP_LOADING_PALETTES.length];
  refs.appLoadingOverlay.style.setProperty("--loading-primary", palette.primary);
  refs.appLoadingOverlay.style.setProperty("--loading-secondary", palette.secondary);
  refs.appLoadingOverlay.style.setProperty("--loading-primary-soft", palette.primarySoft);
  refs.appLoadingOverlay.style.setProperty("--loading-secondary-soft", palette.secondarySoft);
  refs.appLoadingOverlay.style.setProperty("--loading-grid", palette.grid);
  refs.appLoadingOverlay.style.setProperty("--loading-beam", palette.beam);
  refs.appLoadingOverlay.style.setProperty("--loading-surface", palette.surface);
  refs.appLoadingOverlay.style.setProperty("--loading-surface-strong", palette.surfaceStrong);
  refs.appLoadingOverlay.style.setProperty("--loading-panel-glow", palette.panelGlow);
}

function syncAppLoadingText({ title, detail }) {
  if (refs.appLoadingTitle && title) {
    refs.appLoadingTitle.textContent = title;
  }
  if (refs.appLoadingCopy) {
    refs.appLoadingCopy.textContent = detail || "";
  }
  if (refs.appLoadingHint) {
    refs.appLoadingHint.textContent = APP_LOADING_MESSAGES[appLoadingState.phraseIndex];
  }
}

function animateAppLoadingHint() {
  if (!refs.appLoadingHint) {
    return;
  }
  anime.remove(refs.appLoadingHint);
  anime({
    targets: refs.appLoadingHint,
    opacity: [0.45, 1],
    translateY: [8, 0],
    duration: 320,
    easing: "easeOutQuad",
  });
}

function advanceAppLoadingPresentation() {
  appLoadingState.phraseIndex = (appLoadingState.phraseIndex + 1) % APP_LOADING_MESSAGES.length;
  appLoadingState.paletteIndex = (appLoadingState.paletteIndex + 1) % APP_LOADING_PALETTES.length;
  applyAppLoadingPalette(appLoadingState.paletteIndex);
  syncAppLoadingText({
    detail: appLoadingState.detail,
  });
  animateAppLoadingHint();
}

function resetAppLoadingVisualState() {
  const targets = [
    refs.appLoadingVisual,
    refs.appLoadingBeam,
    refs.appLoadingRingOuter,
    refs.appLoadingRingMid,
    refs.appLoadingRingInner,
    refs.appLoadingOrbit,
    refs.appLoadingCore,
    refs.appLoadingNodeA,
    refs.appLoadingNodeB,
    refs.appLoadingNodeC,
    refs.appLoadingHint,
  ].filter(Boolean);
  anime.remove(targets);
  gsap.killTweensOf(targets);
  gsap.set(targets, { clearProps: "all" });
}

function stopAppLoadingAnimation() {
  if (appLoadingState.timeline) {
    appLoadingState.timeline.kill();
    appLoadingState.timeline = null;
  }
  appLoadingState.active = false;
  resetAppLoadingVisualState();
}

function waitForInitialMapRender(timeoutMs = 1800) {
  if (!state.map?.on || !state.map?.un) {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) {
        return;
      }
      settled = true;
      clearTimeout(timer);
      state.map?.un("rendercomplete", onRenderComplete);
      resolve();
    };
    const onRenderComplete = () => finish();
    const timer = window.setTimeout(finish, timeoutMs);
    state.map.on("rendercomplete", onRenderComplete);
    requestAnimationFrame(() => {
      state.map?.updateSize();
      state.map?.render();
    });
  });
}

function startAppLoadingAnimation() {
  if (
    !refs.appLoadingBeam
    || !refs.appLoadingRingOuter
    || !refs.appLoadingRingMid
    || !refs.appLoadingRingInner
    || !refs.appLoadingOrbit
    || !refs.appLoadingCore
    || !refs.appLoadingNodeA
    || !refs.appLoadingNodeB
    || !refs.appLoadingNodeC
    || appLoadingState.timeline
  ) {
    return;
  }

  const cycleSeconds = APP_LOADING_CYCLE_MS / 1000;
  resetAppLoadingVisualState();
  gsap.set(
    [
      refs.appLoadingBeam,
      refs.appLoadingRingOuter,
      refs.appLoadingRingMid,
      refs.appLoadingRingInner,
      refs.appLoadingOrbit,
      refs.appLoadingCore,
      refs.appLoadingNodeA,
      refs.appLoadingNodeB,
      refs.appLoadingNodeC,
    ],
    { transformOrigin: "50% 50%" },
  );

  appLoadingState.timeline = gsap.timeline({
    repeat: -1,
    defaults: { ease: "sine.inOut" },
    onRepeat: () => {
      if (appLoadingState.active) {
        advanceAppLoadingPresentation();
      }
    },
  });

  appLoadingState.timeline
    .fromTo(
      refs.appLoadingBeam,
      { y: -58, scaleX: 0.78, scaleY: 0.88, opacity: 0.08 },
      {
        y: 58,
        scaleX: 1.12,
        scaleY: 1.04,
        opacity: 0.76,
        duration: cycleSeconds / 2,
        repeat: 1,
        yoyo: true,
      },
      0,
    )
    .fromTo(
      refs.appLoadingRingOuter,
      { scale: 0.84, opacity: 0.24 },
      {
        scale: 1.1,
        opacity: 0.05,
        duration: cycleSeconds,
      },
      0,
    )
    .fromTo(
      refs.appLoadingRingMid,
      { scale: 0.92, opacity: 0.34 },
      {
        scale: 1.05,
        opacity: 0.86,
        duration: cycleSeconds / 2,
        repeat: 1,
        yoyo: true,
      },
      0,
    )
    .fromTo(
      refs.appLoadingRingInner,
      { scale: 0.94, opacity: 0.42 },
      {
        scale: 1.14,
        opacity: 1,
        duration: cycleSeconds / 2,
        repeat: 1,
        yoyo: true,
      },
      0,
    )
    .fromTo(
      refs.appLoadingCore,
      { scale: 0.92, rotate: -8, y: 0 },
      {
        scale: 1.08,
        rotate: 12,
        y: -6,
        duration: cycleSeconds / 2,
        repeat: 1,
        yoyo: true,
      },
      0,
    )
    .fromTo(
      refs.appLoadingOrbit,
      { rotate: 0 },
      {
        rotate: 360,
        duration: cycleSeconds,
        ease: "none",
      },
      0,
    )
    .fromTo(
      [refs.appLoadingNodeA, refs.appLoadingNodeB, refs.appLoadingNodeC],
      { scale: 1, opacity: 0.58, y: 0 },
      {
        scale: 1.44,
        opacity: 1,
        y: -4,
        duration: 0.72,
        ease: "back.out(1.9)",
        stagger: 0.16,
        repeat: 1,
        yoyo: true,
      },
      0.12,
    )
    .fromTo(
      refs.appLoadingVisual,
      { rotateX: 0, rotateY: 0 },
      {
        rotateX: 2,
        rotateY: -3,
        duration: cycleSeconds / 2,
        repeat: 1,
        yoyo: true,
      },
      0,
    );
}

function ensureAppLoadingAnimation() {
  if (appLoadingState.active) {
    return;
  }
  appLoadingState.active = true;
  startAppLoadingAnimation();
}

function setAppLoadingState(title, detail = "", isError = false, stepId = appLoadingState.stepId) {
  appLoadingState.stepId = stepId || APP_LOADING_STEPS[0].id;
  appLoadingState.detail = detail || "";
  if (globalThis.EAOLoadingScreen?.setState) {
    globalThis.EAOLoadingScreen.setState({
      title,
      detail,
      isError,
      stepId: appLoadingState.stepId,
    });
    return;
  }
  if (!refs.appLoadingOverlay) {
    return;
  }
  refs.appLoadingOverlay.classList.remove("is-hidden");
  refs.appLoadingOverlay.classList.toggle("is-error", Boolean(isError));
  if (refs.appLoadingTitle) {
    refs.appLoadingTitle.textContent = isError
      ? title || detail || "Не удалось загрузить карту"
      : title || detail || "Загружаем карту";
  }
}

function hideAppLoadingState() {
  if (globalThis.EAOLoadingScreen?.hide) {
    globalThis.EAOLoadingScreen.hide();
    return;
  }
  if (!refs.appLoadingOverlay) {
    return;
  }
  refs.appLoadingOverlay.classList.remove("is-error");
  refs.appLoadingOverlay.classList.add("is-hidden");
}

function bootAppLoadingLoop() {
  if (globalThis.EAOLoadingScreen?.boot) {
    globalThis.EAOLoadingScreen.boot();
    return;
  }
  refs.appLoadingOverlay?.classList.remove("is-hidden");
}

function waitForBrowserPaint(frames = 2) {
  return new Promise((resolve) => {
    const step = (remaining) => {
      if (remaining <= 0) {
        resolve();
        return;
      }
      requestAnimationFrame(() => step(remaining - 1));
    };
    step(Math.max(1, Number(frames) || 1));
  });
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
  if (!state.map || !state.districtLayer) {
    return "";
  }
  const coordinate = state.map.getCoordinateFromPixel(pixel);
  if (!coordinate) {
    return "";
  }
  const districtHits = state.districtLayer
    .getSource()
    .getFeatures()
    .filter((feature) => {
      const geometry = feature?.getGeometry?.();
      return Boolean(
        geometry
        && typeof geometry.intersectsCoordinate === "function"
        && geometry.intersectsCoordinate(coordinate),
      );
    });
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
  if (!state.map || !state.homeExtent || !hasRenderableMapViewport()) {
    return;
  }
  state.currentFitTarget = "home";
  const { padding, maxZoom } = getHomeFitOptions();
  state.view.fit(state.homeExtent, {
    padding,
    duration: animate ? 220 : 0,
    maxZoom,
  });
  window.setTimeout(() => {
    rememberHomeView();
    renderResetButton();
  }, animate ? 240 : 0);
}

function getMapViewportSize() {
  const width = Math.round(
    refs.mapContainer?.clientWidth
    || state.map?.getSize?.()?.[0]
    || 0,
  );
  const height = Math.round(
    refs.mapContainer?.clientHeight
    || state.map?.getSize?.()?.[1]
    || 0,
  );
  return { width, height };
}

function hasRenderableMapViewport() {
  const { width, height } = getMapViewportSize();
  return width >= 24 && height >= 24;
}

function getVisibleOverlayRect(element) {
  if (!(element instanceof HTMLElement) || element.classList.contains("is-hidden")) {
    return null;
  }
  const rect = element.getBoundingClientRect();
  if (rect.width < 1 || rect.height < 1) {
    return null;
  }
  const styles = window.getComputedStyle(element);
  if (
    styles.display === "none"
    || styles.visibility === "hidden"
    || styles.pointerEvents === "none"
    || Number.parseFloat(styles.opacity || "1") === 0
  ) {
    return null;
  }
  return rect;
}

function getResponsiveFitPadding(basePadding = [22, 22, 22, 22]) {
  const safePadding = Array.isArray(basePadding) && basePadding.length === 4
    ? basePadding.map((value) => Math.max(0, Math.round(Number(value) || 0)))
    : [22, 22, 22, 22];
  if (window.innerWidth > 960) {
    return safePadding;
  }

  const mapRect = refs.mapContainer?.getBoundingClientRect?.();
  if (!mapRect || mapRect.width < 1 || mapRect.height < 1) {
    return [
      Math.max(safePadding[0], 8),
      Math.max(safePadding[1], 8),
      Math.max(safePadding[2], 96),
      Math.max(safePadding[3], 8),
    ];
  }

  const padding = {
    top: Math.max(safePadding[0], 8),
    right: Math.max(safePadding[1], 8),
    bottom: Math.max(safePadding[2], 96),
    left: Math.max(safePadding[3], 8),
  };

  const filtersRect = refs.filtersPanel?.classList.contains("is-open")
    ? getVisibleOverlayRect(refs.filtersPanel)
    : null;
  const legendRect = refs.legendPanel?.classList.contains("is-open")
    ? getVisibleOverlayRect(refs.legendPanel)
    : null;
  const mobileSheetRect = filtersRect || legendRect;
  if (mobileSheetRect) {
    padding.bottom = Math.max(padding.bottom, Math.round(mapRect.bottom - mobileSheetRect.top) + 12);
    padding.left = Math.max(padding.left, 16);
    padding.right = Math.max(padding.right, 16);
  }

  const resetRect = getVisibleOverlayRect(refs.mapResetButton);
  if (resetRect) {
    padding.bottom = Math.max(padding.bottom, Math.round(mapRect.bottom - resetRect.top) + 12);
    padding.left = Math.max(padding.left, Math.round(resetRect.right - mapRect.left) + 12);
  }

  const stateRect = getVisibleOverlayRect(refs.mapState);
  if (stateRect) {
    padding.bottom = Math.max(padding.bottom, Math.round(mapRect.bottom - stateRect.top) + 12);
    padding.right = Math.max(padding.right, Math.round(mapRect.right - stateRect.left) + 12);
  }

  const mobileMenuRect = getVisibleOverlayRect(refs.mobilePanelMenu);
  if (mobileMenuRect) {
    padding.bottom = Math.max(padding.bottom, Math.round(mapRect.bottom - mobileMenuRect.top) + 12);
  }

  return [padding.top, padding.right, padding.bottom, padding.left];
}

function getHomeFitOptions() {
  const { width } = getMapViewportSize();
  const padding = getResponsiveFitPadding([22, 22, 22, 22]);
  let maxZoom = 9.7;
  if (window.innerWidth <= 960) {
    if (width <= 390) {
      maxZoom = 7.72;
    } else if (width <= 430) {
      maxZoom = 7.96;
    } else {
      maxZoom = 8.28;
    }
  }
  return { padding, maxZoom };
}

function getDistrictFitOptions(feature) {
  const mapSize = state.map?.getSize?.() || Object.values(getMapViewportSize());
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

  if (window.innerWidth <= 960) {
    maxZoom = Math.min(maxZoom, viewportWidth <= 430 ? 10.2 : 10.7);
  }

  return {
    padding: getResponsiveFitPadding([verticalPadding, horizontalPadding, verticalPadding, horizontalPadding]),
    maxZoom,
  };
}

function fitDistrict(district, animate = true) {
  const feature = getDistrictFeature(district);
  if (!feature) {
    fitHome(animate);
    return;
  }
  if (!hasRenderableMapViewport()) {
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
  if (!position || !hasRenderableMapViewport()) {
    return false;
  }
  state.currentFitTarget = `object:${getObjectId(item)}`;
  const objectZoom = window.innerWidth <= 960 ? 11.4 : 12.6;
  state.view.animate({
    center: fromLonLat(position),
    zoom: objectZoom,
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
  document.body.classList.toggle("map-reset-visible", visible);
  document.body.classList.toggle("map-object-active", Boolean(state.activeObjectId));
  document.body.classList.toggle("map-district-active", Boolean(state.activeDistrict && !state.activeObjectId));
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
  const isMobileViewport = window.innerWidth <= 960;
  const desktopRailMode = !isMobileViewport;
  document.body.classList.toggle("mobile-sheet-open", isMobileViewport && (filtersOpen || legendOpen));
  document.body.classList.toggle("mobile-filters-open", isMobileViewport && filtersOpen);
  document.body.classList.toggle("mobile-legend-open", isMobileViewport && legendOpen);
  refs.filtersToggle?.setAttribute("aria-expanded", String(filtersOpen));
  refs.legendToggle?.setAttribute("aria-expanded", String(legendOpen));
  refs.filtersRestore?.setAttribute("aria-expanded", String(filtersOpen));
  refs.legendRestore?.setAttribute("aria-expanded", String(legendOpen));
  refs.filtersRestore?.classList.toggle("is-active", filtersOpen);
  refs.legendRestore?.classList.toggle("is-active", legendOpen);
  refs.filtersRestore?.classList.toggle("is-hidden", desktopRailMode || (!isMobileViewport && filtersOpen));
  refs.legendRestore?.classList.toggle("is-hidden", desktopRailMode || (!isMobileViewport && legendOpen));
}

function ensureMobilePanelMenu() {
  if (!refs.filtersRestore || !refs.legendRestore) {
    return;
  }
  let menu = refs.mobilePanelMenu;
  if (!(menu instanceof HTMLElement)) {
    menu = document.createElement("div");
    menu.id = "mobile-panel-menu";
    menu.className = "mobile-panel-menu";
    menu.setAttribute("aria-label", "Меню карты");
    document.body.appendChild(menu);
    refs.mobilePanelMenu = menu;
  }
  [
    [refs.filtersRestore, "Фильтры"],
    [refs.legendRestore, "Легенда"],
  ].forEach(([button, label]) => {
    if (!(button instanceof HTMLElement)) {
      return;
    }
    if (button.parentElement !== menu) {
      menu.appendChild(button);
    }
    if (!button.querySelector(".panel-fab-label")) {
      const text = document.createElement("span");
      text.className = "panel-fab-label";
      text.textContent = label;
      button.appendChild(text);
    }
  });
}

function syncResponsivePanels(force = false) {
  const isMobileViewport = window.innerWidth <= 960;
  if (!force && state.isMobileViewport === isMobileViewport) {
    return;
  }
  state.isMobileViewport = isMobileViewport;
  if (isMobileViewport) {
    document.body.classList.remove("filters-collapsed", "legend-collapsed");
    refs.filtersPanel.classList.remove("is-open");
    refs.legendPanel.classList.remove("is-open");
  } else {
    refs.filtersPanel.classList.add("is-open");
    refs.legendPanel.classList.add("is-open");
  }
  syncPanelButtons();
}

function setPanelState(panel, open) {
  const isMobileViewport = window.innerWidth <= 960;
  if (panel === "filters") {
    refs.filtersPanel.classList.toggle("is-open", open);
    if (isMobileViewport && open) {
      refs.legendPanel.classList.remove("is-open");
    }
    document.body.classList.toggle("filters-collapsed", !open && window.innerWidth > 960);
  }
  if (panel === "legend") {
    refs.legendPanel.classList.toggle("is-open", open);
    if (isMobileViewport && open) {
      refs.filtersPanel.classList.remove("is-open");
    }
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

function scheduleMapResizeSync(attempt = 0) {
  const retryAttempt = Number.isFinite(attempt) ? attempt : 0;
  if (state.resizeFrame) {
    return;
  }
  state.resizeFrame = requestAnimationFrame(() => {
    state.resizeFrame = 0;
    syncPanelButtons();
    if (!hasRenderableMapViewport()) {
      if (retryAttempt < 6 && !state.resizeRetryTimer) {
        state.resizeRetryTimer = window.setTimeout(() => {
          state.resizeRetryTimer = 0;
          scheduleMapResizeSync(retryAttempt + 1);
        }, 140);
      }
      return;
    }
    if (state.resizeRetryTimer) {
      window.clearTimeout(state.resizeRetryTimer);
      state.resizeRetryTimer = 0;
    }
    state.map?.updateSize();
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
  const statusBadge = cardFragment.querySelector(".object-status");
  const yearBadge = cardFragment.querySelector(".object-card-year");
  const statusDot = cardFragment.querySelector(".object-card-status-dot");
  const title = cardFragment.querySelector(".object-card-title");
  const locality = cardFragment.querySelector(".object-card-locality");
  const copy = cardFragment.querySelector(".object-card-copy");
  const progressFill = cardFragment.querySelector(".object-card-progress-fill");
  const progressValue = cardFragment.querySelector(".object-card-progress-value");
  const palette = getCategoryPalette(item.category);
  const statusPalette = getStatusPalette(item.status);
  const statusColor = STATUS_COLORS[item.status] || "#64748b";
  card.dataset.objectId = String(getObjectId(item));
  card.setAttribute("role", "button");
  card.tabIndex = 0;
  card.setAttribute(
    "aria-label",
    [item.name, item.locality, item.district, item.status, "Открыть карточку объекта"].filter(Boolean).join(". "),
  );
  card.classList.toggle("is-active", Number(card.dataset.objectId) === Number(state.activeObjectId || 0));
  card.style.setProperty("--card-category", palette.accent);
  card.style.setProperty("--card-status", statusColor);
  type.textContent = item.category;
  type.style.background = palette.soft;
  type.style.color = palette.text;
  statusBadge.textContent = item.status || "";
  statusBadge.style.background = statusPalette.soft;
  statusBadge.style.color = statusPalette.text;
  if (item.year) {
    yearBadge.textContent = item.year;
  } else {
    yearBadge.remove();
  }
  statusDot.style.background = statusColor;
  title.textContent = item.name;
  const localityParts = [item.locality, item.district].filter(Boolean);
  if (localityParts.length) {
    locality.textContent = localityParts.join(" · ");
  } else {
    locality.remove();
  }
  copy.textContent = item.description_preview || item.stage || "Описание уточняется.";
  const progress = Number(item.progress) || 0;
  progressFill.style.width = `${progress}%`;
  progressFill.style.background = statusColor;
  progressValue.textContent = progress > 0 ? `${progress}%` : "";
  if (progress <= 0) {
    cardFragment.querySelector(".object-card-progress").remove();
  }
  if (item.cover_photo?.src) {
    const image = document.createElement("img");
    image.src = item.cover_photo.src;
    image.alt = item.cover_photo.alt || item.name;
    image.loading = "lazy";
    image.decoding = "async";
    image.fetchPriority = "low";
    media.appendChild(image);
  } else {
    media.style.background = palette.soft;
    media.appendChild(createElement("div", "object-card-media-placeholder", item.locality || item.category || "Объект"));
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

  let nextIndex = 0;
  const appendChunk = () => {
    if (renderToken !== state.cardsRenderToken) {
      return;
    }
    const fragment = document.createDocumentFragment();
    const frameBudgetMs = items.length > 320 ? 4.5 : 6.5;
    const frameStart = performance.now();
    let processed = 0;
    while (
      nextIndex < items.length
      && (processed < 12 || (performance.now() - frameStart) < frameBudgetMs)
    ) {
      fragment.appendChild(buildObjectCardFragment(items[nextIndex]));
      nextIndex += 1;
      processed += 1;
    }
    refs.cardsList.appendChild(fragment);
    if (nextIndex < items.length) {
      state.cardsRenderFrame = requestAnimationFrame(appendChunk);
    } else {
      state.cardsRenderFrame = 0;
    }
  };

  appendChunk();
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
  const statusPalette = getStatusPalette(item.status);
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
  const badges = createElement("div", "object-hover-preview-badges");
  const type = createElement("div", "object-hover-preview-type", item.category || "Объект");
  type.style.background = palette.soft;
  type.style.color = palette.text;
  const statusBadge = createElement("div", "object-hover-preview-status", item.status || "");
  statusBadge.style.background = statusPalette.soft;
  statusBadge.style.color = statusPalette.text;
  badges.append(type, statusBadge);
  const title = createElement("div", "object-hover-preview-title", item.name || "Без названия");
  const copy = createElement(
    "div",
    "object-hover-preview-copy",
    item.description_preview || item.stage || item.locality || "Описание уточняется.",
  );
  body.append(badges, title, copy);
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

function buildChartElement(counts, district) {
  const entries = getLegendModeEntries();
  const total = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
  const compact = COMPACT_DISTRICT_CHARTS.has(String(district || "").trim());
  const element = createElement("div", `osm-chart-marker${compact ? "" : " is-large"}`);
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
  text.setAttribute("y", "0");
  text.setAttribute("dy", "0.02em");
  text.setAttribute("text-anchor", "middle");
  text.setAttribute("dominant-baseline", "central");
  text.setAttribute("class", "osm-chart-total");
  text.style.fontSize = total >= 100 ? "12px" : "14px";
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
      element: buildChartElement(counts, district),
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
  const statusColor = STATUS_COLORS[item.status] || "#64748b";
  const root = createElement("div", `osm-object-marker${selected ? " is-selected" : ""}`);
  const button = createElement("button", "osm-object-button");
  const markerTouchState = { pointerId: null, startX: 0, startY: 0, moved: false };
  button.type = "button";
  button.setAttribute("aria-label", `Открыть объект ${item.name}`);
  const shadow = createElement("span", "osm-object-shadow");
  const pin = createElement("span", "osm-object-pin");
  pin.style.setProperty("--marker-accent", palette.accent);
  pin.style.setProperty("--marker-status", statusColor);
  pin.appendChild(createElement("span", "osm-object-pin-head"));
  pin.appendChild(createElement("span", "osm-object-pin-tail"));
  pin.appendChild(createElement("span", "osm-object-pin-core"));
  pin.appendChild(createElement("span", "osm-object-pin-glint"));
  pin.appendChild(createElement("span", "osm-object-pin-status-ring"));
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
  button.addEventListener("pointerdown", (event) => {
    markerTouchState.pointerId = event.pointerId;
    markerTouchState.startX = event.clientX;
    markerTouchState.startY = event.clientY;
    markerTouchState.moved = false;
  });
  button.addEventListener("pointermove", (event) => {
    if (markerTouchState.pointerId !== event.pointerId || markerTouchState.moved) {
      return;
    }
    const deltaX = Math.abs(event.clientX - markerTouchState.startX);
    const deltaY = Math.abs(event.clientY - markerTouchState.startY);
    if (deltaX > 8 || deltaY > 8) {
      markerTouchState.moved = true;
    }
  });
  button.addEventListener("pointerup", (event) => {
    if (markerTouchState.pointerId === event.pointerId) {
      markerTouchState.pointerId = null;
    }
  });
  button.addEventListener("pointercancel", () => {
    markerTouchState.pointerId = null;
    markerTouchState.moved = false;
  });
  button.addEventListener("click", (event) => {
    if (markerTouchState.moved) {
      markerTouchState.moved = false;
      return;
    }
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
      stopEvent: false,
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
  if (refs.districtSelect) {
    refs.districtSelect.value = "Все";
  }
}

function toggleDistrict(district) {
  state.activeDistrict = state.activeDistrict === district ? null : district;
  clearActiveObjectSelection();
  applyMapStyles();
  renderFilteredState();
  updateUrlState();
  if (refs.districtSelect) {
    refs.districtSelect.value = state.activeDistrict || "Все";
  }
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

function updateClearFiltersButton() {
  if (!refs.clearFiltersButton) return;
  const hasFilters = state.search || state.activeCategory !== "Все" || state.activeStatus !== "Все" || state.activeDistrict || state.sort !== "asc";
  refs.clearFiltersButton.classList.toggle("is-hidden", !hasFilters);
}

function applyFilters() {
  const activeObjectChanged = syncActiveObjectSelection();
  updateClearFiltersButton();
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
  button.setAttribute("aria-label", kind === "like" ? "Поставить лайк объекту" : "Поставить дизлайк объекту");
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
  const label = createElement("span", "vote-button-label", kind === "like" ? "Поддерживают" : "Не поддерживают");
  const bubble = createElement("span", "vote-button-count", String(count));
  button.append(icon, label, bubble);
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

function buildLightboxNavButton(direction, onClick) {
  const button = createElement("button", `modal-lightbox-nav is-${direction}`);
  button.type = "button";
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

function syncModalFrameState(frame, photo) {
  if (!frame) {
    return;
  }
  const zoomable = Boolean(photo?.src);
  frame.classList.toggle("is-zoomable", zoomable);
  if (!zoomable) {
    frame.removeAttribute("role");
    frame.removeAttribute("tabindex");
    frame.removeAttribute("aria-label");
    return;
  }
  frame.setAttribute("role", "button");
  frame.setAttribute("tabindex", "0");
  frame.setAttribute("aria-label", `Открыть фото ${state.modalPhotoIndex + 1} на весь экран`);
}

function buildLightboxSlide(detail, photo, index) {
  const slide = createElement("article", "modal-lightbox-slide");
  slide.dataset.photoIndex = String(index);
  const frame = createElement("div", "modal-lightbox-frame");
  frame.classList.toggle("is-empty", !photo?.src);
  frame.appendChild(makePhotoElement(photo, detail.name));
  const meta = createElement("div", "modal-lightbox-meta");
  meta.appendChild(createElement("div", "modal-lightbox-caption", photo.caption || detail.locality || detail.name));
  meta.appendChild(
    createElement("div", "modal-lightbox-updated", photo.updated_at ? `Обновлено: ${photo.updated_at}` : "Дата не указана"),
  );
  slide.append(frame, meta);
  return slide;
}

function syncModalLightboxPosition(behavior = "smooth") {
  const activeSlide = refs.modalLightboxTrack?.querySelector(`[data-photo-index="${state.modalPhotoIndex}"]`);
  if (!activeSlide) {
    return;
  }
  activeSlide.scrollIntoView({
    behavior,
    block: "nearest",
    inline: "nearest",
  });
}

function updateModalLightbox(detail, options = {}) {
  if (!refs.modalLightboxTrack) {
    return;
  }
  const { scroll = false, behavior = "smooth" } = options;
  const photos = getDetailPhotos(detail);
  const hasGallery = photos.length > 1;
  if (refs.modalLightboxCounter) {
    refs.modalLightboxCounter.textContent = `${state.modalPhotoIndex + 1} / ${photos.length}`;
  }
  if (refs.modalLightboxPrev) {
    refs.modalLightboxPrev.disabled = state.modalPhotoIndex <= 0;
    refs.modalLightboxPrev.classList.toggle("is-hidden", !hasGallery);
  }
  if (refs.modalLightboxNext) {
    refs.modalLightboxNext.disabled = state.modalPhotoIndex >= photos.length - 1;
    refs.modalLightboxNext.classList.toggle("is-hidden", !hasGallery);
  }
  refs.modalLightboxTrack.querySelectorAll(".modal-lightbox-slide").forEach((slide, index) => {
    slide.classList.toggle("is-active", index === state.modalPhotoIndex);
  });
  if (scroll) {
    syncModalLightboxPosition(behavior);
  }
}

function renderModalLightbox(detail) {
  if (!refs.modalLightboxTrack) {
    return;
  }
  const fragment = document.createDocumentFragment();
  getDetailPhotos(detail).forEach((photo, index) => {
    fragment.appendChild(buildLightboxSlide(detail, photo, index));
  });
  refs.modalLightboxTrack.replaceChildren(fragment);
  updateModalLightbox(detail, { scroll: state.modalLightboxOpen, behavior: "auto" });
}

function openModalLightbox(detail, nextIndex = state.modalPhotoIndex) {
  const photos = getDetailPhotos(detail);
  const normalized = Math.max(0, Math.min(nextIndex, photos.length - 1));
  if (!photos[normalized]?.src || !refs.modalLightbox) {
    return;
  }
  state.modalPhotoIndex = normalized;
  state.modalLightboxOpen = true;
  renderModalLightbox(detail);
  refs.modalLightbox.classList.remove("is-hidden");
  refs.modalLightbox.setAttribute("aria-hidden", "false");
  document.body.classList.add("modal-lightbox-open");
  updateModalLightbox(detail, { scroll: true, behavior: "auto" });
}

function closeModalLightbox() {
  if (state.modalLightboxScrollFrame) {
    cancelAnimationFrame(state.modalLightboxScrollFrame);
    state.modalLightboxScrollFrame = 0;
  }
  if (document.activeElement instanceof HTMLElement && refs.modalLightbox?.contains(document.activeElement)) {
    document.activeElement.blur();
  }
  state.modalLightboxOpen = false;
  document.body.classList.remove("modal-lightbox-open");
  if (!refs.modalLightbox) {
    return;
  }
  refs.modalLightbox.classList.add("is-hidden");
  refs.modalLightbox.setAttribute("aria-hidden", "true");
  refs.modalClose?.focus?.({ preventScroll: true });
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

function updateModalPhoto(detail, options = {}) {
  const { syncLightbox = true, lightboxBehavior = "smooth" } = options;
  const photos = getDetailPhotos(detail);
  state.modalPhotoIndex = Math.max(0, Math.min(state.modalPhotoIndex, photos.length - 1));
  const photo = photos[state.modalPhotoIndex];
  const frame = refs.modalContent.querySelector(".modal-media-frame");
  if (!frame) {
    renderModal(detail);
    return;
  }
  const mediaNode = frame.querySelector("img, .empty-state");
  frame.classList.toggle("is-empty", !photo?.src);
  syncModalFrameState(frame, photo);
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
  if (state.modalLightboxOpen) {
    updateModalLightbox(detail, { scroll: syncLightbox, behavior: lightboxBehavior });
  }
}

function setModalPhotoIndex(detail, nextIndex, options = {}) {
  const photos = getDetailPhotos(detail);
  const normalized = Math.max(0, Math.min(nextIndex, photos.length - 1));
  if (normalized === state.modalPhotoIndex) {
    return;
  }
  state.modalPhotoIndex = normalized;
  updateModalPhoto(detail, options);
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
  frame.classList.toggle("is-empty", !photo?.src);
  frame.appendChild(makePhotoElement(photo, detail.name));
  syncModalFrameState(frame, photo);
  frame.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (!photo?.src || target?.closest(".modal-slider-button")) {
      return;
    }
    openModalLightbox(detail, state.modalPhotoIndex);
  });
  frame.addEventListener("keydown", (event) => {
    if (!photo?.src || (event.key !== "Enter" && event.key !== " ")) {
      return;
    }
    event.preventDefault();
    openModalLightbox(detail, state.modalPhotoIndex);
  });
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
  if (false) {
    const feedbackPanelPrimary = createElement("div", "modal-feedback");
    const feedbackPanel = feedbackPanelPrimary;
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
  }
  const heroTop = createElement("div", "modal-overview-top");
  const heroBadges = createElement("div", "modal-badges");
  const categoryChip = buildModalChip(detail.category || "Объект");
  categoryChip.style.background = palette.soft;
  categoryChip.style.color = palette.text;
  categoryChip.style.borderColor = `${palette.accent}22`;
  heroBadges.appendChild(categoryChip);
  heroBadges.appendChild(buildModalChip(detail.year || "Год не указан", "modal-chip-neutral"));
  const status = createElement("div", "modal-status", detail.status || "Статус не указан");
  status.style.background = `${statusColor}18`;
  status.style.color = statusColor;
  status.style.border = `1px solid ${statusColor}55`;
  heroTop.append(heroBadges, status);
  hero.appendChild(heroTop);
  const highlightGrid = createElement("div", "modal-highlight-grid");
  [
    ["Этап", detail.stage || "Уточняется"],
    ["Обновлено", detail.updated_at || "—"],
    ["Бюджет", detail.budget || "—"],
    ["Срок", `${detail.start_date || "—"} → ${detail.deadline || "—"}`],
  ].forEach(([label, value]) => {
    highlightGrid.appendChild(buildModalHighlight(label, value));
  });
  hero.appendChild(highlightGrid);
  const progressPanel = createElement("section", "modal-progress-panel");
  progressPanel.appendChild(createElement("div", "modal-section-title", "Статус и сроки"));
  const progressIntro = createElement("div", "modal-progress-intro");
  progressIntro.appendChild(createElement("div", "modal-progress-stage", detail.stage || "Этап уточняется"));
  progressIntro.appendChild(createElement("div", "modal-progress-value", `${detail.progress || 0}%`));
  progressPanel.appendChild(progressIntro);
  const track = createElement("div", "modal-progress-track");
  const fill = createElement("div", "modal-progress-fill");
  fill.style.width = `${detail.progress || 0}%`;
  fill.style.background = statusColor;
  track.appendChild(fill);
  progressPanel.appendChild(track);
  const progressMeta = createElement("div", "modal-progress-meta");
  progressMeta.appendChild(createElement("div", "modal-progress-copy", `${detail.start_date || "—"} → ${detail.deadline || "—"}`));
  progressMeta.appendChild(createElement("div", "modal-progress-side-note", detail.status || "Без статуса"));
  progressPanel.appendChild(progressMeta);
  hero.appendChild(progressPanel);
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

  const overview = createElement("section", "modal-panel modal-main");
  overview.appendChild(createElement("div", "modal-kicker", "Карточка объекта"));
  const title = createElement("h2", "modal-title", detail.name || "Без названия");
  title.id = "object-modal-title";
  overview.appendChild(title);
  overview.appendChild(createElement("p", "modal-subtitle", locationParts.join(" · ") || "Муниципалитет и населённый пункт не указаны"));

  const description = createElement("section", "modal-section-block modal-description");
  description.appendChild(createElement("div", "modal-section-title", "Описание объекта"));
  description.appendChild(createElement("div", "modal-body", detail.description || "Описание будет добавлено позже."));

  overview.appendChild(description);

  const details = createElement("section", "modal-section-block modal-details");
  details.appendChild(createElement("div", "modal-section-title", "Команда и расположение"));
  const detailList = createElement("div", "modal-detail-list");
  const coordinateParts = [];
  if (detail.latitude && detail.longitude) {
    coordinateParts.push(`${Number(detail.longitude).toFixed(5)}, ${Number(detail.latitude).toFixed(5)}`);
  }
  [
    ["Населённый пункт", detail.locality || "—"],
    ["Муниципалитет", detail.district || "—"],
    ["Координаты", coordinateParts.length ? coordinateParts.join(" ") : "—"],
    ["Заказчик", detail.customer || "—"],
    ["Подрядчик", detail.contractor || "—"],
    ["Ответственный", detail.responsible || "—"],
    ["Куратор", detail.supervisor || "—"],
    ["Ориентир", detail.approximate_address || "—"],
  ].forEach(([label, value]) => {
    detailList.appendChild(buildModalDetailRow(label, value));
  });
  details.appendChild(detailList);

  overview.appendChild(details);

  const note = createElement("section", "modal-section-block modal-risk");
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

  overview.appendChild(note);

  layout.append(hero, overview);
  refs.modalContent.appendChild(layout);
  renderModalLightbox(detail);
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
  closeModalLightbox();
  state.lastFocusedElement = document.activeElement instanceof HTMLElement ? document.activeElement : null;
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
  closeModalLightbox();
  if (document.activeElement instanceof HTMLElement && refs.modal.contains(document.activeElement)) {
    document.activeElement.blur();
  }
  state.modalObjectId = null;
  updateUrlState();
  refs.modal.classList.add("is-hidden");
  refs.modal.setAttribute("aria-hidden", "true");
  resetModalScroll();
  const restoreTarget =
    state.lastFocusedElement instanceof HTMLElement && document.contains(state.lastFocusedElement)
      ? state.lastFocusedElement
      : refs.mapContainer;
  restoreTarget?.focus?.({ preventScroll: true });
  state.lastFocusedElement = null;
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
  let hoverFrame = 0;
  let pendingPixel = null;
  let pendingDragging = false;

  const clearHoverState = () => {
    setHoverDistrict(null);
    refs.mapContainer.style.cursor = "";
  };

  const flushHover = () => {
    hoverFrame = 0;
    if (pendingDragging || !pendingPixel) {
      clearHoverState();
      return;
    }
    const districtName = getDistrictNameAtPixel(pendingPixel);
    setHoverDistrict(districtName);
    refs.mapContainer.style.cursor = districtName ? "pointer" : "";
  };

  state.map.on("pointermove", (event) => {
    pendingDragging = Boolean(event.dragging);
    pendingPixel = pendingDragging ? null : event.pixel;
    if (pendingDragging) {
      hideObjectHoverPreview();
    }
    if (!hoverFrame) {
      hoverFrame = requestAnimationFrame(flushHover);
    }
  });
  state.map.getViewport().addEventListener("pointerleave", () => {
    pendingPixel = null;
    pendingDragging = false;
    if (hoverFrame) {
      cancelAnimationFrame(hoverFrame);
      hoverFrame = 0;
    }
    clearHoverState();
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
    renderBuffer: 96,
    updateWhileAnimating: false,
    updateWhileInteracting: false,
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
    renderBuffer: 96,
    updateWhileAnimating: false,
    updateWhileInteracting: false,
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
        source: new OSM({
          url: buildAssetUrl("/api/map-tiles/osm/{z}/{x}/{y}.png"),
          wrapX: false,
          crossOrigin: "anonymous",
          transition: 120,
        }),
        zIndex: 0,
        preload: 1,
        useInterimTilesOnError: true,
      }),
      state.maskLayer,
      state.districtLayer,
    ],
    view: state.view,
    maxTilesLoading: 16,
    controls: defaultControls ? defaultControls({ zoom: false, rotate: false }) : undefined,
    interactions: defaultInteractions ? defaultInteractions({ altShiftDragRotate: false, pinchRotate: false }) : undefined,
  });

  const viewport = state.map.getViewport?.();
  if (viewport instanceof HTMLElement) {
    viewport.style.touchAction = "none";
    viewport.addEventListener("pointerdown", () => {
      refs.mapContainer?.focus?.({ preventScroll: true });
    }, { passive: true });
  }
  if (window.innerWidth <= 960) {
    requestAnimationFrame(() => {
      refs.mapContainer?.focus?.({ preventScroll: true });
    });
  }

  fitHome(false);
  rememberHomeView();
  state.map.on("movestart", () => {
    refs.mapContainer?.classList.add("is-moving");
    hideObjectHoverPreview();
  });
  state.map.on("moveend", () => {
    refs.mapContainer?.classList.remove("is-moving");
    renderResetButton();
  });
  bindMapClickHandler();
  bindMapHoverHandler();
  bindMapResizeObserver();
}

function bindGlobalUi() {
  ensureMobilePanelMenu();
  syncResponsivePanels(true);
  window.addEventListener("scroll", hideObjectHoverPreview, { passive: true });
  window.addEventListener("resize", hideObjectHoverPreview);
  window.addEventListener("resize", () => syncResponsivePanels());
  window.visualViewport?.addEventListener("resize", scheduleMapResizeSync);
  refs.searchInput.addEventListener("input", (event) => {
    const nextValue = event.target.value;
    if (state.filterInputTimer) {
      window.clearTimeout(state.filterInputTimer);
    }
    state.filterInputTimer = window.setTimeout(() => {
      state.search = nextValue;
      state.filterInputTimer = 0;
      applyFilters();
    }, 180);
  });
  refs.districtSelect.addEventListener("change", (event) => {
    const value = event.target.value;
    if (value === "Все") {
      state.activeDistrict = null;
    } else {
      state.activeDistrict = value;
    }
    invalidateCollections();
    applyMapStyles();
    applyFilters();
    if (state.activeDistrict) {
      fitDistrict(state.activeDistrict);
      setMapState(`Выбран район: ${state.activeDistrict}`);
    } else {
      fitHome(true);
      setMapState("Показана общая карта области");
    }
    updateUrlState();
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
  refs.clearFiltersButton?.addEventListener("click", () => {
    state.search = "";
    state.activeCategory = "Все";
    state.activeStatus = "Все";
    state.activeDistrict = null;
    state.sort = "asc";
    refs.searchInput.value = "";
    invalidateCollections();
    populateFilterControls();
    applyFilters();
    clearDistrictSelection();
  });
  refs.legendToggle?.addEventListener("click", () => setPanelState("legend", !refs.legendPanel.classList.contains("is-open")));
  refs.filtersRestore?.addEventListener("click", () => {
    const nextState = window.innerWidth <= 960
      ? !refs.filtersPanel.classList.contains("is-open")
      : true;
    setPanelState("filters", nextState);
  });
  refs.legendRestore?.addEventListener("click", () => {
    const nextState = window.innerWidth <= 960
      ? !refs.legendPanel.classList.contains("is-open")
      : true;
    setPanelState("legend", nextState);
  });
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
  refs.cardsList.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") {
      return;
    }
    const card = event.target instanceof Element ? event.target.closest(".object-card[data-object-id]") : null;
    if (!card) {
      return;
    }
    event.preventDefault();
    const item = getObjectById(card.dataset.objectId);
    if (item) {
      focusObject(item, true);
      openModal(item);
    }
  });
  refs.modal.addEventListener("click", (event) => {
    if (event.target instanceof HTMLElement && event.target.dataset.closeModal === "true") {
      closeModal();
      return;
    }
    if (event.target instanceof HTMLElement && event.target.dataset.closeLightbox === "true") {
      closeModalLightbox();
    }
  });
  refs.modalClose.addEventListener("click", closeModal);
  [refs.modalLightboxPrev, refs.modalLightboxNext].forEach((button, index) => {
    if (!button) {
      return;
    }
    const direction = index === 0 ? "prev" : "next";
    button.innerHTML = "";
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
    button.addEventListener("click", () => {
      const detail = getActiveModalDetail();
      if (!detail) {
        return;
      }
      setModalPhotoIndex(detail, state.modalPhotoIndex + (direction === "prev" ? -1 : 1));
    });
  });
  refs.modalLightboxClose?.addEventListener("click", closeModalLightbox);
  refs.modalLightboxTrack?.addEventListener("scroll", () => {
    if (!state.modalLightboxOpen || state.modalLightboxScrollFrame) {
      return;
    }
    state.modalLightboxScrollFrame = requestAnimationFrame(() => {
      state.modalLightboxScrollFrame = 0;
      const detail = getActiveModalDetail();
      if (!detail || !refs.modalLightboxTrack) {
        return;
      }
      const photos = getDetailPhotos(detail);
      const nextIndex = Math.max(
        0,
        Math.min(Math.round(refs.modalLightboxTrack.scrollLeft / Math.max(refs.modalLightboxTrack.clientWidth, 1)), photos.length - 1),
      );
      if (nextIndex !== state.modalPhotoIndex) {
        state.modalPhotoIndex = nextIndex;
        updateModalPhoto(detail, { syncLightbox: false });
      } else {
        updateModalLightbox(detail, { scroll: false });
      }
    });
  });
  refs.modalLightboxTrack?.addEventListener("wheel", (event) => {
    if (!state.modalLightboxOpen) {
      return;
    }
    const delta = Math.abs(event.deltaY) > Math.abs(event.deltaX) ? event.deltaY : event.deltaX;
    if (Math.abs(delta) < 24) {
      return;
    }
    const now = Date.now();
    if (now - state.modalLightboxWheelTick < 220) {
      event.preventDefault();
      return;
    }
    state.modalLightboxWheelTick = now;
    const detail = getActiveModalDetail();
    if (!detail) {
      return;
    }
    event.preventDefault();
    setModalPhotoIndex(detail, state.modalPhotoIndex + (delta > 0 ? 1 : -1));
  }, { passive: false });
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.modalLightboxOpen) {
      closeModalLightbox();
      return;
    }
    if (event.key === "Escape" && state.modalObjectId) {
      closeModal();
      return;
    }
    if (!state.modalObjectId || !["ArrowLeft", "ArrowRight"].includes(event.key)) {
      return;
    }
    const detail = getActiveModalDetail();
    if (!detail || getDetailPhotos(detail).length < 2) {
      return;
    }
    event.preventDefault();
    setModalPhotoIndex(detail, state.modalPhotoIndex + (event.key === "ArrowRight" ? 1 : -1));
  });
  window.addEventListener("resize", scheduleMapResizeSync);
}

async function init() {
  setAppLoadingState(
    "Загружаем карту ЕАО...",
    "Получаем геометрию области и стартовые данные карты.",
    false,
    "bundle",
  );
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
    setAppLoadingState(
      "Карта загружена...",
      "Поднимаем базовую подложку и районные слои.",
      false,
      "map",
    );
    void waitForInitialMapRender(650);
    setAppLoadingState(
      "Карта загружена...",
      "Загружаем карточки объектов и сводные данные.",
      false,
      "objects",
    );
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
    renderCategoryLegendKey();
    setAppLoadingState(
      "Карта загружена...",
      "Собираем фильтры, карточки и начальное состояние интерфейса.",
      false,
      "ui",
    );
    const deferHomeDecorations = !state.initialDistrict.trim() && state.initialObjectId <= 0;
    renderFilteredState(deferHomeDecorations ? { charts: false, markers: false } : undefined);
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
          if (refs.districtSelect) {
            refs.districtSelect.value = state.activeDistrict || "Все";
          }
        }
        focusObject(initialObject, false);
        await openModal(initialObject);
      }
    }
    hideAppLoadingState();
    if (deferHomeDecorations) {
      void waitForBrowserPaint(1).then(() => {
        renderFilteredState({ cards: false });
      });
    }
  } catch (error) {
    console.error(error);
    setAppLoadingState(
      "Не удалось загрузить карту",
      "Проверьте, что локальный сервер запущен и данные карты доступны.",
      true,
      appLoadingState.stepId,
    );
    setMapState("Не удалось загрузить карту и данные.");
    refs.cardsList.innerHTML = `<div class="empty-state">Проверьте, что Flask-сервер запущен и данные доступны.</div>`;
  }
}

bootAppLoadingLoop();
void init();
