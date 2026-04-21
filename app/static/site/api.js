const siteConfig = window.EAO_SITE_CONFIG || {};
const JSON_HEADERS = {
  Accept: "application/json",
};

function normalizeBaseUrl(value) {
  return String(value || "").trim().replace(/\/+$/, "");
}

const API_BASE_URL = normalizeBaseUrl(siteConfig.apiBaseUrl);
const ASSET_BASE_URL = normalizeBaseUrl(siteConfig.assetBaseUrl || siteConfig.apiBaseUrl);
const API_ORIGIN = API_BASE_URL ? new URL(API_BASE_URL, window.location.href).origin : window.location.origin;
const API_FETCH_CREDENTIALS = API_ORIGIN === window.location.origin ? "same-origin" : "include";

export function buildApiUrl(path) {
  const normalizedPath = String(path || "").startsWith("/") ? String(path) : `/${String(path || "")}`;
  return `${API_BASE_URL}${normalizedPath}`;
}

export function buildAssetUrl(path) {
  const normalizedPath = String(path || "").startsWith("/") ? String(path) : `/${String(path || "")}`;
  return `${ASSET_BASE_URL}${normalizedPath}`;
}

async function readJson(response) {
  const payload = await response.json().catch(() => ({}));
  return { ok: response.ok, status: response.status, payload };
}

export async function fetchMapSvg() {
  const response = await fetch(buildAssetUrl("/eao_snapshot.svg"), {
    headers: { Accept: "image/svg+xml" },
    credentials: API_FETCH_CREDENTIALS,
  });
  if (!response.ok) {
    throw new Error(`svg_request_failed:${response.status}`);
  }
  return response.text();
}

export async function fetchObjectSummaries() {
  const response = await fetch(buildApiUrl("/api/public/objects"), {
    headers: JSON_HEADERS,
    credentials: API_FETCH_CREDENTIALS,
  });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`objects_request_failed:${result.status}`);
  }
  return {
    objects: Array.isArray(result.payload.objects) ? result.payload.objects : [],
    categories: Array.isArray(result.payload.categories) ? result.payload.categories : [],
  };
}

export async function fetchMapBundle() {
  const response = await fetch(buildApiUrl("/api/public/map"), {
    headers: JSON_HEADERS,
    credentials: API_FETCH_CREDENTIALS,
  });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`map_bundle_failed:${result.status}`);
  }
  return result.payload;
}

export async function fetchObjectDetail(objectId) {
  const response = await fetch(buildApiUrl(`/api/public/objects/${objectId}`), {
    headers: JSON_HEADERS,
    credentials: API_FETCH_CREDENTIALS,
  });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`object_detail_failed:${result.status}`);
  }
  return result.payload;
}

export async function fetchObjectFeedback(objectId) {
  const response = await fetch(buildApiUrl(`/api/objects/${objectId}/feedback`), {
    headers: JSON_HEADERS,
    credentials: API_FETCH_CREDENTIALS,
  });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`feedback_request_failed:${result.status}`);
  }
  return result.payload;
}

export async function submitObjectFeedback(objectId, vote) {
  const response = await fetch(buildApiUrl(`/api/objects/${objectId}/feedback`), {
    method: "POST",
    credentials: API_FETCH_CREDENTIALS,
    headers: {
      ...JSON_HEADERS,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ vote }),
  });
  return readJson(response);
}
