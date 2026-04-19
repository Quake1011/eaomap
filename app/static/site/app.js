import {
  fetchMapSvg,
  fetchObjectDetail,
  fetchObjectSummaries,
  submitObjectFeedback,
} from "./api.js";

const CATEGORY_COLORS = {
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

const state = {
  objects: [],
  objectsVersion: 0,
  detailCache: new Map(),
  activeDistrict: null,
  activeCategory: "Все",
  activeStatus: "Все",
  search: "",
  sort: "asc",
  filterCacheKey: "",
  filterCacheItems: [],
  chartCacheKey: "",
  chartCacheItems: [],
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
  panelSyncTimer: 0,
  cardsDragActive: false,
  cardsDragPointerId: -1,
  cardsDragStartX: 0,
  cardsDragStartY: 0,
  cardsDragStartScrollTop: 0,
  cardsDragStartScrollLeft: 0,
  cardsDragMoved: false,
  cardsDragSuppressUntil: 0,
  searchInputTimer: 0,
  cardsRenderToken: 0,
  cardsRenderFrame: 0,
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
  filtersPanel: document.getElementById("filters-panel"),
  legendPanel: document.getElementById("legend-panel"),
  filtersToggle: document.getElementById("filters-toggle"),
  legendToggle: document.getElementById("legend-toggle"),
  filtersRestore: document.getElementById("filters-restore"),
  legendRestore: document.getElementById("legend-restore"),
  activeDistrictChip: document.getElementById("active-district-chip"),
  searchInput: document.getElementById("search-input"),
  categorySelect: document.getElementById("category-select"),
  statusSelect: document.getElementById("status-select"),
  sortSelect: document.getElementById("sort-select"),
  cardsList: document.getElementById("cards-list"),
  objectsCounter: document.getElementById("objects-counter"),
  legendList: document.getElementById("legend-list"),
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

function getCategoryPalette(category) {
  return CATEGORY_COLORS[category] || { accent: "#64748b", soft: "#f1f5f9", text: "#334155" };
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
  return String(value || "").replace(/\s+/g, " ").trim().toLowerCase();
}

function invalidateObjectCaches() {
  state.filterCacheKey = "";
  state.filterCacheItems = [];
  state.chartCacheKey = "";
  state.chartCacheItems = [];
}

function buildCollectionCacheKey(kind) {
  return JSON.stringify([
    kind,
    state.objectsVersion,
    state.activeCategory,
    state.activeStatus,
    kind === "cards" ? state.activeDistrict : "",
    normalizeText(state.search),
    kind === "cards" ? state.sort : "",
  ]);
}

function filterObjects() {
  const cacheKey = buildCollectionCacheKey("cards");
  if (state.filterCacheKey === cacheKey) {
    return state.filterCacheItems;
  }
  const token = normalizeText(state.search);
  const items = state.objects
    .filter((item) => state.activeCategory === "Все" || item.category === state.activeCategory)
    .filter((item) => state.activeStatus === "Все" || item.status === state.activeStatus)
    .filter((item) => !state.activeDistrict || item.district === state.activeDistrict)
    .filter((item) => {
      if (!token) {
        return true;
      }
      return normalizeText([item.name, item.locality, item.district, item.category].join(" ")).includes(token);
    })
    .sort((left, right) => {
      const direction = state.sort === "desc" ? -1 : 1;
      return direction * String(left.name || "").localeCompare(String(right.name || ""), "ru", { sensitivity: "base" });
    });
  state.filterCacheKey = cacheKey;
  state.filterCacheItems = items;
  return items;
}

function objectsForCharts() {
  const cacheKey = buildCollectionCacheKey("charts");
  if (state.chartCacheKey === cacheKey) {
    return state.chartCacheItems;
  }
  const token = normalizeText(state.search);
  const items = state.objects
    .filter((item) => state.activeCategory === "Все" || item.category === state.activeCategory)
    .filter((item) => state.activeStatus === "Все" || item.status === state.activeStatus)
    .filter((item) => {
      if (!token) {
        return true;
      }
      return normalizeText([item.name, item.locality, item.district, item.category].join(" ")).includes(token);
    });
  state.chartCacheKey = cacheKey;
  state.chartCacheItems = items;
  return items;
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

function buildHomeViewBox() {
  if (!state.baseViewBox || !state.mapBounds) {
    return state.baseViewBox;
  }
  const base = state.baseViewBox;
  const bounds = state.mapBounds;
  const aspect = getViewportAspect();
  const marginX = 54;
  const marginY = 42;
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
  return clampTransform({ x, y, width, height, scale: base.width / Math.max(1, width) });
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
    state.districtSlotMap.set(district, node);
    registerDistrictNode(node, district);
  });
}

function populateFilterControls() {
  const categories = ["Все", ...new Set(state.objects.map((item) => item.category))];
  const statuses = ["Все", ...new Set(state.objects.map((item) => item.status))];
  refs.categorySelect.innerHTML = categories.map((value) => `<option value="${value}">${value}</option>`).join("");
  refs.statusSelect.innerHTML = statuses.map((value) => `<option value="${value}">${value}</option>`).join("");
  refs.categorySelect.value = state.activeCategory;
  refs.statusSelect.value = state.activeStatus;
  refs.sortSelect.value = state.sort;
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
      renderDistrictCharts();
      renderMarkers();
    });
    const text = document.createElement("span");
    text.textContent = item.label;
    label.append(checkbox, text);
    refs.legendList.appendChild(label);
  });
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

