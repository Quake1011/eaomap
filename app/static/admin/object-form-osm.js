const ol = globalThis.ol;

if (!ol) {
  throw new Error("OpenLayers bundle is not available.");
}

const defaultControls =
  typeof ol.control?.defaults === "function"
    ? ol.control.defaults
    : ol.control?.defaults?.defaults;

const {
  Map: OlMap,
  View,
  Feature,
  format: { GeoJSON },
  geom: { Point, Polygon },
  layer: { Tile: TileLayer, Vector: VectorLayer },
  proj: { fromLonLat, toLonLat, transformExtent },
  source: { OSM, Vector: VectorSource },
  style: { Fill, Stroke, Style, Circle: CircleStyle },
} = ol;

const picker = document.getElementById("admin-map-picker");
const latitudeInput = document.getElementById("map-latitude-input");
const longitudeInput = document.getElementById("map-longitude-input");
const coordinateMethodInput = document.getElementById("map-coordinate-method");
const approximateSuggest = document.getElementById("map-approximate-suggest");
const approximateAddressInput = document.getElementById("map-approximate-address-input");
const approximateAddressValueInput = document.getElementById("map-approximate-address-value");
const approximateSuggestList = document.getElementById("map-approximate-suggestions");
const approximateButton = document.getElementById("map-picker-approximate");
const placeApproximateButton = document.getElementById("map-picker-place-approximate");
const clearButton = document.getElementById("map-picker-clear");
const resetButton = document.getElementById("map-picker-reset");
const zoomInButton = document.getElementById("map-picker-zoom-in");
const zoomOutButton = document.getElementById("map-picker-zoom-out");
const mapPickerStatus = document.getElementById("map-picker-status");
const districtInput = document.querySelector('[name="district"]');
const localityInput = document.querySelector('[name="locality"]');
const nameInput = document.querySelector('[name="name"]');
const categoryInput = document.querySelector('[name="category"]');
const APPROXIMATE_SUGGEST_LIMIT = 6;
const PLACE_LABELS = {
  city: "Город",
  town: "Посёлок",
  village: "Село",
  hamlet: "Деревня",
  locality: "Населённый пункт",
};
const PLACE_PRIORITY = {
  city: 4,
  town: 3,
  village: 2,
  hamlet: 1,
  locality: 1,
};

if (picker && latitudeInput && longitudeInput) {
  void initMapPicker();
}

async function readMapBundle() {
  const response = await fetch("/api/public/map", { headers: { Accept: "application/json" } });
  if (!response.ok) {
    throw new Error(`map_bundle_failed:${response.status}`);
  }
  return response.json();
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
  const feature = new GeoJSON().readFeature(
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
  return feature;
}

function buildMarkerStyle() {
  return new Style({
    image: new CircleStyle({
      radius: 9,
      fill: new Fill({ color: "#d4552d" }),
      stroke: new Stroke({ color: "rgba(255,255,255,0.96)", width: 3 }),
    }),
  });
}

function districtStyle() {
  return new Style({
    fill: new Fill({ color: "rgba(255,255,255,0.02)" }),
    stroke: new Stroke({ color: "rgba(24,59,86,0.42)", width: 1.6 }),
  });
}

function maskStyle() {
  return new Style({
    fill: new Fill({ color: "rgba(255,255,255,0.76)" }),
  });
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
  return Number(value).toFixed(6).replace(/0+$/, "").replace(/\.$/, "");
}

function normalizeLookupText(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/ё/g, "е")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim()
    .replace(/\s+/g, " ");
}

function tokenizeLookupText(value) {
  return normalizeLookupText(value).split(" ").filter(Boolean);
}

