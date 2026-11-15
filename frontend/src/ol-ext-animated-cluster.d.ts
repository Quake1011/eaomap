declare module "ol-ext/layer/AnimatedCluster.js" {
  import VectorLayer from "ol/layer/Vector.js";
  import type { Options as VectorLayerOptions } from "ol/layer/Vector.js";

  export type AnimatedClusterOptions = VectorLayerOptions & {
    animationDuration?: number;
    animationMethod?: (progress: number) => number;
  };

  export default class AnimatedClusterLayer extends VectorLayer {
    constructor(options?: AnimatedClusterOptions);
  }
}
