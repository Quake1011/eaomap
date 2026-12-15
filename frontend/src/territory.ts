import GeoJSON from "ol/format/GeoJSON.js";
import { getArea, getLength } from "ol/sphere.js";
import type Geometry from "ol/geom/Geometry.js";
import { Fill, Stroke, Style } from "ol/style.js";

export type Shape = { type: "Polygon" | "LineString"; coordinates: number[][] | number[][][] };
export type Field = {
  id: string;
  label: string;
  kind: "text" | "number" | "boolean" | "date";
  unit: string;
  required: boolean;
};
export type Passport = {
  condition?: string;
  completedOn?: string;
  inspections?: { date: string; description: string }[];
  program?: string;
  initiative?: string;
  outcome?: string;
  funding?: string;
  spent?: string;
  events?: { date: string; title: string; body: string; url: string; photo: string }[];
  documents?: { title: string; url: string }[];
  shapes?: Shape[];
  values?: Record<string, string>;
  attributes?: (Pick<Field, "label" | "unit" | "kind"> & { value: string })[];
};
export type Version = { id: number; changed_at: string; changed_by: string };
const format = new GeoJSON({ featureProjection: "EPSG:3857" });
export const geometry = (shape: Shape) => format.readGeometry(shape)!;
export const encode = (g: Geometry) => format.writeGeometryObject(g, { decimals: 7 }) as Shape;
export function territoryStyle(color = "#1557c9") {
  return [
    new Style({ stroke: new Stroke({ width: 7, color: "rgba(255,255,255,.92)" }) }),
    new Style({ stroke: new Stroke({ width: 3.5, color }), fill: new Fill({ color: color + "30" }) }),
  ];
}
export function measures(shapes: Shape[]) {
  let area = 0,
    length = 0;
  for (const shape of shapes) {
    if (shape.type === "Polygon") area += getArea(geometry(shape));
    else length += getLength(geometry(shape));
  }
  const pretty = (n: number) => n.toLocaleString("ru-RU", { maximumFractionDigits: 2 });
  return [
    area && (area >= 10000 ? pretty(area / 10000) + " га" : pretty(area) + " м²"),
    length && (length >= 1000 ? pretty(length / 1000) + " км" : pretty(length) + " м"),
  ]
    .filter(Boolean)
    .join(" · ");
}

export function importShapes(raw: string) {
  const result: Shape[] = [];
  let points = 0;
  const fail = () => {
    throw new Error("Нужны линии или полигоны GeoJSON в WGS 84, до 32 частей и 3000 точек.");
  };
  function parse(value: unknown, depth = 0) {
    if (!value || typeof value !== "object" || depth > 5) return fail();
    const { type, features, geometry: geom, coordinates: c } = value as Record<string, unknown>;
    if (type === "FeatureCollection" && Array.isArray(features))
      return features.forEach((f) => parse(f, depth + 1));
    if (type === "Feature") return parse(geom, depth + 1);
    if (!Array.isArray(c) || !c.length) return fail();
    if (type === "MultiLineString" || type === "MultiPolygon")
      return c.forEach((part) => parse({ type: type.slice(5), coordinates: part }, depth + 1));
    if (type !== "Polygon" && type !== "LineString") return fail();
    for (const ring of type === "Polygon" ? c : [c]) {
      if (!Array.isArray(ring) || ring.length < (type === "Polygon" ? 4 : 2)) return fail();
      for (const pt of ring)
        if (
          ++points > 3000 ||
          !Array.isArray(pt) ||
          pt.length !== 2 ||
          !pt.every(Number.isFinite) ||
          Math.abs(pt[0]) > 180 ||
          Math.abs(pt[1]) > 85
        )
          return fail();
      if (type === "Polygon" && String(ring[0]) !== String(ring.at(-1))) return fail();
    }
    if (result.length >= 32) return fail();
    result.push({ type, coordinates: c });
  }
  parse(JSON.parse(raw));
  if (!result.length) fail();
  return result;
}
