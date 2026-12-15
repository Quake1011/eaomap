import { InspectionNews } from "./InspectionNews";
import {BookmarkButton, SavedProjects, useBookmarks} from "./ProjectTools";
import { CategorySymbols, makeSymbolLookup } from "./categoryDesign";
import MediaViewer from "./MediaViewer";
import { BrandLoader } from "./BrandLoader";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import {
  ArrowSquareOut, ChartBar, Question,
  MapTrifold, List, SortAscending, SortDescending, Info, SidebarSimple,
  ChatCircleDots,
  CaretLeft,
  CaretRight,
  CaretDown,
  Funnel,
  LinkSimple,
  StackSimple,
  ListBullets,
  MagnifyingGlass,
  MapPin,
  SlidersHorizontal,
  X,
} from "@phosphor-icons/react";
import MapGuide from "./MapGuide";
import { CategoryBar, CategoryList, CategoryBadge, StatusIcon } from "./projectSymbols";
import { AtlasMark } from "./AtlasMark";
import { ThemePicker, useDarkTheme } from "./SiteTheme";
import { LayerPanel, useMapSettings } from "./MapSettings";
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
} from "./api";
import { getSearchMatchInfo, normalizeSearchText } from "./search";
import ObjectDiscussion from "./ObjectDiscussion";
import ParticipationHub from "./ParticipationHub";
import VisitorConsent from "./VisitorConsent";
import InstallAppButton from "./InstallAppButton";
import useDialogFocus from "./useDialogFocus";
const PrintProject = lazy(()=>import("./PrintProject"));
const ProjectPassport = lazy(()=>import("./ProjectPassport"));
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

