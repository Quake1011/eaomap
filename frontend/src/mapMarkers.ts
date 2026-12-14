import Icon from "ol/style/Icon.js";
import type { MapObject } from "./api";
import type { makeSymbolLookup } from "./categoryDesign";
type SymbolLookup = ReturnType<typeof makeSymbolLookup>;

export function groupByCategory(items: MapObject[]) {
  const counts = new Map<string, number>();
  for (const item of items) {
    const name = item.category || "Без категории";
    counts.set(name, (counts.get(name) || 0) + 1);
  }
  return [...counts].sort(([a], [b]) => a.localeCompare(b, "ru"));
}

function markerCanvas(radius: number) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = (radius + 5) * 4;
  const ctx = canvas.getContext("2d")!;
  ctx.translate(canvas.width / 2, canvas.height / 2);
  ctx.scale(2, 2);
  ctx.shadowColor = "#102f5640";
  ctx.shadowBlur = 6;
  ctx.shadowOffsetY = 3;
  ctx.fillStyle = "white";
  ctx.beginPath();
  ctx.arc(0, 0, radius, 0, 2 * Math.PI);
  ctx.fill();
  ctx.shadowColor = "transparent";
  return ctx;
}

export function projectMarker(name: string, selected: boolean, symbolFor: SymbolLookup) {
  const { color, path } = symbolFor(name);
  const radius = selected ? 22 : 17;
  const ctx = markerCanvas(radius);
  if (selected) {
    ctx.strokeStyle = "#14345a";
    ctx.lineWidth = 2;
    ctx.stroke();
  }
  ctx.beginPath();
  ctx.fillStyle = color;
  ctx.arc(0, 0, radius - 2.5, 0, Math.PI * 2);
  ctx.fill();
  const scale = selected ? 1 : .83;
  ctx.scale(scale, scale);
  ctx.translate(-12, -12);
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2.4;
  ctx.lineJoin = ctx.lineCap = "round";
  ctx.stroke(new Path2D(path));
  return new Icon({ img: ctx.canvas, scale: .5 });
}

export function clusterMarker(items: MapObject[], symbolFor: SymbolLookup) {
  const groups = groupByCategory(items);
  const radius = Math.min(26, 18 + Math.log2(items.length) * 1.4);
  const ctx = markerCanvas(radius);
  let angle = -Math.PI / 2;
  for (const [name, count] of groups) {
    const arc = 2 * Math.PI * count / items.length;
    const inset = groups.length === 1 ? 0 : Math.min(.033, arc / 6);
    ctx.beginPath();
    ctx.strokeStyle = symbolFor(name).color;
    ctx.lineWidth = 5;
    ctx.arc(0, 0, radius - 4.5, angle + inset, angle + arc - inset);
    ctx.stroke();
    angle += arc;
  }
  return new Icon({ img: ctx.canvas, scale: .5 });
}
