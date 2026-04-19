<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 __WIDTH__ __HEIGHT__" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
  <defs>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="8" stdDeviation="12" flood-color="#7b6949" flood-opacity="0.12" />
    </filter>
    <clipPath id="region-clip">
      <path d="__REGION_PATH__" />
    </clipPath>
    <clipPath id="active-district-clip">
      <path id="active-district-clip-path" d="" />
    </clipPath>
  </defs>
  <style>
__STYLES__
  </style>
  <rect id="page-background" width="__WIDTH__" height="__HEIGHT__" fill="#f5f1e8" />
  <g id="map-stage">
    <g id="map-camera">
      <g id="layer-region">
        <path d="__REGION_PATH__" fill="#f7e8c3" stroke="none" fill-rule="evenodd" />
      </g>
      <g clip-path="url(#region-clip)">
        <g id="layer-districts">
          __DISTRICT_PATHS__
        </g>
        <g id="layer-roads">
          __ROAD_CASING_PATHS__
          __ROAD_FILL_PATHS__
        </g>
        <g id="layer-railways">
          __RAIL_PATHS__
        </g>
        <g id="layer-district-borders">
          __DISTRICT_BORDER_PATHS__
        </g>
        <g id="layer-inactive-districts">
          __INACTIVE_DISTRICT_OVERLAYS__
        </g>
      </g>
      __REGION_OUTLINE_PATH__
      __ACTIVE_DISTRICT_OUTLINE__
      <g id="layer-district-labels">
        __DISTRICT_LABELS__
      </g>
      <g id="layer-settlement-points">
        __SETTLEMENT_POINTS__
      </g>
      <g id="layer-settlement-labels">
        __SETTLEMENT_LABELS__
      </g>
      <g id="layer-hit-zones" aria-label="Кликабельные районы и городской округ">
        __DISTRICT_OVERLAYS__
      </g>
      <g id="layer-district-charts">
        __DISTRICT_CHART_SLOTS__
      </g>
      <g id="layer-object-clusters"></g>
    </g>
  </g>
</svg>
