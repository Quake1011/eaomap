import { useEffect, useRef, useState } from "react";
import Feature from "ol/Feature.js";
import OLMap from "ol/Map.js";
import View from "ol/View.js";
import Geometry from "ol/geom/Geometry.js";
import Point from "ol/geom/Point.js";
import { boundingExtent } from "ol/extent.js";
import { easeOut } from "ol/easing.js";
import { fromLonLat, transformExtent } from "ol/proj.js";
import GeoJSON from "ol/format/GeoJSON.js";
import ClusterSource from "ol/source/Cluster.js";
import VectorSource from "ol/source/Vector.js";
import XYZ from "ol/source/XYZ.js";
import TileLayer from "ol/layer/Tile.js";
import VectorLayer from "ol/layer/Vector.js";
import AnimatedClusterLayer from "ol-ext/layer/AnimatedCluster.js";
import CircleStyle from "ol/style/Circle.js";
import Fill from "ol/style/Fill.js";
import Stroke from "ol/style/Stroke.js";
import Style from "ol/style/Style.js";
import type { StyleFunction } from "ol/style/Style.js";
import Text from "ol/style/Text.js";
import { Minus, Plus, Compass, X } from "@phosphor-icons/react";
import { hasUsableMapPosition, type MapObject, type MapBundle } from "./api";

function motion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 360;
}

function viewPadding(map: OLMap) {
  const [width, height] = map.getSize() || [800, 600];
  const compact = width < 600;
  const narrow = window.matchMedia("(max-width: 760px)").matches;
  const bottom = narrow ? 112 : 66;
  return [Math.min(height * .2, 90), compact ? 36 : 82, Math.min(height * .29, bottom), compact ? 30 : 62];
}

// Canvas styles need resolved CSS color values.
const PROGRAMME_BLUE = "#2e4ea4";
const PROGRAMME_RED = "#ed1b2e";

export type MapLayerVisibility = {
  base: boolean;
  districts: boolean;
  settlements: boolean;
};
type MapCanvasProps = {
  objects: MapObject[];
  selectedId: number | null;
  bundle: MapBundle | null;
  layers: MapLayerVisibility;
  mapObjectCount: number;
  activeDistrict: string;
  onSelect: (item: MapObject) => void;
  onTileError: () => void;
};


