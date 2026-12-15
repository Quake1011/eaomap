import { EditorField, TeamAndSchedule } from "./EditorField";
import PassportEditor from "./PassportEditor";
import type {Passport,Version} from "./territory";
import { CategoryWorkspace, type CategoryUsage } from "./CategoryWorkspace";
import type { CategoryDesign } from "./categoryDesign";
import { ThemeSelect } from "./SiteTheme";
import { BrandLoader } from "./BrandLoader";
import MediaViewer from "./MediaViewer";
import AdminGuide from "./AdminGuide";
import useDialogFocus from "./useDialogFocus";
import { BookOpen, Eye, EyeSlash, List, Stack, Rows } from "@phosphor-icons/react";
import { resetTeamSession, adminFetch, useAdminActivity, useSessionGeneration } from "./adminClient";
import { AtlasMark } from "./AtlasMark";
import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowSquareOut,
  Buildings,
  BellSimple,
  CalendarBlank,
  ChartBar,
  ChatCircleDots,
  Check,
  ClockCounterClockwise,
  DownloadSimple,
  FloppyDisk,
  FolderOpen,
  Funnel,
  Flag,
  ListBullets,
  MapPin,
  MagnifyingGlass,
  Plus,
  SignOut,
  SpinnerGap,
  Trash,
  ThumbsUp,
  UploadSimple,
  Users,
  UsersThree,
  X,
} from "@phosphor-icons/react";
import type { MapObject, MapPhoto } from "./api";
import EngagementWorkspace from "./EngagementWorkspace";
import InspectionsWorkspace from "./InspectionsWorkspace";
import DepartmentWorkspace from "./DepartmentWorkspace";

type AdminRole = "admin" | "editor" | "monitor" | "volunteer" | "agency";
type AdminUser = { id: number; username: string; role: AdminRole; agency_name?: string };
type AdminAccount = AdminUser & { created_at: string; active_sessions: number };
type AdminNotification = { id: number; kind: string; title: string; body: string; entity_type: string; entity_id: number | null; created_at: string; read_at: string };
type AdminMeta = { categories: string[]; districts: string[]; statuses: string[] };
type AuditOptions = { admins: Pick<AdminUser,"id"|"username">[]; actions: string[]; entity_types: string[]; districts: string[]; categories: string[]; statuses: string[] };
type Pagination = { page: number; page_size: number; total_items: number; total_pages: number };
type AdminObject = MapObject & { modified_at?: string; description?: string; tags?: string[]; photos?: MapPhoto[] };
type ObjectEditor = Record<string, unknown> & { passport?:Passport; versions?:Version[]; db_id?: number | null; name: string; photos: MapPhoto[] };
type AuditRow = {
  id: number;
  created_at: string;
  username: string;
  action: string;
  entity_type: string;
  entity_label: string;
  district: string;
  category: string;
  status: string;
  details: unknown;
};
type ViewName = "overview" | "objects" | "categories" | "accounts" | "audit" | "engagement" | "inspections" | "department" | "editor";
const roleLabels: Record<AdminRole, string> = {
  admin: "Администратор",
  editor: "Редактор объектов",
  monitor: "Модератор обращений",
  volunteer: "Волонтёр",
  agency: "Представитель ведомства",
};
// Earlier demo images were served with a one-year immutable cache policy.
const previewSrc = (src = "") => src.startsWith("/api/demo-photo/") ? src.split("?")[0]+"?v=2" : src;
const permissions: Record<AdminRole, string> = {
  admin: "Полный доступ, включая удаление данных, управление сотрудниками и настройку категорий.",
  editor: "Создаёт и редактирует карточки, загружает медиа, импортирует и выгружает реестр.",
  monitor: "Модерирует обращения, отзывы и опросы, назначает проверки, работает с результатами и журналом.",
  agency: "Видит обращения своего ведомства и готовит ответы с вложениями.",
  volunteer: "Видит назначенные проверки и передаёт отчёты с материалами.",
};
const roleViews: Record<AdminRole, readonly ViewName[]> = {
  admin: ["overview", "objects", "categories", "accounts", "audit", "engagement", "inspections", "editor"],
  editor: ["overview", "objects", "editor"],
  monitor: ["overview", "audit", "engagement", "inspections"],
  volunteer: ["inspections"],
  agency: ["department"],
};
function roleDefaultView(role: AdminRole, editingId: number | null): ViewName {
  if (role === "volunteer") return "inspections";
  if (role === "agency") return "department";
  if (role === "monitor") return "engagement";
  if (role === "editor") return editingId === null ? "objects" : "editor";
  return editingId === null ? "overview" : "editor";
}
type AdminResponse = Record<string, any>;
type CsvImportPreview = {
  needs_mapping?: boolean;
  needs_photo_mapping?: boolean;
  needs_registry_mapping?: boolean;
  missing_fields?: string[];
  headers?: string[];
  photo_source_fields?: string[];
  unmapped_media_headers?: string[];
  registry_id_field?: string;
  unmapped_registry_headers?: string[];
  mapping?: Record<string, string>;
  suggested_mapping?: Record<string, string>;
  field_labels?: Record<string, string>;
  source_format?: string;
  sheet_name?: string;
  header_row?: number;
  total_rows?: number;
  created: number;
  updated: number;
  skipped: number;
  geocoded: number;
  verified: number;
  with_photos?: number;
  with_videos?: number;
  updated_by_registry_id?: number;
  created_without_registry_id?: number;
  preview: Array<{
    line: number;
    action: "create" | "update";
    name: string;
    locality: string;
    district: string;
    category: string;
    year: string;
    verification_status: string;
    has_coordinates: boolean;
    counted_coordinates: boolean;
    coordinate_method: string;
    photo_count: number;
    video_count: number;
  }>;
};

