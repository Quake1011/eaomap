const SVG_NS = "http://www.w3.org/2000/svg";
const ZOOM_STEP = 0.82;
const MAX_ZOOM = 14;
const DRAG_THRESHOLD = 4;

const picker = document.getElementById("admin-map-picker");
const xInput = document.getElementById("map-x-input");
const yInput = document.getElementById("map-y-input");
const clearButton = document.getElementById("map-picker-clear");
const resetButton = document.getElementById("map-picker-reset");
const zoomInButton = document.getElementById("map-picker-zoom-in");
const zoomOutButton = document.getElementById("map-picker-zoom-out");

if (picker && xInput && yInput) {
  void initMapPicker();
}

async function initMapPicker() {
  const svgUrl = picker.dataset.svgUrl;
  if (!svgUrl) {
    return;
  }

  picker.classList.add("is-loading");

  try {
    const response = await fetch(svgUrl, { headers: { Accept: "image/svg+xml" }, cache: "no-store" });
    if (!response.ok) {
      throw new Error(`map_picker_svg_failed:${response.status}`);
    }

    const svgText = await response.text();
    const parsed = new DOMParser().parseFromString(svgText, "image/svg+xml");
    const svgRoot = parsed.documentElement;
    svgRoot.removeAttribute("width");
    svgRoot.removeAttribute("height");
    svgRoot.setAttribute("preserveAspectRatio", "xMidYMid meet");

    const baseViewBox = readViewBox(svgRoot);
    if (!baseViewBox) {
      throw new Error("map_picker_missing_viewbox");
    }

    picker.replaceChildren(svgRoot);
    picker.classList.remove("is-loading");
    picker.classList.add("is-ready");

    const markerLayer = document.createElementNS(SVG_NS, "g");
    markerLayer.setAttribute("class", "map-picker-marker-layer");
    markerLayer.setAttribute("pointer-events", "none");
    svgRoot.appendChild(markerLayer);

    const aspect = baseViewBox.width / Math.max(1, baseViewBox.height);
    const minWidth = baseViewBox.width / MAX_ZOOM;
    const state = {
      baseViewBox,
      currentViewBox: { ...baseViewBox },
      aspect,
      minWidth,
      syncFrame: 0,
      dragPointerId: -1,
      dragStartX: 0,
      dragStartY: 0,
      dragStartViewBox: { ...baseViewBox },
      dragMoved: false,
      suppressClickUntil: 0,
    };

    const commitView = () => {
      state.syncFrame = 0;
      applyViewBox(svgRoot, state.currentViewBox);
      renderMarker(markerLayer, parseCoordinate(xInput.value), parseCoordinate(yInput.value), getMarkerScale(state));
    };

    const syncView = (immediate = false) => {
      if (immediate) {
        if (state.syncFrame) {
          cancelAnimationFrame(state.syncFrame);
          state.syncFrame = 0;
        }
        commitView();
        return;
      }
      if (state.syncFrame) {
        return;
      }
      state.syncFrame = requestAnimationFrame(commitView);
    };

    const setMarkerPosition = (x, y) => {
      xInput.value = formatCoordinate(x);
      yInput.value = formatCoordinate(y);
      renderMarker(markerLayer, x, y, getMarkerScale(state));
    };

    const renderFromInputs = () => {
      renderMarker(markerLayer, parseCoordinate(xInput.value), parseCoordinate(yInput.value), getMarkerScale(state));
    };

    const resetView = () => {
      state.currentViewBox = { ...state.baseViewBox };
      syncView(true);
    };

    const zoomAtClientPoint = (scaleFactor, clientX, clientY) => {
      const point = clientPointToSvg(svgRoot, clientX, clientY);
      if (!point) {
        return;
      }
      const nextWidth = clampNumber(state.currentViewBox.width * scaleFactor, state.minWidth, state.baseViewBox.width);
      const nextHeight = nextWidth / state.aspect;
      const ratioX = (point.x - state.currentViewBox.x) / Math.max(1, state.currentViewBox.width);
      const ratioY = (point.y - state.currentViewBox.y) / Math.max(1, state.currentViewBox.height);
      state.currentViewBox = clampViewBox(
        {
          x: point.x - ratioX * nextWidth,
          y: point.y - ratioY * nextHeight,
          width: nextWidth,
          height: nextHeight,
        },
        state.baseViewBox,
        state.aspect,
        state.minWidth,
      );
      syncView();
    };

    const zoomFromCenter = (scaleFactor) => {
      const rect = picker.getBoundingClientRect();
      zoomAtClientPoint(scaleFactor, rect.left + rect.width / 2, rect.top + rect.height / 2);
    };

    const handlePointerDown = (event) => {
      if (event.button !== 0 && event.pointerType !== "touch") {
        return;
      }
      state.dragPointerId = event.pointerId;
      state.dragStartX = event.clientX;
      state.dragStartY = event.clientY;
      state.dragStartViewBox = { ...state.currentViewBox };
      state.dragMoved = false;
      picker.setPointerCapture?.(event.pointerId);
    };

    const handlePointerMove = (event) => {
      if (event.pointerId !== state.dragPointerId) {
        return;
      }
      const deltaX = event.clientX - state.dragStartX;
      const deltaY = event.clientY - state.dragStartY;
      if (!state.dragMoved && Math.hypot(deltaX, deltaY) >= DRAG_THRESHOLD) {
        state.dragMoved = true;
        picker.classList.add("is-panning");
      }
      if (!state.dragMoved) {
        return;
      }
      const rect = picker.getBoundingClientRect();
      state.currentViewBox = clampViewBox(
        {
          ...state.dragStartViewBox,
          x: state.dragStartViewBox.x - (deltaX / Math.max(1, rect.width)) * state.dragStartViewBox.width,
          y: state.dragStartViewBox.y - (deltaY / Math.max(1, rect.height)) * state.dragStartViewBox.height,
        },
        state.baseViewBox,
        state.aspect,
        state.minWidth,
      );
      syncView();
      event.preventDefault();
    };

    const releasePointer = (pointerId) => {
      if (pointerId !== state.dragPointerId) {
        return;
      }
      if (picker.hasPointerCapture?.(pointerId)) {
        picker.releasePointerCapture?.(pointerId);
      }
      picker.classList.remove("is-panning");
      if (state.dragMoved) {
        state.suppressClickUntil = performance.now() + 180;
      }
      state.dragPointerId = -1;
      state.dragMoved = false;
    };

    const initialX = parseCoordinate(picker.dataset.mapX || xInput.value);
    const initialY = parseCoordinate(picker.dataset.mapY || yInput.value);

    applyViewBox(svgRoot, state.currentViewBox);
    renderMarker(markerLayer, initialX, initialY, getMarkerScale(state));

    svgRoot.addEventListener("click", (event) => {
      if (performance.now() < state.suppressClickUntil) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      const point = clientPointToSvg(svgRoot, event.clientX, event.clientY);
      if (!point) {
        return;
      }
      setMarkerPosition(point.x, point.y);
    });

    picker.addEventListener("pointerdown", handlePointerDown);
    picker.addEventListener("pointermove", handlePointerMove);
    picker.addEventListener("pointerup", (event) => releasePointer(event.pointerId));
    picker.addEventListener("pointercancel", (event) => releasePointer(event.pointerId));
    picker.addEventListener("lostpointercapture", (event) => releasePointer(event.pointerId));
    picker.addEventListener(
      "wheel",
      (event) => {
        event.preventDefault();
        const scaleFactor = event.deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP;
        zoomAtClientPoint(scaleFactor, event.clientX, event.clientY);
      },
      { passive: false },
    );

    xInput.addEventListener("input", renderFromInputs);
    yInput.addEventListener("input", renderFromInputs);
    clearButton?.addEventListener("click", () => {
      xInput.value = "";
      yInput.value = "";
      markerLayer.replaceChildren();
    });
    resetButton?.addEventListener("click", resetView);
    zoomInButton?.addEventListener("click", () => zoomFromCenter(ZOOM_STEP));
    zoomOutButton?.addEventListener("click", () => zoomFromCenter(1 / ZOOM_STEP));
  } catch (_error) {
    picker.classList.remove("is-loading");
    picker.textContent = "Не удалось загрузить карту для установки точки.";
  }
}

