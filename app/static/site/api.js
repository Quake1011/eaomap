const JSON_HEADERS = {
  Accept: "application/json",
};

async function readJson(response) {
  const payload = await response.json().catch(() => ({}));
  return { ok: response.ok, status: response.status, payload };
}

export async function fetchMapSvg() {
  const response = await fetch("/eao_snapshot.svg", { headers: { Accept: "image/svg+xml" } });
  if (!response.ok) {
    throw new Error(`svg_request_failed:${response.status}`);
  }
  return response.text();
}

export async function fetchObjectSummaries() {
  const response = await fetch("/api/public/objects", { headers: JSON_HEADERS, credentials: "same-origin" });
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
  const response = await fetch("/api/public/map", { headers: JSON_HEADERS, credentials: "same-origin" });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`map_bundle_failed:${result.status}`);
  }
  return result.payload;
}

export async function fetchObjectDetail(objectId) {
  const response = await fetch(`/api/public/objects/${objectId}`, { headers: JSON_HEADERS, credentials: "same-origin" });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`object_detail_failed:${result.status}`);
  }
  return result.payload;
}

export async function fetchObjectFeedback(objectId) {
  const response = await fetch(`/api/objects/${objectId}/feedback`, { headers: JSON_HEADERS, credentials: "same-origin" });
  const result = await readJson(response);
  if (!result.ok) {
    throw new Error(`feedback_request_failed:${result.status}`);
  }
  return result.payload;
}

export async function submitObjectFeedback(objectId, vote) {
  const response = await fetch(`/api/objects/${objectId}/feedback`, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      ...JSON_HEADERS,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ vote }),
  });
  return readJson(response);
}