function escapeRegExp(value) {
  return String(value || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function scoreLookupText(query, candidate) {
  const normalizedQuery = normalizeLookupText(query);
  const normalizedCandidate = normalizeLookupText(candidate);
  if (!normalizedQuery || !normalizedCandidate) {
    return 0;
  }
  if (normalizedQuery === normalizedCandidate) {
    return 4;
  }
  if (normalizedQuery.includes(normalizedCandidate)) {
    return 3 + normalizedCandidate.length / Math.max(1, normalizedQuery.length);
  }
  if (normalizedCandidate.includes(normalizedQuery)) {
    return 2 + normalizedQuery.length / Math.max(1, normalizedCandidate.length);
  }

  const queryTokens = new Set(tokenizeLookupText(normalizedQuery));
  const candidateTokens = new Set(tokenizeLookupText(normalizedCandidate));
  if (!queryTokens.size || !candidateTokens.size) {
    return 0;
  }

  let overlap = 0;
  candidateTokens.forEach((token) => {
    if (queryTokens.has(token)) {
      overlap += 1;
    }
  });

  let prefixHits = 0;
  candidateTokens.forEach((candidateToken) => {
    queryTokens.forEach((queryToken) => {
      if (candidateToken.startsWith(queryToken) || queryToken.startsWith(candidateToken)) {
        prefixHits += 1;
      }
    });
  });

  return overlap / Math.max(1, candidateTokens.size) + Math.min(prefixHits, 3) * 0.22;
}

function placePriority(place) {
  return PLACE_PRIORITY[String(place || "").toLowerCase()] || 0;
}

function placeLabel(place) {
  return PLACE_LABELS[String(place || "").toLowerCase()] || "Населённый пункт";
}

function composeSuggestionDisplay(settlementName, query) {
  const trimmedQuery = String(query || "").trim();
  if (!trimmedQuery) {
    return settlementName;
  }
  const normalizedQuery = normalizeLookupText(trimmedQuery);
  const normalizedSettlement = normalizeLookupText(settlementName);
  if (!normalizedQuery || normalizedQuery === normalizedSettlement) {
    return settlementName;
  }
  if (normalizedSettlement.startsWith(normalizedQuery)) {
    return settlementName;
  }
  if (normalizedQuery.includes(normalizedSettlement)) {
    return trimmedQuery;
  }
  return `${settlementName}, ${trimmedQuery}`;
}

function trimSuggestionAddress(query, settlementName) {
  const raw = String(query || "").trim();
  if (!raw) {
    return "";
  }

  const cleaned = raw.replace(
    new RegExp(
      `^\\s*(?:г\\.?|гор\\.?|город|пгт\\.?|пос\\.?|поселок|посёлок|с\\.?|село|д\\.?|дер\\.?|деревня)?\\s*${escapeRegExp(settlementName)}\\s*[,;:\\-]?\\s*`,
      "i",
    ),
    "",
  );
  const trimmed = cleaned.trim();
  if (!trimmed || normalizeLookupText(trimmed) === normalizeLookupText(settlementName)) {
    return "";
  }
  return trimmed;
}

function looksLikePreciseAddressQuery(value) {
  const raw = String(value || "").trim();
  if (!raw) {
    return false;
  }
  return (
    /\d/.test(raw) ||
    /\b(ул|улица|просп|проспект|пер|переул|проезд|дом|д\.|строение|стр\.|корпус|к\.|шоссе|площадь|наб\.|набережная)\b/i.test(
      raw,
    ) ||
    tokenizeLookupText(raw).length >= 4
  );
}

function buildSettlementIndex(bundle, districtFeatures) {
  const settlements = Array.isArray(bundle?.settlements) ? bundle.settlements : [];
  return settlements
    .map((settlement) => {
      const longitude = Number(settlement?.longitude);
      const latitude = Number(settlement?.latitude);
      if (!Number.isFinite(longitude) || !Number.isFinite(latitude)) {
        return null;
      }

      const projectedCoordinate = fromLonLat([longitude, latitude]);
      let district = "";
      for (const districtFeature of districtFeatures) {
        const geometry = districtFeature.getGeometry();
        if (geometry?.intersectsCoordinate(projectedCoordinate)) {
          district = String(districtFeature.get("name") || "").trim();
          break;
        }
      }

      return {
        name: String(settlement?.name || "").trim(),
        normalized: normalizeLookupText(settlement?.normalized || settlement?.name || ""),
        longitude,
        latitude,
        place: String(settlement?.place || "").trim(),
        district,
      };
    })
    .filter(Boolean)
    .sort(
      (left, right) =>
        placePriority(right.place) - placePriority(left.place) || left.name.localeCompare(right.name, "ru"),
    );
}

function rankSettlementMatches(query, settlements, currentDistrict = "") {
  return settlements
    .map((settlement) => {
      const nameScore = scoreLookupText(query, settlement.name);
      const districtScore = scoreLookupText(query, settlement.district);
      return {
        settlement,
        nameScore,
        score:
          Math.max(nameScore, districtScore * 0.65) +
          (settlement.district === currentDistrict ? 0.24 : 0) +
          placePriority(settlement.place) * 0.08,
      };
    })
    .sort(
      (left, right) =>
        right.score - left.score ||
        placePriority(right.settlement.place) - placePriority(left.settlement.place) ||
        left.settlement.name.localeCompare(right.settlement.name, "ru"),
    );
}

function buildApproximateSuggestions({ query, locality, district, settlements }) {
  const trimmedQuery = String(query || "").trim();
  const trimmedLocality = String(locality || "").trim();
  const currentDistrict = String(district || "").trim();
  const hasQuery = Boolean(normalizeLookupText(trimmedQuery));
  if (hasQuery && looksLikePreciseAddressQuery(trimmedQuery)) {
    return [];
  }
  const hasLocality = Boolean(normalizeLookupText(trimmedLocality));
  const districtSettlements = settlements.filter((settlement) => settlement.district === currentDistrict);
  const fallbackSettlements = districtSettlements.length ? districtSettlements : settlements;
  const suggestionMap = new Map();

  const addSuggestion = (item) => {
    if (!item?.locality && !item?.approximateAddress) {
      return;
    }
    const existing = suggestionMap.get(item.key);
    if (!existing || item.score > existing.score) {
      suggestionMap.set(item.key, item);
    }
  };

  if (hasLocality) {
    const bestLocalityMatch = rankSettlementMatches(trimmedLocality, settlements, currentDistrict).find(
      (entry) => entry.nameScore >= 0.78,
    );
    const matchedSettlement = bestLocalityMatch?.settlement || null;
    const resolvedLocality = matchedSettlement?.name || trimmedLocality;
    const resolvedDistrict = matchedSettlement?.district || currentDistrict;
    const resolvedAddress = matchedSettlement ? trimSuggestionAddress(trimmedQuery, matchedSettlement.name) : trimmedQuery;
    const displayValue = matchedSettlement
      ? composeSuggestionDisplay(matchedSettlement.name, trimmedQuery)
      : trimmedQuery
        ? `${resolvedLocality}, ${trimmedQuery}`
        : resolvedLocality;

    addSuggestion({
      key: `primary:${normalizeLookupText(resolvedLocality)}:${normalizeLookupText(resolvedAddress)}:${normalizeLookupText(
        resolvedDistrict,
      )}`,
      displayValue,
      title: displayValue,
      badge: trimmedQuery ? "Ориентир" : "Пункт",
      meta: matchedSettlement
        ? `${placeLabel(matchedSettlement.place)} · ${resolvedDistrict} · ${
            trimmedQuery ? "поставить черновую точку" : "центр населённого пункта"
          }`
        : `${resolvedDistrict || "ЕАО"} · ${trimmedQuery ? "использовать данные формы" : "данные из карточки объекта"}`,
      locality: resolvedLocality,
      district: resolvedDistrict,
      approximateAddress: resolvedAddress,
      score: 9.5 + (bestLocalityMatch?.score || 0),
    });
  }

  let rankedSettlements = [];
  if (hasQuery) {
    rankedSettlements = rankSettlementMatches(trimmedQuery, settlements, currentDistrict)
      .filter((entry) => entry.nameScore >= 0.78)
      .slice(0, APPROXIMATE_SUGGEST_LIMIT);

    if (!rankedSettlements.length && !hasLocality) {
      rankedSettlements = fallbackSettlements.slice(0, APPROXIMATE_SUGGEST_LIMIT).map((settlement, index) => ({
        settlement,
        nameScore: 0,
        score: 1.2 - index * 0.01,
      }));
    }
  } else {
    rankedSettlements = fallbackSettlements.slice(0, APPROXIMATE_SUGGEST_LIMIT).map((settlement, index) => ({
      settlement,
      nameScore: 0,
      score: 1 - index * 0.01,
    }));
  }

  rankedSettlements.forEach((entry, index) => {
    const settlement = entry.settlement;
    const resolvedAddress = trimSuggestionAddress(trimmedQuery, settlement.name);
    const displayValue = composeSuggestionDisplay(settlement.name, trimmedQuery);

    addSuggestion({
      key: `settlement:${settlement.normalized}:${normalizeLookupText(resolvedAddress)}:${normalizeLookupText(
        settlement.district,
      )}`,
      displayValue,
      title: displayValue,
      badge: hasQuery ? (entry.nameScore >= 0.78 ? "Совпадение" : "Пункт") : "Пункт",
      meta: `${placeLabel(settlement.place)} · ${settlement.district || "ЕАО"} · ${
        hasQuery ? "выбрать населённый пункт для точки" : "подставить населённый пункт"
      }`,
      locality: settlement.name,
      district: settlement.district || currentDistrict,
      approximateAddress: resolvedAddress,
      score: 6.5 + entry.score - index * 0.02,
    });
  });

  return Array.from(suggestionMap.values())
    .sort((left, right) => right.score - left.score || left.title.localeCompare(right.title, "ru"))
    .slice(0, APPROXIMATE_SUGGEST_LIMIT);
}

function setPickerStatus(message = "", isError = false) {
  if (!mapPickerStatus) {
    return;
  }
  mapPickerStatus.textContent = message;
  mapPickerStatus.classList.toggle("is-error", Boolean(message) && isError);
}

async function requestApproximatePoint(payload) {
  const response = await fetch("/api/admin/object-location/approximate", {
    method: "POST",
    headers: {
      "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content,
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    cache: "no-store",
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (response.ok) {
    return data;
  }
  const errorCode = String(data?.error || "");
  if (errorCode === "missing_location_hint") {
    throw new Error("Укажите населённый пункт или ориентир, чтобы найти примерную точку.");
  }
  if (errorCode === "invalid_district") {
    throw new Error("Сначала выберите корректный муниципалитет.");
  }
  if (errorCode === "location_not_resolved") {
    throw new Error("Не удалось определить примерную точку по указанным данным.");
  }
  if (response.status === 401 || errorCode === "unauthorized") {
    throw new Error("Сессия администратора истекла. Обновите страницу и войдите снова.");
  }
  throw new Error("Не удалось получить примерную точку.");
}

async function requestOsmAddressSearch(payload) {
  const response = await fetch("/api/admin/object-location/search", {
    method: "POST",
    headers: {
      "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content,
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    cache: "no-store",
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => ({}));
  if (response.ok) {
    return {
      query: String(data?.query || "").trim(),
      results: Array.isArray(data?.results) ? data.results : [],
    };
  }
  const errorCode = String(data?.error || "");
  if (errorCode === "missing_location_hint" || errorCode === "missing_query") {
    throw new Error("Укажите адрес или населённый пункт для поиска в OSM.");
  }
  if (errorCode === "invalid_district") {
    throw new Error("Сначала выберите корректный муниципалитет.");
  }
  if (response.status === 401 || errorCode === "unauthorized") {
    throw new Error("Сессия администратора истекла. Обновите страницу и войдите снова.");
  }
  if (errorCode === "osm_address_search_failed") {
    throw new Error("OSM сейчас не отвечает на адресный поиск.");
  }
  throw new Error("Не удалось выполнить адресный поиск в OSM.");
}

async function initMapPicker() {
  picker.classList.add("is-loading");
  try {
    const bundle = await readMapBundle();
    const geoJson = new GeoJSON();
    const regionFeature = geoJson.readFeature(bundle.region, { featureProjection: "EPSG:3857" });
    const districtFeatures = geoJson.readFeatures(bundle.districts, { featureProjection: "EPSG:3857" });
    const settlementIndex = buildSettlementIndex(bundle, districtFeatures);
    const regionExtent = transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857");
    const paddedExtent = [
      regionExtent[0] - 18000,
      regionExtent[1] - 18000,
      regionExtent[2] + 18000,
      regionExtent[3] + 18000,
    ];

    const markerSource = new VectorSource();
    const markerLayer = new VectorLayer({
      source: markerSource,
      style: buildMarkerStyle(),
      zIndex: 40,
    });

      const map = new OlMap({
      target: picker,
      layers: [
        new TileLayer({
          source: new OSM({ url: "/api/map-tiles/osm/{z}/{x}/{y}.png" }),
          zIndex: 0,
        }),
        new VectorLayer({
          source: new VectorSource({
            features: [buildMaskFeature(bundle.region)],
          }),
          style: maskStyle(),
          zIndex: 10,
        }),
        new VectorLayer({
          source: new VectorSource({ features: districtFeatures }),
          style: districtStyle(),
          zIndex: 20,
        }),
        markerLayer,
      ],
      view: new View({
        center: fromLonLat([(bundle.bounds[0] + bundle.bounds[2]) / 2, (bundle.bounds[1] + bundle.bounds[3]) / 2]),
        zoom: 8,
        minZoom: 7.6,
        maxZoom: 18,
        extent: paddedExtent,
        constrainOnlyCenter: true,
        smoothExtentConstraint: true,
      }),
      controls: defaultControls ? defaultControls({ zoom: false, rotate: false }) : undefined,
    });

    const markerFeature = new Feature();
    const suggestState = {
      items: [],
      activeIndex: -1,
      closeTimer: 0,
    };

    const readApproximateAddressValue = () =>
      String(approximateAddressValueInput?.value || approximateAddressInput?.value || "").trim();

    const syncApproximateAddressValue = (value = approximateAddressInput?.value || "") => {
      if (approximateAddressValueInput) {
        approximateAddressValueInput.value = value;
      }
    };

    const syncMarkerFromInputs = () => {
      const latitude = parseCoordinate(latitudeInput.value);
      const longitude = parseCoordinate(longitudeInput.value);
      if (latitude === null || longitude === null) {
        markerSource.clear();
        return;
      }
      markerFeature.setGeometry(new Point(fromLonLat([longitude, latitude])));
      if (!markerSource.hasFeature(markerFeature)) {
        markerSource.addFeature(markerFeature);
      }
    };

    const setCoordinate = (latitude, longitude, fit = false, method = "unknown") => {
      latitudeInput.value = formatCoordinate(latitude);
      longitudeInput.value = formatCoordinate(longitude);
      if (coordinateMethodInput) coordinateMethodInput.value = method;
      syncMarkerFromInputs();
      if (fit) {
        map.getView().animate({
          center: fromLonLat([longitude, latitude]),
          zoom: Math.max(11, map.getView().getZoom() || 8),
          duration: 220,
        });
      }
    };

    const closeSuggestions = () => {
      window.clearTimeout(suggestState.closeTimer);
      suggestState.items = [];
      suggestState.activeIndex = -1;
      if (!approximateSuggestList || !approximateAddressInput) {
        return;
      }
      approximateSuggestList.hidden = true;
      approximateAddressInput.setAttribute("aria-expanded", "false");
      approximateAddressInput.removeAttribute("aria-activedescendant");
      approximateSuggestList.replaceChildren();
    };

    const setActiveSuggestion = (index) => {
      if (!approximateSuggestList || !approximateAddressInput || !suggestState.items.length) {
        suggestState.activeIndex = -1;
        return;
      }

      const safeIndex = ((index % suggestState.items.length) + suggestState.items.length) % suggestState.items.length;
      suggestState.activeIndex = safeIndex;
      Array.from(approximateSuggestList.children).forEach((element, elementIndex) => {
        const isActive = elementIndex === safeIndex;
        element.classList.toggle("is-active", isActive);
        element.setAttribute("aria-selected", isActive ? "true" : "false");
        if (isActive) {
          approximateAddressInput.setAttribute("aria-activedescendant", element.id);
          element.scrollIntoView({ block: "nearest" });
        }
      });
    };

    const runApproximateLookup = async ({
      district,
      locality,
      approximateAddress,
      statusMessage = "Определяем примерную точку…",
      busyLabel = "Поиск…",
      actionButton = approximateButton,
    }) => {
      const resolvedDistrict = String(district || "").trim();
      const resolvedLocality = String(locality || "").trim();
      const resolvedApproximateAddress = String(approximateAddress || "").trim();
      if (!resolvedDistrict || (!resolvedLocality && !resolvedApproximateAddress)) {
        throw new Error("Укажите населённый пункт или ориентир, чтобы найти примерную точку.");
      }

      const originalLabel = actionButton?.textContent;
      if (actionButton) {
        actionButton.disabled = true;
        actionButton.textContent = busyLabel;
      }
      setPickerStatus(statusMessage);
      try {
        const result = await requestApproximatePoint({
          name: String(nameInput?.value || "").trim(),
          category: String(categoryInput?.value || "").trim(),
          district: resolvedDistrict,
          locality: resolvedLocality,
          approximate_address: resolvedApproximateAddress,
        });
        setCoordinate(result.latitude, result.longitude, true, "approximate");
        setPickerStatus(result.hint || "Примерная точка выставлена.");
        return result;
      } catch (error) {
        const message = error instanceof Error ? error.message : "Не удалось определить примерную точку.";
        setPickerStatus(message, true);
        throw error;
      } finally {
        if (actionButton) {
          actionButton.disabled = false;
          actionButton.textContent = originalLabel || "Поставить примерно";
        }
      }
    };

    const renderSuggestionItems = (items) => {
      if (!approximateSuggestList || !approximateAddressInput) {
        return;
      }

      suggestState.items = items;
      approximateSuggestList.replaceChildren();
      if (!items.length) {
        closeSuggestions();
        return;
      }

      items.forEach((item, index) => {
        const button = document.createElement("button");
        button.type = "button";
        button.id = `map-approximate-suggestion-${index}`;
        button.className = "geo-suggest-item";
        button.setAttribute("role", "option");
        button.setAttribute("aria-selected", "false");
        button.addEventListener("pointerdown", (event) => {
          event.preventDefault();
        });
        button.addEventListener("click", () => {
          void applySuggestion(item);
        });

        const head = document.createElement("span");
        head.className = "geo-suggest-item-head";

        const title = document.createElement("span");
        title.className = "geo-suggest-item-title";
        title.textContent = item.title;

        const badge = document.createElement("span");
        badge.className = "geo-suggest-item-badge";
        badge.textContent = item.badge;

        const meta = document.createElement("span");
        meta.className = "geo-suggest-item-meta";
        meta.textContent = item.meta;

        head.append(title, badge);
        button.append(head, meta);
        approximateSuggestList.append(button);
      });

      approximateSuggestList.hidden = false;
      approximateAddressInput.setAttribute("aria-expanded", "true");
      setActiveSuggestion(0);
    };

    const applySuggestion = async (suggestion) => {
      if (!suggestion) {
        return;
      }

      if (districtInput && suggestion.district) {
        const hasDistrictOption = Array.from(districtInput.options).some((option) => option.value === suggestion.district);
        if (hasDistrictOption) {
          districtInput.value = suggestion.district;
        }
      }
      if (localityInput && suggestion.locality) {
        localityInput.value = suggestion.locality;
      }
      if (approximateAddressInput) {
        approximateAddressInput.value = suggestion.displayValue || suggestion.approximateAddress || "";
      }
      syncApproximateAddressValue(suggestion.approximateAddress || suggestion.displayValue || "");
      closeSuggestions();

      if (suggestion.source === "osm") {
        const latitude = Number(suggestion.latitude);
        const longitude = Number(suggestion.longitude);
        if (Number.isFinite(latitude) && Number.isFinite(longitude)) {
          setCoordinate(latitude, longitude, true, "address_geocode");
          setPickerStatus(suggestion.hint || "Точка выбрана по результату поиска OSM.");
          return;
        }
      }

      await runApproximateLookup({
        district: String(districtInput?.value || suggestion.district || "").trim(),
        locality: suggestion.locality,
        approximateAddress: suggestion.approximateAddress,
        statusMessage: "Ставим черновую точку по выбранной подсказке…",
        busyLabel: "Ставим…",
      });
    };

    const renderSuggestions = () => {
      if (!approximateSuggestList || !approximateAddressInput) {
        return;
      }

      const items = buildApproximateSuggestions({
        query: approximateAddressInput.value,
        locality: String(localityInput?.value || "").trim(),
        district: String(districtInput?.value || "").trim(),
        settlements: settlementIndex,
      });

      renderSuggestionItems(items);
    };

    const searchAddressInOsm = async ({ fallbackToApproximate = false } = {}) => {
      const district = String(districtInput?.value || "").trim();
      const locality = String(localityInput?.value || "").trim();
      const approximateAddress = readApproximateAddressValue();
      const canUseApproximateFallback = Boolean(district && (locality || approximateAddress));
      if (!locality && !approximateAddress) {
        setPickerStatus("Укажите адрес или населённый пункт для поиска в OSM.", true);
        return false;
      }

      const originalLabel = approximateButton?.textContent;
      let fallbackReason = "";
      if (approximateButton) {
        approximateButton.disabled = true;
        approximateButton.textContent = "Ищем…";
      }
      setPickerStatus("Ищем точный адрес через OSM…");

      try {
        const result = await requestOsmAddressSearch({
          district,
          locality,
          approximate_address: approximateAddress,
        });
        const items = result.results.filter((item) => item && typeof item === "object");

        if (items.length === 1) {
          await applySuggestion(items[0]);
          return true;
        }

        if (items.length > 1) {
          renderSuggestionItems(items);
          setPickerStatus("Найдено несколько адресов в OSM. Выберите точный вариант из списка.");
          return true;
        }

        fallbackReason = "OSM не нашёл точного совпадения по этому адресу";
      } catch (error) {
        fallbackReason = error instanceof Error ? error.message : "OSM сейчас недоступен для адресного поиска";
      } finally {
        if (approximateButton) {
          approximateButton.disabled = false;
          approximateButton.textContent = originalLabel || "Найти адрес";
        }
      }

      closeSuggestions();
      if (!fallbackToApproximate || !canUseApproximateFallback) {
        const cleanReason = String(fallbackReason || "OSM не смог обработать этот адрес").replace(/[.?!\s]+$/u, "");
        const suffix = canUseApproximateFallback
          ? " Уточните адрес и попробуйте ещё раз."
          : " Выберите район, если нужен локальный черновой режим.";
        setPickerStatus(`${cleanReason}.${suffix}`, true);
        return false;
      }

      try {
        await runApproximateLookup({
          district,
          locality,
          approximateAddress,
          statusMessage: "Точный адрес в OSM не найден, ставим черновую точку по локальным данным…",
          busyLabel: "Ставим…",
        });
        return true;
      } catch (error) {
        void error;
        return false;
      }
    };

    const fitRegion = (duration = 0) => {
      map.getView().fit(regionFeature.getGeometry(), {
        padding: [26, 26, 26, 26],
        duration,
        maxZoom: 9.8,
      });
    };

    map.on("singleclick", (event) => {
      const [longitude, latitude] = toLonLat(event.coordinate);
      setCoordinate(latitude, longitude);
      setPickerStatus("Точка поставлена. Выберите основание привязки и проверьте совпадение перед сохранением.");
    });

    const markCoordinateAsUnverified = () => {
      if (coordinateMethodInput) coordinateMethodInput.value = "unknown";
      syncMarkerFromInputs();
    };
    latitudeInput.addEventListener("input", markCoordinateAsUnverified);
    longitudeInput.addEventListener("input", markCoordinateAsUnverified);
    approximateAddressInput?.addEventListener("focus", renderSuggestions);
    approximateAddressInput?.addEventListener("input", () => {
      if (coordinateMethodInput) coordinateMethodInput.value = "unknown";
      syncApproximateAddressValue();
      setPickerStatus("");
      renderSuggestions();
    });
    approximateAddressInput?.addEventListener("keydown", (event) => {
      if (!suggestState.items.length) {
        if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          approximateButton?.click();
        }
        return;
      }

      if (event.key === "ArrowDown") {
        event.preventDefault();
        setActiveSuggestion(suggestState.activeIndex + 1);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        setActiveSuggestion(suggestState.activeIndex - 1);
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        closeSuggestions();
        return;
      }
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        const activeSuggestion =
          suggestState.items[suggestState.activeIndex >= 0 ? suggestState.activeIndex : 0] || null;
        if (activeSuggestion) {
          void applySuggestion(activeSuggestion);
        }
      }
    });
    approximateAddressInput?.addEventListener("blur", () => {
      window.clearTimeout(suggestState.closeTimer);
      suggestState.closeTimer = window.setTimeout(closeSuggestions, 140);
    });
    localityInput?.addEventListener("input", () => {
      if (coordinateMethodInput) coordinateMethodInput.value = "unknown";
      setPickerStatus("");
      if (document.activeElement === approximateAddressInput) {
        renderSuggestions();
      }
    });
    districtInput?.addEventListener("change", () => {
      if (coordinateMethodInput) coordinateMethodInput.value = "unknown";
      setPickerStatus("");
      if (document.activeElement === approximateAddressInput) {
        renderSuggestions();
      }
    });
    document.addEventListener("pointerdown", (event) => {
      if (approximateSuggest && !approximateSuggest.contains(event.target)) {
        closeSuggestions();
      }
    });
    clearButton?.addEventListener("click", () => {
      latitudeInput.value = "";
      longitudeInput.value = "";
      if (coordinateMethodInput) coordinateMethodInput.value = "unknown";
      markerSource.clear();
      setPickerStatus("");
    });
    resetButton?.addEventListener("click", () => fitRegion(220));
    zoomInButton?.addEventListener("click", () => {
      const zoom = map.getView().getZoom() || 8;
      map.getView().animate({ zoom: Math.min(18, zoom + 1), duration: 180 });
    });
    zoomOutButton?.addEventListener("click", () => {
      const zoom = map.getView().getZoom() || 8;
      map.getView().animate({ zoom: Math.max(7.6, zoom - 1), duration: 180 });
    });
    approximateButton?.addEventListener("click", async () => {
      await searchAddressInOsm();
    });
    placeApproximateButton?.addEventListener("click", async () => {
      try {
        await runApproximateLookup({
          district: String(districtInput?.value || "").trim(),
          locality: String(localityInput?.value || "").trim(),
          approximateAddress: readApproximateAddressValue(),
          statusMessage: "Ставим точку приблизительно…",
          busyLabel: "Ставим…",
          actionButton: placeApproximateButton,
        });
      } catch (_error) {
        // The picker status displays the actionable validation message.
      }
    });

    const initialLatitude = parseCoordinate(picker.dataset.latitude || latitudeInput.value);
    const initialLongitude = parseCoordinate(picker.dataset.longitude || longitudeInput.value);
    if (initialLatitude !== null && initialLongitude !== null) {
      setCoordinate(initialLatitude, initialLongitude, true, String(coordinateMethodInput?.value || "unknown"));
    } else {
      fitRegion();
    }

    picker.classList.remove("is-loading");
    picker.classList.add("is-ready");
  } catch (_error) {
    console.error(_error);
    picker.classList.remove("is-loading");
    picker.textContent = "Не удалось загрузить OSM-карту для установки точки.";
  }
}
