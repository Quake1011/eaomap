import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import {
  ArrowSquareOut,
  Buildings,
  ChartLineUp,
  ChatCircleDots,
  CaretLeft,
  CaretRight,
  CaretDown,
  Check,
  Funnel,
  LinkSimple,
  StackSimple,
  ListBullets,
  MagnifyingGlass,
  MapPin,
  SlidersHorizontal,
  Star,
  X,
} from "@phosphor-icons/react";
import type { MapLayerVisibility } from "./MapCanvas";
import { STATUS_GROUPS, normalizeCategoryLabel, statusGroupFor, uniqueCategoryLabels, type StatusGroup } from "./mapPresentation";
import {
  fetchMapBundle,
  fetchObjectDetail,
  fetchPublicObjects,
  coordinateMethodLabel,
  hasUsableMapPosition,
  type MapBundle,
  type MapObject,
  type MapPhoto,
  type DatasetReadiness,
  sendObjectReview,
} from "./api";
import { getSearchMatchInfo, normalizeSearchText } from "./search";
import ParticipationHub from "./ParticipationHub";
import VisitorConsent from "./VisitorConsent";
import InstallAppButton from "./InstallAppButton";
import useDialogFocus from "./useDialogFocus";
const MapCanvas = lazy(() => import("./MapCanvas"));

type LoadState = "loading" | "ready" | "error";
type VerificationFilter = "" | "verified" | "unverified" | "demo";
type PhotoFilter = "" | "with" | "without";
type CoordinateFilter = "" | "checked" | "approximate" | "missing";
type ProgressFilter = "" | "not_started" | "in_progress" | "complete";
const numberFormatter = new Intl.NumberFormat("ru-RU");
const OBJECT_BATCH_SIZE = 40;

function uniqueFacetValues(values: unknown[]): string[] {
  return [...new Set(values.map((value) => String(value ?? "").trim()).filter(Boolean))]
    .sort((first, second) => first.localeCompare(second, "ru", { numeric: true, sensitivity: "base" }));
}

function FacetSelect({
  id,
  label,
  value,
  options,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="advanced-filter" htmlFor={id}>
      <span>{label}</span>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)} disabled={!options.length}>
        <option value="">{options.length ? "Любое значение" : "Нет данных"}</option>
        {options.map((option) => <option key={option} value={option}>{option}</option>)}
      </select>
    </label>
  );
}

function statusTone(status: string): string {
  return statusGroupFor(status);
}

function hasStatus(status: string, group: StatusGroup): boolean {
  return statusTone(status) === group;
}

const EMPTY_CATEGORY_KEY = "__empty_category__";
const EMPTY_CATEGORY_LABEL = "Без категории";

function categoryFilterKey(category: string): string {
  const normalized = normalizeCategoryLabel(category);
  return !normalized || normalized === normalizeCategoryLabel(EMPTY_CATEGORY_LABEL) ? EMPTY_CATEGORY_KEY : normalized;
}

function uniqueObjectsById(items: MapObject[]): MapObject[] {
  const unique = new Map<number, MapObject>();
  for (const item of items) {
    if (!Number.isSafeInteger(item.db_id) || item.db_id <= 0) continue;
    const current = unique.get(item.db_id);
    if (!current || (!hasUsableMapPosition(current) && hasUsableMapPosition(item))) {
      unique.set(item.db_id, item);
    }
  }
  return [...unique.values()];
}

function formatProgress(value: MapObject["progress"]): string {
  const progress = Number(value);
  if (!Number.isFinite(progress)) return "—";
  return Math.max(0, Math.min(100, Math.round(progress))) + "%";
}

function progressWidth(value: MapObject["progress"]): string {
  const progress = Number(value);
  if (!Number.isFinite(progress)) return "0%";
  return Math.max(0, Math.min(100, progress)) + "%";
}

function getPhotoStage(stage?: string): { label: string; tone: "before" | "during" | "after" } | null {
  const normalized = stage?.trim().toLocaleLowerCase("ru");
  if (normalized === "до" || normalized === "до работ") return { label: "До работ", tone: "before" };
  if (normalized === "во время" || normalized === "во время работ") return { label: "Во время работ", tone: "during" };
  if (normalized === "после" || normalized === "после работ") return { label: "После работ", tone: "after" };
  return null;
}

function PhotoComparison({ before, after }: { before: MapPhoto; after: MapPhoto }) {
  const [split, setSplit] = useState(50);
  const beforeTitle = before.caption || before.alt || "Объект до работ";
  const afterTitle = after.caption || after.alt || "Объект после работ";

  return (
    <section className="photo-comparison" aria-labelledby="photo-comparison-title">
      <div className="photo-comparison-heading">
        <strong id="photo-comparison-title">Сравнить результат</strong>
        <span>До и после работ</span>
      </div>
      <div className="photo-comparison-frame">
        <img className="photo-comparison-after" src={after.src || ""} alt={`${afterTitle}, после работ`} loading="lazy" />
        <img
          className="photo-comparison-before"
          src={before.src || ""}
          alt={`${beforeTitle}, до работ`}
          loading="lazy"
          style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }}
        />
        <span className="photo-comparison-label is-before" aria-hidden="true">До</span>
        <span className="photo-comparison-label is-after" aria-hidden="true">После</span>
        <span className="photo-comparison-divider" aria-hidden="true" style={{ left: `${split}%` }}><i /></span>
      </div>
      <label className="photo-comparison-control">
        <span>До</span>
        <input
          type="range"
          min="0"
          max="100"
          value={split}
          onChange={(event) => setSplit(Number(event.target.value))}
          aria-label="Сравнить фотографии до и после работ"
          aria-valuetext={`Граница сравнения: ${split} процентов от левого края`}
        />
        <span>После</span>
      </label>
    </section>
  );
}

