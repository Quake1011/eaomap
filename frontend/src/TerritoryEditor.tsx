import { useEffect, useRef, useState } from "react";
import Map from "ol/Map.js";
import View from "ol/View.js";
import { fromLonLat } from "ol/proj.js";
import { circular } from "ol/geom/Polygon.js";
import Feature from "ol/Feature.js";
import Point from "ol/geom/Point.js";
import { Draw, Modify } from "ol/interaction.js";
import { Vector as VectorLayer, Tile } from "ol/layer.js";
import { Vector, XYZ } from "ol/source.js";
import { encode, geometry, importShapes, measures, territoryStyle, type Shape } from "./territory";
import "ol/ol.css";

export default function TerritoryEditor({
  lon,
  lat,
  shapes,
  change,
}: {
  lon: number;
  lat: number;
  shapes: Shape[];
  change: (s: Shape[]) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<"Polygon" | "LineString" | "Modify" | null>(null);
  const [radius, setRadius] = useState("100");
  const [error, setError] = useState("");
  const [map, setMap] = useState<Map>();
  const [source] = useState(() => new Vector({ wrapX: false }));
  const [marker] = useState(() => new Vector({ wrapX: false }));
  const current = useRef({ change, shapes });
  current.current = { change, shapes };
  const known = Number.isFinite(lon) && Number.isFinite(lat) && Math.abs(lon) <= 180 && Math.abs(lat) <= 85;
  const draw = useRef<Draw | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const fit = useRef(true);
  useEffect(() => {
    const instance = new Map({
      target: host.current!,
      view: new View({ center: fromLonLat([132.93, 48.79]), zoom: 8, maxZoom: 20 }),
      layers: [
        new Tile({
          source: new XYZ({
            url: "/api/map-tiles/osm/{z}/{x}/{y}.png",
            maxZoom: 19,
            attributions: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
          }),
        }),
        new VectorLayer({ source, style: territoryStyle() }),
        new VectorLayer({ source: marker }),
      ],
    });
    setMap(instance);
    return () => instance.setTarget(undefined);
  }, [source, marker]);
  useEffect(() => {
    marker.clear();
    if (!known || !map) return;
    const center = fromLonLat([lon, lat]);
    marker.addFeature(new Feature(new Point(center)));
    if (!current.current.shapes.length) {
      map.getView().setCenter(center);
      map.getView().setZoom(16);
    }
  }, [marker, map, lon, lat, known]);
  useEffect(() => {
    if (!map) return;
    source.clear();
    source.addFeatures(shapes.map((s, index) => new Feature({ geometry: geometry(s), index })));
    if (fit.current && shapes.length) {
      map.getView().fit(source.getExtent()!, { padding: [35, 35, 35, 35], maxZoom: 18 });
      fit.current = false;
    }
  }, [map, shapes, source]);
  useEffect(() => {
    if (!map || !mode) return;
    const tool = mode === "Modify" ? new Modify({ source }) : new Draw({ type: mode });
    if (tool instanceof Draw) {
      draw.current = tool;
      tool.on("drawend", (e) => {
        current.current.change([...current.current.shapes, encode(e.feature.getGeometry()!)]);
        setMode(null);
      });
    } else
      tool.on("modifyend", () =>
        current.current.change(
          source
            .getFeatures()
            .sort((a, b) => a.get("index") - b.get("index"))
            .map((f) => encode(f.getGeometry()!)),
        ),
      );
    map.addInteraction(tool);
    return () => {
      draw.current = null;
      map.removeInteraction(tool);
    };
  }, [map, mode, source]);
  function append(items: Shape[]) {
    setMode(null);
    fit.current = true;
    change([...current.current.shapes, ...items]);
    setError("");
  }
  return (
    <div className="territory-editor">
      <div className="pass-tools">
        {(["Polygon", "LineString", "Modify"] as const).map((m, i) => (
          <button
            type="button"
            key={m}
            disabled={m === "Modify" && !shapes.length}
            aria-pressed={mode === m}
            onClick={() => setMode(mode === m ? null : m)}
          >
            {["Территория", "Линия", "Изменить точки"][i]}
          </button>
        ))}
        <button type="button" onClick={() => file.current?.click()}>
          Импорт GeoJSON
        </button>
        <input
          type="file"
          ref={file}
          hidden
          accept=".geojson,.json"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            try {
              if (f.size > 1000000) throw new Error("Размер файла до 1 МБ.");
              append(importShapes(await f.text()));
            } catch (err) {
              setError(err instanceof SyntaxError ? "Файл не является JSON." : String((err as Error).message));
            }
          }}
        />
      </div>
      <p role="status">
        {mode === "Modify"
          ? "Перетащите вершину или потяните за край, чтобы добавить точку."
          : mode
            ? "Ставьте точки касанием. Для завершения линии нажмите последнюю точку, для полигона — первую."
            : "Добавьте один или несколько участков. Основная метка задаётся в разделе «Адрес»."}
      </p>
      {mode && (
        <div className="pass-tools">
          {mode !== "Modify" && (
            <button type="button" onClick={() => draw.current?.removeLastPoint()}>
              Отменить точку
            </button>
          )}
          <button type="button" onClick={() => setMode(null)}>
            {mode === "Modify" ? "Готово" : "Отменить рисование"}
          </button>
        </div>
      )}
      <div className="territory-map" ref={host} tabIndex={0} aria-label="Границы объекта" />
      {error && <p role="alert">{error}</p>}
      {known && (
        <div className="pass-tools">
          <label>
            Радиус, м <input type="number" step="any" value={radius} onChange={(e) => setRadius(e.target.value)} />
          </label>
          <button
            type="button"
            title="От 1 до 50 000 м"
            disabled={+radius < 1 || +radius > 50000}
            onClick={() => append([encode(circular([lon, lat], +radius, 64).transform("EPSG:4326", "EPSG:3857"))])}
          >
            Круг вокруг метки
          </button>
        </div>
      )}
      {!!shapes.length && (
        <div className="pass-parts">
          <strong>Всего ≈ {measures(shapes)}</strong>
          {shapes.map((s, i) => (
            <div className="pass-tools" key={i}>
              <span>
                {s.type === "Polygon" ? "Участок" : "Линия"} {i + 1} · {measures([s])}
              </span>
              <button
                type="button"
                onClick={() =>
                  map?.getView().fit(geometry(s).getExtent(), { padding: [35, 35, 35, 35], maxZoom: 18 })
                }
              >
                Показать
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode(null);
                  change(shapes.filter((_, idx) => idx !== i));
                }}
              >
                Убрать
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
