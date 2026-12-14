import type { CategoryDesign } from "./categoryDesign";
export type MapObject = {
  edited_at?:string;
  program?:string;
  condition?:string;
  has_territory?:boolean;
  has_history?:boolean;
  passport?: import("./territory").Passport;
  id: string;
  db_id: number;
  name: string;
  category: string;
  district: string;
  locality: string;
  status: string;
  year: string | number | null;
  stage?: string;
  approximate_address?: string;
  description_preview?: string;
  search_text?: string;
  description?: string;
  responsible?: string;
  customer?: string;
  supervisor?: string;
  contractor?: string;
  risk?: string;
  tags?: string[];
  photos_count?: number;
  updated_at?: string;
  start_date?: string;
  deadline?: string;
  latitude: number | null;
  longitude: number | null;
  coordinate_method?: "unknown" | "address_geocode" | "official_registry" | "manual_checked" | "approximate" | "demo";
  progress?: number | null;
  budget?: number | string | null;
  likes?: number;
  dislikes?: number;
  feedback?: ObjectFeedback;
  photos?: MapPhoto[];
  cover_photo?: MapPhoto | null;
  source_name?: string;
  source_url?: string;
  source_date?: string;
  registry_id?: string;
  verification_status?: "demo" | "unverified" | "verified";
  reviews?: ObjectReviews;
};

const PLOTTABLE_COORDINATE_METHODS = new Set([
  "address_geocode",
  "official_registry",
  "manual_checked",
  "approximate",
  "demo",
]);

export function hasUsableMapPosition(item: Pick<MapObject, "latitude" | "longitude" | "coordinate_method">): boolean {
  return Number.isFinite(item.latitude)
    && Number.isFinite(item.longitude)
    && PLOTTABLE_COORDINATE_METHODS.has(item.coordinate_method || "unknown");
}

export function coordinateMethodLabel(method?: MapObject["coordinate_method"]): string {
  switch (method) {
    case "address_geocode": return "Выбрана по адресу на карте";
    case "official_registry": return "Координаты из официального реестра";
    case "manual_checked": return "Точка проверена вручную";
    case "approximate": return "Приблизительное расположение";
    case "demo": return "Демонстрационная точка";
    default: return "Точность расположения не подтверждена";
  }
}

export type MapPhoto = {
  src?: string;
  type?: "image" | "video";
  poster?: string;
  alt?: string;
  caption?: string;
  updated_at?: string;
  stage?: string;
};

export type MapFeature = {
  type: "Feature";
  properties?: Record<string, string | number | boolean | null>;
  geometry: {
    type: string;
    coordinates: unknown;
  };
};

export type MapFeatureCollection = {
  type: "FeatureCollection";
  features: MapFeature[];
};

export type GeoPoint = { latitude: number; longitude: number };

export type ObjectFeedback = {
  likes: number;
  dislikes: number;
  can_vote: boolean;
  user_vote: "like" | "dislike" | null;
  note?: string;
};

export type ObjectReview = { rating: number; body: string; created_at: string; is_own?: boolean };
export type ObjectReviews = {
  count: number;
  average: number;
  has_submitted: boolean;
  own_status: "" | "pending" | "approved" | "rejected";
  own_review?: ObjectReview | null;
  reviews: ObjectReview[];
};
export type DatasetReadiness = {
  total: number;
  verified: number;
  unverified: number;
  demo: number;
  with_coordinates: number;
  verified_with_coordinates: number;
  verified_with_photos: number;
  verified_photo_missing: number;
  verified_localities: number;
  category_count: number;
  registry_target: number;
  is_demo_only: boolean;
  demo_hidden: boolean;
  mode: string;
};
export type PublicPollOption = { id: number; object_id: number | null; label: string; votes: number };
export type PublicPoll = {
  id: number;
  title: string;
  description: string;
  status: string;
  created_at: string;
  total_votes: number;
  has_voted: boolean;
  options: PublicPollOption[];
};
export type PublicIdeaStatus = "pending" | "open" | "rejected" | "closed" | "implemented";
export type PublicIdea = {
  id: number;
  title: string;
  description: string;
  district: string;
  locality: string;
  place: string;
  status: PublicIdeaStatus;
  created_at: string;
  total_votes: number;
  has_voted: boolean;
};
export type PublicIdeaPage = {
  ideas: PublicIdea[];
  pagination: { page: number; page_size: number; total_items: number; total_pages: number };
  districts: string[];
};
export type ControlReportStatus = {
  id: number;
  object_label: string;
  kind: string;
  location: string;
  status: "received" | "reviewing" | "forwarded" | "resolved" | "closed";
  public_update: string;
  created_at: string;
  public_updated_at: string;
};