function statusTone(status: string): StatusGroup {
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

function projectsLabel(count: number) {
  if (count % 100 >= 11 && count % 100 <= 14) return "проектов";
  const digit = count % 10;
  return digit === 1 ? "проект" : digit >= 2 && digit <= 4 ? "проекта" : "проектов";
}

function App() {
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const filtersRef = useDialogFocus<HTMLDivElement>(filtersOpen, () => setFiltersOpen(false));
  const previousProject = useRef<HTMLElement | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const detailRef = useRef<HTMLElement>(null);
  const [objects, setObjects] = useState<MapObject[]>([]);
  const bookmarks=useBookmarks(objects);
  const [savedOpen,setSavedOpen]=useState(false);
  const [printing,setPrinting]=useState(false);
  const [symbolFor, setSymbolFor] = useState(() => makeSymbolLookup([]));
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
    || (legacyStatus ? statusGroupFor(legacyStatus) : initialParams.current.has("status_group") || initialParams.current.has("object") || initialParams.current.has("exact_status") ? "" : "done");
  const initialCategory = initialParams.current.get("category") || "";
  const [category, setCategory] = useState(initialCategory);
  const [statusGroup, setStatusGroupFilter] = useState<StatusGroup | "">(initialStatusGroupValue);
  const [localityFilter, setLocalityFilter] = useState(initialParams.current.get("locality") || "");
  const [programFilter,setProgramFilter]=useState(initialParams.current.get("program")||"");
  const [conditionFilter,setConditionFilter]=useState(initialParams.current.get("condition")||"");
  const [contentFilter,setContentFilter]=useState(initialParams.current.get("content")||"");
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
    "program", "condition", "content", "locality", "exact_status", "stage", "progress", "verification", "responsible", "supervisor", "customer", "contractor", "source", "tag", "photos", "coordinates",
  ].some((key) => Boolean(initialParams.current.get(key))));
  const [visibleObjectLimit, setVisibleObjectLimit] = useState(OBJECT_BATCH_SIZE);
  const [sortDescending, setSortDescending] = useState(false);
  const [selected, setSelected] = useState<MapObject | null>(null);
  const [detail, setDetail] = useState<MapObject | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [participationTab, setParticipationTab] = useState<"polls" | "report" | "status" | null>(null);
  const [panelOpen, setPanelOpen] = useState(() => !window.matchMedia("(max-width: 760px)").matches);
  useEffect(() => {
    const mobile = window.matchMedia("(max-width: 760px)");
    const onLayoutChange = () => { if (!filtersOpen) setPanelOpen(!mobile.matches); };
    mobile.addEventListener("change", onLayoutChange);
    return () => mobile.removeEventListener("change", onLayoutChange);
  }, [filtersOpen]);
  const { settings: mapLayers, setSettings: setMapLayers } = useMapSettings();
  const dark = useDarkTheme();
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
        setSymbolFor(() => makeSymbolLookup(response.category_styles || []));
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
        if (document.querySelector('[aria-modal="true"]')) return;
        focusSearchField();
      }
    };
    window.addEventListener("keydown", focusSearch);
    return () => window.removeEventListener("keydown", focusSearch);
  }, [selected]);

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
  const timelineYears=years.filter(y=>/^\d{4}$/.test(y)).sort();
  const programs=useMemo(()=>uniqueFacetValues(objects.map(item=>item.program)),[objects]);
  const conditions=useMemo(()=>uniqueFacetValues(objects.map(item=>item.condition)),[objects]);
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
      if (programFilter && item.program!==programFilter) return false;
      if (conditionFilter && item.condition!==conditionFilter) return false;
      if (contentFilter==="territory" && !item.has_territory) return false;
      if (contentFilter==="history" && !item.has_history) return false;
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
          ? item.photos.filter((photo) => photo.type !== "video" && Boolean(photo.src) && !photo.src?.startsWith("/api/demo-photo/")).length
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
        item.verification_status === "demo" ? "" : item.description_preview,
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
    objects, query, district, localityFilter, yearFilter, programFilter, conditionFilter, contentFilter, exactStatusFilter, stageFilter, verificationFilter,
    progressFilter, responsibleFilter, supervisorFilter, customerFilter, contractorFilter, sourceFilter, tagFilter, photoFilter, coordinateFilter,
  ]);
  const contextualObjects = contextualSearch.objects;
  const [directionsOpen, setDirectionsOpen] = useState(false);
  const allCategoryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of contextualObjects) {
      const key = categoryFilterKey(item.category);
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    return counts;
  }, [contextualObjects]);
  const categoryCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of contextualObjects) {
      if (statusGroup && !hasStatus(item.status, statusGroup)) continue;
      const key = categoryFilterKey(item.category || "");
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    return counts;
  }, [contextualObjects, statusGroup]);
  const statusCounts = useMemo(() => {
    const counts = new Map<StatusGroup, number>(STATUS_GROUPS.map(({ key }) => [key, 0]));
    for (const item of contextualObjects) {
      if (category && categoryFilterKey(item.category || "") !== categoryFilterKey(category)) continue;
      const group = statusGroupFor(item.status);
      counts.set(group, (counts.get(group) || 0) + 1);
    }
    return counts;
  }, [contextualObjects, category]);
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
  const selectedIndex = selected ? filteredObjects.findIndex(item => item.db_id === selected.db_id) : -1;
  const total = filteredObjects.length;
  const visibleObjects = filteredObjects.slice(0, visibleObjectLimit);
  const mappedObjectCount = new Set(filteredObjects.filter(hasUsableMapPosition).map((item) => item.db_id)).size;
  const unplacedCount = filteredObjects.length - mappedObjectCount;
  const photos = useMemo(() => {
    const media = detail?.photos?.filter(photo => photo.src && !photo.src.startsWith("/api/demo-photo/")) || [];
    const result = media.findIndex(photo => photo.type !== "video" && getPhotoStage(photo.stage)?.tone === "after");
    if (result > 0) media.unshift(...media.splice(result, 1));
    return media;
  }, [detail?.photos]);
  const beforePhoto = photos.find((photo) => photo.type !== "video" && getPhotoStage(photo.stage)?.tone === "before");
  const afterPhoto = photos.find((photo) => photo.type !== "video" && getPhotoStage(photo.stage)?.tone === "after");
  const currentPhotoStage = getPhotoStage(photos[galleryIndex]?.stage);
  const currentPhotoTitle = photos[galleryIndex]?.caption || "";
  const closeParticipation = useCallback(() => setParticipationTab(null), []);
  const closeGallery = useCallback(() => setGalleryOpen(false), []);
  const noteTileError = useCallback(() => setBasemapHasErrors(true), []);
  const skipToCatalog = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    closeDetails();
    setPanelOpen(true);
    requestAnimationFrame(() => objectCatalogRef.current?.focus());
  };

  const chooseObject = (item: MapObject) => {
    setLayerMenuOpen(false);
    setMenuOpen(false);
    if (!selected) previousProject.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const requestId = detailRequestRef.current + 1;
    detailRequestRef.current = requestId;
    bookmarks.seen(item);
    setSelected(item);
    setDetail(item);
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
    requestAnimationFrame(() => previousProject.current?.focus({ preventScroll: true }));
    setSelected(null);
    setDetail(null);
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

  const focusSearchField = () => {
    if (selected) closeDetails();
    setPanelOpen(true);
    requestAnimationFrame(() => document.querySelector<HTMLInputElement>(".catalog-search input")?.focus());
  };

  const clearFilters = () => {
    setQuery("");
    setDistrict("");
    setCategory("");
    setStatusGroupFilter("");
    setLocalityFilter("");
    setYearFilter("");
    setProgramFilter(""); setConditionFilter(""); setContentFilter("");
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
    programFilter, conditionFilter, contentFilter,
    localityFilter, exactStatusFilter, stageFilter, progressFilter, verificationFilter, responsibleFilter, supervisorFilter,
    customerFilter, contractorFilter, sourceFilter, tagFilter, photoFilter, coordinateFilter,
  ].filter(Boolean).length;
  const filterCount = advancedFilterCount + Number(Boolean(yearFilter)) + Number(Boolean(district)) + Number(Boolean(category));
  const hasFilters = Boolean(query || filterCount || statusGroup);
  const allStatusesCount = [...statusCounts.values()].reduce((sum, count) => sum + count, 0);
  const chooseStatus = (next: StatusGroup | "") => {
    if (selected) closeDetails();
    setStatusGroupFilter(next);
    if (exactStatusFilter && next && !hasStatus(exactStatusFilter, next)) setExactStatusFilter("");
  };

  useEffect(() => {
    if (!selected) return;
    detailRef.current?.scrollTo(0, 0);
    detailRef.current?.focus({ preventScroll: true });
  }, [selected?.db_id]);

  useEffect(() => {
    const dismiss = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || guideOpen || galleryOpen || participationTab || filtersOpen || event.defaultPrevented) return;
      if (menuOpen) setMenuOpen(false);
      else if (layerMenuOpen) setLayerMenuOpen(false);
      else if (selected) closeDetails();
      else if (window.matchMedia("(max-width: 760px)").matches) setPanelOpen(false);
    };
    const outside = (event: PointerEvent) => {
      if (!(event.target instanceof Element)) return;
      if (!event.target.closest(".nav-more")) setMenuOpen(false);
    };
    window.addEventListener("keydown", dismiss);
    document.addEventListener("pointerdown", outside);
    return () => {
      window.removeEventListener("keydown", dismiss);
      document.removeEventListener("pointerdown", outside);
    };
  }, [menuOpen, layerMenuOpen, selected, participationTab, galleryOpen, filtersOpen, guideOpen]);

  useEffect(() => {
    setVisibleObjectLimit(OBJECT_BATCH_SIZE);
    listRef.current?.scrollTo(0, 0);
  }, [
    sortDescending,
    query, district, category, statusGroup, localityFilter, yearFilter, programFilter, conditionFilter, contentFilter, exactStatusFilter, stageFilter,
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
    if (!filteredObjects.some((item) => item.db_id === id)) clearFilters();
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
      status_group: statusGroup || "all",
      locality: localityFilter,
      year: yearFilter,
      program: programFilter, condition:conditionFilter, content:contentFilter,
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
    loadState, query, district, category, statusGroup, localityFilter, yearFilter, programFilter, conditionFilter, contentFilter, exactStatusFilter, stageFilter,
    progressFilter, verificationFilter, responsibleFilter, supervisorFilter, customerFilter, contractorFilter, sourceFilter, tagFilter,
    photoFilter, coordinateFilter, selected,
  ]);



  const reviewProject = guideOpen && [selected, ...filteredObjects].find(item =>
    item && (item.verification_status === "demo" || item.verification_status === "verified"));
  const statusChoice = (
    <label className="status-choice">
      <StatusIcon status={statusGroup}/>
      <select value={statusGroup} onChange={event => chooseStatus(event.target.value as StatusGroup | "")} aria-label="Статус проектов">
        <option value="">Все проекты · {allStatusesCount}</option>
        {STATUS_GROUPS.map(({ key, label }) => <option value={key} key={key}>{label} · {statusCounts.get(key)}</option>)}
      </select>
      <CaretDown size={16}/>
    </label>
  );

  const orderedDirections = useMemo(() => {
    function rank(name: string) {
      const key = categoryFilterKey(name);
      if (categoryCounts.has(key)) return 0;
      return allCategoryCounts.has(key) || name === category ? 1 : 2;
    }
    return [...categories].sort((a, b) => rank(a) - rank(b));
  }, [categories, categoryCounts, allCategoryCounts, category]);
  const directionProps = {
    categories: orderedDirections, active: category,
    countFor: (name:string) => categoryCounts.get(categoryFilterKey(name)) || 0,
    allStatusesCount: (name:string) => allCategoryCounts.get(categoryFilterKey(name)) || 0,
    showAllStatuses: (name:string) => { chooseStatus(""); setCategory(name); },
    onChange: setCategory,
  };
  return (
    <CategorySymbols.Provider value={symbolFor}>
    <main data-base={mapLayers.base}
      className={`map-workspace atlas${panelOpen ? " catalog-open" : ""}${selected ? " showing-project" : ""}`}>
      <a className="skip-link" href="#object-catalog" onClick={skipToCatalog}>Перейти к списку объектов</a>
      <Suspense fallback={<div className="map-target map-pending"><BrandLoader label="Загружаем карту"/></div>}>
        <MapCanvas
          objects={filteredObjects}
          selectedId={selected?.db_id ?? null}
          territory={detail && detail.db_id===selected?.db_id ? detail.passport?.shapes : undefined}
          territoryColor={selected ? symbolFor(selected.category).color : undefined}
          bundle={bundle}
          layers={mapLayers}
          dark={dark}
          onDistrict={name => {
            setDistrict(name);
            setMapLayers(current => ({ ...current, mode: "points" }));
          }}
          mapObjectCount={mappedObjectCount}
          activeDistrict={district}
          onSelect={chooseObject}
          onTileError={noteTileError}
        />
      </Suspense>

      {loadState === "loading" && <div className="map-busy"><BrandLoader label="Загружаем проекты"/></div>}
      <header className="atlas-header">
        <a className="atlas-brand" href="/">
          <AtlasMark/>
          <div><h1>Карта проектов <small>ЕАО</small></h1><span>Еврейская автономная область</span></div>
        </a>
        <nav aria-label="Разделы">
          <a className="nav-current" href="/" aria-current="page"><MapTrifold size={19} weight="duotone"/>Карта</a>
          <a className="nav-results" href="/results"><ChartBar size={19} weight="duotone"/>Результаты</a>
          <button className="nav-engage" type="button" onClick={() => setParticipationTab("polls")} aria-label="Участие жителей"><ChatCircleDots size={20} weight="duotone"/><span>Участие жителей</span></button>
          <button type="button" className="nav-guide" aria-label="Как пользоваться картой" title="Как пользоваться картой" aria-haspopup="dialog" onClick={() => setGuideOpen(true)}>
            <Question size={22} weight="duotone"/><span>Помощь</span>
          </button>
          <div className="nav-more">
            <button type="button" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)} aria-label="Меню"><List size={23}/></button>
            <div className="nav-popover" hidden={!menuOpen}>
              <ThemePicker/>
              <button type="button" className="saved-trigger" onClick={()=>{setMenuOpen(false);setSavedOpen(true)}}>
                Избранное · {bookmarks.items.length}{bookmarks.count?" · Обновлено "+bookmarks.count:""}
              </button>
              <a className="mobile-results" href="/results">Результаты проектов</a>
              <a href="https://proekty.er.ru/regions/evreiskaya-avtonomnaya-oblast" target="_blank" rel="noreferrer">Партпроекты в регионе <ArrowSquareOut size={16}/></a>
              <a href="https://np.er.ru/" target="_blank" rel="noreferrer">Народная программа <ArrowSquareOut size={16}/></a>
              <a href="/privacy">Данные и учёт посещений</a>
              <InstallAppButton />
              <a href="/admin/">Вход для команды</a>
              <VisitorConsent />
            </div>
          </div>
        </nav>
      </header>

      {guideOpen && <MapGuide close={() => setGuideOpen(false)}
        search={focusSearchField}
        showMap={() => { if (selected) closeDetails(); setPanelOpen(false); }}
        openProject={reviewProject ? () => chooseObject(reviewProject) : undefined}
      />}
      <div className="status-rail" role="group" aria-label="Статус проекта">
        <button type="button" aria-pressed={!statusGroup} onClick={() => chooseStatus("")}><StatusIcon status=""/>Все <b>{allStatusesCount}</b></button>
        {(["done", "active", "planned", "paused"] as const).map(key => (
          <button key={key} type="button" aria-pressed={statusGroup === key} onClick={() => chooseStatus(key)}>
            <StatusIcon status={key}/>{STATUS_GROUPS.find(item => item.key === key)?.label} <b>{statusCounts.get(key)}</b>
          </button>
        ))}
      </div>
      {statusChoice}
      {!selected && loadState === "ready" && objects.length > 0 && (
        <CategoryBar {...directionProps}/>
      )}
      <button className="open-catalog" type="button" onClick={() => { setLayerMenuOpen(false); setPanelOpen(true); }} aria-controls="object-catalog" aria-expanded={panelOpen}>
        <ListBullets size={21}/><span>Список проектов{category && <small>{category}</small>}</span><b>{total}</b>
      </button>
      {dataset?.is_demo_only && <span className="demo-on-map">Демонстрационные данные</span>}

      <aside ref={objectCatalogRef} id="object-catalog" tabIndex={-1} className="catalog" aria-label="Список проектов">
        <div className="catalog-filters">
          <div className="search-line">
            <label className="catalog-search">
              <MagnifyingGlass size={19}/>
              <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Название или адрес" aria-label="Поиск проектов" aria-keyshortcuts="Control+k Meta+k" />
            </label>
            <button type="button" className="all-filters" aria-label="Все фильтры" title="Все фильтры" onClick={() => setFiltersOpen(true)}>
              <SlidersHorizontal size={21}/>{(advancedFilterCount + Number(Boolean(yearFilter))) > 0 && <b>{advancedFilterCount + Number(Boolean(yearFilter))}</b>}
            </button>
          </div>
          <div className="quick-filters">
            <label className="district-choice">
              <span aria-hidden="true">{district || "Все районы"}</span>
              <select aria-label="Район" value={district} onChange={event => setDistrict(event.target.value)}>
                <option value="">Все районы</option>
                {districts.map(value => <option key={value}>{value}</option>)}
              </select><CaretDown size={14}/>
            </label>
            <button type="button" className="district-choice direction-filter" aria-haspopup="dialog"
              aria-label={`Направление — ${category || "Все направления"}`} onClick={() => setDirectionsOpen(true)}>
              <span>{category || "Все направления"}</span><CaretDown size={14}/>
            </button>
            {directionsOpen && <CategoryList {...directionProps} close={() => setDirectionsOpen(false)}/>}
          </div>
          {dataset?.is_demo_only && <p className="sample-note"><Info size={16}/>Демонстрационные данные</p>}
        </div>
        {filtersOpen && (
        <div className="filter-veil" onMouseDown={event => { if (event.target === event.currentTarget) setFiltersOpen(false); }}>
        <div className="filter-dialog" role="dialog" aria-modal="true" aria-label="Фильтры проектов" ref={filtersRef}>
          <div className="filter-heading"><h2>Фильтры проектов</h2><button className="icon-button" type="button" aria-label="Закрыть фильтры" onClick={() => setFiltersOpen(false)}><X size={20}/></button></div>
          <section className="filter-content">
          <FacetSelect id="map-status-filter" label="Статус" value={STATUS_GROUPS.find(item => item.key === statusGroup)?.label || ""} options={STATUS_GROUPS.map(item => item.label)} onChange={label => chooseStatus(STATUS_GROUPS.find(item => item.label === label)?.key || "")}/>
          <div className="map-facet-row map-facet-select">
            <label className="map-facet-label" htmlFor="map-category-filter">Направление</label>
            <label className={"filter-select" + (category ? " is-selected" : "")}>
              <select id="map-category-filter" aria-label="Направление" value={category} onChange={(event) => setCategory(event.target.value)}>
                <option value="">Все направления</option>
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
          <FacetSelect id="filter-year" label="Год" value={yearFilter} options={years} onChange={setYearFilter} />
          {timelineYears.length>1&&<label className="year-scale"><span>Все годы</span>
            <input type="range" min={0} max={timelineYears.length} value={timelineYears.indexOf(yearFilter)+1}
              aria-label="Год проекта" aria-valuetext={yearFilter||"Все годы"} onChange={e=>setYearFilter(timelineYears[Number(e.target.value)-1]||"")}/>
            <span>{yearFilter || timelineYears.at(-1)}</span></label>}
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
              <FacetSelect id="filter-condition" label="Состояние объекта" value={conditionFilter} options={conditions} onChange={setConditionFilter}/>
              <FacetSelect id="filter-program" label="Программа" value={programFilter} options={programs} onChange={setProgramFilter}/>
              <label className="advanced-filter"><span>Содержание карточки</span>
                <select value={contentFilter} onChange={e=>setContentFilter(e.target.value)}>
                  <option value="">Любое</option><option value="territory">Есть границы</option><option value="history">Есть история</option>
                </select>
              </label>
              <FacetSelect id="filter-locality" label="Населённый пункт" value={localityFilter} options={localities} onChange={setLocalityFilter} />
              <FacetSelect id="filter-exact-status" label="Точный статус проекта" value={exactStatusFilter} options={exactStatuses} onChange={(value) => { setExactStatusFilter(value); if (value) setStatusGroupFilter(statusGroupFor(value)); }} />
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
          </section>
          <div className="filter-footer">
            <button type="button" className="text-button" onClick={clearFilters}>Сбросить всё</button>
            <button type="button" className="show-results" onClick={() => setFiltersOpen(false)}>Показать · {total}</button>
          </div>
        </div>
        </div>
        )}
        <div className="catalog-order">
          {statusChoice}
          <h2 aria-live="polite">{loadState === "ready" ? `${numberFormatter.format(total)} ${projectsLabel(total)}` : "Проекты"}</h2>
          {total > 0 && (query || filterCount > 0) && <button className="clear-all" type="button" onClick={clearFilters} aria-label="Сбросить все фильтры">Сбросить</button>}
          <button type="button" onClick={() => setSortDescending(value => !value)} aria-label={sortDescending ? "Сортировать от А до Я" : "Сортировать от Я до А"}>
            {sortDescending ? <SortDescending size={18}/> : <SortAscending size={18}/>} {sortDescending ? "Я–А" : "А–Я"}
          </button>
          <button type="button" className="hide-catalog" aria-label="Свернуть список проектов" title="Свернуть список" onClick={() => setPanelOpen(false)}><SidebarSimple size={19}/></button>
        </div>
        <div className="object-list" ref={listRef}>
          {unplacedCount > 0 && <p className="catalog-note">Без метки на карте — {unplacedCount}. Координаты уточняются.</p>}
          {loadState === "loading" && (
            <div className="list-skeleton" aria-label="Загружаем объекты">
              {Array.from({ length: 5 }, (_, index) => <div className="skeleton-item" key={index}><i /><span /><b /></div>)}
            </div>
          )}
          {loadState === "error" && (
            <div className="empty-state error-state">
              <strong>Не удалось загрузить карту</strong>
              <p>{loadError}</p>
              <button className="primary-button" type="button" onClick={load}>Повторить</button>
            </div>
          )}
          {loadState === "ready" && filteredObjects.length === 0 && (
            <div className="empty-state">
              <strong>{objects.length ? "По этим условиям проектов нет" : "Проекты пока не опубликованы"}</strong>
              {objects.length > 0 && hasFilters && <button className="text-button" type="button" onClick={clearFilters}>Очистить фильтры</button>}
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
              <CategoryBadge name={item.category}/>
              <span className="object-row-copy">
                <strong>{item.name}</strong>
                <small>{[item.locality || item.district || "ЕАО", item.year, !statusGroup && item.status].filter(Boolean).join(" · ")}</small>
                {item.verification_status !== "verified" && !dataset?.is_demo_only && <small>{item.verification_status === "demo" ? "Демо-запись" : "Источник не подтверждён"}</small>}
              </span>
              <CaretRight size={17} aria-hidden="true"/>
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
        <button type="button" className="mobile-map-return" onClick={() => setPanelOpen(false)}><MapTrifold size={19}/>На карту · {mappedObjectCount}</button>
      </aside>

      {loadState === "ready" && !panelOpen && !selected && total === 0 && objects.length > 0 && <button className="no-map-results" type="button" onClick={clearFilters}>Ничего не найдено · Сбросить фильтры</button>}
      {loadState === "ready" && !panelOpen && !selected && !objects.length && <p className="no-map-results">Проекты пока не опубликованы</p>}
      <div className="map-credit">
        {basemapHasErrors && mapLayers.base !== "plain" && <span role="status">Часть карты недоступна</span>}
        <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
      </div>

      <div className="map-tools">
        <button
          type="button"
          className={"layer-toggle" + (layerMenuOpen ? " is-on" : "")}
          aria-expanded={layerMenuOpen}
          aria-haspopup="dialog"
          aria-controls="map-layer-menu"
          aria-label="Настроить слои карты"
          onClick={() => setLayerMenuOpen((value) => !value)}
          title="Настроить отображение карты"
        >
          <StackSimple size={20} weight="regular" /><span>Слои</span>
        </button>
      </div>
      {layerMenuOpen && <LayerPanel settings={selected ? {...mapLayers, mode:"points"} : mapLayers}
        change={next => {
          if (selected && next.mode !== "points") closeDetails();
          setMapLayers(next);
        }} close={() => setLayerMenuOpen(false)}/>}
      {!selected && mapLayers.mode !== "points" && (
        <button type="button" className="layer-key" title="Вернуться к меткам" aria-label="Вернуться к меткам проектов"
          onClick={() => setMapLayers(current => ({...current, mode:"points"}))}>
          {mapLayers.mode === "heat" ? <>Мало <i/> Много</> : <>Проекты по районам</>}<X size={15}/>
        </button>
      )}

      {selected && (
        <aside ref={detailRef} tabIndex={-1} className="detail-panel" aria-label="Карточка проекта">
        <div className="detail-topline">
          <button type="button" className="to-list" onClick={() => { closeDetails(); setPanelOpen(true); }}><CaretLeft size={17}/>К списку</button>
          <div className="detail-actions">
            {shareMessage && <small role="status">{shareMessage}</small>}
            <BookmarkButton item={selected} list={bookmarks}/>
            <button className="icon-button" type="button" onClick={shareSelection} aria-label="Скопировать ссылку на объект" title="Скопировать ссылку"><LinkSimple size={16} /></button>
            <button className="icon-button" type="button" onClick={closeDetails} aria-label="Закрыть карточку"><X size={17} /></button>
          </div>
        </div>
          {selectedIndex >= 0 && total > 1 && <div className="project-paging" role="group" aria-label="Проекты в текущем списке">
            <button type="button" disabled={!selectedIndex} onClick={() => chooseObject(filteredObjects[selectedIndex - 1])} aria-label="Предыдущий проект"><CaretLeft size={17}/>Назад</button>
            <span aria-live="polite">{selectedIndex + 1} из {total}</span>
            <button type="button" disabled={selectedIndex === total - 1} onClick={() => chooseObject(filteredObjects[selectedIndex + 1])} aria-label="Следующий проект">Далее<CaretRight size={17}/></button>
          </div>}
          <div className="detail-title-wrap">
            <div className="project-direction"><CategoryBadge name={selected.category}/>{selected.category || EMPTY_CATEGORY_LABEL}</div>
            {(detail?.verification_status || selected.verification_status) === "demo" && <span className="demo-label">Демо-запись</span>}
            <span className={"detail-status " + statusTone(detail?.status || selected.status)}><StatusIcon status={statusTone(detail?.status || selected.status)}/>{detail?.status || selected.status}</span>
            <h2>{detail?.name || selected.name}</h2>
            <p><MapPin size={14} /> {[detail?.locality || selected.locality, detail?.district || selected.district].filter(Boolean).join(", ") || "ЕАО"}</p>
            {(detail?.coordinate_method || selected.coordinate_method) !== "demo" && (
              <div className={`detail-coordinate-note is-${detail?.coordinate_method || selected.coordinate_method || "unknown"}`}>{coordinateMethodLabel(detail?.coordinate_method || selected.coordinate_method)}</div>
            )}
          </div>
          {detailLoading && <BrandLoader label="Загружаем карточку"/>}
          {detailError && <p className="inline-error">{detailError}</p>}
          {photos.length > 0 && (
            <section className="photo-gallery" aria-label="Фото и видео объекта">
              <button className="photo-gallery-cover" type="button" onClick={() => setGalleryOpen(true)} aria-label={`Открыть ${photos[galleryIndex]?.type === "video" ? "видео" : "фото"}${currentPhotoStage ? `: ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : " на весь экран"}`}>
                {photos[galleryIndex]?.type === "video"
                  ? <video src={photos[galleryIndex]?.src} muted playsInline preload="metadata" poster={photos[galleryIndex]?.poster || undefined} aria-label={photos[galleryIndex]?.alt || `Видеоматериал объекта${currentPhotoStage ? `, ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : ""}`} />
                  : <img src={photos[galleryIndex]?.src} alt={photos[galleryIndex]?.alt || `${currentPhotoTitle || selected.name}${currentPhotoStage ? `, ${currentPhotoStage.label.toLocaleLowerCase("ru")}` : ""}`} loading="eager" fetchPriority="high" />}
                {currentPhotoStage && <span className={`photo-stage-label is-${currentPhotoStage.tone}`}>{currentPhotoStage.label}</span>}
                {photos.length > 1 && <span>{galleryIndex + 1} / {photos.length}</span>}
              </button>
              {(currentPhotoTitle || photos[galleryIndex]?.updated_at) && (
                <div className="photo-gallery-meta" aria-live="polite">
                  {currentPhotoTitle && <strong>{currentPhotoTitle}</strong>}
                  {photos[galleryIndex]?.updated_at && <small>{photos[galleryIndex].updated_at}</small>}
                </div>
              )}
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
                        {stage && <span className={`photo-thumb-stage is-${stage.tone}`}>{stage.tone === "after" ? "После" : stage.tone === "before" ? "До" : "В ходе"}</span>}
                      </button>
                    );
                  })}
                </div>
              )}
            </section>
          )}
          {!detailLoading && !detailError && detail && <ObjectDiscussion key={detail.db_id} project={detail} />}
          <div className="detail-metrics">
            <div><span>Готовность</span><strong>{formatProgress(detail?.progress ?? selected.progress)}</strong></div>
            <div><span>Год</span><strong>{detail?.year || selected.year || "—"}</strong></div>
          </div>
          <div className="detail-progress"><span style={{ width: progressWidth(detail?.progress ?? selected.progress) }} /></div>
          <div className="detail-field"><span>Этап</span><strong>{detail?.stage || selected.stage || "Информация уточняется"}</strong></div>
          {(detail?.verification_status || selected.verification_status) !== "demo" && (detail?.description || selected.description_preview) && (
            <p className="detail-description">{detail?.description || selected.description_preview}</p>
          )}
          {detail&&detail.db_id===selected.db_id&&<Suspense fallback={<BrandLoader label="Загружаем паспорт"/>}>
            <ProjectPassport item={detail} photos={photos} open={index=>{setGalleryIndex(index);setGalleryOpen(true)}}/>
          </Suspense>}
          {beforePhoto && afterPhoto && <PhotoComparison key={`${selected.db_id}-${beforePhoto.src}-${afterPhoto.src}`} before={beforePhoto} after={afterPhoto} />}
          {!detailLoading&&!detailError&&detail&&<button type="button" className="print-trigger" onClick={()=>setPrinting(true)}>Печать и QR-код</button>}
          <button className="report-object-button" type="button" onClick={() => setParticipationTab("report")}><ChatCircleDots size={15} /> Сообщить о проблеме</button>
          {detail?.verification_status && detail.verification_status !== "demo" && <div className={`object-source-state is-${detail.verification_status}`}>
            <strong>{detail.verification_status === "verified" ? "Источник подтверждён" : "Источник не подтверждён"}</strong>
            {detail.source_name && <span>{detail.source_name}{detail.source_date ? ` · ${detail.source_date}` : ""}</span>}
            {detail.source_url && <a href={detail.source_url} target="_blank" rel="noreferrer">Открыть источник <ArrowSquareOut size={13} /></a>}
          </div>}
          {!!detail?.passport?.inspections?.length && (
            <InspectionNews key={detail.db_id} visits={detail.passport.inspections} />
          )}
        </aside>
      )}

      {savedOpen&&<SavedProjects list={bookmarks} close={()=>setSavedOpen(false)} open={item=>{
        setSavedOpen(false);
        if(!filteredObjects.some(o=>o.db_id===item.db_id))clearFilters();
        setMapLayers(current=>({...current,mode:"points"}));
        chooseObject(item);
      }}/>}
      {printing&&detail&&<Suspense fallback={<BrandLoader label="Готовим печать"/>}><PrintProject item={detail} close={()=>setPrinting(false)}/></Suspense>}
      {galleryOpen && photos[galleryIndex] && <MediaViewer items={photos} index={galleryIndex} select={setGalleryIndex}
        title={selected?.name || currentPhotoTitle} stage={currentPhotoStage?.label} close={closeGallery}/>}
      {participationTab && <ParticipationHub initialObject={selected} initialTab={participationTab} onClose={closeParticipation} />}
      {loadState === "error" && !panelOpen && <button type="button" className="retry-map" onClick={load}>Нет данных · Повторить</button>}
    </main>
    </CategorySymbols.Provider>
  );
}

export default App;