function App() {
  const [objects, setObjects] = useState<MapObject[]>([]);
  const [categoryCatalog, setCategoryCatalog] = useState<string[]>([]);
  const objectCatalogRef = useRef<HTMLElement | null>(null);
  const [dataset, setDataset] = useState<DatasetReadiness | null>(null);
  const [bundle, setBundle] = useState<MapBundle | null>(null);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [basemapHasErrors, setBasemapHasErrors] = useState(false);
  const [loadError, setLoadError] = useState("");
  const initialParams = useRef(new URLSearchParams(window.location.search));
  const initialObjectParam = useRef(initialParams.current.get("object") || "");
  const [query, setQuery] = useState(initialParams.current.get("q") || "");
  const [district, setDistrict] = useState(initialParams.current.get("district") || "");
  const initialStatusGroup = initialParams.current.get("status_group") || "";
  const legacyStatus = initialParams.current.get("status") || "";
  const initialStatusGroupValue = STATUS_GROUPS.find(({ key }) => key === initialStatusGroup)?.key
    || (legacyStatus ? statusGroupFor(legacyStatus) : "");
  const initialCategory = initialParams.current.get("category") || "";
  const [category, setCategory] = useState(initialCategory);
  const [statusGroup, setStatusGroupFilter] = useState<StatusGroup | "">(initialStatusGroupValue);
  const [localityFilter, setLocalityFilter] = useState(initialParams.current.get("locality") || "");
  const [yearFilter, setYearFilter] = useState(initialParams.current.get("year") || "");
  const [exactStatusFilter, setExactStatusFilter] = useState(initialParams.current.get("exact_status") || "");
  const [stageFilter, setStageFilter] = useState(initialParams.current.get("stage") || "");
  const initialProgressFilter = initialParams.current.get("progress") || "";
  const [progressFilter, setProgressFilter] = useState<ProgressFilter>(
    ["not_started", "in_progress", "complete"].includes(initialProgressFilter)
      ? initialProgressFilter as ProgressFilter
      : "",
  );
  const initialVerificationFilter = initialParams.current.get("verification") || "";
  const [verificationFilter, setVerificationFilter] = useState<VerificationFilter>(
    ["verified", "unverified", "demo"].includes(initialVerificationFilter)
      ? initialVerificationFilter as VerificationFilter
      : "",
  );
  const [responsibleFilter, setResponsibleFilter] = useState(initialParams.current.get("responsible") || "");
  const [supervisorFilter, setSupervisorFilter] = useState(initialParams.current.get("supervisor") || "");
  const [customerFilter, setCustomerFilter] = useState(initialParams.current.get("customer") || "");
  const [contractorFilter, setContractorFilter] = useState(initialParams.current.get("contractor") || "");
  const [sourceFilter, setSourceFilter] = useState(initialParams.current.get("source") || "");
  const [tagFilter, setTagFilter] = useState(initialParams.current.get("tag") || "");
  const [initialPhotoFilter] = useState(initialParams.current.get("photos") || "");
  const [photoFilter, setPhotoFilter] = useState<PhotoFilter>(
    initialPhotoFilter === "with" || initialPhotoFilter === "without" ? initialPhotoFilter : "",
  );
  const [initialCoordinateFilter] = useState(initialParams.current.get("coordinates") || "");
  const [coordinateFilter, setCoordinateFilter] = useState<CoordinateFilter>(
    initialCoordinateFilter === "checked" || initialCoordinateFilter === "approximate" || initialCoordinateFilter === "missing"
      ? initialCoordinateFilter
      : "",
  );
  const [advancedFiltersOpen, setAdvancedFiltersOpen] = useState(() => [
    "locality", "year", "exact_status", "stage", "progress", "verification", "responsible", "supervisor", "customer", "contractor", "source", "tag", "photos", "coordinates",
  ].some((key) => Boolean(initialParams.current.get(key))));
  const [visibleObjectLimit, setVisibleObjectLimit] = useState(OBJECT_BATCH_SIZE);
  const [sortDescending, setSortDescending] = useState(false);
  const [selected, setSelected] = useState<MapObject | null>(null);
  const [detail, setDetail] = useState<MapObject | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [reviewRating, setReviewRating] = useState(0);
  const [reviewBody, setReviewBody] = useState("");
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewMessage, setReviewMessage] = useState("");
  const [participationTab, setParticipationTab] = useState<"polls" | "report" | "status" | null>(null);
  const [panelOpen, setPanelOpen] = useState(() => !window.matchMedia("(max-width: 760px)").matches);
  const [mapLayers, setMapLayers] = useState<MapLayerVisibility>({ base: true, districts: true, settlements: true });
  const [layerMenuOpen, setLayerMenuOpen] = useState(false);
  const [galleryIndex, setGalleryIndex] = useState(0);
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [shareMessage, setShareMessage] = useState("");
  const detailRequestRef = useRef(0);

  const load = () => {
    setLoadState("loading");
    setLoadError("");
    const controller = new AbortController();
    Promise.all([fetchPublicObjects(controller.signal), fetchMapBundle(controller.signal)])
      .then(([response, mapData]) => {
        setObjects(uniqueObjectsById(response.objects));
        setCategoryCatalog(response.categories || []);
        setDataset(response.dataset || null);
        setBundle(mapData);
        setLoadState("ready");
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setLoadError(error instanceof Error ? error.message : "Не удалось получить данные");
        setLoadState("error");
      });
    return () => controller.abort();
  };

  useEffect(() => load(), []);

  useEffect(() => {
    const focusSearch = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLocaleLowerCase() === "k") {
        event.preventDefault();
        document.querySelector<HTMLInputElement>(".global-search input")?.focus();
      }
    };
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, []);

  const districts = useMemo(
    () => [...new Set(objects.map((item) => item.district).filter(Boolean))].sort((a, b) => a.localeCompare(b, "ru")),
    [objects],
  );
  const categories = useMemo(
    () => {
      const labels = uniqueCategoryLabels([...categoryCatalog, ...objects.map((item) => item.category)]);
      if (objects.some((item) => !normalizeCategoryLabel(item.category))
        && !labels.some((label) => categoryFilterKey(label) === EMPTY_CATEGORY_KEY)) {
        labels.push(EMPTY_CATEGORY_LABEL);
      }
      return labels;
    },
    [categoryCatalog, objects],
  );
  const localities = useMemo(() => uniqueFacetValues(objects.map((item) => item.locality)), [objects]);
  const years = useMemo(() => uniqueFacetValues(objects.map((item) => item.year)), [objects]);
  const exactStatuses = useMemo(() => uniqueFacetValues(objects.map((item) => item.status)), [objects]);
  const stages = useMemo(() => uniqueFacetValues(objects.map((item) => item.stage)), [objects]);
  const responsibles = useMemo(() => uniqueFacetValues(objects.map((item) => item.responsible)), [objects]);
  const supervisors = useMemo(() => uniqueFacetValues(objects.map((item) => item.supervisor)), [objects]);
  const customers = useMemo(() => uniqueFacetValues(objects.map((item) => item.customer)), [objects]);
  const contractors = useMemo(() => uniqueFacetValues(objects.map((item) => item.contractor)), [objects]);
  const sources = useMemo(() => uniqueFacetValues(objects.map((item) => item.source_name)), [objects]);
  const tags = useMemo(() => uniqueFacetValues(objects.flatMap((item) => item.tags || [])), [objects]);
  const hasProgressMetadata = useMemo(
    () => objects.some((item) => item.progress !== null && item.progress !== undefined && Number.isFinite(Number(item.progress))),
    [objects],
  );
  const hasPhotoMetadata = useMemo(
    () => objects.some((item) => Number.isFinite(item.photos_count) || Array.isArray(item.photos)),
    [objects],
  );
  const contextualSearch = useMemo(() => {
    const normalizedQuery = normalizeSearchText(query);
    const scores = new Map<number, number>();
    const matches = objects.filter((item) => {
      if (district && item.district !== district) return false;
      if (localityFilter && item.locality !== localityFilter) return false;
      if (yearFilter && String(item.year ?? "") !== yearFilter) return false;
      if (exactStatusFilter && item.status !== exactStatusFilter) return false;
      if (stageFilter && item.stage !== stageFilter) return false;
      const rawProgress = item.progress;
      const progress = rawProgress === null || rawProgress === undefined || !Number.isFinite(Number(rawProgress))
        ? null
        : Math.max(0, Math.min(100, Number(rawProgress)));
      if (progressFilter && progress === null) return false;
      if (progressFilter === "not_started" && progress !== null && progress !== 0) return false;
      if (progressFilter === "in_progress" && (progress === null || progress <= 0 || progress >= 100)) return false;
      if (progressFilter === "complete" && (progress === null || progress < 100)) return false;
      const verificationStatus = item.verification_status || (item.coordinate_method === "demo" ? "demo" : "unverified");
      if (verificationFilter && verificationStatus !== verificationFilter) return false;
      if (responsibleFilter && item.responsible !== responsibleFilter) return false;
      if (supervisorFilter && item.supervisor !== supervisorFilter) return false;
      if (customerFilter && item.customer !== customerFilter) return false;
      if (contractorFilter && item.contractor !== contractorFilter) return false;
      if (sourceFilter && item.source_name !== sourceFilter) return false;
      if (tagFilter && !item.tags?.includes(tagFilter)) return false;
      const photoCount = item.photos_count !== undefined
        ? Number(item.photos_count)
        : Array.isArray(item.photos)
          ? item.photos.filter((photo) => Boolean(photo.src)).length
          : null;
      if (photoFilter && photoCount === null) return false;
      if (photoFilter === "with" && photoCount !== null && photoCount === 0) return false;
      if (photoFilter === "without" && photoCount !== null && photoCount > 0) return false;
      const hasCoordinates = hasUsableMapPosition(item);
      if (coordinateFilter === "checked" && (!hasCoordinates || !["address_geocode", "official_registry", "manual_checked"].includes(item.coordinate_method || ""))) return false;
      if (coordinateFilter === "approximate" && item.coordinate_method !== "approximate") return false;
      if (coordinateFilter === "missing" && hasCoordinates) return false;
      const result = getSearchMatchInfo(normalizedQuery, [
        item.search_text,
        item.name,
        item.district,
        item.locality,
        item.approximate_address,
        item.category,
        item.status,
        item.year,
        item.stage,
        item.description_preview,
        item.responsible,
        item.customer,
        item.supervisor,
        item.contractor,
        item.budget,
        item.risk,
        item.source_name,
        item.source_url,
        item.source_date,
        item.registry_id,
        item.tags?.join(" "),
      ]);
      if (result.matched) scores.set(item.db_id, result.score);
      return result.matched;
    });
    return { objects: matches, scores };
  }, [
    objects, query, district, localityFilter, yearFilter, exactStatusFilter, stageFilter, verificationFilter,
    progressFilter, responsibleFilter, supervisorFilter, customerFilter, contractorFilter, sourceFilter, tagFilter, photoFilter, coordinateFilter,
  ]);
  const contextualObjects = contextualSearch.objects;
  const mapFacetObjects = useMemo(() => {
    const seen = new Set<number>();
    return contextualObjects.filter((item) => {
      if (!hasUsableMapPosition(item) || seen.has(item.db_id)) return false;
      seen.add(item.db_id);
      return true;
    });
  }, [contextualObjects]);
  const categoryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of mapFacetObjects) {
      if (statusGroup && !hasStatus(item.status, statusGroup)) continue;
      const key = categoryFilterKey(item.category || "");
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    return counts;
  }, [mapFacetObjects, statusGroup]);
  const statusCounts = useMemo(() => {
    const counts = new Map<StatusGroup, number>(STATUS_GROUPS.map(({ key }) => [key, 0]));
    for (const item of mapFacetObjects) {
      if (category && categoryFilterKey(item.category || "") !== categoryFilterKey(category)) continue;
      const group = statusGroupFor(item.status);
      counts.set(group, (counts.get(group) || 0) + 1);
    }
    return counts;
  }, [mapFacetObjects, category]);
  const filteredObjects = useMemo(() => {
    const normalizedQuery = normalizeSearchText(query);
    return contextualObjects
      .filter((item) => !statusGroup || hasStatus(item.status, statusGroup))
      .filter((item) => !category || categoryFilterKey(item.category || "") === categoryFilterKey(category))
      .map((item) => ({
        item,
        score: normalizedQuery ? contextualSearch.scores.get(item.db_id) || 0 : 0,
      }))
      .sort((first, second) => {
        if (normalizedQuery && Math.abs(second.score - first.score) > 0.0001) return second.score - first.score;
        return first.item.name.localeCompare(second.item.name, "ru") * (sortDescending ? -1 : 1);
      })
      .map(({ item }) => item);
  }, [contextualObjects, contextualSearch, query, category, statusGroup, sortDescending]);
  const visibleObjects = filteredObjects.slice(0, visibleObjectLimit);
  const mappedObjectCount = new Set(filteredObjects.filter(hasUsableMapPosition).map((item) => item.db_id)).size;
  const unplacedCount = objects.filter((item) => !hasUsableMapPosition(item)).length;
  const photos = detail?.photos?.filter((photo) => Boolean(photo.src)) || [];
  const beforePhoto = photos.find((photo) => photo.type !== "video" && getPhotoStage(photo.stage)?.tone === "before");
  const afterPhoto = photos.find((photo) => photo.type !== "video" && getPhotoStage(photo.stage)?.tone === "after");
  const currentPhotoStage = getPhotoStage(photos[galleryIndex]?.stage);
  const currentPhotoTitle = photos[galleryIndex]?.caption || detail?.locality || selected?.locality || selected?.name || "Материал объекта";
  const closeParticipation = useCallback(() => setParticipationTab(null), []);
  const closeGallery = useCallback(() => setGalleryOpen(false), []);
  const galleryDialogRef = useDialogFocus<HTMLDivElement>(galleryOpen, closeGallery);
  const noteTileError = useCallback(() => setBasemapHasErrors(true), []);
  const skipToCatalog = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    setPanelOpen(true);
    requestAnimationFrame(() => objectCatalogRef.current?.focus());
  };

  const chooseObject = (item: MapObject) => {
    if (window.matchMedia("(max-width: 760px)").matches) {
      setPanelOpen(false);
      setLayerMenuOpen(false);
    }
    const requestId = detailRequestRef.current + 1;
    detailRequestRef.current = requestId;
    setSelected(item);
    setDetail(item);
    setReviewRating(0);
    setReviewBody("");
    setReviewMessage("");
    setGalleryIndex(0);
    setGalleryOpen(false);
    setShareMessage("");
    setDetailError("");
    setDetailLoading(true);
    fetchObjectDetail(item.db_id)
      .then((result) => {
        if (detailRequestRef.current === requestId) {
          setDetail(result);
          setSelected((current) => current?.db_id === result.db_id
            ? { ...current, verification_status: result.verification_status, coordinate_method: result.coordinate_method }
            : current);
          setObjects((current) => current.map((object) => object.db_id === result.db_id
            ? { ...object, verification_status: result.verification_status, coordinate_method: result.coordinate_method }
            : object));
        }
      })
      .catch((error: unknown) => {
        if (detailRequestRef.current === requestId) {
          setDetailError(error instanceof Error ? error.message : "Не удалось загрузить карточку");
        }
      })
      .finally(() => { if (detailRequestRef.current === requestId) setDetailLoading(false); });
  };

  const closeDetails = () => {
    detailRequestRef.current += 1;
    setSelected(null);
    setDetail(null);
    setReviewRating(0);
    setReviewBody("");
    setReviewMessage("");
    setGalleryOpen(false);
    setShareMessage("");
  };

  const shareSelection = async () => {
    if (!selected) return;
    try {
      await navigator.clipboard.writeText(window.location.href);
      setShareMessage("Ссылка скопирована");
    } catch {
      setShareMessage("Скопируйте ссылку из адресной строки");
    }
  };

  const submitReview = async () => {
    if (!selected || reviewBusy || reviewRating < 1 || reviewBody.trim().length < 10) return;
    const objectId = selected.db_id;
    const requestId = detailRequestRef.current;
    setReviewBusy(true);
    setReviewMessage("");
    try {
      const result = await sendObjectReview(objectId, reviewRating, reviewBody.trim());
      if (detailRequestRef.current === requestId) setReviewMessage(result.message);
      setReviewBody("");
      const refreshed = await fetchObjectDetail(objectId);
      if (detailRequestRef.current === requestId) setDetail(refreshed);
    } catch (error) {
      if (detailRequestRef.current === requestId) setReviewMessage(error instanceof Error ? error.message : "Не удалось отправить отзыв");
    } finally {
      setReviewBusy(false);
    }
  };

  const clearFilters = () => {
    setQuery("");
    setDistrict("");
    setCategory("");
    setStatusGroupFilter("");
    setLocalityFilter("");
    setYearFilter("");
    setExactStatusFilter("");
    setStageFilter("");
    setProgressFilter("");
    setVerificationFilter("");
    setResponsibleFilter("");
    setSupervisorFilter("");
    setCustomerFilter("");
    setContractorFilter("");
    setSourceFilter("");
    setTagFilter("");
    setPhotoFilter("");
    setCoordinateFilter("");
    setAdvancedFiltersOpen(false);
    setVisibleObjectLimit(OBJECT_BATCH_SIZE);
  };
  const advancedFilterCount = [
    localityFilter, yearFilter, exactStatusFilter, stageFilter, progressFilter, verificationFilter, responsibleFilter, supervisorFilter,
    customerFilter, contractorFilter, sourceFilter, tagFilter, photoFilter, coordinateFilter,
  ].filter(Boolean).length;
  const hasFilters = Boolean(query || district || category || statusGroup || advancedFilterCount);

  useEffect(() => {
    setVisibleObjectLimit(OBJECT_BATCH_SIZE);
  }, [
    query, district, category, statusGroup, localityFilter, yearFilter, exactStatusFilter, stageFilter,
    progressFilter, verificationFilter, responsibleFilter, supervisorFilter, customerFilter, contractorFilter, sourceFilter, tagFilter,
    photoFilter, coordinateFilter,
  ]);

  useEffect(() => {
    if (loadState !== "ready" || !initialObjectParam.current || selected) return;
    const rawId = initialObjectParam.current.replace(/^db-/i, "");
    const id = Number(rawId);
    if (!Number.isInteger(id) || id <= 0) return;
    const linkedObject = objects.find((item) => item.db_id === id);
    if (!linkedObject) return;
    setQuery("");
    setDistrict(linkedObject.district || "");
    setCategory("");
    chooseObject(linkedObject);
    initialObjectParam.current = "";
  }, [loadState, objects, selected]);

  useEffect(() => {
    if (loadState !== "ready") return;
    const url = new URL(window.location.href);
    const values: Record<string, string> = {
      q: query.trim(),
      district,
      category,
      status_group: statusGroup,
      locality: localityFilter,
      year: yearFilter,
      exact_status: exactStatusFilter,
      stage: stageFilter,
      progress: progressFilter,
      verification: verificationFilter,
      responsible: responsibleFilter,
      supervisor: supervisorFilter,
      customer: customerFilter,
      contractor: contractorFilter,
      source: sourceFilter,
      tag: tagFilter,
      photos: photoFilter,
      coordinates: coordinateFilter,
      object: selected ? `db-${selected.db_id}` : "",
    };
    for (const [key, value] of Object.entries(values)) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    url.searchParams.delete("status");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }, [
    loadState, query, district, category, statusGroup, localityFilter, yearFilter, exactStatusFilter, stageFilter,
    progressFilter, verificationFilter, responsibleFilter, supervisorFilter, customerFilter, contractorFilter, sourceFilter, tagFilter,
    photoFilter, coordinateFilter, selected,
  ]);

  useEffect(() => {
    if (!galleryOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "ArrowLeft") setGalleryIndex((index) => Math.max(0, index - 1));
      if (event.key === "ArrowRight") setGalleryIndex((index) => Math.min(photos.length - 1, index + 1));
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [galleryOpen, photos.length]);

  return (
    <main className="map-workspace">
      <a className="skip-link" href="#object-catalog" onClick={skipToCatalog}>Перейти к списку объектов</a>
      <Suspense fallback={<div className="map-target map-pending" aria-label="Загружаем карту" />}>
        <MapCanvas
          objects={filteredObjects}
          selectedId={selected?.db_id ?? null}
          bundle={bundle}
          layers={mapLayers}
          mapObjectCount={mappedObjectCount}
          activeDistrict={district}
          onSelect={chooseObject}
          onTileError={noteTileError}
        />
      </Suspense>

      <header className="map-topbar">
        <a className="brand-lockup" href="/" aria-label="Карта развития ЕАО">
          <span className="brand-mark"><MapPin size={20} weight="fill" /></span>
          <span className="brand-copy"><strong>ЕАО</strong><small>Карта развития</small></span>
        </a>
        <label className="global-search">
          <MagnifyingGlass size={18} weight="regular" aria-hidden="true" />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Поиск по данным карточки"
            aria-label="Поиск по названию, адресу, описанию, источнику, ответственным и реквизитам"
          />
          <kbd>Ctrl K</kbd>
        </label>
        <div className="topbar-actions">
          <span className={"connection-state connection-" + loadState}>
            <i />
            {loadState === "ready" ? "Данные загружены" : loadState === "error" ? "Нет связи" : "Загрузка данных"}
          </span>
          <InstallAppButton />
          <a className="results-link" href="/results" aria-label="Открыть результаты проекта" title="Результаты проекта"><ChartLineUp size={17} /><span>Результаты</span></a>
          <button className="participation-trigger" type="button" onClick={() => setParticipationTab("polls")}><ChatCircleDots size={16} /> <span>Участвовать</span></button>
          <a className="admin-link" href="/admin" title="Открыть панель управления">
            <ArrowSquareOut size={16} /> Админка
          </a>
        </div>
      </header>

      <button
        className={"panel-open-button" + (panelOpen ? " is-hidden" : "")}
        type="button"
        onClick={() => { setLayerMenuOpen(false); setPanelOpen(true); }}
        aria-label="Показать список объектов"
        aria-expanded={panelOpen}
      >
        <ListBullets size={19} />
        <span>Объекты</span>
        <b>{filteredObjects.length}</b>
      </button>

      <aside ref={objectCatalogRef} id="object-catalog" tabIndex={-1} className={"objects-panel" + (panelOpen ? "" : " is-collapsed")} aria-label="Список объектов">
        <div className="panel-heading">
          <div>
            <span className="eyebrow">Карта развития ЕАО</span>
            <h1>Объекты области</h1>
          </div>
          <button
            className="icon-button panel-collapse"
            type="button"
            onClick={() => { setLayerMenuOpen(false); setPanelOpen(false); }}
            aria-label="Свернуть список объектов"
          >
            <X size={17} />
          </button>
        </div>

        {dataset && (dataset.is_demo_only || dataset.demo > 0 || dataset.verified < dataset.total || dataset.verified_with_photos < dataset.registry_target) && (
          <div className={"dataset-notice" + (dataset.is_demo_only ? " is-demo" : "")} role="status">
            <strong>{dataset.is_demo_only ? "Демонстрационные данные" : "Проверка источников"}</strong>
            <span>{dataset.is_demo_only
              ? "Показаны демонстрационные данные. Официальный реестр не загружен."
              : `Полный комплект (источник, координаты и фото): ${dataset.verified_with_photos} из ${dataset.registry_target}. Геопривязка проверена у ${dataset.verified_with_coordinates}; источники подтверждены у ${dataset.verified}.${dataset.demo_hidden && dataset.demo > 0 ? ` Демонстрационных записей скрыто с карты: ${dataset.demo}.` : ""}`}</span>
          </div>
        )}
        {unplacedCount > 0 && <div className="dataset-notice is-location-review" role="status"><strong>Нужно уточнить расположение</strong><span>{unplacedCount} записей без подтверждённой координатной привязки. Они доступны в списке, но метка появится на карте после проверки адреса.</span></div>}

        <section className="map-facets" aria-label="Фильтры карты">
          <div className="map-facets-heading">
            <div><SlidersHorizontal size={15} /><strong>Фильтры карты</strong></div>
            <div className="map-facets-actions">
              <span className="map-filter-total"><b>{numberFormatter.format(mappedObjectCount)}</b> на карте</span>
              {hasFilters && <button type="button" className="text-button" onClick={clearFilters}>Сбросить</button>}
            </div>
          </div>
          <div className="map-facet-row map-facet-select">
            <label className="map-facet-label" htmlFor="map-status-filter">Статус</label>
            <label className={"filter-select" + (statusGroup ? " is-selected" : "")}>
              <select
                id="map-status-filter"
                aria-label="Статус"
                value={statusGroup}
                onChange={(event) => setStatusGroupFilter(event.target.value as StatusGroup | "")}
              >
                <option value="">Все статусы · {numberFormatter.format([...statusCounts.values()].reduce((sum, count) => sum + count, 0))}</option>
                {STATUS_GROUPS.map((item) => {
                  const count = statusCounts.get(item.key) || 0;
                  const selectedStatus = statusGroup === item.key;
                  return <option key={item.key} value={item.key} disabled={count === 0 && !selectedStatus}>{item.label} · {numberFormatter.format(count)}</option>;
                })}
              </select>
              <CaretDown size={14} aria-hidden="true" />
            </label>
          </div>
          <div className="map-facet-row map-facet-select">
            <label className="map-facet-label" htmlFor="map-category-filter">Категория</label>
            <label className={"filter-select" + (category ? " is-selected" : "")}>
              <select id="map-category-filter" aria-label="Категория" value={category} onChange={(event) => setCategory(event.target.value)}>
                <option value="">Все категории</option>
                {categories.map((value) => {
                  const key = categoryFilterKey(value);
                  const count = categoryCounts.get(key) || 0;
                  const selectedCategory = category && categoryFilterKey(category) === key;
                  return <option key={key} value={value} disabled={count === 0 && !selectedCategory}>{value} · {numberFormatter.format(count)}</option>;
                })}
              </select>
              <CaretDown size={14} aria-hidden="true" />
            </label>
          </div>
          <div className="map-facet-row map-facet-select">
            <label className="map-facet-label" htmlFor="map-district-filter">Район</label>
            <label className={"filter-select" + (district ? " is-selected" : "")}>
              <select id="map-district-filter" aria-label="Район" value={district} onChange={(event) => setDistrict(event.target.value)}>
                <option value="">Все районы</option>
                {districts.map((value) => <option key={value} value={value}>{value}</option>)}
              </select>
              <CaretDown size={14} aria-hidden="true" />
            </label>
          </div>
          <div className="map-facet-advanced-toggle-row">
            <button
              className="advanced-filter-toggle"
              type="button"
              aria-expanded={advancedFiltersOpen}
              aria-controls="map-advanced-filters"
              onClick={() => setAdvancedFiltersOpen((open) => !open)}
            >
              <Funnel size={15} />
              <span>Расширенные фильтры</span>
              {advancedFilterCount > 0 && <b>{advancedFilterCount}</b>}
              <CaretDown className={advancedFiltersOpen ? "is-open" : ""} size={15} />
            </button>
            <span className="advanced-filter-result">{numberFormatter.format(filteredObjects.length)} результатов</span>
          </div>
          {advancedFiltersOpen && (
            <div className="advanced-filter-grid" id="map-advanced-filters" aria-label="Дополнительные критерии поиска">
              <FacetSelect id="filter-locality" label="Населённый пункт" value={localityFilter} options={localities} onChange={setLocalityFilter} />
              <FacetSelect id="filter-year" label="Год" value={yearFilter} options={years} onChange={setYearFilter} />
              <FacetSelect id="filter-exact-status" label="Точный статус проекта" value={exactStatusFilter} options={exactStatuses} onChange={setExactStatusFilter} />
              <FacetSelect id="filter-stage" label="Этап работ" value={stageFilter} options={stages} onChange={setStageFilter} />
              <label className="advanced-filter" htmlFor="filter-progress">
                <span>Готовность проекта</span>
                <select id="filter-progress" value={progressFilter} onChange={(event) => setProgressFilter(event.target.value as ProgressFilter)} disabled={!hasProgressMetadata}>
                  <option value="">{hasProgressMetadata ? "Любой уровень" : "Нет данных"}</option>
                  <option value="not_started">Не начат · 0%</option>
                  <option value="in_progress">В работе · 1–99%</option>
                  <option value="complete">Выполнен · 100%</option>
                </select>
              </label>
              <label className="advanced-filter" htmlFor="filter-verification">
                <span>Проверка источника</span>
                <select id="filter-verification" value={verificationFilter} onChange={(event) => setVerificationFilter(event.target.value as VerificationFilter)}>
                  <option value="">Любой статус</option>
                  <option value="verified">Источник проверен</option>
                  <option value="unverified">Не проверен</option>
                  <option value="demo">Демо-запись</option>
                </select>
              </label>
              <FacetSelect id="filter-responsible" label="Ответственный" value={responsibleFilter} options={responsibles} onChange={setResponsibleFilter} />
              <FacetSelect id="filter-supervisor" label="Куратор" value={supervisorFilter} options={supervisors} onChange={setSupervisorFilter} />
              <FacetSelect id="filter-customer" label="Заказчик" value={customerFilter} options={customers} onChange={setCustomerFilter} />
              <FacetSelect id="filter-contractor" label="Исполнитель" value={contractorFilter} options={contractors} onChange={setContractorFilter} />
              <FacetSelect id="filter-source" label="Источник данных" value={sourceFilter} options={sources} onChange={setSourceFilter} />
              <FacetSelect id="filter-tag" label="Тег" value={tagFilter} options={tags} onChange={setTagFilter} />
              <label className="advanced-filter" htmlFor="filter-photos">
                <span>Фотографии</span>
                <select id="filter-photos" value={photoFilter} onChange={(event) => setPhotoFilter(event.target.value as PhotoFilter)} disabled={!hasPhotoMetadata}>
                  <option value="">{hasPhotoMetadata ? "С фото и без фото" : "Нет данных"}</option>
                  <option value="with">Есть фото</option>
                  <option value="without">Нет фото</option>
                </select>
              </label>
              <label className="advanced-filter" htmlFor="filter-coordinates">
                <span>Точность координат</span>
                <select id="filter-coordinates" value={coordinateFilter} onChange={(event) => setCoordinateFilter(event.target.value as CoordinateFilter)}>
                  <option value="">Любая</option>
                  <option value="checked">Проверены</option>
                  <option value="approximate">Приблизительные</option>
                  <option value="missing">Без точки на карте</option>
                </select>
              </label>
            </div>
          )}
          <small className="map-facet-help">Поиск охватывает название, описание, адрес, источник, ответственных и реквизиты. Фильтры применяются к карте и списку одновременно.</small>
        </section>

        <div className="list-toolbar">
          <div className="list-title">
            <Buildings size={17} weight="regular" />
            <h2>Список</h2>
            {filteredObjects.length !== mappedObjectCount && <span className="result-count" title="Включая записи без координат на карте">{numberFormatter.format(filteredObjects.length)} в списке</span>}
          </div>
          <button
            className="sort-button"
            type="button"
            onClick={() => setSortDescending((value) => !value)}
            aria-label={sortDescending ? "Сортировать от А до Я" : "Сортировать от Я до А"}
            title="Изменить порядок сортировки"
          >
            <Funnel size={15} />
            <span>{sortDescending ? "Я—А" : "А—Я"}</span>
          </button>
        </div>

        <div className="object-list" aria-live="polite">
          {loadState === "loading" && (
            <div className="list-skeleton" aria-label="Загружаем объекты">
              {Array.from({ length: 5 }, (_, index) => <div className="skeleton-item" key={index}><i /><span /><b /></div>)}
            </div>
          )}
          {loadState === "error" && (
            <div className="empty-state error-state">
              <span className="empty-icon"><StackSimple size={21} /></span>
              <strong>Не удалось загрузить карту</strong>
              <p>{loadError}</p>
              <button className="primary-button" type="button" onClick={load}>Повторить</button>
            </div>
          )}
          {loadState === "ready" && filteredObjects.length === 0 && (
            <div className="empty-state">
              <span className="empty-icon"><MagnifyingGlass size={21} /></span>
              <strong>Ничего не найдено</strong>
              <p>Измените запрос или сбросьте выбранные фильтры.</p>
              {hasFilters && <button className="text-button" type="button" onClick={clearFilters}>Очистить фильтры</button>}
            </div>
          )}
          {loadState === "ready" && visibleObjects.map((item) => (
            <button
              type="button"
              className={"object-row" + (selected?.db_id === item.db_id ? " is-active" : "")}
              key={item.db_id}
              onClick={() => chooseObject(item)}
              aria-pressed={selected?.db_id === item.db_id}
            >
              <span className="object-row-copy">
                <strong>{item.name}</strong>
                <small><MapPin size={12} /> {item.locality || item.district || "ЕАО"}</small>
                <span className="object-row-meta">{item.year || "Срок не указан"}<i /><em className={`object-verification is-${item.verification_status || "unverified"}`}>{item.verification_status === "verified" ? "Источник проверен" : item.verification_status === "demo" ? "Демо" : "Источник не подтверждён"}</em></span>
              </span>
              {selected?.db_id === item.db_id && <Check className="row-check" size={16} weight="bold" />}
            </button>
          ))}
          {loadState === "ready" && visibleObjects.length < filteredObjects.length && (
            <div className="list-load-more">
              <span>Показано {numberFormatter.format(visibleObjects.length)} из {numberFormatter.format(filteredObjects.length)}</span>
              <button type="button" onClick={() => setVisibleObjectLimit((limit) => Math.min(limit + OBJECT_BATCH_SIZE, filteredObjects.length))}>
                Показать ещё {Math.min(OBJECT_BATCH_SIZE, filteredObjects.length - visibleObjects.length)}
                <CaretDown size={15} />
              </button>
            </div>
          )}
        </div>
        <div className="panel-foot"><span>ЕАО</span><span className="foot-dot" />Обновление данных</div>
      </aside>

      <div className="map-attribution">
        <span className={"map-status-dot" + (basemapHasErrors ? " is-degraded" : "")} />
        {basemapHasErrors ? <span className="map-tile-status" role="status">Часть подложки недоступна · точки работают</span> : "Карта объектов ЕАО"}
        <span className="attribution-separator">·</span>
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
        <span className="attribution-separator">·</span>
        <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noreferrer">Исправить карту</a>
      </div>

      <div className="map-tools">
        <button
          type="button"
          className={"layer-toggle" + (layerMenuOpen ? " is-on" : "")}
          aria-expanded={layerMenuOpen}
          aria-controls="map-layer-menu"
          onClick={() => setLayerMenuOpen((value) => !value)}
          title="Настроить отображение карты"
        >
          <StackSimple size={17} weight="regular" /><span>Слои</span><i />
        </button>
        {layerMenuOpen && (
          <section className="layers-menu" id="map-layer-menu" aria-label="Настройки слоёв карты">
            <div className="layers-menu-heading"><strong>Состав карты</strong></div>
            {([
              ["base", "Подложка OpenStreetMap"],
              ["districts", "Границы и названия районов"],
              ["settlements", "Подписи населённых пунктов"],
            ] as Array<[keyof MapLayerVisibility, string]>).map(([key, label]) => (
              <label className="layer-option" key={key}>
                <input
                  type="checkbox"
                  checked={mapLayers[key]}
                  onChange={() => setMapLayers((current) => ({ ...current, [key]: !current[key] }))}
                />
                <span>{label}</span>
              </label>
            ))}
          </section>
        )}
      </div>

      {selected && (
        <aside className="detail-panel" aria-label="Карточка объекта">
        <div className="detail-topline">
          <span>Карточка проекта</span>
          <div className="detail-actions">
            {shareMessage && <small role="status">{shareMessage}</small>}
            <button className="icon-button" type="button" onClick={shareSelection} aria-label="Скопировать ссылку на объект" title="Скопировать ссылку"><LinkSimple size={16} /></button>
            <button className="icon-button" type="button" onClick={closeDetails} aria-label="Закрыть карточку"><X size={17} /></button>
          </div>
        </div>
          <div className="detail-title-wrap">
            <span className={"detail-status " + statusTone(detail?.status || selected.status)}>{detail?.status || selected.status}</span>
            <h2>{detail?.name || selected.name}</h2>
            <p><MapPin size={14} /> {detail?.locality || selected.locality}{(detail?.district || selected.district) ? ", " + (detail?.district || selected.district) : ""}</p>
            <div className={`detail-coordinate-note is-${detail?.coordinate_method || selected.coordinate_method || "unknown"}`}>{coordinateMethodLabel(detail?.coordinate_method || selected.coordinate_method)}</div>
          </div>
          {detailLoading && <div className="detail-loading"><span />Загружаем сведения</div>}
          {detailError && <p className="inline-error">{detailError}</p>}
          <div className="detail-metrics">
            <div><span>Готовность</span><strong>{formatProgress(detail?.progress ?? selected.progress)}</strong></div>
            <div><span>Срок</span><strong>{detail?.year || selected.year || "—"}</strong></div>
          </div>
          <div className="detail-progress"><span style={{ width: progressWidth(detail?.progress ?? selected.progress) }} /></div>
          <div className="detail-divider" />
          <div className="detail-field"><span>Категория</span><strong>{detail?.category || selected.category || "Не указана"}</strong></div>
          <div className="detail-field"><span>Этап</span><strong>{detail?.stage || selected.stage || "Информация уточняется"}</strong></div>
          {(detail?.description || selected.description_preview) && (
            <p className="detail-description">{detail?.description || selected.description_preview}</p>
          )}
          {photos.length > 0 && (
            <section className="photo-gallery" aria-label="Фото и видео объекта">
              <button className="photo-gallery-cover" type="button" onClick={() => setGalleryOpen(true)} aria-label={`Открыть ${photos[galleryIndex]?.type === "video" ? "видео" : "фото"}${currentPhotoStage ? `: ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : " на весь экран"}`}>
                {photos[galleryIndex]?.type === "video"
                  ? <video src={photos[galleryIndex]?.src} muted playsInline preload="metadata" poster={photos[galleryIndex]?.poster || undefined} aria-label={photos[galleryIndex]?.alt || `Видеоматериал объекта${currentPhotoStage ? `, ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : ""}`} />
                  : <img src={photos[galleryIndex]?.src} alt={photos[galleryIndex]?.alt || `${currentPhotoTitle}${currentPhotoStage ? `, ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : ""}`} loading="lazy" />}
                {currentPhotoStage && <span className={`photo-stage-label is-${currentPhotoStage.tone}`}>{currentPhotoStage.label}</span>}
                <span>{galleryIndex + 1} / {photos.length}</span>
              </button>
              <div className="photo-gallery-meta">
                <strong>{currentPhotoTitle}</strong>
                <small>{photos[galleryIndex]?.updated_at ? `Обновлено: ${photos[galleryIndex].updated_at}` : "Дата не указана"}</small>
              </div>
              {photos.length > 1 && (
                <div className="photo-thumbnails" role="group" aria-label="Выбрать фото или видео">
                  {photos.map((photo, index) => {
                    const stage = getPhotoStage(photo.stage);
                    const type = photo.type === "video" ? "Видео" : "Фото";
                    return (
                      <button
                        key={`${photo.src}-${index}`}
                        type="button"
                        className={galleryIndex === index ? "is-active" : ""}
                        onClick={() => setGalleryIndex(index)}
                        aria-label={`${type} ${index + 1}${stage ? `, ${stage.label.toLocaleLowerCase("ru")}` : ""}: ${photo.caption || detail?.name || selected.name}`}
                        aria-pressed={galleryIndex === index}
                      >
                        {photo.type === "video" ? <span className="video-thumb" aria-hidden="true">▶</span> : <img src={photo.src} alt="" loading="lazy" />}
                        {stage && <span className={`photo-thumb-stage is-${stage.tone}`}>{stage.label}</span>}
                      </button>
                    );
                  })}
                </div>
              )}
            </section>
          )}
          {beforePhoto && afterPhoto && <PhotoComparison key={`${selected.db_id}-${beforePhoto.src}-${afterPhoto.src}`} before={beforePhoto} after={afterPhoto} />}
          {selected.verification_status === "verified" && detail?.verification_status === "verified" ? (
            <section className="quality-review-box" aria-label="Оценка качества работ">
              <div className="quality-review-heading"><div><strong>Оценка качества</strong><span>{detail?.reviews?.count ? `${detail.reviews.average.toFixed(1)} · ${detail.reviews.count} отзывов` : "Пока нет опубликованных отзывов"}</span></div><small>Публикация после проверки</small></div>
              {detail?.reviews?.has_submitted ? <p className="quality-review-state" role="status">{detail.reviews.own_status === "approved" ? "Ваш отзыв опубликован. Спасибо за участие." : "Ваш отзыв на проверке модератором."}</p> : (
                <>
                  <div className="quality-review-stars" role="group" aria-label="Оцените качество работ от 1 до 5">
                    {[1, 2, 3, 4, 5].map((value) => <button key={value} type="button" className={reviewRating >= value ? "is-active" : ""} onClick={() => setReviewRating(value)} aria-label={`${value} из 5`} aria-pressed={reviewRating === value}><Star size={20} weight={reviewRating >= value ? "fill" : "regular"} /></button>)}
                  </div>
                  <textarea className="quality-review-input" value={reviewBody} onChange={(event) => setReviewBody(event.target.value)} minLength={10} maxLength={2000} rows={3} placeholder="Что вы заметили в качестве или доступности работ?" aria-label="Текст отзыва" />
                  <div className="quality-review-submit-row"><small>Не указывайте личные данные · {reviewBody.length}/2000</small><button type="button" onClick={submitReview} disabled={reviewBusy || reviewRating < 1 || reviewBody.trim().length < 10}>{reviewBusy ? "Отправка…" : "Отправить отзыв"}</button></div>
                </>
              )}
              {reviewMessage && <p className="quality-review-state" role="status">{reviewMessage}</p>}
              {detail?.reviews?.reviews?.map((review, index) => <article className="public-review" key={`${review.created_at}-${index}`}><div><span>{Array.from({ length: review.rating }, () => "★").join("")}</span><small>{new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium" }).format(new Date(review.created_at))}</small></div><p>{review.body}</p></article>)}
            </section>
          ) : (
            <section className="quality-review-box" aria-label="Оценка качества работ">
              <div className="quality-review-heading"><div><strong>Оценка качества</strong><span>Доступна только для подтверждённых объектов</span></div><small>Проверка источника</small></div>
              <p className="quality-review-state" role="status">{detailLoading ? "Загружаем сведения об объекте…" : "Оценка появится после подтверждения источника по этой карточке."}</p>
            </section>
          )}
          <button className="report-object-button" type="button" onClick={() => setParticipationTab("report")}><ChatCircleDots size={15} /> Сообщить о проблеме на объекте</button>
          {detail?.verification_status && <div className={`object-source-state is-${detail.verification_status}`}>
            <strong>{detail.verification_status === "verified" ? "Источник подтверждён" : detail.verification_status === "demo" ? "Демонстрационная запись" : "Источник не подтверждён"}</strong>
            {detail.source_name && <span>{detail.source_name}{detail.source_date ? ` · ${detail.source_date}` : ""}</span>}
            {detail.source_url && <a href={detail.source_url} target="_blank" rel="noreferrer">Открыть источник <ArrowSquareOut size={13} /></a>}
          </div>}
          <a className="detail-admin-link" href={`/admin/?object=${selected.db_id}`} target="_blank" rel="noreferrer">
            Подробнее в панели управления <ArrowSquareOut size={15} />
          </a>
        </aside>
      )}

      {galleryOpen && photos[galleryIndex] && (
        <div ref={galleryDialogRef} className="photo-lightbox" role="dialog" aria-modal="true" aria-label="Просмотр фото и видео объекта" tabIndex={-1}>
          <button className="photo-lightbox-backdrop" type="button" data-dialog-backdrop tabIndex={-1} onClick={closeGallery} aria-hidden="true" />
          <section className="photo-lightbox-window">
            <div className="photo-lightbox-toolbar">
              <span>{galleryIndex + 1} / {photos.length}</span>
              <button className="icon-button" type="button" onClick={() => setGalleryOpen(false)} aria-label="Закрыть просмотр"><X size={19} /></button>
            </div>
            <div className="photo-lightbox-stage">
              <button type="button" onClick={() => setGalleryIndex((index) => Math.max(0, index - 1))} disabled={galleryIndex <= 0} aria-label="Предыдущий материал"><CaretLeft size={22} /></button>
              {photos[galleryIndex].type === "video"
                ? <video src={photos[galleryIndex].src} poster={photos[galleryIndex].poster || undefined} controls autoPlay playsInline aria-label={photos[galleryIndex].alt || `Видеоматериал объекта${currentPhotoStage ? `, ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : ""}`} />
                : <img src={photos[galleryIndex].src} alt={photos[galleryIndex].alt || `${currentPhotoTitle}${currentPhotoStage ? `, ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : ""}`} />}
              <button type="button" onClick={() => setGalleryIndex((index) => Math.min(photos.length - 1, index + 1))} disabled={galleryIndex >= photos.length - 1} aria-label="Следующий материал"><CaretRight size={22} /></button>
            </div>
            <div className="photo-lightbox-caption">
              <strong>{currentPhotoTitle}</strong>
              {currentPhotoStage && <span className={`photo-stage-label is-${currentPhotoStage.tone}`}>{currentPhotoStage.label}</span>}
              <span>{photos[galleryIndex].updated_at ? `Обновлено: ${photos[galleryIndex].updated_at}` : "Дата не указана"}</span>
            </div>
          </section>
        </div>
      )}
      {participationTab && <ParticipationHub initialObject={selected} initialTab={participationTab} onClose={closeParticipation} />}
      <VisitorConsent />
    </main>
  );
}

export default App;