function describeCurrentScope() {
  refs.activeDistrictChip.textContent = state.activeDistrict || "Вся область";
}

function shouldSuppressCardClick() {
  return state.cardsDragSuppressUntil > performance.now();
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
    refs.cardsList.classList.add("is-dragging");
    refs.cardsList.setPointerCapture?.(event.pointerId);
  });
  refs.cardsList.addEventListener("pointermove", (event) => {
    if (!state.cardsDragActive || event.pointerId !== state.cardsDragPointerId) {
      return;
    }
    const deltaX = event.clientX - state.cardsDragStartX;
    const deltaY = event.clientY - state.cardsDragStartY;
    if (!state.cardsDragMoved && Math.hypot(deltaX, deltaY) >= DRAG_THRESHOLD) {
      state.cardsDragMoved = true;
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
      refs.cardsList.releasePointerCapture?.(event.pointerId);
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

function renderCards() {
  const items = filterObjects();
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

function renderDistrictCharts() {
  if (!state.svgRoot) {
    return;
  }
  const chartsVisible = state.legend.objectsCharts !== false;
  const countsByDistrict = new Map();
  objectsForCharts().forEach((item) => {
    if (!countsByDistrict.has(item.district)) {
      countsByDistrict.set(item.district, {});
    }
    const current = countsByDistrict.get(item.district);
    current[item.category] = (current[item.category] || 0) + 1;
  });

  state.districtSlotMap.forEach((slot, district) => {
    slot.innerHTML = "";
    slot.classList.toggle("is-hidden", Boolean(state.activeDistrict) || !chartsVisible);
    slot.classList.toggle("is-muted", Boolean(state.activeDistrict && state.activeDistrict !== district));
    if (state.activeDistrict || !chartsVisible) {
      return;
    }
    const radius = Number(slot.getAttribute("data-radius") || "24");
    const innerRadius = Math.max(8, radius * 0.52);
    const counts = countsByDistrict.get(district) || {};
    const total = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
    const chartFragment = document.createDocumentFragment();
    const base = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    base.setAttribute("cx", "0");
    base.setAttribute("cy", "0");
    base.setAttribute("r", String(radius));
    base.setAttribute("class", "district-chart-base");
    chartFragment.appendChild(base);
    let startAngle = 0;
    Object.entries(CATEGORY_COLORS).forEach(([label, palette]) => {
      const count = counts[label] || 0;
      if (!count || !total) {
        return;
      }
      const endAngle = startAngle + (count / total) * 360;
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", donutSlicePath(radius, innerRadius, startAngle, endAngle));
      path.setAttribute("fill", palette.accent);
      path.setAttribute("class", "district-chart-segment");
      chartFragment.appendChild(path);
      startAngle = endAngle;
    });
    const core = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    core.setAttribute("cx", "0");
    core.setAttribute("cy", "0");
    core.setAttribute("r", String(Math.max(6, innerRadius - 1.2)));
    core.setAttribute("class", "district-chart-core");
    chartFragment.appendChild(core);
    const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
    label.setAttribute("x", "0");
    label.setAttribute("y", "2");
    label.setAttribute("class", "district-chart-total");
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
  const hitScale = 1 / Math.max(1, Math.sqrt(scale));
  if (
    !force
    && state.lastInverseScale !== null
    && state.lastHitScale !== null
    && Math.abs(state.lastInverseScale - inverseScale) < 0.0005
    && Math.abs(state.lastHitScale - hitScale) < 0.0005
  ) {
    return;
  }
  state.lastInverseScale = inverseScale;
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
    node.setAttribute("transform", `scale(${inverseScale})`);
  });
  state.objectMarkerHitNodes.forEach((node) => {
    node.setAttribute("transform", `scale(${hitScale})`);
  });
}

function renderMarkers() {
  if (!state.objectLayer) {
    return;
  }
  state.objectLayer.replaceChildren();
  refreshMarkerScaleCaches();
  if (!state.activeDistrict || state.legend.objectsCharts === false) {
    return;
  }
  const markerFragment = document.createDocumentFragment();
  filterObjects().forEach((item) => {
    if (!Number.isFinite(Number(item.map_x)) || !Number.isFinite(Number(item.map_y))) {
      return;
    }
    const palette = getCategoryPalette(item.category);
    const marker = document.createElementNS("http://www.w3.org/2000/svg", "g");
    marker.setAttribute("class", "map-object-marker");
    marker.dataset.objectId = String(getObjectId(item));
    marker.setAttribute("transform", `translate(${Number(item.map_x)} ${Number(item.map_y)})`);
    marker.setAttribute("pointer-events", "all");
    const hit = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    hit.setAttribute("cx", "0");
    hit.setAttribute("cy", "0");
    hit.setAttribute("r", "18");
    hit.setAttribute("class", "map-object-marker-hit");
    hit.setAttribute("pointer-events", "all");
    const visual = document.createElementNS("http://www.w3.org/2000/svg", "g");
    visual.setAttribute("class", "map-object-marker-visual");
    visual.setAttribute("pointer-events", "none");
    const ring = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    ring.setAttribute("cx", "0");
    ring.setAttribute("cy", "0");
    ring.setAttribute("r", "8.4");
    ring.setAttribute("class", "map-object-marker-ring");
    const core = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    core.setAttribute("cx", "0");
    core.setAttribute("cy", "0");
    core.setAttribute("r", "4.8");
    core.setAttribute("class", "map-object-marker-core");
    core.setAttribute("fill", palette.accent);
    visual.append(ring, core);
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
    return;
  }
  state.transform = clampTransform(state.transform);
  state.svgRoot.setAttribute(
    "viewBox",
    `${state.transform.x} ${state.transform.y} ${state.transform.width} ${state.transform.height}`,
  );
  syncMarkerScale();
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
  const availableWidth = Math.max(0, rect.width - 56);
  const availableHeight = Math.max(0, rect.height - 92);
  let width = availableWidth;
  let height = width / aspect;
  if (height > availableHeight) {
    height = availableHeight;
    width = height * aspect;
  }
  refs.mapViewport.style.width = `${Math.max(0, width)}px`;
  refs.mapViewport.style.height = `${Math.max(0, height)}px`;
}

function syncMapViewport(animate = false) {
  updateMapViewportSize();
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
  const padding = bboxRatio < 0.14 ? 160 : 92;
  const maxScale = bboxRatio < 0.14 ? 4.3 : 5.4;
  const aspect = getViewportAspect();
  let targetWidth = bbox.width + padding * 2;
  let targetHeight = bbox.height + padding * 2;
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
  if (animate) {
    animateTransform(clampTransform(target));
    return;
  }
  if (state.transformFrame) {
    cancelAnimationFrame(state.transformFrame);
    state.transformFrame = 0;
  }
  state.transform = clampTransform(target);
  applyTransform();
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
  animateTransform({ ...state.homeViewBox, scale: 1 });
}

function clearDistrictSelection() {
  state.activeDistrict = null;
  describeCurrentScope();
  setActiveDistrictVisualState();
  renderCards();
  renderDistrictCharts();
  renderMarkers();
  hideMarkerPreview();
  updateUrlState();
  resetMapFocus();
  setMapState("Показана общая карта области");
}

function toggleDistrict(district) {
  state.activeDistrict = state.activeDistrict === district ? null : district;
  describeCurrentScope();
  setActiveDistrictVisualState();
  renderCards();
  renderDistrictCharts();
  renderMarkers();
  updateUrlState();
  if (state.activeDistrict) {
    focusDistrict(state.activeDistrict);
    setMapState(`Выбран район: ${state.activeDistrict}`);
  } else {
    clearDistrictSelection();
  }
}

function applyFilters() {
  describeCurrentScope();
  renderCards();
  renderDistrictCharts();
  renderMarkers();
  hideMarkerPreview();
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
    image.decoding = "async";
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

function renderModal(detail) {
  const palette = getCategoryPalette(detail.category);
  const statusColor = STATUS_COLORS[detail.status] || "#64748b";
  const feedback = detail.feedback || { likes: detail.likes || 0, dislikes: detail.dislikes || 0, can_vote: true, user_vote: null };
  const photos = Array.isArray(detail.photos) && detail.photos.length ? detail.photos : [{}];
  state.modalPhotoIndex = Math.min(state.modalPhotoIndex, photos.length - 1);
  const photo = photos[state.modalPhotoIndex];
  refs.modalContent.innerHTML = "";

  const head = createElement("div", "modal-head");
  head.appendChild(createElement("div", "modal-kicker", `${detail.category} · ${detail.year}`));
  head.appendChild(createElement("h2", "modal-title", detail.name));
  head.appendChild(createElement("p", "modal-subtitle", `${detail.locality} · ${detail.district}`));
  const status = createElement("div", "modal-status", detail.status);
  status.style.background = `${statusColor}18`;
  status.style.color = statusColor;
  status.style.border = `1px solid ${statusColor}55`;
  head.appendChild(status);
  refs.modalContent.appendChild(head);

  const columns = createElement("div", "modal-columns");
  const leftColumn = createElement("div", "modal-column");
  const rightColumn = createElement("div", "modal-column");
  const media = createElement("section", "modal-media");
  const frame = createElement("div", "modal-media-frame");
  frame.appendChild(makePhotoElement(photo, detail.name));
  media.appendChild(frame);
  const photoMeta = createElement("div", "modal-photo-meta");
  photoMeta.innerHTML = `<div><div class="modal-photo-caption">${photo.caption || detail.locality}</div></div><div>${photo.updated_at ? `Обновлено: ${photo.updated_at}` : "Дата не указана"}</div>`;
  media.appendChild(photoMeta);
  if (photos.length > 1) {
    const galleryNav = createElement("div", "site-header-actions");
    const prev = createElement("button", "icon-button", "←");
    const next = createElement("button", "icon-button", "→");
    prev.type = "button";
    next.type = "button";
    prev.disabled = state.modalPhotoIndex <= 0;
    next.disabled = state.modalPhotoIndex >= photos.length - 1;
    prev.addEventListener("click", () => {
      state.modalPhotoIndex -= 1;
      renderModal(detail);
    });
    next.addEventListener("click", () => {
      state.modalPhotoIndex += 1;
      renderModal(detail);
    });
    galleryNav.append(prev, next);
    media.appendChild(galleryNav);
  }
  const voteRow = createElement("div", "vote-row");
  const likeButton = buildVoteButton("like", feedback.likes, feedback.user_vote === "like", state.feedbackBusy || feedback.can_vote === false);
  const dislikeButton = buildVoteButton("dislike", feedback.dislikes, feedback.user_vote === "dislike", state.feedbackBusy || feedback.can_vote === false);
  likeButton.addEventListener("click", () => handleFeedback(detail, "like"));
  dislikeButton.addEventListener("click", () => handleFeedback(detail, "dislike"));
  voteRow.append(likeButton, dislikeButton);
  media.appendChild(voteRow);
  media.appendChild(createElement("div", "vote-note", feedback.can_vote === false ? "Голос с этого IP уже учтён" : "С одного IP доступен один голос"));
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
  note.appendChild(createElement("div", "modal-section-title", "Риски и теги"));
  note.appendChild(createElement("div", "modal-note-body", detail.risk || "Существенные риски не выделены."));
  const tags = createElement("div", "modal-tags");
  (detail.tags || []).forEach((tag) => {
    const chip = createElement("span", "modal-tag", tag);
    chip.style.background = palette.soft;
    chip.style.color = palette.text;
    tags.appendChild(chip);
  });
  note.appendChild(tags);
  rightColumn.appendChild(note);

  columns.append(leftColumn, rightColumn);
  refs.modalContent.appendChild(columns);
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
  refs.modalContent.innerHTML = `<div class="empty-state">Загрузка карточки объекта…</div>`;
  try {
    const detail = await fetchObjectDetail(objectId);
    state.detailCache.set(objectId, detail);
    renderModal(detail);
  } catch (_error) {
    refs.modalContent.innerHTML = `<div class="empty-state">Не удалось загрузить данные объекта.</div>`;
  }
}

function closeModal() {
  state.modalObjectId = null;
  updateUrlState();
  refs.modal.classList.add("is-hidden");
  refs.modal.setAttribute("aria-hidden", "true");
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
  state.objectsVersion += 1;
  invalidateObjectCaches();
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
  renderCards();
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
    renderCards();
  });
  refs.filtersToggle.addEventListener("click", () => setPanelState("filters", !refs.filtersPanel.classList.contains("is-open")));
  refs.legendToggle.addEventListener("click", () => setPanelState("legend", !refs.legendPanel.classList.contains("is-open")));
  refs.filtersRestore?.addEventListener("click", () => setPanelState("filters", true));
  refs.legendRestore?.addEventListener("click", () => setPanelState("legend", true));
  refs.activeDistrictChip?.addEventListener("click", () => {
    if (state.activeDistrict) {
      clearDistrictSelection();
    }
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
    if (window.innerWidth <= 960) {
      document.body.classList.remove("filters-collapsed", "legend-collapsed");
      refs.filtersPanel.classList.add("is-open");
      refs.legendPanel.classList.add("is-open");
    }
    syncPanelButtons();
    syncMapViewport(false);
  });
  refs.mapContainer.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof Element) || !state.activeDistrict) {
      return;
    }
    if (target.closest(".district-zone, .district-fill, .district-border, .district-label, .district-chart-slot, .map-object-marker")) {
      return;
    }
    clearDistrictSelection();
  });
}

async function init() {
  setMapState("Загрузка карты…");
  bindGlobalUi();
  bindCardsDragScroll();
  try {
    const [objects] = await Promise.all([fetchObjectSummaries(), injectMapSvg()]);
    state.objects = objects;
    state.objectsVersion += 1;
    invalidateObjectCaches();
    populateFilterControls();
    renderLegend();
    describeCurrentScope();
    applyLegendVisibility();
    renderCards();
    renderDistrictCharts();
    renderMarkers();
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