export type PublicProjectResults = {
  objects: {
    verified_with_coordinates: number;
    verified_with_photos: number;
    verified_photo_missing: number;
    target: number;
    localities_covered: number;
    localities_target: number;
    categories: number;
    category_target: number;
    demo_records: number;
  };
  participation: {
    reviews: { published: number; average_rating: number; target: number };
    control_reports: { received: number; pending: number; forwarded: number; resolved: number; target: number };
    public_inspections: { confirmed: number; target: number };
    polls: { open: number; votes: number };
    ideas: { published: number; open: number; votes: number };
    unique_visitors_opt_in: number;
    visitor_goal: { target: number; deadline: string; source_url: string };
  };
  confirmed_activities: {
    counts: Record<string, number>;
    targets: Record<string, number>;
  };
  annual: AnnualProjectResult[];
};

export type AnnualProjectResult = {
  year: number;
  verified_objects: number;
  completed_objects: number;
  completion_rate: number;
  reports_received: number;
  reports_resolved: number;
  resolution_rate: number;
  confirmed_inspections: number;
  approved_reviews: number;
  average_rating: number;
  published_ideas: number;
  idea_votes: number;
  activities: Record<string, number>;
};

export type MapBundle = {
  bounds: [number, number, number, number];
  region?: MapFeature;
  districts?: MapFeatureCollection;
  district_centers?: Record<string, GeoPoint>;
  settlements?: Array<{ name: string; longitude: number; latitude: number; place?: string }>;
};

type ObjectsResponse = { category_styles?: CategoryDesign[]; objects: MapObject[]; categories: string[]; dataset: DatasetReadiness };

async function request<T>(url: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
    signal,
    credentials: "same-origin",
  });
  if (!response.ok) {
    throw new Error("Сервер вернул ошибку " + response.status);
  }
  return response.json() as Promise<T>;
}

export async function fetchPublicObjects(signal?: AbortSignal): Promise<ObjectsResponse> {
  return request<ObjectsResponse>("/api/public/objects", signal);
}

export async function fetchPublicProjectResults(signal?: AbortSignal): Promise<PublicProjectResults> {
  return request<PublicProjectResults>("/api/public/results", signal);
}

export async function fetchMapBundle(signal?: AbortSignal): Promise<MapBundle> {
  return request<MapBundle>("/api/public/map", signal);
}

export async function fetchObjectDetail(id: number, signal?: AbortSignal): Promise<MapObject> {
  return request<MapObject>("/api/public/objects/" + id, signal);
}

export async function sendFeedback(id: number, vote: "like" | "dislike"): Promise<ObjectFeedback> {
  const response = await fetch("/api/objects/" + id + "/feedback", {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ vote }),
  });
  const result = await response.json();
  if (response.status === 429 && result.error === "rate_limited") {
    throw Object.assign(new Error(result.message || "Слишком много оценок. Попробуйте позже."), { status: 429 });
  }
  if ((!response.ok && response.status !== 409 && response.status !== 429)
      || typeof result?.can_vote !== "boolean" || !Number.isInteger(result.likes) || !Number.isInteger(result.dislikes)) {
    throw new Error(result?.error || "Не удалось отправить оценку");
  }
  return result;
}

async function sendJson<T>(url: string, payload: unknown, method = "POST"): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(payload),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof result?.message === "string" ? result.message : String(result?.error || "Не удалось выполнить действие");
    throw Object.assign(new Error(message), { status: response.status, code: result?.error });
  }
  return result as T;
}

export function sendObjectReview(id: number, rating: number, body: string): Promise<{ status: string; message: string }> {
  return sendJson(`/api/objects/${id}/reviews`, { rating, body });
}

export function submitControlReport(payload: { object_id?: number; kind: string; district?: string; location: string; body: string }): Promise<{ id: number; receipt_code: string; status: string }> {
  return sendJson("/api/engagement/reports", payload);
}

export function lookupControlReport(code: string): Promise<ControlReportStatus> {
  return sendJson("/api/engagement/reports/status", { code });
}

export async function fetchPublicPolls(): Promise<PublicPoll[]> {
  const result = await request<{ polls: PublicPoll[] }>("/api/engagement/polls");
  return result.polls || [];
}

export function voteInPoll(pollId: number, optionId: number): Promise<{ poll: PublicPoll; message: string }> {
  return sendJson(`/api/engagement/polls/${pollId}/votes`, { option_id: optionId });
}

export async function fetchPublicIdeas(page = 1): Promise<PublicIdeaPage> {
  return request<PublicIdeaPage>(`/api/engagement/ideas?page=${page}`);
}

export function submitPublicIdea(payload: {
  title: string;
  description: string;
  district: string;
  locality: string;
  place: string;
}): Promise<{ idea: { id: number; status: "pending"; created_at: string }; message: string }> {
  return sendJson("/api/engagement/ideas", payload);
}

export function voteForIdea(ideaId: number): Promise<{ idea: PublicIdea; message: string }> {
  return sendJson(`/api/engagement/ideas/${ideaId}/votes`, {});
}