const EMPTY_PHOTO: MapPhoto = { src: "", type: "image", poster: "", alt: "", caption: "", updated_at: "", stage: "" };
const COUNTABLE_COORDINATE_METHODS = new Set(["address_geocode", "official_registry", "manual_checked"]);
const DEMO_PHOTO_SOURCE = /^https?:\/\/picsum\.photos\/seed\/([^/?#]+)\/1280\/860\/?$/i;

function hasImageAtStage(photos: MapPhoto[], acceptedStages: Set<string>): boolean {
  return photos.some((photo) => Boolean(photo.src?.trim())
    && photo.type !== "video"
    && acceptedStages.has((photo.stage || "").trim().toLocaleLowerCase("ru")));
}

function PhotoStageGuide({ photos }: { photos: MapPhoto[] }) {
  const hasBefore = hasImageAtStage(photos, new Set(["до", "до работ"]));
  const hasAfter = hasImageAtStage(photos, new Set(["после", "после работ"]));
  const ready = hasBefore && hasAfter;
  const stages = [
    { label: "До работ", complete: hasBefore },
    { label: "После работ", complete: hasAfter },
  ];

  return (
    <div className={`admin-photo-stage-guide${ready ? " is-ready" : ""}`} role="status">
      <div>
        <strong>{ready ? "Сравнение до и после готово" : "Как включить сравнение до и после"}</strong>
        <p>Добавьте по одному фото этапов «До работ» и «После работ». Видео останутся в общей галерее, но не участвуют в сравнении.</p>
      </div>
      <ul aria-label="Готовность фотографий для сравнения">
        {stages.map((stage) => <li className={stage.complete ? "is-complete" : ""} key={stage.label}>
          <span aria-hidden="true">{stage.complete ? <Check size={12} weight="bold" /> : "·"}</span>{stage.label}
        </li>)}
      </ul>
    </div>
  );
}

function objectReadiness(item: AdminObject) {
  const source = item.verification_status === "verified" && Boolean(item.source_name?.trim()) && Boolean(item.source_date?.trim());
  const coordinates = item.latitude !== null && item.longitude !== null
    && Number.isFinite(item.latitude) && Number.isFinite(item.longitude)
    && COUNTABLE_COORDINATE_METHODS.has(item.coordinate_method || "unknown");
  const photo = (item.photos || []).some((entry) => {
    const src = String(entry.src || "").trim();
    return (entry.type || "image") === "image" && Boolean(src)
      && !src.toLowerCase().startsWith("/api/demo-photo/") && !DEMO_PHOTO_SOURCE.test(src);
  });
  return {
    demo: item.verification_status === "demo" || item.coordinate_method === "demo",
    source,
    coordinates,
    photo,
  };
}

function initialObjectId(): number | null {
  const value = Number(new URLSearchParams(window.location.search).get("object") || 0);
  return Number.isInteger(value) && value > 0 ? value : null;
}

async function apiRequest<T extends AdminResponse>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await adminFetch(path, { ...init, headers, credentials: "same-origin" });
  const body = await response.text();
  let payload: AdminResponse = {};
  try { payload = body ? JSON.parse(body) as AdminResponse : {}; } catch { payload = {}; }
  if (!response.ok) {
    const error = new Error(String(payload.error || `server_error_${response.status}`)) as Error & { status?: number };
    error.status = response.status;
    throw error;
  }
  return payload as T;
}

function readableError(error: unknown): string {
  const message = error instanceof Error ? error.message : "unknown_error";
  const known: Record<string, string> = {
    csrf_invalid: "Сессия изменилась. Обновите страницу и повторите вход.",
    rate_limited: "Слишком много попыток. Подождите минуту и попробуйте снова.",
    invalid_credentials: "Логин или пароль не подошли.",
    unauthorized: "Сессия завершилась. Войдите снова.",
    forbidden: "Для этого действия у вашей учётной записи недостаточно прав.",
    not_found: "Запись уже недоступна.",
    confirmation_required: "Введите слово УДАЛИТЬ для подтверждения.",
    invalid_payload: "Проверьте заполнение формы.",
    invalid_username: "Логин должен содержать 3–32 латинских символа, цифры, точку, дефис или подчёркивание.",
    invalid_password: "Пароль должен содержать от 12 до 256 символов.",
    invalid_role: "Выберите доступную роль.",
    duplicate_username: "Такой логин уже используется.",
    last_admin_required: "В системе должен оставаться хотя бы один администратор.",
    cannot_change_own_role: "Нельзя изменить роль своей учётной записи.",
    cannot_delete_self: "Нельзя удалить учётную запись, под которой выполнен вход.",
    empty_update: "Укажите роль или новый пароль.",
    snapshot_regeneration_failed: "Не удалось пересобрать снимок карты. Проверьте доступность источников данных и повторите попытку.",
    file_required: "Выберите файл для загрузки.",
    invalid_media_type: "Формат не поддерживается. Выберите JPEG, PNG, WebP, MP4 или WebM.",
    invalid_media_file: "Содержимое файла не соответствует его формату.",
    media_too_large: "Файл больше 15 МБ. Выберите файл меньшего размера.",
  };
  return known[message] || message;
}

function blankEditor(meta: AdminMeta | null): ObjectEditor {
  return {
    db_id: null,
    name: "",
    category: meta?.categories[0] || "",
    district: meta?.districts[0] || "",
    locality: "",
    approximate_address: "",
    status: meta?.statuses[0] || "",
    year: String(new Date().getFullYear()),
    stage: "",
    description: "",
    responsible: "",
    customer: "",
    supervisor: "",
    contractor: "",
    progress: 0,
    start_date: "",
    deadline: "",
    updated_at: "",
    budget: "",
    risk: "",
    tags_text: "",
    latitude: "",
    longitude: "",
    coordinate_method: "unknown",
    source_name: "",
    source_url: "",
    source_date: "",
    verification_status: "unverified",
    photos: Array.from({ length: 4 }, () => ({ ...EMPTY_PHOTO })),
  };
}

function formatDate(value?: string): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function statusClass(value: string): string {
  const status = value.toLocaleLowerCase("ru");
  if (status.includes("приостанов") || status.includes("пауз")) return "is-paused";
  if (status.includes("заверш") || status.includes("готов") || status.includes("введён")) return "is-done";
  if (status.includes("работ") || status.includes("стро") || status.includes("приёмк") || status.includes("закупк")) return "is-active";
  return "is-planned";
}

const auditEntities: Record<string,string> = {
  session:"Сеанс", object:"Объект", map:"Карта", seed:"Демонстрационные данные", system:"Система",
  category:"Категория", review:"Отзыв", report:"Сообщение", control_report:"Обращение",
  poll:"Голосование", media:"Медиа", project_activity:"Результат проекта", admin_account:"Учётная запись",
  inspection:"Проверка", idea:"Идея",
};
const auditFields: Record<string,string> = {
  role:"Роль", password_reset:"Смена пароля", deleted:"Удалено", reason:"Причина", source:"Источник",
  previous_role:"Прежняя роль", status:"Статус", previous_status:"Прежний статус", category:"Категория",
  created:"Создано", updated:"Изменено", skipped:"Пропущено", total:"Всего", count:"Количество",
  name:"Название", old_name:"Прежнее название", new_name:"Новое название", filters:"Фильтры",
  district:"Район", agency_name:"Ведомство", file_size:"Размер в байтах", filename:"Имя файла",
  q:"Поиск", readiness:"Готовность", username:"Логин", comment:"Комментарий", vote:"Оценка",
};

function eventValue(value: unknown): string {
  if (value === true) return "Да";
  if (value === false) return "Нет";
  if (value === "invalid_credentials") return "Неверный логин или пароль";
  if (typeof value === "string" && Object.hasOwn(roleLabels,value)) return roleLabels[value as AdminRole];
  if (Array.isArray(value)) return value.map(eventValue).join(", ");
  if (value && typeof value === "object") return Object.entries(value)
    .filter(([,v]) => v !== "" && v != null).map(([k,v]) => (auditFields[k] || k)+" — "+eventValue(v)).join(" · ") || "Без фильтров";
  return value == null || value === "" ? "—" : String(value);
}

function AuditDetail({row,close}:{row:AuditRow;close:()=>void}) {
  const ref = useDialogFocus<HTMLDivElement>(true, close);
  const fields = row.details && typeof row.details === "object" ? Object.entries(row.details) : [];
  return <div className="manual-shade" onClick={event => { if (event.target === event.currentTarget) close(); }}>
    <div role="dialog" aria-modal="true" aria-label="Сведения о событии" ref={ref} className="team-manual">
      <header><div><h2>{actionTitle(row.action)}</h2><p>{formatDate(row.created_at)} · № {row.id}</p></div>
        <button type="button" aria-label="Закрыть сведения" onClick={close}><X size={20}/></button>
      </header>
      <dl className="manual-scroll event-fields">
        <div><dt>Пользователь</dt><dd>{row.username === "public" ? "Житель" : row.username}</dd></div>
        <div><dt>Тип записи</dt><dd>{auditEntities[row.entity_type] || row.entity_type}</dd></div>
        {row.entity_label && <div><dt>Запись</dt><dd>{row.entity_label}</dd></div>}
        {row.district && <div><dt>Район</dt><dd>{row.district}</dd></div>}
        {fields.map(([name,value]) => <div key={name}><dt>{auditFields[name] || name.replaceAll("_"," ")}</dt><dd>{eventValue(value)}</dd></div>)}
      </dl>
    </div>
  </div>;
}

function actionTitle(action: string): string {
  const labels: Record<string, string> = {
    login_success: "Вход в панель", login_failed: "Неудачный вход", logout: "Выход",
    object_create: "Создание объекта", object_update: "Изменение объекта", object_delete: "Удаление объекта",
    category_create: "Создание категории", category_rename: "Переименование категории", category_style: "Оформление категории", category_delete: "Удаление категории",
    map_regenerate: "Обновление карты", demo_reseed: "Обновление демоданных", public_feedback_vote: "Быстрая оценка жителя", public_review_moderated: "Проверка отзыва", public_report_updated: "Обработка сообщения", poll_create: "Создание голосования", poll_status_change: "Изменение голосования", project_activity_create: "Добавление результата проекта", project_activity_review: "Проверка результата проекта", media_upload: "Загрузка медиа", objects_csv_import: "Импорт CSV", objects_csv_export: "Экспорт CSV",
    admin_sessions_revoked: "Завершение сеансов", admin_account_create: "Создание учётной записи", admin_account_update: "Изменение учётной записи", admin_account_delete: "Удаление учётной записи",
  };
  return labels[action] || action.replaceAll("_", " ");
}

function AdminApp() {
  const generation = useSessionGeneration();
  return <Workspace key={generation}/>;
}

function Workspace() {
  const initialEditingId = initialObjectId();
  const [sessionReady, setSessionReady] = useState(false);
  const [user, setUser] = useState<AdminUser | null>(null);
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [view, setView] = useState<ViewName>(initialEditingId === null ? "overview" : "editor");
  const [meta, setMeta] = useState<AdminMeta | null>(null);
  const [pageError, setPageError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [regenerationBusy, setRegenerationBusy] = useState(false);
  const [monitoring, setMonitoring] = useState<AdminResponse | null>(null);
  const [objects, setObjects] = useState<AdminObject[]>([]);
  const [objectsPagination, setObjectsPagination] = useState<Pagination | null>(null);
  const [objectsLoading, setObjectsLoading] = useState(false);
  const [objectsError, setObjectsError] = useState("");
  const [objectStats, setObjectStats] = useState<AdminResponse | null>(null);
  const [objectQuery, setObjectQuery] = useState("");
  const [objectDistrict, setObjectDistrict] = useState("");
  const [objectCategory, setObjectCategory] = useState("");
  const [objectStatus, setObjectStatus] = useState("");
  const [objectReadinessFilter, setObjectReadinessFilter] = useState("");
  const [objectPage, setObjectPage] = useState(1);
  const [objectRefresh, setObjectRefresh] = useState(0);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [csvPreview, setCsvPreview] = useState<CsvImportPreview | null>(null);
  const [importMapping, setImportMapping] = useState<CsvImportPreview | null>(null);
  const [importFieldMapping, setImportFieldMapping] = useState<Record<string, string>>({});
  const [editingId, setEditingId] = useState<number | null>(initialEditingId);
  const [editor, setEditor] = useState<ObjectEditor | null>(null);
  const [editorBaseline, setEditorBaseline] = useState<ObjectEditor | null>(null);
  const [editorQueue, setEditorQueue] = useState<{ ids: number[]; index: number } | null>(null);
  const [editorBusy, setEditorBusy] = useState(false);
  const [mediaBusy, setMediaBusy] = useState<number | null>(null);
  const [editorError, setEditorError] = useState("");
  const [locationResults, setLocationResults] = useState<AdminResponse[]>([]);
  const [locationBusy, setLocationBusy] = useState(false);
  const [categories, setCategories] = useState<CategoryUsage[]>([]);
  const [categoryToDelete, setCategoryToDelete] = useState("");
  const [deleteConfirmation, setDeleteConfirmation] = useState("");
  const [auditRows, setAuditRows] = useState<AuditRow[]>([]);
  const [auditPagination, setAuditPagination] = useState<Pagination | null>(null);
  const [auditDetail, setAuditDetail] = useState<AuditRow | null>(null);
  const [auditOptions, setAuditOptions] = useState<AuditOptions>({ admins: [], actions: [], entity_types: [], districts: [], categories: [], statuses: [] });
  const [auditFilters, setAuditFilters] = useState({ q: "", username: "", action: "", entity_type: "", district: "", category: "", status: "", since: "", until: "" });
  const [auditPage, setAuditPage] = useState(1);
  const [accounts, setAccounts] = useState<AdminAccount[]>([]);
  const [accountsBusy, setAccountsBusy] = useState(false);
  const [accountSavingId, setAccountSavingId] = useState<number | null>(null);
  const [accountRoleDrafts, setAccountRoleDrafts] = useState<Record<number, AdminRole>>({});
  const [accountPasswordDrafts, setAccountPasswordDrafts] = useState<Record<number, string>>({});
  const [newAccountUsername, setNewAccountUsername] = useState("");
  const [newAccountPassword, setNewAccountPassword] = useState("");
  const [accountQuery, setAccountQuery] = useState("");
  const [newAccountRole, setNewAccountRole] = useState<AdminRole>("editor");
  const [newAccountAgency, setNewAccountAgency] = useState("");
  const [accountAgencyDrafts, setAccountAgencyDrafts] = useState<Record<number, string>>({});
  const [notificationRows, setNotificationRows] = useState<AdminNotification[]>([]);
  const [notificationUnread, setNotificationUnread] = useState(0);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notificationsLoading, setNotificationsLoading] = useState(false);

  const [guide, setGuide] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [pageSize, setPageSize] = useState(30);
  const [dense, setDense] = useState(false);
  const [mediaIndex, setMediaIndex] = useState<number | null>(null);
  const mediaItems = editor?.photos.filter(item => item.src?.trim()) || [];
  const activity = useAdminActivity(Boolean(user));
  const drawerRef = useDialogFocus<HTMLElement>(drawer, () => setDrawer(false));
  const confirmRef = useDialogFocus<HTMLElement>(Boolean(categoryToDelete), () => setCategoryToDelete(""));
  useEffect(() => {
    const wide = matchMedia("(min-width: 961px)");
    const reset = () => { if (wide.matches) setDrawer(false); };
    wide.addEventListener("change",reset);
    return () => wide.removeEventListener("change",reset);
  }, []);
  useEffect(() => {
    if (!notificationsOpen) return;
    const dismiss = (event: PointerEvent) => {
      if (!(event.target as Element)?.closest(".admin-notification-control")) setNotificationsOpen(false);
    };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setNotificationsOpen(false); };
    document.addEventListener("pointerdown",dismiss);
    document.addEventListener("keydown",escape);
    return () => {document.removeEventListener("pointerdown",dismiss);document.removeEventListener("keydown",escape);};
  }, [notificationsOpen]);
  useEffect(() => {
    setMediaIndex(null);
    window.scrollTo({top:0});
    document.querySelector(".admin-page-content")?.scrollTo({top:0});
  }, [view,editingId]);

  const editorDirty = Boolean(editor && editorBaseline && JSON.stringify(editor) !== JSON.stringify(editorBaseline));
  const requestView = (nextView: ViewName) => {
    if (!user || !roleViews[user.role].includes(nextView)) return false;
    if (view === "editor" && nextView !== view) {
      if (editorBusy || mediaBusy !== null || locationBusy) {
        setEditorError("Дождитесь завершения текущей операции перед переходом.");
        return false;
      }
      if (editorDirty && !window.confirm("Есть несохранённые изменения. Покинуть редактор и потерять их?")) return false;
      setEditor(null);
      setEditorBaseline(null);
      setEditorQueue(null);
      setEditingId(null);
      setLocationResults([]);
    }
    setDrawer(false);
    setNotificationsOpen(false);
    if (view === "accounts" && nextView !== "accounts") {
      setAccountPasswordDrafts({});
      setNewAccountPassword("");
      setAccountQuery("");
    }
    setView(nextView);
    return true;
  };

  useEffect(() => {
    document.title = "Администрирование · Карта проектов ЕАО";
    document.documentElement.classList.add("admin-document");
    document.body.classList.add("admin-view");
    const controller = new AbortController();
    apiRequest<{ admin: AdminUser | null }>("/api/admin/session", { signal:controller.signal })
      .then((result) => {
        if (!result.admin) return;
        setUser(result.admin);
        setView(roleDefaultView(result.admin.role, initialEditingId));
      })
      .catch((error) => {
        if (!controller.signal.aborted && (error as Error & { status?: number }).status !== 401) setPageError(readableError(error));
      })
      .finally(() => {if (!controller.signal.aborted) setSessionReady(true);});
    return () => {
      controller.abort();
      document.documentElement.classList.remove("admin-document");
      document.body.classList.remove("admin-view");
    };
  }, []);

  useEffect(() => {
    if (!user || roleViews[user.role]?.includes(view)) return;
    setEditor(null);
    setView(roleDefaultView(user.role, null));
  }, [user, view]);

  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    apiRequest<AdminResponse>("/api/admin/meta", { signal: controller.signal })
      .then((result) => setMeta({ categories: result.categories || [], districts: result.districts || [], statuses: result.statuses || [] }))
      .catch((error) => { if ((error as Error).name !== "AbortError") setPageError(readableError(error)); });
    if (["admin", "editor", "monitor"].includes(user.role)) {
      apiRequest<AdminResponse>("/api/admin/monitoring", { signal: controller.signal })
        .then((result) => setMonitoring(result.monitoring))
        .catch((error) => { if ((error as Error).name !== "AbortError") setPageError(readableError(error)); });
    } else {
      setMonitoring(null);
    }
    return () => controller.abort();
  }, [user]);

  useEffect(() => {
    if (!user) {
      setNotificationRows([]);
      setNotificationUnread(0);
      return;
    }
    let active = true;
    const load = () => {
      setNotificationsLoading(true);
      apiRequest<{ rows: AdminNotification[]; unread_count: number }>("/api/admin/notifications")
        .then((result) => {
          if (!active) return;
          setNotificationRows(result.rows || []);
          setNotificationUnread(Number(result.unread_count || 0));
        })
        .catch(() => undefined)
        .finally(() => { if (active) setNotificationsLoading(false); });
    };
    load();
    const timer = window.setInterval(() => { if (!document.hidden) load(); }, 60_000);
    window.addEventListener("focus", load);
    window.addEventListener("eao-notifications-updated", load);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", load);
      window.removeEventListener("eao-notifications-updated", load);
    };
  }, [user]);

  useEffect(() => {
    if (!user || view !== "objects") return;
    const controller = new AbortController();
    setObjectsLoading(true);
    setObjectsError("");
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams({ page: String(objectPage), page_size: String(pageSize) });
      if (objectQuery.trim()) params.set("q", objectQuery.trim());
      if (objectDistrict) params.set("district", objectDistrict);
      if (objectCategory) params.set("category", objectCategory);
      if (objectStatus) params.set("status", objectStatus);
      if (objectReadinessFilter) params.set("readiness", objectReadinessFilter);
      apiRequest<AdminResponse>(`/api/admin/objects?${params}`, { signal: controller.signal })
        .then((result) => {
          setObjects(result.objects || []);
          setObjectsPagination(result.pagination || null);
          setObjectStats(result.stats || null);
          if (result.options) setMeta((current) => ({ ...current, ...result.options } as AdminMeta));
        })
        .catch((error) => { if ((error as Error).name !== "AbortError") setObjectsError(readableError(error)); })
        .finally(() => { if (!controller.signal.aborted) setObjectsLoading(false); });
    }, objectQuery ? 220 : 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [user, view, objectQuery, objectDistrict, objectCategory, objectStatus, objectReadinessFilter, objectPage, objectRefresh, pageSize]);

  useEffect(() => {
    if (!user || (view !== "categories" && view !== "editor")) return;
    apiRequest<{ categories: CategoryUsage[] }>("/api/admin/categories")
      .then((result) => setCategories(result.categories || []))
      .catch((error) => setPageError(readableError(error)));
  }, [user, view]);

  useEffect(() => {
    if (!user || user.role !== "admin" || view !== "accounts") return;
    const controller = new AbortController();
    setAccountsBusy(true);
    apiRequest<{ accounts: AdminAccount[] }>("/api/admin/accounts", { signal: controller.signal })
      .then((result) => {
        const rows = result.accounts || [];
        setAccounts(rows);
        setAccountRoleDrafts(Object.fromEntries(rows.map((account) => [account.id, account.role])));
        setAccountAgencyDrafts(Object.fromEntries(rows.map((account) => [account.id, account.agency_name || ""])));
      })
      .catch((error) => { if ((error as Error).name !== "AbortError") setPageError(readableError(error)); })
      .finally(() => { if (!controller.signal.aborted) setAccountsBusy(false); });
    return () => controller.abort();
  }, [user, view]);

  useEffect(() => {
    if (!user || view !== "audit") return;
    const controller = new AbortController();
    const params = new URLSearchParams({ page: String(auditPage), page_size: "50" });
    Object.entries(auditFilters).forEach(([key, value]) => { if (value) params.set(key, value); });
    apiRequest<AdminResponse>(`/api/admin/audit?${params}`, { signal: controller.signal })
      .then((result) => {
        setAuditRows(result.rows || []);
        setAuditPagination(result.pagination || null);
        if (result.options) setAuditOptions({
          admins: result.options.admins || [],
          actions: result.options.actions || [],
          entity_types: result.options.entity_types || [],
          districts: result.options.districts || [],
          categories: result.options.categories || [],
          statuses: result.options.statuses || [],
        });
        if (result.options) setMeta((current) => ({ ...current, categories: current?.categories || result.options.categories || [], districts: current?.districts || result.options.districts || [], statuses: current?.statuses || result.options.statuses || [] } as AdminMeta));
      })
      .catch((error) => { if ((error as Error).name !== "AbortError") setPageError(readableError(error)); });
    return () => controller.abort();
  }, [user, view, auditFilters, auditPage]);

  useEffect(() => {
    if (!user || view !== "editor") return;
    setEditorError("");
    setLocationResults([]);
    if (editingId === null) {
      const next = blankEditor(meta);
      setEditor(next);
      setEditorBaseline(next);
      return;
    }
    const controller = new AbortController();
    setEditor(null);
    setEditorBaseline(null);
    apiRequest<AdminResponse>(`/api/admin/objects/${editingId}`, { signal: controller.signal })
      .then((result) => {
        const next = result.object as ObjectEditor;
        setEditor(next);
        setEditorBaseline(next);
      })
      .catch((error) => { if ((error as Error).name !== "AbortError") setEditorError(readableError(error)); });
    return () => controller.abort();
  }, [user, view, editingId]);

  useEffect(() => {
    if (view !== "editor" || !editorDirty) return;
    const protectUnsavedChanges = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", protectUnsavedChanges);
    return () => window.removeEventListener("beforeunload", protectUnsavedChanges);
  }, [editorDirty, view]);

  const categoryTotal = useMemo(() => {
    const values = objectStats?.by_category as Record<string, number> | undefined;
    return Math.max(1, ...Object.values(values || {}));
  }, [objectStats]);

  const loginSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (loginBusy) return;
    setLoginBusy(true);
    setPageError("");
    try {
      const result = await apiRequest<{ admin: AdminUser }>("/api/admin/login", { method: "POST", body: JSON.stringify({ username: login, password }) });
      setUser(result.admin);
      setPassword("");
      setView(roleDefaultView(result.admin.role, editingId));
    } catch (error) {
      setPageError(readableError(error));
    } finally {
      setPasswordVisible(false);
      setLoginBusy(false);
    }
  };

  const logout = async () => {
    if (!requestView(roleDefaultView(user?.role || "admin", null))) return;
    try { await apiRequest("/api/admin/logout", { method: "POST", body: "{}" }); }
    catch (error) { setPageError(readableError(error)); }

  };

  const openNewObject = () => {
    const next = blankEditor(meta);
    setEditingId(null);
    setEditor(next);
    setEditorBaseline(next);
    setEditorQueue(null);
    setEditorError("");
    setView("editor");
  };
  const openObject = (id: number) => {
    const ids = objects.map((item) => item.db_id);
    const index = ids.indexOf(id);
    setEditingId(id);
    setEditor(null);
    setEditorBaseline(null);
    setEditorQueue(ids.length > 1 && index >= 0 ? { ids, index } : null);
    setEditorError("");
    setView("editor");
  };

  const saveObject = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!editor) return;
    const submitEvent = event.nativeEvent as SubmitEvent;
    const saveAndNext = submitEvent.submitter instanceof HTMLButtonElement && submitEvent.submitter.dataset.saveMode === "next";
    setEditorBusy(true);
    setEditorError("");
    try {
      const route = editingId === null ? "/api/admin/objects" : `/api/admin/objects/${editingId}`;
      const result = await apiRequest<AdminResponse>(route, { method: editingId === null ? "POST" : "PUT", body: JSON.stringify({...editor,versions:undefined,revision:editor.versions?.[0]?.id||0,passport:editor.passport||{}}) });
      if (result.object?.db_id) setNotice(editingId === null ? "Объект добавлен" : "Изменения сохранены");
      setEditorBaseline(editor);
      const nextId = saveAndNext && editorQueue && editorQueue.index < editorQueue.ids.length - 1
        ? editorQueue.ids[editorQueue.index + 1]
        : null;
      if (nextId) {
        setEditorQueue((current) => current ? { ...current, index: current.index + 1 } : current);
        setEditingId(nextId);
        setEditor(null);
        setEditorBaseline(null);
        setLocationResults([]);
        setNotice("Объект сохранён. Открыта следующая карточка.");
        return;
      }
      setEditorQueue(null);
      setView("objects");
    } catch (error) {
      setEditorError(readableError(error));
      requestAnimationFrame(()=>document.querySelector(".admin-alert.is-error")?.scrollIntoView({block:"center"}));
    } finally {
      setEditorBusy(false);
    }
  };

  const deleteObject = async () => {
    if (editingId === null) return;
    setEditorBusy(true);
    try {
      await apiRequest(`/api/admin/objects/${editingId}`, { method: "DELETE", body: JSON.stringify({ confirmation: deleteConfirmation }) });
      setDeleteConfirmation("");
      setCategoryToDelete("");
      setNotice("Объект удалён");
      setEditor(null);
      setEditorBaseline(null);
      setEditorQueue(null);
      setView("objects");
    } catch (error) {
      setEditorError(readableError(error));
    } finally {
      setEditorBusy(false);
    }
  };

  const previewCsv = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("file");
    if (!(file instanceof File) || !file.name) { setPageError("Выберите файл Excel (.xlsx) или CSV."); return; }
    setCsvFile(file);
    setBusy(true); setPageError("");
    try {
      const payload = new FormData();
      payload.set("file", file);
      payload.set("preview", "1");
      const result = await apiRequest<CsvImportPreview>("/api/admin/objects/import", { method: "POST", body: payload });
      if (result.needs_mapping) {
        setImportMapping(result);
        setImportFieldMapping(result.mapping || result.suggested_mapping || {});
        setCsvPreview(null);
      } else {
        setCsvPreview(result);
        setImportMapping(null);
        setImportFieldMapping({});
      }
      setNotice("");
    } catch (error) { setPageError(readableError(error)); }
    finally { setBusy(false); }
  };

  const previewMappedImport = async () => {
    if (!csvFile) return;
    setBusy(true); setPageError("");
    try {
      const payload = new FormData();
      payload.set("file", csvFile);
      payload.set("preview", "1");
      const reviewedMapping = { ...importFieldMapping };
      for (const field of importMapping?.photo_source_fields || []) {
        if (!(field in reviewedMapping)) reviewedMapping[field] = "";
      }
      if (importMapping?.registry_id_field && !(importMapping.registry_id_field in reviewedMapping)) {
        reviewedMapping[importMapping.registry_id_field] = "";
      }
      payload.set("field_mapping", JSON.stringify(reviewedMapping));
      setImportFieldMapping(reviewedMapping);
      const result = await apiRequest<CsvImportPreview>("/api/admin/objects/import", { method: "POST", body: payload });
      if (result.needs_mapping) {
        setImportMapping(result);
        setImportFieldMapping(result.mapping || importFieldMapping);
      } else {
        setCsvPreview(result);
        setImportMapping(null);
      }
    } catch (error) { setPageError(readableError(error)); }
    finally { setBusy(false); }
  };

  const confirmCsvImport = async () => {
    if (!csvFile) return;
    setBusy(true); setPageError("");
    try {
      const payload = new FormData();
      payload.set("file", csvFile);
      if (Object.keys(importFieldMapping).length) payload.set("field_mapping", JSON.stringify(importFieldMapping));
      const result = await apiRequest<CsvImportPreview>("/api/admin/objects/import", { method: "POST", body: payload });
      setNotice(`Импорт завершён: добавлено ${result.created}, обновлено ${result.updated}, пустых строк пропущено ${result.skipped}`);
      setCsvPreview(null); setImportMapping(null); setImportFieldMapping({}); setCsvFile(null); setObjectPage(1); setObjectRefresh((value) => value + 1);
      const input = document.querySelector<HTMLInputElement>(".admin-import-card input[type=file]");
      if (input) input.value = "";
    } catch (error) { setPageError(readableError(error)); }
    finally { setBusy(false); }
  };

  const exportQuery = new URLSearchParams();
  if (objectQuery) exportQuery.set("q", objectQuery);
  if (objectDistrict) exportQuery.set("district", objectDistrict);
  if (objectCategory) exportQuery.set("category", objectCategory);
  if (objectStatus) exportQuery.set("status", objectStatus);
  if (objectReadinessFilter) exportQuery.set("readiness", objectReadinessFilter);
  const exportHref = "/admin/objects/export.csv" + (exportQuery.size ? `?${exportQuery}` : "");

  const saveCategory = async (design: CategoryDesign, current?: string) => {
    const result = await apiRequest<{ categories: CategoryUsage[]; created?: boolean }>("/api/admin/categories", {
      method: current ? "PUT" : "POST", body: JSON.stringify({ ...design, current_name: current }),
    }).catch(error => { throw new Error(readableError(error)); });
    applyCategoryRows(result.categories);
    if (result.created === false) throw new Error("Такая категория уже есть.");
    if (current && objectCategory === current) setObjectCategory(design.name);
    setNotice(current ? "Категория обновлена" : "Категория добавлена");
  };

  const removeCategory = async () => {
    if (!categoryToDelete) return;
    setBusy(true); setPageError("");
    try {
      const result = await apiRequest<{ categories: CategoryUsage[] }>("/api/admin/categories", { method: "DELETE", body: JSON.stringify({ name: categoryToDelete.slice(9), confirmation: deleteConfirmation }) });
      applyCategoryRows(result.categories || []); setCategoryToDelete(""); setDeleteConfirmation(""); setNotice("Категория удалена");
    } catch (error) { setPageError(readableError(error)); }
    finally { setBusy(false); }
  };

  const refreshAccounts = async () => {
    const result = await apiRequest<{ accounts: AdminAccount[] }>("/api/admin/accounts");
    const rows = result.accounts || [];
    setAccounts(rows);
    setAccountRoleDrafts(Object.fromEntries(rows.map((account) => [account.id, account.role])));
    setAccountAgencyDrafts(Object.fromEntries(rows.map((account) => [account.id, account.agency_name || ""])));
  };

  const createAccount = async (event: FormEvent) => {
    event.preventDefault();
    setPageError("");
    setAccountsBusy(true);
    try {
      await apiRequest("/api/admin/accounts", {
        method: "POST",
        body: JSON.stringify({
          username: newAccountUsername,
          password: newAccountPassword,
          role: newAccountRole,
          ...(newAccountRole === "agency" ? { agency_name: newAccountAgency } : {}),
        }),
      });
      setNewAccountUsername("");
      setNewAccountPassword("");
      setNewAccountRole("editor");
      setNewAccountAgency("");
      await refreshAccounts();
      setNotice("Учётная запись создана");
    } catch (error) {
      setPageError(readableError(error));
    } finally {
      setAccountsBusy(false);
    }
  };

  const saveAccount = async (account: AdminAccount) => {
    const role = accountRoleDrafts[account.id] ?? account.role;
    const password = accountPasswordDrafts[account.id] || "";
    const agencyName = accountAgencyDrafts[account.id] ?? account.agency_name ?? "";
    const body: { role?: AdminRole; password?: string; agency_name?: string } = {};
    if (role !== account.role) body.role = role;
    if (password) body.password = password;
    if (role === "agency" && agencyName.trim() !== (account.agency_name || "")) body.agency_name = agencyName.trim();
    if (!Object.keys(body).length) return;
    if (!window.confirm(`Сохранить изменения для «${account.username}»? Все сеансы этой учётной записи завершатся.`)) return;
    setPageError("");
    setAccountSavingId(account.id);
    try {
      await apiRequest(`/api/admin/accounts/${account.id}`, { method: "PATCH", body: JSON.stringify(body) });
      if (account.id === user?.id && password) { resetTeamSession(); return; }
      setAccountPasswordDrafts((current) => ({ ...current, [account.id]: "" }));
      await refreshAccounts();
      setNotice(`Изменения для ${account.username} сохранены`);
    } catch (error) {
      setPageError(readableError(error));
    } finally {
      setAccountSavingId(null);
    }
  };

  const revokeSessions = async (account: AdminAccount) => {
    if (!window.confirm(`Завершить все сеансы «${account.username}»? Несохранённые изменения могут быть потеряны. Сотрудник сможет войти снова с текущим паролем.`)) return;
    setAccountSavingId(account.id);
    setPageError("");
    try {
      await apiRequest(`/api/admin/accounts/${account.id}/revoke`, { method: "POST" });
      if (account.id === user?.id) { resetTeamSession(); return; }
      setAccounts(rows => rows.map(row => row.id === account.id ? {...row, active_sessions:0} : row));
      setNotice(`Сеансы сотрудника ${account.username} завершены`);
    } catch (error) {
      setPageError(readableError(error));
    } finally {
      setAccountSavingId(null);
    }
  };

  const removeAccount = async (account: AdminAccount) => {
    if (account.id === user?.id || !window.confirm(`Удалить учётную запись «${account.username}»? Доступ будет закрыт сразу.`)) return;
    setPageError("");
    setAccountSavingId(account.id);
    try {
      await apiRequest(`/api/admin/accounts/${account.id}`, { method: "DELETE", body: "{}" });
      await refreshAccounts();
      setNotice(`Учётная запись ${account.username} удалена`);
    } catch (error) {
      setPageError(readableError(error));
    } finally {
      setAccountSavingId(null);
    }
  };

  const refreshMonitoring = async () => {
    setBusy(true);
    try {
      const result = await apiRequest<AdminResponse>("/api/admin/monitoring");
      setMonitoring(result.monitoring);
    } catch (error) { setPageError(readableError(error)); }
    finally { setBusy(false); }
  };

  const regenerateSnapshot = async () => {
    if (!window.confirm("Пересобрать SVG-снимок карты из текущих данных? Операция может занять несколько минут.")) return;
    setRegenerationBusy(true);
    setPageError("");
    try {
      await apiRequest("/api/admin/regenerate", { method: "POST", body: "{}" });
      setNotice("Снимок карты обновлён");
    } catch (error) {
      setPageError(readableError(error));
    } finally {
      setRegenerationBusy(false);
    }
  };

  const updateEditor = (key: string, value: unknown) => setEditor((current) => {
    if (!current) return current;
    const next = { ...current, [key]: value };
    if (["latitude", "longitude", "district", "locality", "approximate_address"].includes(key)) next.coordinate_method = "unknown";
    return next;
  });
  const applyCategoryRows = (rows: CategoryUsage[]) => {
    setCategories(rows);
    setMeta((current) => current ? { ...current, categories: rows.map((row) => row.name) } : current);
  };
  const updatePhoto = (index: number, key: keyof MapPhoto, value: string) => {
    setEditor((current) => {
      if (!current) return current;
      const next = [...(current.photos || [])];
      next[index] = { ...(next[index] || EMPTY_PHOTO), [key]: value };
      return { ...current, photos: next };
    });
  };

  const clearPhoto = (index: number) => {
    setEditor((current) => {
      if (!current) return current;
      const next = [...(current.photos || [])];
      next[index] = { ...EMPTY_PHOTO };
      return { ...current, photos: next };
    });
  };

  const uploadMedia = async (index: number, file?: File) => {
    if (!file) return;
    setMediaBusy(index);
    setEditorError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const result = await apiRequest<{ media: MapPhoto }>("/api/admin/media", { method: "POST", body: form });
      updatePhoto(index, "src", String(result.media.src || ""));
      updatePhoto(index, "type", result.media.type === "video" ? "video" : "image");
      updatePhoto(index, "poster", String(result.media.poster || ""));
      setNotice("Файл загружен. Сохраните карточку объекта, чтобы добавить его в галерею.");
    } catch (error) {
      setEditorError(readableError(error));
    } finally {
      setMediaBusy(null);
    }
  };

  const searchLocation = async (approximate = false) => {
    if (!editor) return;
    setLocationBusy(true); setEditorError(""); setLocationResults([]);
    try {
      const body = { district: String(editor.district || ""), locality: String(editor.locality || ""), approximate_address: String(editor.approximate_address || ""), name: String(editor.name || ""), category: String(editor.category || "") };
      if (approximate) {
        const result = await apiRequest<AdminResponse>("/api/admin/object-location/approximate", { method: "POST", body: JSON.stringify(body) });
        updateEditor("latitude", result.latitude); updateEditor("longitude", result.longitude); updateEditor("coordinate_method", "approximate");
        setNotice(String(result.hint || "Координаты рассчитаны приблизительно."));
      } else {
        const result = await apiRequest<AdminResponse>("/api/admin/object-location/search", { method: "POST", body: JSON.stringify(body) });
        setLocationResults(result.results || []);
        if (!result.results?.length) setEditorError("Адрес не найден. Уточните населённый пункт или ориентир.");
      }
    } catch (error) { setEditorError(readableError(error)); }
    finally { setLocationBusy(false); }
  };

  const selectLocation = (result: AdminResponse) => {
    if (result.display_name && !editor?.approximate_address) updateEditor("approximate_address", result.display_name);
    updateEditor("latitude", result.latitude);
    updateEditor("longitude", result.longitude);
    updateEditor("coordinate_method", "address_geocode");
    setNotice("Точка выбрана по адресу. Сохраните объект, чтобы применить изменения.");
    setLocationResults([]);
  };

  const refreshNotifications = async () => {
    setNotificationsLoading(true);
    try {
      const result = await apiRequest<{ rows: AdminNotification[]; unread_count: number }>("/api/admin/notifications");
      setNotificationRows(result.rows || []);
      setNotificationUnread(Number(result.unread_count || 0));
    } catch {
      setPageError("Не удалось обновить уведомления.");
    } finally {
      setNotificationsLoading(false);
    }
  };

  const markAllNotificationsRead = async () => {
    try {
      await apiRequest("/api/admin/notifications/read", { method: "POST", body: "{}" });
      const now = new Date().toISOString();
      setNotificationRows((current) => current.map((item) => ({ ...item, read_at: item.read_at || now })));
      setNotificationUnread(0);
    } catch {
      setPageError("Не удалось отметить уведомления прочитанными.");
    }
  };

  const openNotification = async (item: AdminNotification) => {
    if (!item.read_at) {
      try {
        await apiRequest("/api/admin/notifications/read", { method: "POST", body: JSON.stringify({ ids: [item.id] }) });
        setNotificationRows((current) => current.map((row) => row.id === item.id ? { ...row, read_at: new Date().toISOString() } : row));
        setNotificationUnread((count) => Math.max(0, count - 1));
      } catch { /* Keep the notification available if marking it fails. */ }
    }
    setNotificationsOpen(false);
    if (item.entity_type === "control_report") requestView(user?.role === "agency" ? "department" : "engagement");
    else if (item.entity_type === "inspection") requestView("inspections");
  };

  const navItems: Array<{ key: ViewName; label: string; icon: typeof ChartBar; roles: readonly AdminRole[] }> = [
    { key: "overview", label: "Обзор", icon: ChartBar, roles: ["admin", "editor", "monitor"] },
    { key: "objects", label: "Объекты", icon: Buildings, roles: ["admin", "editor"] },
    { key: "engagement", label: "Участие жителей", icon: ChatCircleDots, roles: ["admin", "monitor"] },
    { key: "department", label: "Обращения ведомства", icon: Buildings, roles: ["agency"] },
    { key: "inspections", label: "Общественные проверки", icon: Flag, roles: ["admin", "monitor", "volunteer"] },
    { key: "categories", label: "Категории", icon: FolderOpen, roles: ["admin"] },
    { key: "accounts", label: "Доступы команды", icon: UsersThree, roles: ["admin"] },
    { key: "audit", label: "Журнал действий", icon: ClockCounterClockwise, roles: ["admin", "monitor"] },
  ];

  if (!sessionReady) return <BrandLoader full label="Проверяем доступ"/>;
  if (!user) return (
    <main className="admin-login-page">
      <section className="admin-login-card">
        <a className="admin-brand" href="/"><AtlasMark/><strong>Карта проектов ЕАО</strong></a>
        <h1>Вход для команды</h1>
        <p>Используйте учётную запись, которую вам выдал администратор карты.</p>
        {pageError && <div className="admin-alert is-error" role="alert">{pageError}</div>}
        <form onSubmit={loginSubmit} className="admin-login-form">
          <label>Логин<input name="username" maxLength={128} value={login} onChange={(event) => setLogin(event.target.value)} autoComplete="username" required /></label>
          <div className="access-password"><label htmlFor="access-pass">Пароль</label><input id="access-pass" name="password" maxLength={256} type={passwordVisible ? "text" : "password"} value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required />
            <button type="button" aria-label={passwordVisible ? "Скрыть пароль" : "Показать пароль"} onClick={() => setPasswordVisible(!passwordVisible)}>{passwordVisible ? <EyeSlash size={21}/> : <Eye size={21}/>}</button>
          </div>
          <button className="admin-primary-button" type="submit" disabled={loginBusy}>{loginBusy ? <SpinnerGap className="spin" size={17} /> : null}Войти</button>
        </form>
        <details><summary>Не получается войти?</summary><p>Проверьте раскладку, Caps Lock и разрешение файлов cookie. После серии ошибок подождите минуту. Если пароль потерян, попросите администратора назначить новый в разделе «Доступы команды».</p></details>
        <div className="site-tools"><a className="admin-back-link" href="/"><ArrowLeft size={15} /> Вернуться к карте</a><ThemeSelect/></div>
      </section>
    </main>
  );

  const renderOverview = () => {
    const stats = monitoring?.stats as AdminResponse | undefined;
    const byStatus = stats?.by_status as Record<string, number> | undefined;
    const byCategory = stats?.by_category as Record<string, number> | undefined;
    const topDistricts = (monitoring?.top_districts || []) as Array<{ district: string; count: number }>;
    const topAdmins = (monitoring?.top_admins || []) as Array<{ username: string; count: number }>;
    const actionBreakdown = (monitoring?.action_breakdown || []) as Array<{ action: string; count: number }>;
    const recent = (monitoring?.recent_events || []) as AuditRow[];
    const dataReadiness = (monitoring?.data_readiness || {}) as { total?: number; verified?: number; unverified?: number; demo?: number; verified_with_coordinates?: number; verified_with_photos?: number; verified_photo_missing?: number; verified_localities?: number; location_review_count?: number; registry_target?: number; is_demo_only?: boolean; category_count?: number };
    const engagement = (monitoring?.engagement || {}) as AdminResponse;
    const engagementReviews = (engagement.reviews || {}) as AdminResponse;
    const engagementReports = (engagement.reports || {}) as AdminResponse;
    const engagementPolls = (engagement.polls || {}) as AdminResponse;
    const total = Number(monitoring?.total_objects || 0);
    return (
      <div className="admin-content-grid">
        <div className="admin-page-heading"><div><span className="admin-eyebrow">Сводка системы</span><h1>Обзор</h1><p>Состояние карты и активность команды.</p></div><div className="admin-heading-actions"><button className="admin-secondary-button" type="button" onClick={refreshMonitoring} disabled={busy}><SpinnerGap className={busy ? "spin" : ""} size={15} /> Обновить</button>{user?.role === "admin" && <button className="admin-secondary-button" type="button" onClick={regenerateSnapshot} disabled={regenerationBusy}><MapPin size={15} /> {regenerationBusy ? "Пересборка…" : "Пересобрать снимок"}</button>}</div></div>
        <section className="admin-metric-grid">
          <article className="admin-metric"><span className="metric-icon is-teal"><Buildings size={18} /></span><small>Записей в базе</small><strong>{total}</strong><span className="metric-note">полный комплект: {Number(dataReadiness.verified_with_photos || 0)} / {Number(dataReadiness.registry_target || 500)} · без фото: {Number(dataReadiness.verified_photo_missing || 0)} · демо: {Number(dataReadiness.demo || 0)}</span></article>
          <article className="admin-metric"><span className="metric-icon is-blue"><CalendarBlank size={18} /></span><small>Изменено за сутки</small><strong>{Number(monitoring?.updated_24h || 0)}</strong><span className="metric-note">за последние 24 часа</span></article>
          <article className="admin-metric"><span className="metric-icon is-blue"><CalendarBlank size={18} /></span><small>Изменено за неделю</small><strong>{Number(monitoring?.updated_7d || 0)}</strong><span className="metric-note">за последние 7 дней</span></article>
          <article className="admin-metric"><span className="metric-icon is-amber"><ClockCounterClockwise size={18} /></span><small>Действий за сутки</small><strong>{Number(monitoring?.audit_24h || 0)}</strong><span className="metric-note">в журнале администраторов</span></article>
          {user?.role !== "editor" && <>
          <article className="admin-metric"><span className="metric-icon is-rose"><Users size={18} /></span><small>Отзывы на проверке</small><strong>{Number(engagementReviews.pending || 0)}</strong><span className="metric-note">ждут решения модератора</span></article>
          <article className="admin-metric"><span className="metric-icon is-blue"><Flag size={18} /></span><small>Сообщения контроля</small><strong>{Number(engagementReports.total || 0)}</strong><span className="metric-note">получено от жителей</span></article>
          <article className="admin-metric"><span className="metric-icon is-teal"><ThumbsUp size={18} /></span><small>Голоса в опросах</small><strong>{Number(engagementPolls.votes || 0)}</strong><span className="metric-note">принято платформой</span></article>
          </>}
        </section>
        {(Number(dataReadiness.verified_with_photos || 0) < Number(dataReadiness.registry_target || 500) || Number(dataReadiness.category_count || 0) < 7) && <div className="admin-data-warning"><div><strong>{dataReadiness.is_demo_only ? "Официальный реестр ещё не загружен" : "Реестр данных заполнен не полностью"}</strong><span>Цель учитывает записи с подтверждённым источником, проверенными координатами и фотографией: {Number(dataReadiness.verified_with_photos || 0)} из {Number(dataReadiness.registry_target || 500)}. Геопривязка проверена у {Number(dataReadiness.verified_with_coordinates || 0)} записей; без фото среди них: {Number(dataReadiness.verified_photo_missing || 0)}. Точек требуют проверки: {Number(dataReadiness.location_review_count || 0)}. Демо-записей: {Number(dataReadiness.demo || 0)}. Категорий: {Number(dataReadiness.category_count || 0)} из 7.</span></div>{user?.role !== "monitor" && <button type="button" onClick={() => requestView("objects")}>Открыть реестр <ArrowSquareOut size={14} /></button>}</div>}
        <section className="admin-dashboard-panels">
          <article className="admin-card admin-breakdown-card"><div className="admin-card-heading"><div><h2>Объекты по статусу</h2><p>Распределение всей базы</p></div><span className="admin-card-icon"><ChartBar size={17} /></span></div>
            <div className="admin-bars">{Object.entries(byStatus || {}).map(([label, count]) => <div className="admin-bar-row" key={label}><span>{label}</span><div><i className={statusClass(label)} style={{ width: `${Math.max(4, (Number(count) / Math.max(1, total)) * 100)}%` }} /></div><strong>{count}</strong></div>)}</div>
          </article>
          <article className="admin-card admin-breakdown-card"><div className="admin-card-heading"><div><h2>Объекты по районам</h2><p>Городской округ и муниципальные районы</p></div><span className="admin-card-icon"><MapPin size={17} /></span></div>
            <div className="admin-bars">{topDistricts.map((item) => <div className="admin-bar-row" key={item.district}><span>{item.district}</span><div><i className="is-teal" style={{ width: `${Math.max(5, (item.count / Math.max(1, topDistricts[0]?.count || 1)) * 100)}%` }} /></div><strong>{item.count}</strong></div>)}</div>
          </article>
        </section>
        <section className="admin-dashboard-panels admin-lower-panels">
          <article className="admin-card"><div className="admin-card-heading"><div><h2>Категории</h2><p>Число объектов в каждой категории</p></div>{user?.role === "admin" && <button className="admin-quiet-button" type="button" onClick={() => requestView("categories")}>Управлять <ArrowSquareOut size={14} /></button>}</div>
            <div className="admin-category-list">{Object.entries(byCategory || {}).map(([name, count]) => <div className="admin-category-row" key={name}><span><i />{name}</span><div className="admin-mini-track"><i style={{ width: `${Math.max(4, (Number(count) / categoryTotal) * 100)}%` }} /></div><strong>{count}</strong></div>)}</div>
          </article>
          {user?.role !== "editor" && <article className="admin-card"><div className="admin-card-heading"><div><h2>Последние действия</h2><p>Записи из журнала аудита</p></div><button className="admin-quiet-button" type="button" onClick={() => requestView("audit")}>Весь журнал <ArrowSquareOut size={14} /></button></div>
            <div className="admin-recent-list">{recent.slice(0, 6).map((row) => <div className="admin-recent-row" key={row.id}><span className="recent-mark"><i /></span><div><strong>{actionTitle(row.action)}</strong><small>{row.entity_label || row.username} · {formatDate(row.created_at)}</small></div></div>)}</div>
          </article>}

          {user?.role !== "editor" && <article className="admin-card"><div className="admin-card-heading"><div><h2>Активность команды</h2><p>Число действий в журнале</p></div><span className="admin-card-icon"><Users size={17} /></span></div>
            <div className="admin-bars">{topAdmins.map((item) => <div className="admin-bar-row" key={item.username}><span>{item.username}</span><div><i className="is-teal" style={{ width: `${Math.max(5, (item.count / Math.max(1, topAdmins[0]?.count || 1)) * 100)}%` }} /></div><strong>{item.count}</strong></div>)}{topAdmins.length === 0 && <div className="admin-empty">Пока нет действий администраторов.</div>}</div>
          </article>}
          <article className="admin-card"><div className="admin-card-heading"><div><h2>Распределение действий</h2><p>События за всё время</p></div><span className="admin-card-icon"><ChartBar size={17} /></span></div>
            <div className="admin-bars">{actionBreakdown.map((item) => <div className="admin-bar-row" key={item.action}><span>{actionTitle(item.action)}</span><div><i className="is-active" style={{ width: `${Math.max(5, (item.count / Math.max(1, actionBreakdown[0]?.count || 1)) * 100)}%` }} /></div><strong>{item.count}</strong></div>)}{actionBreakdown.length === 0 && <div className="admin-empty">Событий пока нет.</div>}</div>
          </article>
        </section>
      </div>
    );
  };

  const renderObjects = () => (
    <div className="admin-content-grid">
      <div className="admin-page-heading"><div><span className="admin-eyebrow">Каталог</span><h1>Объекты</h1><p>Поиск, правка и CSV-экспорт. Импортируйте реестр из Excel или CSV.</p></div><button className="admin-primary-button admin-heading-action" type="button" onClick={openNewObject}><Plus size={17} /> Добавить объект</button></div>
      <section className="admin-card admin-object-tools">
        <label className="admin-search"><MagnifyingGlass size={17} aria-hidden="true" /><input aria-label="Поиск объектов каталога" value={objectQuery} onChange={(event) => { setObjectQuery(event.target.value); setObjectPage(1); }} placeholder="Название, адрес или описание" /></label>
        <label className="admin-select"><span>Район</span><select value={objectDistrict} onChange={(event) => { setObjectDistrict(event.target.value); setObjectPage(1); }}><option value="">Все районы</option>{(meta?.districts || []).map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="admin-select"><span>Категория</span><select value={objectCategory} onChange={(event) => { setObjectCategory(event.target.value); setObjectPage(1); }}><option value="">Все категории</option>{(meta?.categories || []).map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="admin-select"><span>Статус</span><select value={objectStatus} onChange={(event) => { setObjectStatus(event.target.value); setObjectPage(1); }}><option value="">Все статусы</option>{(meta?.statuses || []).map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="admin-select"><span>Проверка данных</span><select value={objectReadinessFilter} onChange={(event) => { setObjectReadinessFilter(event.target.value); setObjectPage(1); }}><option value="">Все записи</option><option value="incomplete">Требуют обработки</option><option value="source">Проверить источник</option><option value="coordinates">Нужны координаты</option><option value="photo">Нужно фото</option><option value="complete">Полный комплект</option><option value="demo">Демо-записи</option></select></label>
        <a className="admin-secondary-button admin-export-button" href={exportHref}><DownloadSimple size={16} /> CSV</a>
      </section>
      <div className="catalog-preferences">
        <button type="button" onClick={() => {setObjectCategory("");setObjectQuery("");setObjectDistrict("");setObjectStatus("");setObjectReadinessFilter("");setObjectPage(1);}}
          disabled={!(objectQuery || objectCategory || objectDistrict || objectStatus || objectReadinessFilter)}>Сбросить фильтры</button>
        <label>На странице <select value={pageSize} onChange={event => {setPageSize(Number(event.target.value)); setObjectPage(1);}}>
          {[15,30,50,100].map(size => <option key={size}>{size}</option>)}</select></label>
        <button type="button" aria-pressed={dense} onClick={() => setDense(!dense)}>{dense ? <Stack size={17}/> : <Rows size={17}/>}Компактно</button>
      </div>
      {objectsError && objects.length > 0 && <div className="admin-alert is-error" role="alert">Не удалось обновить список. Показаны предыдущие результаты. {objectsError}</div>}
      <div className="admin-card admin-table-card">
        <div className="admin-table-heading">
          <div><strong>{objectsPagination?.total_items ?? (objectsLoading ? "…" : objectsError ? "—" : 0)}</strong><span>{objectsPagination ? " объектов найдено" : objectsLoading ? " Каталог загружается" : objectsError ? " ошибка загрузки" : " объектов найдено"}</span></div>
          {objectsError ? <button className="admin-quiet-button" type="button" onClick={() => setObjectRefresh((value) => value + 1)}>Повторить</button> : <span>{objectsPagination ? `Страница ${objectsPagination.page} из ${objectsPagination.total_pages}` : objectsLoading ? "Подождите" : "Страница 1 из 1"}</span>}
        </div>
        <div className={`admin-table-scroll project-records${dense ? " compact" : ""}`} aria-busy={objectsLoading}><table className="admin-table"><thead><tr><th>Название</th><th>Категория</th><th>Район</th><th>Статус</th><th>Данные</th><th>Готовность</th><th></th></tr></thead><tbody>
          {objects.map((item) => {
            const checks = objectReadiness(item);
            return <tr className="admin-object-row" key={item.db_id} onClick={() => openObject(item.db_id)}>
              <td><button className="admin-object-link" type="button" onClick={(event) => { event.stopPropagation(); openObject(item.db_id); }} aria-label={`Открыть карточку объекта: ${item.name}`}><strong>{item.name}</strong><small>{item.locality || item.approximate_address || "Адрес не указан"}</small></button></td>
              <td>{item.category}</td>
              <td>{item.district}</td>
              <td><span className={`admin-status ${statusClass(item.status)}`}>{item.status}</span></td>
              <td><div className="admin-readiness-list" aria-label="Проверка данных">{checks.demo ? <span className="is-demo">Демо</span> : <><span className={checks.source ? "is-ready" : "is-pending"} title={checks.source ? "Источник подтверждён" : "Нужно заполнить данные источника и подтвердить запись"}>Источник {checks.source ? "✓" : "—"}</span><span className={checks.coordinates ? "is-ready" : "is-pending"} title={checks.coordinates ? "Координаты проверены" : "Нужно проверить координаты"}>Точка {checks.coordinates ? "✓" : "—"}</span><span className={checks.photo ? "is-ready" : "is-pending"} title={checks.photo ? "Добавлена фотография проекта" : "Нужно добавить реальную фотографию проекта"}>Фото {checks.photo ? "✓" : "—"}</span></>}</div></td>
              <td><div className="admin-progress"><i style={{ width: `${Math.max(0, Math.min(100, Number(item.progress || 0)))}%` }} /></div><small>{Number(item.progress || 0)}%</small></td>
              <td><button className="admin-icon-button" type="button" onClick={(event) => { event.stopPropagation(); openObject(item.db_id); }} aria-label={`Редактировать: ${item.name}`}><ArrowSquareOut size={16} /></button></td>
            </tr>;
          })}
          {objectsLoading && objects.length === 0 && <tr><td colSpan={7}><BrandLoader label="Загружаем каталог"/></td></tr>}
          {!objectsLoading && objects.length === 0 && objectsError && <tr><td colSpan={7}><div className="admin-empty" role="alert"><ListBullets size={22} /><strong>Каталог не загрузился</strong><span>{objectsError}</span><button className="admin-secondary-button" type="button" onClick={() => setObjectRefresh((value) => value + 1)}>Повторить</button></div></td></tr>}
          {!objectsLoading && objects.length === 0 && !objectsError && <tr><td colSpan={7}><div className="admin-empty"><ListBullets size={22} /><strong>Ничего не найдено</strong><span>Измените фильтры или запрос.</span></div></td></tr>}
        </tbody></table></div>
        <div className="admin-pagination"><button className="admin-secondary-button" type="button" disabled={!objectsPagination || objectsPagination.page <= 1} onClick={() => setObjectPage((page) => Math.max(1, page - 1))}><ArrowLeft size={15} /> Назад</button><span>{objectsPagination?.page || 1} / {objectsPagination?.total_pages || 1}</span><button className="admin-secondary-button" type="button" disabled={!objectsPagination || objectsPagination.page >= objectsPagination.total_pages} onClick={() => setObjectPage((page) => page + 1)}>Дальше <ArrowRight size={15} /></button></div>
      </div>
      <section className="admin-card admin-import-card">
        <div className="admin-import-intro"><span className="admin-card-icon"><UploadSimple size={18} /></span><div><h2>Импортировать реестр</h2><p>Загрузите Excel или CSV. Сначала система проверит строки и покажет, что добавится и обновится.</p><a className="admin-import-template" href="/api/admin/objects/import-template.csv">Скачать шаблон каталога CSV</a></div></div>
        <form onSubmit={previewCsv}><input type="file" name="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" aria-label="Файл Excel или CSV" onChange={() => { setCsvPreview(null); setImportMapping(null); setImportFieldMapping({}); setCsvFile(null); }} /><button className="admin-secondary-button" type="submit" disabled={busy}><UploadSimple size={15} /> Проверить файл</button></form>
        {importMapping && <div className="csv-mapping" aria-live="polite">
          <div className="csv-preview-heading"><div><strong>{importMapping.missing_fields?.length ? "Сопоставьте поля каталога" : "Настройте импорт колонок"}</strong><span>{importMapping.missing_fields?.length ? "Свяжите обязательные данные и дополнительные поля с колонками файла." : "Нераспознанные колонки можно сопоставить или пропустить."}</span></div><button className="admin-quiet-button" type="button" disabled={busy} onClick={() => { setImportMapping(null); setImportFieldMapping({}); setCsvFile(null); }}>Отменить</button></div>
          <div className="csv-mapping-source">{importMapping.source_format}{importMapping.sheet_name ? ` · лист «${importMapping.sheet_name}»` : ""} · строка заголовков {importMapping.header_row}</div>
          {(importMapping.missing_fields || []).length > 0 && <div className="csv-mapping-fields">{(importMapping.missing_fields || []).map((field) => <label key={field}><span>{importMapping.field_labels?.[field] || field}</span><select value={importFieldMapping[field] || ""} onChange={(event) => setImportFieldMapping((current) => ({ ...current, [field]: event.target.value }))}><option value="">Выберите колонку</option>{field === "status" && <option value="__status_completed__">Все записи — завершённые проекты</option>}{(importMapping.headers || []).map((header) => <option key={header} value={header}>{header}</option>)}</select></label>)}</div>}
          {importMapping.needs_photo_mapping && <section className="csv-media-mapping" aria-label="Сопоставление фотографий и видео">
            <div className="csv-media-mapping-heading"><strong>Фото и видео · необязательно</strong><span>Не распознаны колонки: {(importMapping.unmapped_media_headers || []).join(", ")}. Можно сопоставить их или оставить пустыми.</span></div>
            <div className="csv-mapping-fields">{(importMapping.photo_source_fields || []).map((field) => <label key={field}><span>{importMapping.field_labels?.[field] || field}</span><select value={importFieldMapping[field] || ""} onChange={(event) => setImportFieldMapping((current) => ({ ...current, [field]: event.target.value }))}><option value="">Не сопоставлять</option>{(importMapping.headers || []).map((header) => {
              const usedByAnotherPhoto = (importMapping.photo_source_fields || []).some((otherField) => otherField !== field && importFieldMapping[otherField] === header);
              return <option key={header} value={header} disabled={usedByAnotherPhoto}>{header}</option>;
            })}</select></label>)}</div>
          </section>}
          {importMapping.needs_registry_mapping && <section className="csv-media-mapping" aria-label="Сопоставление номера записи реестра">
            <div className="csv-media-mapping-heading"><strong>ID источника · рекомендуется</strong><span>Не распознан заголовок «{(importMapping.unmapped_registry_headers || []).join("», «")}». Если связать его с ID записи, повторный импорт обновит объект, а не создаст копию.</span></div>
            <div className="csv-mapping-fields"><label><span>{importMapping.field_labels?.[importMapping.registry_id_field || "registry_id"] || "ID записи в официальном реестре"}</span><select value={importFieldMapping[importMapping.registry_id_field || "registry_id"] || ""} onChange={(event) => setImportFieldMapping((current) => ({ ...current, [importMapping.registry_id_field || "registry_id"]: event.target.value }))}><option value="">Не сопоставлять</option>{(importMapping.headers || []).map((header) => <option key={header} value={header}>{header}</option>)}</select></label></div>
          </section>}
          <p className="csv-preview-note">Значения категорий, районов и статусов будут проверены до записи. Не сопоставленные колонки с фото и видео не попадут в карточки.</p>
          <div className="csv-preview-actions"><button className="admin-primary-button" type="button" onClick={() => void previewMappedImport()} disabled={busy || (importMapping.missing_fields || []).some((field) => !importFieldMapping[field])}>{busy ? <SpinnerGap className="spin" size={16} /> : <Check size={16} />} Сформировать предпросмотр</button></div>
        </div>}
        {csvPreview && <div className="csv-preview" aria-live="polite"><div className="csv-preview-heading"><div><strong>Предварительная проверка</strong><span>Изменения пока не записаны</span></div><button className="admin-quiet-button" type="button" disabled={busy} onClick={() => { setCsvPreview(null); setImportMapping(null); setImportFieldMapping({}); setCsvFile(null); }}>Отменить</button></div>
          <div className="csv-preview-source">{csvPreview.source_format}{csvPreview.sheet_name ? ` · лист «${csvPreview.sheet_name}»` : ""} · строк загружено {csvPreview.total_rows} · заголовки в строке {csvPreview.header_row}</div>
          <div className="csv-preview-summary"><span><strong>{csvPreview.created}</strong> новых</span><span><strong>{csvPreview.updated}</strong> обновятся</span>{(csvPreview.updated_by_registry_id || 0) > 0 && <span><strong>{csvPreview.updated_by_registry_id}</strong> найдены по ID реестра</span>}<span><strong>{csvPreview.geocoded}</strong> с проверенной привязкой</span><span><strong>{csvPreview.verified}</strong> с подтверждённым источником</span><span><strong>{csvPreview.with_photos || 0}</strong> с фото</span><span><strong>{csvPreview.with_videos || 0}</strong> с видео</span>{csvPreview.skipped > 0 && <span><strong>{csvPreview.skipped}</strong> пустых строк</span>}</div>
          {(csvPreview.created_without_registry_id || 0) > 0 && <p className="csv-preview-warning">{csvPreview.created_without_registry_id} новых строк без ID источника. Повторная загрузка этого файла может создать копии; укажите registry_id или внутренний db_id для безопасного обновления.</p>}
          {csvPreview.unmapped_media_headers?.length ? <p className="csv-preview-warning">Колонки «{csvPreview.unmapped_media_headers.join("», «")}» не сопоставлены и не будут импортированы.</p> : null}
          <div className="csv-preview-table-wrap"><table className="admin-table"><thead><tr><th>Строка</th><th>Объект</th><th>Населённый пункт</th><th>Действие</th><th>Медиа</th><th>Данные</th></tr></thead><tbody>{csvPreview.preview.map((row) => <tr key={`${row.line}-${row.name}`}><td>{row.line}</td><td><strong>{row.name}</strong></td><td>{row.locality}</td><td>{row.action === "update" ? "Обновить" : "Добавить"}</td><td>{row.photo_count ? `${row.photo_count} фото` : "Без фото"}{row.video_count ? ` · ${row.video_count} видео` : ""}</td><td>{row.counted_coordinates ? "Привязка подтверждена" : row.coordinate_method === "approximate" ? "Приблизительная точка" : row.has_coordinates ? "Точность точки не проверена" : "Без координат"} · {row.verification_status === "verified" ? "источник подтверждён" : "источник не подтверждён"}</td></tr>)}</tbody></table></div>
          <p className="csv-preview-note">Показаны первые {csvPreview.preview.length} строк. Перед подтверждением убедитесь, что выбран правильный файл и число обновлений ожидаемое.</p>
          <div className="csv-preview-actions"><button className="admin-primary-button" type="button" onClick={() => void confirmCsvImport()} disabled={busy}>{busy ? <SpinnerGap className="spin" size={16} /> : <Check size={16} />} Подтвердить импорт</button></div>
        </div>}
      </section>
    </div>
  );

  const renderEditor = () => (
    <div className="admin-content-grid">
      <div className="admin-page-heading"><div><button className="admin-back-link" type="button" onClick={() => requestView("objects")}><ArrowLeft size={15} /> К списку объектов</button><span className="admin-eyebrow">{editingId === null ? "Новая запись" : `Объект #${editingId}`}</span><h1>{editingId === null ? "Добавить объект" : "Редактировать объект"}</h1><p>{editorQueue ? `Запись ${editorQueue.index + 1} из ${editorQueue.ids.length} в текущем списке.` : "Поля с отметкой обязательны для сохранения."}</p></div></div>
      {editorError && <div className="admin-alert is-error" role="alert">{editorError}</div>}
      {!editor ? (!editorError && <BrandLoader label="Загружаем карточку"/>) : (
        <form className="admin-editor-form" onSubmit={saveObject}>
          <div className="editor-steps" role="navigation" aria-label="Разделы карточки">
            {["Основное","Адрес","Сроки и команда","Источник","Медиа","Паспорт и проверки","Границы","История",...(editor.versions?.length?["Версии"]:[])].map((label,i) => <button key={label} type="button" onClick={() => {
              const section = document.getElementById("editor-section-"+i);
              section?.focus({preventScroll:true}); section?.scrollIntoView({block:"start"});
            }}>{i+1}. {label}</button>)}
          </div>
          <section tabIndex={-1} id="editor-section-0" className="admin-card admin-editor-section"><div className="admin-section-heading"><div><span>01</span><h2>Основное</h2></div><small>Название, категория, статус</small></div>
            <div className="admin-form-grid">
              <EditorField label={<>Название объекта <b>*</b></>} hint="Укажите вид работ и место. Например, «Ремонт школы № 5 в Биробиджане»." wide>
                <input value={String(editor.name || "")} onChange={(event) => updateEditor("name", event.target.value)} required />
              </EditorField>
              <EditorField label={<>Категория <b>*</b></>} hint="Определяет значок, цвет на карте и дополнительные поля в паспорте.">
                <select value={String(editor.category || "")} onChange={(event) => updateEditor("category", event.target.value)} required>{(meta?.categories || []).map((value) => <option key={value}>{value}</option>)}</select>
              </EditorField>
              <EditorField label={<>Статус <b>*</b></>} hint="Общее состояние работ. По нему жители фильтруют проекты на карте.">
                <select value={String(editor.status || "")} onChange={(event) => updateEditor("status", event.target.value)} required>{(meta?.statuses || []).map((value) => <option key={value}>{value}</option>)}</select>
              </EditorField>
              <EditorField label={<>Текущий этап <b>*</b></>} hint="Что делают сейчас или уже закончили. Например, «Установили окна».">
                <input value={String(editor.stage || "")} onChange={(event) => updateEditor("stage", event.target.value)} required />
              </EditorField>
              <EditorField label="Готовность, %" hint="Укажите долю выполненных работ от 0 до 100.">
                <input type="number" min="0" max="100" value={String(editor.progress ?? 0)} onChange={(event) => updateEditor("progress", event.target.value)} />
              </EditorField>
              <EditorField label={<>Год <b>*</b></>} hint="Год реализации из реестра. По нему объект попадёт в фильтр карты.">
                <input inputMode="numeric" value={String(editor.year || "")} onChange={(event) => updateEditor("year", event.target.value)} required />
              </EditorField>
              <EditorField label="Бюджет" hint="Плановая сумма с единицей измерения, например 2,5 млн ₽. Фактические расходы укажите в паспорте.">
                <input value={String(editor.budget || "")} onChange={(event) => updateEditor("budget", event.target.value)} />
              </EditorField>
              <EditorField label="Описание" hint="Что сделали и где. Результат для жителей можно описать отдельно в паспорте." wide>
                <textarea rows={4} value={String(editor.description || "")} onChange={(event) => updateEditor("description", event.target.value)} />
              </EditorField>
            </div>
          </section>
          <section tabIndex={-1} id="editor-section-1" className="admin-card admin-editor-section"><div className="admin-section-heading"><div><span>02</span><h2>Расположение</h2></div><small>Уточните район и координаты на карте</small></div>
            <div className="admin-form-grid">
              <EditorField label={<>Район <b>*</b></>} hint="Выберите район или городской округ, где расположен объект.">
                <select value={String(editor.district || "")} onChange={(event) => updateEditor("district", event.target.value)} required>{(meta?.districts || []).map((value) => <option key={value}>{value}</option>)}</select>
              </EditorField>
              <EditorField label={<>Населённый пункт <b>*</b></>} hint="Город, посёлок или село. Например, «с. Ленинское».">
                <input value={String(editor.locality || "")} onChange={(event) => updateEditor("locality", event.target.value)} required />
              </EditorField>
              <div className="admin-field admin-field-wide"><label htmlFor="object-address">Адрес или ориентир</label><div className="admin-location-row"><input id="object-address" aria-describedby="address-hint" value={String(editor.approximate_address || "")} onChange={(event) => updateEditor("approximate_address", event.target.value)} placeholder="Улица, учреждение или ближайший ориентир" /><button className="admin-secondary-button" type="button" onClick={() => searchLocation(false)} disabled={locationBusy}><MagnifyingGlass size={15} /> Найти</button><button className="admin-secondary-button" type="button" onClick={() => searchLocation(true)} disabled={locationBusy}><MapPin size={15} /> Примерно</button></div>
                <small className="editor-hint" id="address-hint">«Найти» покажет варианты по адресу. «Примерно» поставит ориентировочную метку, если точный адрес неизвестен.</small>
              </div>
              <EditorField label="Широта" hint="Первая координата в паре «широта, долгота». Например, 48.79.">
                <input inputMode="decimal" value={String(editor.latitude ?? "")} onChange={(event) => { updateEditor("latitude", event.target.value); updateEditor("coordinate_method", "unknown"); }} />
              </EditorField>
              <EditorField label="Долгота" hint="Вторая координата в той же паре. Например, 132.92.">
                <input inputMode="decimal" value={String(editor.longitude ?? "")} onChange={(event) => { updateEditor("longitude", event.target.value); updateEditor("coordinate_method", "unknown"); }} />
              </EditorField>
              <EditorField label="Точность и основание привязки" hint="Укажите, откуда взяли координаты. После изменения адреса или координат проверьте точку повторно." wide>
                <select value={String(editor.coordinate_method || "unknown")} onChange={(event) => updateEditor("coordinate_method", event.target.value)}><option value="unknown">Не проверена</option><option value="address_geocode">Выбрана по адресу на карте</option><option value="official_registry">Указана в официальном реестре</option><option value="manual_checked">Проверена вручную</option><option value="approximate">Приблизительная</option>{editor.verification_status === "demo" && <option value="demo">Демонстрационная</option>}</select>
              </EditorField>
              <p className="admin-field-note admin-field-wide">Без проверки точка не появится на карте. Приблизительная метка видна на карте, но не засчитывается в число проверенных объектов.</p>
              {locationResults.length > 0 && <div className="admin-location-results admin-field-wide">{locationResults.slice(0, 5).map((result, index) => <button type="button" key={index} onClick={() => selectLocation(result)}><MapPin size={14} /><span><strong>{String(result.name || result.display_name || "Вариант")}</strong><small>{String(result.display_name || "")}</small></span><Check size={15} /></button>)}</div>}
            </div>
          </section>
          <section tabIndex={-1} id="editor-section-2" className="admin-card admin-editor-section">
            <div className="admin-section-heading">
              <div><span>03</span><h2>Сроки и команда</h2></div>
              <small>Все поля раздела необязательны</small>
            </div>
            <TeamAndSchedule editor={editor} update={updateEditor}
              completedOn={editor.passport?.completedOn || ""}
              setCompletedOn={completedOn => updateEditor("passport", { ...editor.passport, completedOn })} />
            <EditorField label="Теги через запятую" hint="Ключевые слова помогут найти объект по теме работ.">
              <input value={String(editor.tags_text || "")} onChange={(event) => updateEditor("tags_text", event.target.value)} placeholder="школа, ремонт, доступность" />
            </EditorField>
          </section>
          <section tabIndex={-1} id="editor-section-3" className="admin-card admin-editor-section"><div className="admin-section-heading"><div><span>04</span><h2>Источник и проверка</h2></div><small>Укажите документ, по которому сверена запись</small></div>
            <div className="admin-form-grid">
              <EditorField label="ID объекта в сводном реестре" hint="Номер из исходного реестра помогает обновить объект при повторном импорте без дубликата." wide>
                <input value={String(editor.registry_id || "")} onChange={(event) => updateEditor("registry_id", event.target.value)} maxLength={180} placeholder="Если номер присвоен" />
              </EditorField>
              <EditorField label="Статус проверки" hint="Выбирайте «Подтверждён источником» после сверки. Понадобятся название и дата документа.">
                <select value={String(editor.verification_status || "unverified")} onChange={(event) => { const next = event.target.value; updateEditor("verification_status", next); if (next === "demo") updateEditor("coordinate_method", "demo"); else if (editor.coordinate_method === "demo") updateEditor("coordinate_method", "unknown"); }}><option value="unverified">Не подтверждён</option><option value="verified">Подтверждён источником</option><option value="demo">Демонстрационная запись</option></select>
              </EditorField>
              <EditorField label="Дата документа / выгрузки" hint="Когда выпустили документ или выгрузили реестр.">
                <input value={String(editor.source_date || "")} onChange={(event) => updateEditor("source_date", event.target.value)} placeholder="Например, 2026-03-15" />
              </EditorField>
              <EditorField label="Название источника" hint="Укажите документ и раздел, по которым можно проверить данные." wide>
                <input value={String(editor.source_name || "")} onChange={(event) => updateEditor("source_name", event.target.value)} placeholder="Сводный реестр Правительства ЕАО, лист 3" />
              </EditorField>
              <EditorField label="Ссылка на источник" hint="Дайте прямую ссылку на документ, который жители могут открыть без входа." wide>
                <input type="url" value={String(editor.source_url || "")} onChange={(event) => updateEditor("source_url", event.target.value)} placeholder="https://…" />
              </EditorField>
            </div>
          </section>
          <section tabIndex={-1} id="editor-section-4" className="admin-card admin-editor-section"><div className="admin-section-heading"><div><span>05</span><h2>Фото и видео</h2></div><small>До четырёх материалов с подписями и этапами работ</small></div>
            <PhotoStageGuide photos={editor.photos || []} />
            <div className="admin-photo-grid">
              {(editor.photos || []).map((photo, index) => (
                <article className="admin-photo-slot" key={index}>
                  <div className="admin-photo-slot-head">
                    <strong>Материал {index + 1}</strong>
                    <div className="admin-photo-slot-actions">
                      {photo.src?.trim() && <button className="preview-material" type="button" aria-label={`Открыть материал ${index+1}`} onClick={() => setMediaIndex(mediaItems.indexOf(photo))}>{photo.type === "video"
                        ? <video src={photo.src} muted playsInline preload="metadata" poster={photo.poster || undefined} />
                        : <img src={previewSrc(photo.src)} referrerPolicy="no-referrer" alt="" />}<Eye size={18}/></button>}
                      {(photo.src || photo.poster || photo.caption || photo.alt || photo.updated_at || photo.stage) && <button className="admin-quiet-button admin-photo-clear" type="button" disabled={mediaBusy === index} onClick={() => clearPhoto(index)} aria-label={`Убрать материал ${index + 1} из карточки`} title="Убрать материал из карточки"><Trash size={14} /> Убрать</button>}
                    </div>
                  </div>
                  <label><span>Загрузить фото или видео · до 15 МБ</span><input type="file" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm" disabled={mediaBusy !== null} onChange={(event) => { void uploadMedia(index, event.currentTarget.files?.[0]); event.currentTarget.value = ""; }} />{mediaBusy === index && <small>Загружаем файл…</small>}</label>
                  <label><span>Или ссылка на материал</span><input value={String(photo.src || "")} onChange={(event) => updatePhoto(index, "src", event.target.value)} placeholder="https://…" /></label>
                  <label><span>Тип материала</span><select value={String(photo.type || "image")} onChange={(event) => updatePhoto(index, "type", event.target.value)}><option value="image">Фотография</option><option value="video">Видео</option></select></label>
                  <EditorField label="Обложка видео · необязательно" hint="Ссылка на изображение, которое появится до начала воспроизведения." className="media-field">
                    <input value={String(photo.poster || "")} onChange={(event) => updatePhoto(index, "poster", event.target.value)} placeholder="https://…" />
                  </EditorField>
                  <EditorField label="Подпись" hint="Что и когда сняли. Например, «Кабинет после ремонта, август 2026»." className="media-field">
                    <input value={String(photo.caption || "")} onChange={(event) => updatePhoto(index, "caption", event.target.value)} />
                  </EditorField>
                  <EditorField label="Описание для доступности" hint="Опишите, что видно на снимке. Этот текст прочитает экранный диктор." className="media-field">
                    <input value={String(photo.alt || "")} onChange={(event) => updatePhoto(index, "alt", event.target.value)} />
                  </EditorField>
                  <EditorField label="Дата обновления" hint="Дата съёмки или публикации именно этого материала." className="media-field">
                    <input value={String(photo.updated_at || "")} onChange={(event) => updatePhoto(index, "updated_at", event.target.value)} />
                  </EditorField>
                  <EditorField label="Этап работ" hint="Отметьте снимки «До» и «После», чтобы в карточке появилось сравнение." className="media-field">
                    <select value={String(photo.stage || "")} onChange={(event) => updatePhoto(index, "stage", event.target.value)}><option value="">Не указан</option><option value="До">До работ</option><option value="Во время">Во время работ</option><option value="После">После работ</option></select>
                  </EditorField>
                </article>
              ))}
            </div>
          </section>
          <PassportEditor key={editingId??"new"} value={editor.passport||{}} change={p=>updateEditor("passport",p)}
            lat={parseFloat(String(editor.latitude??"").replace(",","."))} lon={parseFloat(String(editor.longitude??"").replace(",","."))}
            fields={categories.find(c=>c.name===editor.category)?.fields||[]} photos={editor.photos}
            versions={editor.versions||[]} restore={async version=>{
              setEditorBusy(true);
              try{
                const result=await apiRequest<AdminResponse>("/api/admin/objects/"+editingId+"?version="+version);
                if(!meta?.categories.includes(result.object.category)){
                  setEditorError("Категория этой версии больше не существует. Восстановите её или выберите другую версию.");
                  document.querySelector(".admin-page-heading")?.scrollIntoView();
                  return;
                }
                setEditor(current=>current?.db_id===editingId?{...result.object,versions:current?.versions}:current);
                document.getElementById("editor-section-0")?.scrollIntoView();
              }catch(err){setEditorError(readableError(err))}finally{setEditorBusy(false)}
            }}/>
          <div className="admin-form-actions"><span className="draft-state" role="status">{editorDirty ? "Есть несохранённые изменения" : editingId ? "Сохранено" : "Новая запись"}</span><div>{editingId !== null && user?.role === "admin" && <button className="admin-danger-button" type="button" onClick={() => { setCategoryToDelete(`object:${editingId}`); setDeleteConfirmation(""); }}><Trash size={16} /> Удалить объект</button>}</div><button className="admin-secondary-button" type="button" onClick={() => requestView("objects")}>Отмена</button><button className="admin-primary-button" type="submit" disabled={editorBusy || mediaBusy !== null || locationBusy}>{editorBusy ? <SpinnerGap className="spin" size={16} /> : <FloppyDisk size={16} />}Сохранить объект</button>{editorQueue && editorQueue.index < editorQueue.ids.length - 1 && <button className="admin-secondary-button" type="submit" data-save-mode="next" disabled={editorBusy || mediaBusy !== null || locationBusy}>{editorBusy ? <SpinnerGap className="spin" size={16} /> : <ArrowRight size={16} />}Сохранить и следующий</button>}</div>
        </form>
      )}
    </div>
  );

  const renderCategories = () => (
    <CategoryWorkspace rows={categories} save={saveCategory}
      remove={name => { setCategoryToDelete(`category:${name}`); setDeleteConfirmation(""); }}/>
  );

  const matchingAccounts = accounts.filter(account =>
    [account.username,roleLabels[account.role],account.agency_name].join(" ").toLowerCase().includes(accountQuery.toLowerCase().trim())
  );
  const renderAccounts = () => (
    <div className="admin-content-grid">
      <div className="admin-page-heading"><div><span className="admin-eyebrow">Команда и безопасность</span><h1>Доступы команды</h1><p>Создавайте учётные записи, назначайте роли и обновляйте пароли.</p></div></div>
      <form className="admin-card admin-account-create" onSubmit={createAccount}>
        <div className="admin-card-heading"><div><h2>Добавить сотрудника</h2><p>Новый пароль задаётся один раз и не показывается после сохранения.</p></div><span className="admin-card-icon"><Plus size={17} /></span></div>
        <div className="admin-account-create-fields">
          <label className="admin-field">Логин<input value={newAccountUsername} onChange={(event) => setNewAccountUsername(event.target.value)} autoComplete="off" minLength={3} maxLength={32} pattern="[A-Za-z0-9_.-]{3,32}" placeholder="Например, ivan.petrov" required /></label>
          <label className="admin-field">Пароль<input type="password" value={newAccountPassword} onChange={(event) => setNewAccountPassword(event.target.value)} autoComplete="new-password" minLength={12} maxLength={256} required /></label>
          <label className="admin-field">Роль<select value={newAccountRole} onChange={(event) => setNewAccountRole(event.target.value as AdminRole)}><option value="editor">Редактор объектов</option><option value="monitor">Модератор обращений и проверок</option><option value="volunteer">Волонтёр</option><option value="agency">Представитель ведомства</option><option value="admin">Администратор</option></select></label>
          {newAccountRole === "agency" && <label className="admin-field admin-account-agency-field">Ведомство<input value={newAccountAgency} onChange={(event) => setNewAccountAgency(event.target.value)} maxLength={180} placeholder="Например, управление дорожного хозяйства" required /></label>}
          <button className="admin-primary-button" type="submit" disabled={accountsBusy || newAccountPassword.length < 12 || !newAccountUsername.trim() || (newAccountRole === "agency" && !newAccountAgency.trim())}>{accountsBusy ? <SpinnerGap className="spin" size={16} /> : <Plus size={16} />} Создать доступ</button>
        </div>
        <p className="role-description"><strong>{roleLabels[newAccountRole]}</strong> · {permissions[newAccountRole]}</p>
        <p className="admin-account-hint">Логин — 3–32 латинских символа, цифры, точка, дефис или подчёркивание. Пароль — 12–256 символов.</p>
      </form>
      <section className="admin-card admin-account-list">
        <div className="admin-card-heading"><div><h2>Учётные записи</h2><p>Здесь можно сменить роль, сбросить пароль или отозвать доступ.</p></div><span className="admin-account-count">{accounts.length}</span></div>
        <div className="account-finder">
          <input type="search" aria-label="Поиск сотрудников" placeholder="Логин, роль или ведомство" value={accountQuery} onChange={event => setAccountQuery(event.target.value)} />
          <span role="status">{matchingAccounts.length} из {accounts.length}</span>
        </div>
        {accountQuery && !matchingAccounts.length && <p className="role-description">Совпадений нет. Измените запрос или очистите поиск.</p>}
        {accountsBusy && accounts.length === 0 ? <BrandLoader label="Загружаем учётные записи"/> : accounts.length === 0 ? <div className="admin-empty"><UsersThree size={23} /><strong>Учётных записей пока нет</strong><span>Создайте первую запись для сотрудника.</span></div> : (
          <div className="admin-account-rows">{matchingAccounts.map((account) => {
            const role = accountRoleDrafts[account.id] ?? account.role;
            const passwordDraft = accountPasswordDrafts[account.id] || "";
            const agencyDraft = accountAgencyDrafts[account.id] ?? account.agency_name ?? "";
            const isSelf = account.id === user?.id;
            const isSaving = accountSavingId === account.id;
            const hasChanges = role !== account.role || Boolean(passwordDraft) || (role === "agency" && agencyDraft.trim() !== (account.agency_name || ""));
            return <article className={`admin-account-row${role === "agency" ? " is-agency" : ""}`} key={account.id}>
              <div className="admin-account-identity"><span className="admin-avatar">{account.username.slice(0, 1).toLocaleUpperCase("ru")}</span><div><strong>{account.username}{isSelf && <i>Вы</i>}</strong><small>Добавлен {formatDate(account.created_at)}</small>
                <small>Активных сеансов — {account.active_sessions}</small>
                {account.active_sessions > 0 && <button className="revoke-sessions" type="button" disabled={isSaving}
                  onClick={() => void revokeSessions(account)}>Завершить все сеансы</button>}</div></div>
              <label className="admin-field">Роль<select value={role} disabled={isSelf || isSaving} onChange={(event) => setAccountRoleDrafts((current) => ({ ...current, [account.id]: event.target.value as AdminRole }))}><option value="editor">Редактор объектов</option><option value="monitor">Модератор обращений и проверок</option><option value="volunteer">Волонтёр</option><option value="agency">Представитель ведомства</option><option value="admin">Администратор</option></select></label>
              {role === "agency" && <label className="admin-field admin-account-agency-field">Ведомство<input value={agencyDraft} disabled={isSaving} maxLength={180} placeholder="Название ведомства" onChange={(event) => setAccountAgencyDrafts((current) => ({ ...current, [account.id]: event.target.value }))} /></label>}
              <label className="admin-field">Новый пароль<input type="password" value={passwordDraft} autoComplete="new-password" minLength={12} maxLength={256} placeholder="Оставьте пустым без изменений" onChange={(event) => setAccountPasswordDrafts((current) => ({ ...current, [account.id]: event.target.value }))} /></label>
              <div className="admin-account-actions"><button className="admin-secondary-button" type="button" disabled={!hasChanges || isSaving || (Boolean(passwordDraft) && passwordDraft.length < 12) || (role === "agency" && !agencyDraft.trim())} onClick={() => void saveAccount(account)}>{isSaving ? <SpinnerGap className="spin" size={15} /> : <FloppyDisk size={15} />} Сохранить</button><button className="admin-icon-button is-danger" type="button" disabled={isSelf || isSaving} onClick={() => void removeAccount(account)} aria-label={`Удалить учётную запись ${account.username}`} title={isSelf ? "Нельзя удалить свою учётную запись" : "Отозвать доступ"}><Trash size={16} /></button></div>
            </article>;
          })}</div>
        )}
      </section>
    </div>
  );

  const updateAuditFilter = (key: keyof typeof auditFilters, value: string) => {
    setAuditFilters((current) => ({ ...current, [key]: value })); setAuditPage(1);
  };
  const renderAudit = () => (
    <div className="admin-content-grid">
      <div className="admin-page-heading"><div><span className="admin-eyebrow">Контроль изменений</span><h1>Журнал действий</h1><p>Входы, изменения базы, импорт и обратная связь.</p></div></div>
      <section className="admin-card admin-audit-filters">
        <label className="admin-search"><MagnifyingGlass size={16} /><input value={auditFilters.q} onChange={(event) => updateAuditFilter("q", event.target.value)} placeholder="Поиск по объекту, пользователю или деталям" /></label>
        <label className="admin-select"><span>Пользователь</span><select value={auditFilters.username} onChange={(event) => updateAuditFilter("username", event.target.value)}><option value="">Все</option>{auditOptions.admins.map((admin) => <option key={admin.id} value={admin.username}>{admin.username}</option>)}<option value="public">Жители</option></select></label>
        <label className="admin-select"><span>Действие</span><select value={auditFilters.action} onChange={(event) => updateAuditFilter("action", event.target.value)}><option value="">Все действия</option>{auditOptions.actions.map((value) => <option key={value} value={value}>{actionTitle(value)}</option>)}</select></label>
        <label className="admin-select"><span>Тип записи</span><select value={auditFilters.entity_type} onChange={(event) => updateAuditFilter("entity_type", event.target.value)}><option value="">Все типы</option>{auditOptions.entity_types.map((value) => <option key={value} value={value}>{auditEntities[value] || value.replaceAll("_", " ")}</option>)}</select></label>
        <label className="admin-select"><span>Район</span><select value={auditFilters.district} onChange={(event) => updateAuditFilter("district", event.target.value)}><option value="">Все районы</option>{auditOptions.districts.map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="admin-select"><span>Категория</span><select value={auditFilters.category} onChange={(event) => updateAuditFilter("category", event.target.value)}><option value="">Все категории</option>{auditOptions.categories.map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="admin-select"><span>Статус</span><select value={auditFilters.status} onChange={(event) => updateAuditFilter("status", event.target.value)}><option value="">Все статусы</option>{auditOptions.statuses.map((value) => <option key={value}>{value}</option>)}</select></label>
        <label className="admin-date-filter"><span>С даты</span><input type="datetime-local" value={auditFilters.since} onChange={(event) => updateAuditFilter("since", event.target.value)} /></label>
        <label className="admin-date-filter"><span>По дату</span><input type="datetime-local" value={auditFilters.until} onChange={(event) => updateAuditFilter("until", event.target.value)} /></label>
        <button className="admin-secondary-button" type="button" onClick={() => { setAuditFilters({ q: "", username: "", action: "", entity_type: "", district: "", category: "", status: "", since: "", until: "" }); setAuditPage(1); }}><Funnel size={15} /> Сбросить</button>
      </section>
      <section className="admin-card admin-table-card"><div className="admin-table-heading"><div><strong>{auditPagination?.total_items ?? 0}</strong><span> событий</span></div><span>Страница {auditPagination?.page || 1} из {auditPagination?.total_pages || 1}</span></div>
        <div className="admin-table-scroll admin-audit-scroll"><table className="admin-table admin-audit-table"><thead><tr><th>Время</th><th>Пользователь</th><th>Действие</th><th>Объект / запись</th><th>Район</th><th>Детали</th></tr></thead><tbody>{auditRows.map((row) => <tr key={row.id}><td data-label="Время">{formatDate(row.created_at)}</td><td data-label="Пользователь">{row.username}</td><td data-label="Действие"><span className="admin-audit-action" data-action={row.action}>{actionTitle(row.action)}</span></td><td data-label="Объект / запись"><strong>{row.entity_label || auditEntities[row.entity_type] || row.entity_type}</strong>{row.category && <small>{row.category}</small>}</td><td data-label="Район">{row.district || "—"}</td><td data-label="Детали"><button type="button" className="admin-quiet-button" onClick={() => setAuditDetail(row)}>Подробнее</button></td></tr>)}{auditRows.length === 0 && <tr><td data-label="" colSpan={6}><div className="admin-empty"><ClockCounterClockwise size={22} /><strong>Событий нет</strong><span>Измените параметры поиска.</span></div></td></tr>}</tbody></table></div>
        <div className="admin-pagination"><button className="admin-secondary-button" type="button" disabled={!auditPagination || auditPagination.page <= 1} onClick={() => setAuditPage((page) => Math.max(1, page - 1))}><ArrowLeft size={15} /> Назад</button><span>{auditPagination?.page || 1} / {auditPagination?.total_pages || 1}</span><button className="admin-secondary-button" type="button" disabled={!auditPagination || auditPagination.page >= auditPagination.total_pages} onClick={() => setAuditPage((page) => page + 1)}>Дальше <ArrowRight size={15} /></button></div>
      </section>
    </div>
  );

  const viewTitle = { overview: "Обзор", objects: "Объекты", categories: "Категории", accounts: "Доступы команды", audit: "Журнал действий", engagement: "Участие жителей", inspections: "Общественные проверки", department: "Обращения ведомства", editor: "Редактирование объекта" }[view];
  return (
    <main className={`admin-shell${drawer ? " drawer-open" : ""}`}>
      {drawer && <button type="button" tabIndex={-1} className="drawer-dismiss" aria-label="Закрыть разделы" onClick={() => setDrawer(false)}/>}
      <aside id="admin-sections" className="admin-sidebar" ref={drawerRef} role={drawer ? "dialog" : undefined} aria-modal={drawer || undefined} aria-label="Навигация панели">
        <button className="drawer-trigger drawer-close" type="button" aria-label="Закрыть меню" onClick={() => setDrawer(false)}><X size={20}/></button>
        <a className="admin-brand" href="/"><AtlasMark/><strong>Карта проектов ЕАО</strong></a>
        <div className="admin-sidebar-label">Разделы</div>
        <nav aria-label="Разделы панели">{navItems.filter((item) => item.roles.includes(user.role)).map((item) => { const Icon = item.icon; return <button key={item.key} aria-current={view === item.key ? "page" : undefined} className={view === item.key || (view === "editor" && item.key === "objects") ? "is-active" : ""} type="button" onClick={() => requestView(item.key)}><Icon size={18} weight={view === item.key ? "fill" : "regular"} /><span>{item.label}</span>{item.key === "objects" && monitoring && <i>{Number(monitoring?.total_objects || 0)}</i>}</button>; })}</nav>
        <div className="admin-sidebar-bottom"><a href="/"><MapPin size={16} /> Открыть карту <ArrowSquareOut size={14} /></a><div><span className="admin-avatar">{user.username.slice(0, 1).toLocaleUpperCase("ru")}</span><span><strong>{user.username}</strong><small>{roleLabels[user.role]}</small></span><button type="button" onClick={logout} aria-label="Выйти"><SignOut size={17} /></button></div></div>
      </aside>
      <section className="admin-main-area">
        <header className="admin-topbar"><div><button type="button" className="drawer-trigger" aria-controls="admin-sections" aria-expanded={drawer} aria-label="Открыть разделы" onClick={() => setDrawer(true)}><List size={23}/></button><strong>{viewTitle}</strong></div><div className="admin-topbar-actions"><ThemeSelect/><button className="guide-trigger" type="button" aria-label="Инструкция по работе" onClick={() => setGuide(true)}><BookOpen size={20}/><span>Инструкция</span></button><div className="admin-notification-control">
          <button className="admin-notification-trigger" type="button" aria-label={`Уведомления, непрочитанных: ${notificationUnread}`} aria-expanded={notificationsOpen} onClick={() => { const next = !notificationsOpen; setNotificationsOpen(next); if (next) void refreshNotifications(); }}><BellSimple size={17} weight="regular" />{notificationUnread > 0 && <i>{notificationUnread > 99 ? "99+" : notificationUnread}</i>}</button>
          {notificationsOpen && <section className="admin-notification-popover" aria-label="Уведомления команды"><header><div><strong>Уведомления</strong><small>{notificationUnread ? `${notificationUnread} непрочитано` : "Все сообщения прочитаны"}</small></div><button type="button" disabled={!notificationUnread} onClick={() => void markAllNotificationsRead()}>Прочитать все</button></header><div className="admin-notification-list">
            {notificationsLoading && notificationRows.length === 0 ? <BrandLoader label="Загружаем уведомления"/> : notificationRows.length === 0 ? <div className="admin-notification-empty">Новых событий пока нет.</div> : notificationRows.map((item) => <button className={`admin-notification-item${item.read_at ? "" : " is-unread"}`} key={item.id} type="button" onClick={() => void openNotification(item)}><strong>{item.title}</strong><span>{item.body}</span><time dateTime={item.created_at}>{formatDate(item.created_at)}</time></button>)}
          </div></section>}
        </div><a href="/">К карте <ArrowSquareOut size={14} /></a></div></header>
        {activity.loading && <div className="workspace-loading"><BrandLoader label="Обновляем данные"/></div>}
        {activity.warning && <div role="alert" className="session-warning">Скоро сессия завершится из-за бездействия. Сохраните изменения. <button type="button" onClick={activity.resume}>Продолжить работу</button></div>}
        <div className="admin-page-content">
          {pageError && <div className="admin-alert is-error" role="alert"><span>{pageError}</span><button type="button" onClick={() => setPageError("")} aria-label="Закрыть"><X size={15} /></button></div>}
          {notice && <div className="admin-alert is-success" role="status"><Check size={15} /><span>{notice}</span><button type="button" onClick={() => setNotice("")} aria-label="Закрыть"><X size={15} /></button></div>}
          {view === "overview" && renderOverview()}
          {view === "objects" && renderObjects()}
          {view === "engagement" && <EngagementWorkspace />}
          {view === "inspections" && <InspectionsWorkspace role={user.role === "volunteer" ? "volunteer" : user.role === "monitor" ? "monitor" : "admin"} />}
          {view === "department" && <DepartmentWorkspace agencyName={user.agency_name || "Ведомство"} />}
          {view === "editor" && renderEditor()}
          {view === "categories" && renderCategories()}
          {view === "accounts" && renderAccounts()}
          {view === "audit" && renderAudit()}
        </div>
      </section>
      {auditDetail && <AuditDetail row={auditDetail} close={() => setAuditDetail(null)}/>}
      {guide && <AdminGuide view={view} role={roleLabels[user.role]} allowed={roleViews[user.role]} close={() => setGuide(false)}
        navigate={key => { if (requestView(key as ViewName)) setGuide(false); }}/>}
      {mediaIndex !== null && mediaItems[mediaIndex] && <MediaViewer items={mediaItems.map(item => ({...item,src:previewSrc(item.src)}))} index={mediaIndex} title={editor?.name || "Материалы объекта"}
        select={setMediaIndex} close={() => setMediaIndex(null)} stage={mediaItems[mediaIndex].stage}/>}
      {categoryToDelete && (
        <div className="admin-dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) { setCategoryToDelete(""); setDeleteConfirmation(""); } }}>
          <section ref={confirmRef} className="admin-confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-title">
            <span className="admin-dialog-icon"><Trash size={19} /></span><h2 id="delete-title">Подтвердите удаление</h2><p>{categoryToDelete.startsWith("object:") ? "Объект будет удалён из карты." : `Категория «${categoryToDelete.slice(9)}» будет удалена. Проверьте связанные объекты.`}</p>
            <label>Введите <strong>УДАЛИТЬ</strong><input autoFocus value={deleteConfirmation} onChange={(event) => setDeleteConfirmation(event.target.value)} /></label>
            <div><button className="admin-secondary-button" type="button" onClick={() => { setCategoryToDelete(""); setDeleteConfirmation(""); }}>Отмена</button><button className="admin-danger-button" type="button" disabled={busy || deleteConfirmation !== "УДАЛИТЬ"} onClick={() => categoryToDelete.startsWith("object:") ? deleteObject() : removeCategory()}><Trash size={15} /> Удалить</button></div>
          </section>
        </div>
      )}
    </main>
  );
}

export default AdminApp;
