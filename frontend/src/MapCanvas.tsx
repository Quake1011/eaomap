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
      preload: 1,
      useInterimTilesOnError: true,
    });

    const regionSource = new VectorSource<Feature<Geometry>>();
    if (bundle.region) {
      const region = geoJson.readFeature(bundle.region, { featureProjection: "EPSG:3857" });
      regionSource.addFeature(region as Feature<Geometry>);
    }
    const regionLayer = new VectorLayer({
      source: regionSource,
      style: new Style({ fill: new Fill({ color: "rgba(21,105,86,.025)" }), stroke: new Stroke({ color: "rgba(21,105,86,.65)", width: 2 }) }),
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
          fill: new Fill({ color: active ? "rgba(22,129,95,.14)" : "rgba(255,255,255,.025)" }),
          stroke: new Stroke({ color: active ? "#167b62" : "rgba(63,117,107,.7)", width: active ? 2 : 1.15 }),
        });
      },
      zIndex: 2,
    });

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
        if (resolution > 3600) return undefined;
        const name = String(feature.get("name") || "");
        const active = name === activeDistrictRef.current;
        return new Style({
          text: new Text({
            text: name.replace(/ район$/i, " район"),
            font: active ? "700 12px Inter, sans-serif" : "600 11px Inter, sans-serif",
            fill: new Fill({ color: active ? "#145b4a" : "#385750" }),
            stroke: new Stroke({ color: "rgba(255,255,255,.9)", width: 3 }),
            textAlign: "center",
            offsetY: -18,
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
        if (resolution > (major ? 2200 : 650)) return undefined;
        return new Style({
          text: new Text({
            text: String(feature.get("name") || ""),
            font: major ? "600 11px Inter, sans-serif" : "500 10px Inter, sans-serif",
            fill: new Fill({ color: major ? "#344b45" : "#697b75" }),
            stroke: new Stroke({ color: "rgba(255,255,255,.96)", width: 3.5 }),
          }),
        });
      },
      zIndex: 5,
    });

    const clusterSource = new ClusterSource<Feature<Point>>({ source: objectSource, distance: 44, minDistance: 0 });
    const markerStyleCache = new Map<string, Style | Style[]>();
    const markerStyle: StyleFunction = (candidate) => {
      const feature = candidate as Feature<Point>;
      const members = feature.get("features") as Feature<Point>[] | undefined;
      const count = members?.length || 0;
      if (!count || !members) return undefined;
      const selected = members.some((member) => (member.get("object") as MapObject | undefined)?.db_id === selectedRef.current);
      const current = members[0]?.get("object") as MapObject | undefined;
      if (!current) return undefined;
      if (count === 1) {
        const color = "#176b58";
        const cacheKey = `point:${selected}`;
        const cached = markerStyleCache.get(cacheKey);
        if (cached) return cached;
        const style = new Style({
          image: new CircleStyle({
            radius: selected ? 8.5 : 6.5,
            fill: new Fill({ color }),
            stroke: new Stroke({ color: selected ? "#e9a42a" : "rgba(255,255,255,.96)", width: selected ? 3 : 1.5 }),
          }),
        });
        markerStyleCache.set(cacheKey, style);
        return style;
      }

      const clusterColor = "#176b58";
      const cacheKey = `cluster:${count}:${selected}`;
      const cached = markerStyleCache.get(cacheKey);
      if (cached) return cached;
      const clusterRadius = Math.min(21, 8 + Math.log2(count) * 1.6);
      const style = new Style({
        image: new CircleStyle({
          radius: clusterRadius,
          fill: new Fill({ color: clusterColor }),
          stroke: new Stroke({ color: selected ? "#e9a42a" : "rgba(255,255,255,.96)", width: selected ? 2.5 : 1.5 }),
        }),
        text: new Text({
          text: String(count),
          font: count > 99 ? "700 9px Inter, sans-serif" : count > 9 ? "700 10px Inter, sans-serif" : "700 11px Inter, sans-serif",
          fill: new Fill({ color: "#fff" }),
          stroke: new Stroke({ color: "rgba(24,48,41,.72)", width: 2 }),
          textAlign: "center",
          textBaseline: "middle",
        }),
        zIndex: selected ? 12 : 10,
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
        if (tightlyPacked && zoom >= 18) {
          setClusterCandidates(members
            .map((member) => member.get("object") as MapObject | undefined)
            .filter((item): item is MapObject => Boolean(item)));
          return;
        }
        if (tightlyPacked) {
          view.animate({ center: coordinates[0], zoom: Math.min(19, zoom + 2), duration: 500, easing: easeOut });
          return;
        }
        view.fit(extent, { duration: 500, easing: easeOut, maxZoom: 19, padding: [72, 72, 72, 72] });
        return;
      }
      const object = members[0].get("object") as MapObject | undefined;
      if (object) selectRef.current(object);
    });

    if (bundle.bounds?.length === 4) {
      map.getView().fit(transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857"), {
        duration: 0,
        padding: [90, 390, 48, 380],
        maxZoom: 8,
      });
    }

    const resizeObserver = new ResizeObserver(() => map.updateSize());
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
  }, [objects]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const mapLayers = map.getLayers().getArray();
    mapLayers[0]?.setVisible(layers.base);
    mapLayers[2]?.setVisible(layers.districts);
    mapLayers[3]?.setVisible(layers.districts);
    mapLayers[4]?.setVisible(layers.settlements);
  }, [layers]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.getLayers().item(2)?.changed();
    map.getLayers().item(3)?.changed();
    if (!activeDistrict || !bundle?.districts?.features) return;
    const feature = bundle.districts.features.find((item) => String(item.properties?.name || "") === activeDistrict);
    if (!feature) return;
    const geometry = new GeoJSON().readGeometry(feature.geometry, { featureProjection: "EPSG:3857" });
    if (!geometry) return;
    map.getView().fit(geometry.getExtent(), {
      duration: 500,
      easing: easeOut,
      maxZoom: 9,
      padding: [130, 390, 110, 380],
    });
  }, [activeDistrict, bundle]);

  useEffect(() => {
    const map = mapRef.current;
    map?.getLayers().item(5)?.changed();
    if (!map || selectedId === null) return;
    const objectFeature = objectSourceRef.current?.getFeatures().find(
      (feature) => (feature.get("object") as MapObject | undefined)?.db_id === selectedId,
    );
    const coordinates = objectFeature?.getGeometry()?.getCoordinates();
    if (coordinates) {
      map.getView().animate({ center: coordinates, zoom: Math.max(map.getView().getZoom() || 7, 10), duration: 500, easing: easeOut });
    }
  }, [selectedId]);

  useEffect(() => {
    const map = mapRef.current;
    const layer = map?.getLayers().item(0);
    layer?.setVisible(layersRef.current.base);
  }, [bundle]);

  const zoomBy = (amount: number) => {
    const view = mapRef.current?.getView();
    if (!view) return;
    view.animate({ zoom: Math.max(4, Math.min(19, (view.getZoom() || 7) + amount * 0.8)), duration: 500, easing: easeOut });
  };

  const resetView = () => {
    const map = mapRef.current;
    if (!map || !bundle?.bounds) return;
    map.getView().fit(transformExtent(bundle.bounds, "EPSG:4326", "EPSG:3857"), {
      duration: 500,
      easing: easeOut,
      padding: [90, 390, 48, 380],
      maxZoom: 8,
    });
  };

  return (
    <div className="map-frame">
      <div ref={targetRef} className="map-target" role="region" aria-label={`Карта объектов развития ЕАО, ${mapObjectCount} объектов с координатами`} />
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