export default function MapCanvas({
  objects,
  selectedId,
  bundle,
  layers,
  mapObjectCount,
  activeDistrict,
  onSelect,
  onTileError,
}: MapCanvasProps) {
  const targetRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<OLMap | null>(null);
  const objectSourceRef = useRef<VectorSource<Feature<Point>> | null>(null);
  const [clusterCandidates, setClusterCandidates] = useState<MapObject[]>([]);
  const selectRef = useRef(onSelect);
  const selectedRef = useRef(selectedId);
  const previousView = useRef<{ center: number[]; zoom: number } | null>(null);
  const layersRef = useRef(layers);
  const activeDistrictRef = useRef(activeDistrict);
  const tileErrorRef = useRef(onTileError);
  selectRef.current = onSelect;
  selectedRef.current = selectedId;
  layersRef.current = layers;
  activeDistrictRef.current = activeDistrict;
  tileErrorRef.current = onTileError;

  useEffect(() => {
    if (!targetRef.current || !bundle) return;

    const geoJson = new GeoJSON();
    const objectSource = new VectorSource<Feature<Point>>();
    objectSourceRef.current = objectSource;

    const tileSource = new XYZ({
      url: "/api/map-tiles/osm/{z}/{x}/{y}.png",
      crossOrigin: "anonymous",
      maxZoom: 19,
      transition: 250,
    });
    tileSource.on("tileloaderror", () => tileErrorRef.current());
    const tileLayer = new TileLayer({
      source: tileSource,
      className: "ol-layer region-base",
      preload: 0,
      useInterimTilesOnError: true,
    });

    const regionSource = new VectorSource<Feature<Geometry>>();
    if (bundle.region) {
      const region = geoJson.readFeature(bundle.region, { featureProjection: "EPSG:3857" });
      regionSource.addFeature(region as Feature<Geometry>);
    }
    const regionLayer = new VectorLayer({
      source: regionSource,
      style: new Style({ fill: new Fill({ color: "rgba(0,174,239,.12)" }), stroke: new Stroke({ color: PROGRAMME_BLUE, width: 2 }) }),
      zIndex: 1,
    });

    const districtSource = new VectorSource<Feature<Geometry>>();
    if (bundle.districts?.features?.length) {
      const features = geoJson.readFeatures(bundle.districts, { featureProjection: "EPSG:3857" });
      districtSource.addFeatures(features as Feature<Geometry>[]);
    }
    const districtLayer = new VectorLayer({
      source: districtSource,
      style: (feature) => {
        const name = String(feature.get("name") || "");
        const active = Boolean(activeDistrictRef.current) && name === activeDistrictRef.current;
        return new Style({
          fill: new Fill({ color: active ? "rgba(0,174,239,.24)" : "rgba(255,255,255,.025)" }),
          stroke: new Stroke({ color: active ? PROGRAMME_BLUE : "rgba(52,101,175,.75)", width: active ? 2 : 1.25, lineDash: active ? undefined : [5, 4] }),
        });
      },
      zIndex: 2,
    });

    const clusterSource = new ClusterSource<Feature<Point>>({ source: objectSource, distance: 54, minDistance: 14 });
    // Move place labels outside marker circles, including after a filter change.
    const labelShift = (point: Point, resolution: number, label: string) => {
      const [x, y] = point.getCoordinates();
      const dx = (label.length * 3.6 + 25) * resolution;
      const dy = 82 * resolution;
      const nearby = clusterSource.getFeaturesInExtent([x - dx, y - dy, x + dx, y + dy]);
      return [0, -40, 40, -60, 60].find(offset => nearby.every(marker => {
        const pos = (marker.getGeometry() as Point | undefined)?.getCoordinates();
        return !pos || Math.abs((y - pos[1]) / resolution - offset) > 34;
      }));
    };
    const districtLabelSource = new VectorSource<Feature<Point>>();
    for (const [name, center] of Object.entries(bundle.district_centers || {})) {
      if (!Number.isFinite(center.latitude) || !Number.isFinite(center.longitude)) continue;
      const feature = new Feature(new Point(fromLonLat([center.longitude, center.latitude])));
      feature.set("name", name);
      districtLabelSource.addFeature(feature);
    }
    const districtLabelLayer = new VectorLayer({
      source: districtLabelSource,
      declutter: true,
      style: (feature, resolution) => {
        if (resolution > 980) return undefined;
        const name = String(feature.get("name") || "");
        const active = name === activeDistrictRef.current;
        const offsetY = labelShift(feature.getGeometry() as Point, resolution, name);
        if (offsetY === undefined) return undefined;
        return new Style({
          text: new Text({
            text: name.replace(/ район$/i, " р-н"),
            font: active ? "700 12px Manrope, sans-serif" : "600 11px Manrope, sans-serif",
            fill: new Fill({ color: active ? "#144397" : "#39537a" }),
            stroke: new Stroke({ color: "rgba(255,255,255,.9)", width: 3 }),
            textAlign: "center",
            offsetY,
          }),
        });
      },
      zIndex: 4,
    });

    const settlementSource = new VectorSource<Feature<Point>>();
    for (const settlement of bundle.settlements || []) {
      if (!Number.isFinite(settlement.longitude) || !Number.isFinite(settlement.latitude)) continue;
      const feature = new Feature(new Point(fromLonLat([settlement.longitude, settlement.latitude])));
      feature.setProperties({ name: settlement.name, place: settlement.place || "" });
      settlementSource.addFeature(feature);
    }
    const settlementLayer = new VectorLayer({
      source: settlementSource,
      declutter: true,
      style: (feature, resolution) => {
        const place = String(feature.get("place") || "");
        const major = place === "city" || place === "town";
        const name = String(feature.get("name") || "");
        const center = ["Биробиджан", "Облучье", "Ленинское", "Амурзет", "Смидович", "Николаевка"].includes(name);
        if (resolution > (center ? 2900 : major ? 980 : 425)) return undefined;
        const offsetY = labelShift(feature.getGeometry() as Point, resolution, name);
        if (offsetY === undefined) return undefined;
        return new Style({
          text: new Text({
            text: name,
            offsetY,
            font: center ? "800 13px Manrope, sans-serif" : "650 11px Manrope, sans-serif",
            fill: new Fill({ color: center ? "#102761" : "#506481" }),
            stroke: new Stroke({ color: "rgba(255,255,255,.96)", width: 3.5 }),
          }),
        });
      },
      zIndex: 5,
    });

    clusterSource.on("change", () => {
      districtLabelLayer.changed();
      settlementLayer.changed();
    });
    const markerStyleCache = new Map<string, Style | Style[]>();
    const markerStyle: StyleFunction = (candidate) => {
      const feature = candidate as Feature<Point>;
      const members = feature.get("features") as Feature<Point>[] | undefined;
      const count = members?.length || 0;
      if (!count || !members) return undefined;
      const selected = selectedRef.current !== null
        ? members.find(member => (member.get("object") as MapObject | undefined)?.db_id === selectedRef.current)
        : undefined;
      if (selected) {
        return new Style({
          geometry: selected.getGeometry(),
          image: new CircleStyle({
            radius: 11,
            fill: new Fill({ color: PROGRAMME_RED }),
            stroke: new Stroke({ color: "#fff", width: 3 }),
          }),
          zIndex: 14,
        });
      }
      const current = members[0]?.get("object") as MapObject | undefined;
      if (!current) return undefined;
      if (count === 1) {
        const color = PROGRAMME_BLUE;
        const cacheKey = "point";
        const cached = markerStyleCache.get(cacheKey);
        if (cached) return cached;
        const style = new Style({
          image: new CircleStyle({
            radius: 8,
            fill: new Fill({ color }),
            stroke: new Stroke({ color: "#fff", width: 3 }),
          }),
        });
        markerStyleCache.set(cacheKey, style);
        return style;
      }

      const clusterColor = PROGRAMME_BLUE;
      const cacheKey = `cluster:${count}`;
      const cached = markerStyleCache.get(cacheKey);
      if (cached) return cached;
      const clusterRadius = Math.min(24, 12 + Math.log2(count) * 1.5);
      const style = new Style({
        image: new CircleStyle({
          radius: clusterRadius,
          fill: new Fill({ color: clusterColor }),
          stroke: new Stroke({ color: "#fff", width: 2.5 }),
        }),
        text: new Text({
          text: String(count),
          font: "700 14px Manrope, sans-serif",
          fill: new Fill({ color: "#fff" }),
          textAlign: "center",
          textBaseline: "middle",
        }),
        zIndex: 10,
      });
      markerStyleCache.set(cacheKey, style);
      return style;
    };
    const markerLayer = new AnimatedClusterLayer({
      source: clusterSource,
      className: "ol-layer map-object-clusters",
      style: markerStyle,
      animationDuration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 420,
      renderBuffer: 96,
      updateWhileAnimating: true,
      updateWhileInteracting: true,
      zIndex: 10,
    });

    const initialCenter = bundle.bounds
      ? fromLonLat([(bundle.bounds[0] + bundle.bounds[2]) / 2, (bundle.bounds[1] + bundle.bounds[3]) / 2])
      : fromLonLat([132.9, 48.8]);
    const map = new OLMap({
      target: targetRef.current,
      layers: [tileLayer, regionLayer, districtLayer, districtLabelLayer, settlementLayer, markerLayer],
      view: new View({ center: initialCenter, zoom: 7, minZoom: 4, maxZoom: 19, constrainResolution: false, smoothResolutionConstraint: true, enableRotation: false }),
      controls: [],
      maxTilesLoading: 16,
    });
    mapRef.current = map;

    map.on("singleclick", (event) => {
      setClusterCandidates([]);
      let hit: Feature | undefined;
      map.forEachFeatureAtPixel(event.pixel, (feature, layer) => {
        if (layer !== markerLayer) return false;
        hit = feature as Feature;
        return true;
      }, { hitTolerance: 8 });
      if (!hit) return;
      const members = hit.get("features") as Feature<Point>[] | undefined;
      if (!members?.length) return;
      if (members.length > 1) {
        const coordinates = members.map((item) => item.getGeometry()!.getCoordinates());
        const extent = boundingExtent(coordinates);
        const view = map.getView();
        const resolution = view.getResolution() || 1;
        const zoom = view.getZoom() || 7;
        const tightlyPacked = Math.max(extent[2] - extent[0], extent[3] - extent[1]) <= resolution * 1.5;
        if (tightlyPacked || zoom >= 18.9) {
          setClusterCandidates(members
            .map((member) => member.get("object") as MapObject | undefined)
            .filter((item): item is MapObject => Boolean(item)));
          return;
        }
        view.fit(extent, { duration: motion(), easing: easeOut, maxZoom: 19, padding: viewPadding(map) });
        return;
      }
      const object = members[0].get("object") as MapObject | undefined;
      if (object) selectRef.current(object);
    });

    if (bundle.bounds?.length === 4) {
      map.getView().fit(transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857"), {
        duration: 0,
        padding: viewPadding(map),
        maxZoom: 10,
      });
    }

    map.on("pointermove", event => {
      if (event.dragging) return;
      const viewport = map.getViewport();
      if (!viewport) return;
      viewport.style.cursor = map.hasFeatureAtPixel(event.pixel, {
        layerFilter: layer => layer === markerLayer, hitTolerance: 6,
      }) ? "pointer" : "";
    });
    const resizeObserver = new ResizeObserver(() => {
      map.updateSize();
      if (!selectedRef.current && !previousView.current && !activeDistrictRef.current && (map.getView().getZoom() ?? 10) < 9) {
        map.getView().fit(transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857"), {
          padding: viewPadding(map), maxZoom: 10,
        });
      }
    });
    resizeObserver.observe(targetRef.current);
    return () => {
      resizeObserver.disconnect();
      map.setTarget(undefined);
      mapRef.current = null;
      objectSourceRef.current = null;
    };
  }, [bundle]);

  useEffect(() => {
    const source = objectSourceRef.current;
    if (!source) return;
    setClusterCandidates([]);
    const existingById = new Map<number, Feature<Point>>();
    const duplicateFeatures: Feature<Point>[] = [];
    for (const feature of source.getFeatures()) {
      const item = feature.get("object") as MapObject | undefined;
      if (!item || existingById.has(item.db_id)) duplicateFeatures.push(feature);
      else existingById.set(item.db_id, feature);
    }
    if (duplicateFeatures.length) source.removeFeatures(duplicateFeatures);

    const nextIds = new Set<number>();
    const additions: Feature<Point>[] = [];
    for (const item of objects) {
      if (!hasUsableMapPosition(item) || nextIds.has(item.db_id)) continue;
      nextIds.add(item.db_id);
      const coordinates = fromLonLat([item.longitude!, item.latitude!]);
      const existing = existingById.get(item.db_id);
      if (!existing) {
        const feature = new Feature(new Point(coordinates));
        feature.set("object", item);
        additions.push(feature);
        continue;
      }
      if (existing.get("object") !== item) existing.set("object", item);
      const geometry = existing.getGeometry();
      const previous = geometry?.getCoordinates();
      if (!previous || previous[0] !== coordinates[0] || previous[1] !== coordinates[1]) {
        existing.setGeometry(new Point(coordinates));
      }
    }

    const removals = [...existingById.entries()]
      .filter(([id]) => !nextIds.has(id))
      .map(([, feature]) => feature);
    if (removals.length) source.removeFeatures(removals);
    if (additions.length) source.addFeatures(additions);
    // Keep search results reachable after the user has panned away.
    const map = mapRef.current;
    if (!map || !nextIds.size || selectedRef.current !== null || activeDistrictRef.current) return;
    const view = map.getView();
    if (!source.getFeaturesInExtent(view.calculateExtent()).length) {
      view.fit(source.getExtent()!, { padding: viewPadding(map), maxZoom: 12, duration: motion() });
    }
  }, [objects, bundle]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const mapLayers = map.getLayers().getArray();
    mapLayers[0]?.setVisible(layers.base);
    mapLayers[2]?.setVisible(layers.districts);
    mapLayers[3]?.setVisible(layers.districts);
    mapLayers[4]?.setVisible(layers.settlements);
  }, [layers, bundle]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getLayers().item(2)?.changed();
    map.getLayers().item(3)?.changed();
    if (!bundle || selectedRef.current !== null) return;
    if (!activeDistrict) {
      map.getView().fit(transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857"), {
        padding: viewPadding(map), maxZoom: 10,
      });
      return;
    }
    if (!bundle.districts?.features) return;
    const feature = bundle.districts.features.find((item) => String(item.properties?.name || "") === activeDistrict);
    if (!feature) return;
    const geometry = new GeoJSON().readGeometry(feature.geometry, { featureProjection: "EPSG:3857" });
    if (!geometry) return;
    map.getView().fit(geometry.getExtent(), {
      duration: motion(),
      easing: easeOut,
      maxZoom: 9,
      padding: viewPadding(map),
    });
  }, [activeDistrict, bundle]);

  useEffect(() => {
    const map = mapRef.current;
    map?.getLayers().item(5)?.changed();
    if (!map) return;
    const view = map.getView();
    if (selectedId === null) {
      if (previousView.current) {
        view.cancelAnimations();
        view.animate({ ...previousView.current, duration: motion(), easing: easeOut });
        previousView.current = null;
      }
      return;
    }
    const center = view.getCenter();
    if (center && !previousView.current) previousView.current = { center, zoom: view.getZoom() || 7 };
    const objectFeature = objectSourceRef.current?.getFeatures().find(
      (feature) => (feature.get("object") as MapObject | undefined)?.db_id === selectedId,
    );
    const coordinates = objectFeature?.getGeometry()?.getCoordinates();
    if (coordinates) {
      view.cancelAnimations();
      view.animate({ center: coordinates, zoom: Math.max(map.getView().getZoom() || 7, 12), duration: motion(), easing: easeOut });
    }
  }, [selectedId, bundle]);

  useEffect(() => {
    const map = mapRef.current;
    const layer = map?.getLayers().item(0);
    layer?.setVisible(layersRef.current.base);
  }, [bundle]);

  const zoomBy = (amount: number) => {
    const view = mapRef.current?.getView();
    if (!view) return;
    view.animate({ zoom: Math.max(4, Math.min(19, (view.getZoom() || 7) + amount * 0.8)), duration: motion(), easing: easeOut });
  };

  const resetView = () => {
    const map = mapRef.current;
    if (!map || !bundle?.bounds) return;
    setClusterCandidates([]);
    map.getView().fit(transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857"), {
      duration: motion(),
      easing: easeOut,
      padding: viewPadding(map),
      maxZoom: 10,
    });
  };

  return (
    <div className="map-frame">
      <div ref={targetRef} className="map-target" tabIndex={0} role="region" aria-label={`Карта объектов развития ЕАО, ${mapObjectCount} объектов с координатами`} />
      <div className="map-controls" aria-label="Управление картой">
        <button type="button" aria-label="Увеличить масштаб" onClick={() => zoomBy(1)}><Plus size={18} weight="bold" /></button>
        <button type="button" aria-label="Уменьшить масштаб" onClick={() => zoomBy(-1)}><Minus size={18} weight="bold" /></button>
        <span className="map-control-divider" />
        <button type="button" aria-label="Показать область целиком" onClick={resetView}><Compass size={18} weight="regular" /></button>
      </div>
      {clusterCandidates.length > 0 && (
        <section className="map-cluster-picker" aria-label={`Объекты рядом: ${clusterCandidates.length}`}>
          <div className="map-cluster-picker-heading">
            <div><strong>Объекты в этой точке · {clusterCandidates.length}</strong><span>Выберите объект, чтобы открыть карточку.</span></div>
            <button type="button" onClick={() => setClusterCandidates([])} aria-label="Закрыть список объектов"><X size={16} /></button>
          </div>
          <div className="map-cluster-picker-list">
            {clusterCandidates.map((item) => (
              <button type="button" key={item.db_id} onClick={() => { setClusterCandidates([]); selectRef.current(item); }}>
                <strong>{item.name}</strong>
                <span className="map-cluster-item-meta">
                  {item.status} · {item.category || "Без категории"} · {item.locality || item.district}
                </span>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
