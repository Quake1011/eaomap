import type Feature from "ol/Feature.js";
import type Point from "ol/geom/Point.js";
import ImageCanvasSource from "ol/source/ImageCanvas.js";
import type VectorSource from "ol/source/Vector.js";
import { buffer } from "ol/extent.js";

// Accumulate overlapping points at a lower resolution, independently of screen DPR.
export function projectDensity(points: VectorSource<Feature<Point>>) {
  const ramp = document.createElement("canvas");
  ramp.width = 256;
  ramp.height = 1;
  const paint = ramp.getContext("2d")!;
  const gradient = paint.createLinearGradient(0, 0, 256, 0);
  ["#265ae9", "#00bcd6", "#18c790", "#ffda41", "#ff782d", "#df1746"]
    .forEach((color, i) => gradient.addColorStop(i / 5, color));
  paint.fillStyle = gradient;
  paint.fillRect(0, 0, 256, 1);
  const palette = paint.getImageData(0, 0, 256, 1).data;
  const source = new ImageCanvasSource({
    ratio: 1.15,
    canvasFunction(extent, resolution, pixelRatio, size) {
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(size[0]);
      canvas.height = Math.ceil(size[1]);
      const field = document.createElement("canvas");
      const step = Math.max(pixelRatio * 2, Math.max(...size) / 1400);
      field.width = Math.ceil(size[0] / step);
      field.height = Math.ceil(size[1] / step);
      const ctx = field.getContext("2d")!;
      const weights = new Float32Array(field.width * field.height);
      const radius = 36 * pixelRatio / step;
      points.forEachFeatureInExtent(buffer(extent, 36 * resolution), feature => {
        const [lon,lat] = feature.getGeometry()!.getCoordinates();
        const x = (lon - extent[0]) / resolution * pixelRatio / step;
        const y = (extent[3] - lat) / resolution * pixelRatio / step;
        const right = Math.min(field.width, x+radius);
        const bottom = Math.min(field.height, y+radius);
        for (let py=Math.max(0,Math.floor(y-radius)); py<bottom; py++) {
          for (let px=Math.max(0,Math.floor(x-radius)); px<right; px++) {
            const weight = 1 - ((px-x)**2 + (py-y)**2) / (radius*radius);
            if (weight > 0) weights[py*field.width+px] += weight**3;
          }
        }
      });
      const image = ctx.createImageData(field.width, field.height);
      const pixels = image.data;
      for (let i=0; i<pixels.length; i+=4) {
        const weight = weights[i/4];
        if (!weight) continue;
        // A log scale preserves contrast between a handful and dozens of nearby sites.
        const value = Math.min(255, Math.round(55*Math.log1p(weight)));
        pixels[i] = palette[value*4];
        pixels[i+1] = palette[value*4+1];
        pixels[i+2] = palette[value*4+2];
        pixels[i+3] = Math.min(220, value*5);
      }
      ctx.putImageData(image, 0, 0);
      canvas.getContext("2d")!.drawImage(field, 0, 0, field.width*step, field.height*step);
      return canvas;
    },
  });
  points.on("change", () => source.changed());
  return source;
}