function readViewBox(svgRoot) {
  if (svgRoot.viewBox?.baseVal?.width && svgRoot.viewBox.baseVal.height) {
    const { x, y, width, height } = svgRoot.viewBox.baseVal;
    return { x, y, width, height };
  }
  const raw = String(svgRoot.getAttribute("viewBox") || "").trim().split(/\s+/).map(Number);
  if (raw.length !== 4 || raw.some((item) => !Number.isFinite(item))) {
    return null;
  }
  return {
    x: raw[0],
    y: raw[1],
    width: raw[2],
    height: raw[3],
  };
}

function clampViewBox(viewBox, baseViewBox, aspect, minWidth) {
  const width = clampNumber(viewBox.width, minWidth, baseViewBox.width);
  const height = width / Math.max(0.0001, aspect);
  const maxX = baseViewBox.x + baseViewBox.width - width;
  const maxY = baseViewBox.y + baseViewBox.height - height;
  return {
    x: clampNumber(viewBox.x, baseViewBox.x, maxX),
    y: clampNumber(viewBox.y, baseViewBox.y, maxY),
    width,
    height,
  };
}

function applyViewBox(svgRoot, viewBox) {
  svgRoot.setAttribute("viewBox", `${viewBox.x} ${viewBox.y} ${viewBox.width} ${viewBox.height}`);
}

