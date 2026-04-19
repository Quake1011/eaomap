import Map from "https://esm.sh/ol@10.6.1/Map.js";
import View from "https://esm.sh/ol@10.6.1/View.js";
import GeoJSON from "https://esm.sh/ol@10.6.1/format/GeoJSON.js";
import Feature from "https://esm.sh/ol@10.6.1/Feature.js";
import Point from "https://esm.sh/ol@10.6.1/geom/Point.js";
import Polygon from "https://esm.sh/ol@10.6.1/geom/Polygon.js";
import TileLayer from "https://esm.sh/ol@10.6.1/layer/Tile.js";
import VectorLayer from "https://esm.sh/ol@10.6.1/layer/Vector.js";
import OSM from "https://esm.sh/ol@10.6.1/source/OSM.js";
import VectorSource from "https://esm.sh/ol@10.6.1/source/Vector.js";
import { defaults as defaultControls } from "https://esm.sh/ol@10.6.1/control/defaults.js";
import { Fill, Stroke, Style, Circle as CircleStyle } from "https://esm.sh/ol@10.6.1/style.js";
import { fromLonLat, toLonLat, transformExtent } from "https://esm.sh/ol@10.6.1/proj.js";

const picker = document.getElementById("admin-map-picker");
const latitudeInput = document.getElementById("map-latitude-input");
const longitudeInput = document.getElementById("map-longitude-input");
const clearButton = document.getElementById("map-picker-clear");
const resetButton = document.getElementById("map-picker-reset");
const zoomInButton = document.getElementById("map-picker-zoom-in");
const zoomOutButton = document.getElementById("map-picker-zoom-out");

if (picker && latitudeInput && longitudeInput) {
  void initMapPicker();
}

async function readMapBundle() {
  const response = await fetch("/api/public/map", { headers: { Accept: "application/json" }, cache: "no-store" });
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

async function initMapPicker() {
  picker.classList.add("is-loading");
  try {
    const bundle = await readMapBundle();
    const geoJson = new GeoJSON();
    const regionFeature = geoJson.readFeature(bundle.region, { featureProjection: "EPSG:3857" });
    const districtFeatures = geoJson.readFeatures(bundle.districts, { featureProjection: "EPSG:3857" });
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

    const map = new Map({
      target: picker,
      layers: [
        new TileLayer({
          source: new OSM(),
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
      controls: defaultControls({ zoom: false, rotate: false }),
    });

    const markerFeature = new Feature();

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

    const setCoordinate = (latitude, longitude, fit = false) => {
      latitudeInput.value = formatCoordinate(latitude);
      longitudeInput.value = formatCoordinate(longitude);
      syncMarkerFromInputs();
      if (fit) {
        map.getView().animate({
          center: fromLonLat([longitude, latitude]),
          zoom: Math.max(11, map.getView().getZoom() || 8),
          duration: 220,
        });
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
    });

    latitudeInput.addEventListener("input", syncMarkerFromInputs);
    longitudeInput.addEventListener("input", syncMarkerFromInputs);
    clearButton?.addEventListener("click", () => {
      latitudeInput.value = "";
      longitudeInput.value = "";
      markerSource.clear();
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

    const initialLatitude = parseCoordinate(picker.dataset.latitude || latitudeInput.value);
    const initialLongitude = parseCoordinate(picker.dataset.longitude || longitudeInput.value);
    if (initialLatitude !== null && initialLongitude !== null) {
      setCoordinate(initialLatitude, initialLongitude, true);
    } else {
      fitRegion();
    }

    picker.classList.remove("is-loading");
    picker.classList.add("is-ready");
  } catch (_error) {
    picker.classList.remove("is-loading");
    picker.textContent = "Не удалось загрузить OSM-карту для установки точки.";
  }
}