function clampNumber(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

function getMarkerScale(state) {
  return Math.max(0.38, state.currentViewBox.width / Math.max(1, state.baseViewBox.width));
}

function parseCoordinate(value) {
  const normalized = String(value || "").trim().replace(",", ".");
  if (!normalized) {
    return null;
  }
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

function formatCoordinate(value) {
  return Number(value).toFixed(2).replace(/\.00$/, "");
}

function clientPointToSvg(svgRoot, clientX, clientY) {
  if (!svgRoot.createSVGPoint) {
    return null;
  }
  const matrix = svgRoot.getScreenCTM();
  if (!matrix) {
    return null;
  }
  const point = svgRoot.createSVGPoint();
  point.x = clientX;
  point.y = clientY;
  return point.matrixTransform(matrix.inverse());
}

function renderMarker(layer, x, y, markerScale = 1) {
  layer.replaceChildren();
  if (!Number.isFinite(x) || !Number.isFinite(y)) {
    return;
  }

  const marker = document.createElementNS(SVG_NS, "g");
  marker.setAttribute("transform", `translate(${x} ${y}) scale(${markerScale})`);

  const pin = document.createElementNS(SVG_NS, "path");
  pin.setAttribute("class", "map-picker-marker-pin");
  pin.setAttribute("d", "M 0 0 C -9 -7 -14 -15 -14 -24 C -14 -34 -8 -40 0 -40 C 8 -40 14 -34 14 -24 C 14 -15 9 -7 0 0 Z");

  const core = document.createElementNS(SVG_NS, "circle");
  core.setAttribute("class", "map-picker-marker-core");
  core.setAttribute("cx", "0");
  core.setAttribute("cy", "-24");
  core.setAttribute("r", "7");

  const label = document.createElementNS(SVG_NS, "text");
  label.setAttribute("class", "map-picker-marker-label");
  label.setAttribute("x", "0");
  label.setAttribute("y", "-50");
  label.textContent = `${formatCoordinate(x)}, ${formatCoordinate(y)}`;

  marker.append(pin, core, label);
  layer.appendChild(marker);
}
