from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook

from app.data_access import (
    CATEGORIES,
    COORDINATE_METHODS,
    COUNTED_COORDINATE_METHODS,
    DISTRICTS,
    STATUSES,
    create_object,
    fetch_objects_for_map,
    get_object,
    list_categories,
    list_objects,
    update_object,
)


PHOTO_SLOT_COUNT = 4
PHOTO_FIELD_SUFFIXES = ("src", "type", "poster", "alt", "caption", "updated_at", "stage")
PHOTO_SOURCE_FIELDS = tuple(f"photo_{slot}_src" for slot in range(1, PHOTO_SLOT_COUNT + 1))
REGISTRY_ID_FIELD = "registry_id"
CSV_IMPORT_TEMPLATE_FIELDS = (
    "db_id", "registry_id", "name", "category", "district", "locality", "status", "year", "stage",
    "description", "responsible", "customer", "supervisor", "contractor", "progress",
    "start_date", "deadline", "updated_at", "budget", "risk", "approximate_address",
    "source_name", "source_url", "source_date", "verification_status", "coordinate_method", "tags", "latitude", "longitude",
    *(f"photo_{slot}_{suffix}" for slot in range(1, PHOTO_SLOT_COUNT + 1) for suffix in PHOTO_FIELD_SUFFIXES),
)
IMPORT_MAX_FILE_BYTES = 15 * 1024 * 1024
IMPORT_MAX_EXPANDED_BYTES = 100 * 1024 * 1024
IMPORT_MAX_ROWS = 10_000
IMPORT_REQUIRED_FIELDS = ("name", "category", "district", "locality", "status", "year")
IMPORT_CONSTANT_FIELDS = {"status": {"__status_completed__": "Завершен"}}
IMPORT_FIELD_LABELS = {
    "name": "Название объекта",
    "category": "Категория / направление",
    "district": "Муниципалитет",
    "locality": "Населённый пункт или адрес",
    "status": "Статус",
    "year": "Год реализации",
    "stage": "Этап работ",
    "approximate_address": "Адрес",
    "source_name": "Название источника",
    "source_url": "Ссылка на источник",
    "source_date": "Дата источника",
    "description": "Описание",
    "budget": "Стоимость / бюджет",
    "start_date": "Дата начала",
    "deadline": "Срок завершения",
    "contractor": "Подрядчик",
    "latitude": "Широта",
    "longitude": "Долгота",
    "db_id": "ID записи для обновления",
    "registry_id": "ID записи в официальном реестре",
    "verification_status": "Статус проверки",
    "coordinate_method": "Способ проверки координат",
    "tags": "Метки",
    **{
        f"photo_{slot}_{suffix}": f"{label} {slot}"
        for slot in range(1, PHOTO_SLOT_COUNT + 1)
        for suffix, label in {
            "src": "Ссылка на фото или видео",
            "type": "Тип материала",
            "poster": "Ссылка на постер",
            "alt": "Описание изображения",
            "caption": "Подпись к материалу",
            "updated_at": "Дата материала",
            "stage": "Этап работ для материала",
        }.items()
    },
}


def _normalize_header(value: object) -> str:
    text = str(value or "").strip().casefold().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", "", text)


IMPORT_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "db_id": ("db_id",),
    "registry_id": (
        "registry_id", "registry id", "external_id", "external id", "record_id", "record id", "object_id", "object id",
        "id", "ид объекта", "id объекта", "идентификатор объекта", "уникальный идентификатор объекта",
        "идентификатор записи", "id записи", "id в реестре", "ид в реестре", "реестровый номер",
        "номер записи в реестре", "номер объекта в реестре", "код объекта в реестре", "уникальный код объекта",
    ),
    "name": ("name", "название", "наименование", "наименование объекта", "название объекта", "объект", "проект", "наименование проекта", "мероприятие"),
    "category": ("category", "категория", "направление", "сфера", "отрасль", "вид объекта", "тип объекта", "вид работ"),
    "district": ("district", "район", "муниципалитет", "муниципальный район", "муниципальный округ", "муниципальное образование", "муниципальное образование район", "мо"),
    "locality": ("locality", "населенный пункт", "нп", "место расположения", "местонахождение", "адрес", "адрес объекта", "location"),
    "status": ("status", "статус", "статус реализации", "состояние объекта", "состояние"),
    "year": ("year", "год", "год реализации", "год завершения", "год ввода", "год выполнения", "период реализации", "дата завершения"),
    "stage": ("stage", "этап", "этап работ", "стадия", "текущий этап"),
    "approximate_address": ("approximate_address", "точный адрес", "улица и номер"),
    "description": ("description", "описание", "содержание работ", "результат работ", "наименование работ"),
    "responsible": ("responsible", "ответственный", "ответственный орган", "исполнитель"),
    "customer": ("customer", "заказчик", "государственный заказчик"),
    "supervisor": ("supervisor", "контролирующий орган", "технический надзор"),
    "contractor": ("contractor", "подрядчик", "исполнитель работ"),
    "progress": ("progress", "готовность", "процент готовности", "процент выполнения"),
    "start_date": ("start_date", "дата начала", "начало работ"),
    "deadline": ("deadline", "срок завершения", "плановая дата завершения"),
    "updated_at": ("updated_at", "дата обновления", "актуально на"),
    "budget": ("budget", "бюджет", "стоимость", "сумма контракта", "объем финансирования"),
    "risk": ("risk", "риск", "проблема"),
    "source_name": ("source_name", "источник", "название источника", "официальный источник", "документ основание", "наименование документа"),
    "source_url": ("source_url", "ссылка на источник", "ссылка на документ", "url источника"),
    "source_date": ("source_date", "дата источника", "дата документа", "дата публикации"),
    "verification_status": ("verification_status", "статус проверки"),
    "coordinate_method": ("coordinate_method", "способ проверки координат", "метод координат"),
    "tags": ("tags", "метки", "теги"),
    "latitude": ("latitude", "широта", "координата широта"),
    "longitude": ("longitude", "долгота", "координата долгота"),
}
for slot in range(1, PHOTO_SLOT_COUNT + 1):
    IMPORT_HEADER_ALIASES[f"photo_{slot}_src"] = (
        f"photo_{slot}_src", f"photo {slot}", f"photo {slot} url",
        f"фото {slot}", f"фото {slot} ссылка", f"ссылка на фото {slot}",
        f"фотография {slot}", f"ссылка на фотографию {slot}",
        f"изображение {slot}", f"ссылка на изображение {slot}", f"url фото {slot}",
        *(("фото", "фотография", "изображение", "ссылка на фото", "ссылка на изображение", "photo", "image") if slot == 1 else ()),
    )
    IMPORT_HEADER_ALIASES[f"photo_{slot}_type"] = (
        f"photo_{slot}_type", f"тип фото {slot}", f"тип видео {slot}", f"тип медиа {slot}", f"тип материала {slot}",
    )
    IMPORT_HEADER_ALIASES[f"photo_{slot}_poster"] = (f"photo_{slot}_poster", f"постер {slot}", f"постер фото {slot}")
    IMPORT_HEADER_ALIASES[f"photo_{slot}_alt"] = (
        f"photo_{slot}_alt", f"alt фото {slot}", f"описание фото {slot}", f"описание изображения {slot}",
    )
    IMPORT_HEADER_ALIASES[f"photo_{slot}_caption"] = (
        f"photo_{slot}_caption", f"подпись фото {slot}", f"подпись к фото {slot}", f"название фото {slot}",
    )
    IMPORT_HEADER_ALIASES[f"photo_{slot}_updated_at"] = (
        f"photo_{slot}_updated_at", f"дата фото {slot}", f"дата материала {slot}", f"дата съемки {slot}",
    )
    IMPORT_HEADER_ALIASES[f"photo_{slot}_stage"] = (
        f"photo_{slot}_stage", f"этап фото {slot}", f"этап материала {slot}", f"стадия фото {slot}",
    )
IMPORT_HEADER_LOOKUP = {
    _normalize_header(alias): field
    for field, aliases in IMPORT_HEADER_ALIASES.items()
    for alias in aliases
}

_MEDIA_HEADER_MARKERS = ("фото", "фотограф", "изображ", "картин", "снимок", "медиа", "видео", "photo", "image", "picture", "video", "media")
_REGISTRY_ID_HEADER_MARKERS = ("реестров", "идентификатор", "registryid", "externalid", "recordid", "objectid", "кодобъекта", "номерзаписи", "номеробъекта")


def _looks_like_media_header(value: str) -> bool:
    normalized = _normalize_header(value)
    return bool(normalized and any(marker in normalized for marker in _MEDIA_HEADER_MARKERS))


def _looks_like_registry_id_header(value: str) -> bool:
    normalized = _normalize_header(value)
    return bool(normalized and any(marker in normalized for marker in _REGISTRY_ID_HEADER_MARKERS))


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "Да" if value else "Нет"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _unique_headers(values: list[object]) -> list[str]:
    counts: dict[str, int] = {}
    headers: list[str] = []
    for index, value in enumerate(values, start=1):
        base = _cell_text(value) or f"Колонка {index}"
        counts[base] = counts.get(base, 0) + 1
        headers.append(base if counts[base] == 1 else f"{base} ({counts[base]})")
    return headers


def _guess_header_row(rows: list[tuple[int, list[str]]]) -> tuple[int, list[str], dict[str, str]]:
    best: tuple[int, int, int, list[str], dict[str, str]] | None = None
    for row_number, values in rows[:40]:
        headers = _unique_headers(values)
        mapping: dict[str, str] = {}
        for header in headers:
            field = IMPORT_HEADER_LOOKUP.get(_normalize_header(header))
            if field and field not in mapping:
                mapping[field] = header
        score = len(mapping)
        populated_count = sum(bool(value) for value in values)
        if best is None or score > best[0] or (score == best[0] and populated_count > best[2]):
            best = (score, row_number, populated_count, headers, mapping)
        if score >= 4 and "name" in mapping:
            return row_number, headers, mapping
    if best:
        return best[1], best[3], best[4]
    return rows[0][0], _unique_headers(rows[0][1]), {}


def _read_import_upload(file_storage) -> dict[str, object]:
    filename = str(getattr(file_storage, "filename", "") or "")
    suffix = filename.rsplit(".", 1)[-1].casefold() if "." in filename else ""
    payload = file_storage.read(IMPORT_MAX_FILE_BYTES + 1)
    if not payload:
        raise ValueError("Файл импорта пустой.")
    if len(payload) > IMPORT_MAX_FILE_BYTES:
        raise ValueError("Размер файла превышает 15 МБ.")

    if suffix == "csv":
        text = ""
        for encoding in ("utf-8-sig", "utf-8", "cp1251"):
            try:
                text = payload.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if not text:
            raise ValueError("Не удалось прочитать CSV. Сохраните файл в UTF-8 или Windows-1251.")
        try:
            parsed_rows = list(csv.reader(io.StringIO(text, newline=""), dialect=csv.Sniffer().sniff(text[:4096], delimiters=";,")))
        except csv.Error:
            parsed_rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=";"))
        if len(parsed_rows) > IMPORT_MAX_ROWS + 40:
            raise ValueError("В таблице больше 10 000 строк. Разделите файл на части.")
        rows = [(line, [str(value or "").strip() for value in values]) for line, values in enumerate(parsed_rows, start=1) if any(str(value or "").strip() for value in values)]
        source_format = "CSV"
        sheet_name = ""
    elif suffix == "xlsx":
        try:
            with ZipFile(BytesIO(payload)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(entry.file_size for entry in entries) > IMPORT_MAX_EXPANDED_BYTES:
                    raise ValueError("Excel-файл слишком большой после распаковки.")
                if "[Content_Types].xml" not in archive.namelist() or "xl/workbook.xml" not in archive.namelist():
                    raise ValueError("Файл не похож на книгу Excel .xlsx.")
            workbook = load_workbook(BytesIO(payload), read_only=True, data_only=True, keep_links=False)
        except ValueError:
            raise
        except Exception as error:
            raise ValueError("Не удалось открыть Excel-файл. Сохраните его как .xlsx.") from error
        try:
            rows = []
            sheet_name = ""
            best_sheet_score = (-1, -1)
            for worksheet in workbook.worksheets:
                if worksheet.sheet_state != "visible":
                    continue
                if worksheet.max_row and worksheet.max_row > IMPORT_MAX_ROWS + 40:
                    raise ValueError("В таблице больше 10 000 строк. Разделите файл на части.")
                if worksheet.max_column and worksheet.max_column > 250:
                    raise ValueError("В листе Excel больше 250 колонок. Удалите пустые столбцы и сохраните файл.")
                sheet_rows: list[tuple[int, list[str]]] = []
                for row_number, values in enumerate(worksheet.iter_rows(values_only=True), start=1):
                    converted = [_cell_text(value) for value in values]
                    while converted and not converted[-1]:
                        converted.pop()
                    if any(converted):
                        sheet_rows.append((row_number, converted))
                    if len(sheet_rows) > IMPORT_MAX_ROWS + 40:
                        raise ValueError("В таблице больше 10 000 заполненных строк. Разделите файл на части.")
                if sheet_rows:
                    _, detected_headers, detected_mapping = _guess_header_row(sheet_rows)
                    score = (len(detected_mapping), len(detected_headers))
                    if score > best_sheet_score:
                        rows = sheet_rows
                        sheet_name = worksheet.title
                        best_sheet_score = score
        except ValueError:
            raise
        except Exception as error:
            raise ValueError("Не удалось прочитать лист Excel. Проверьте файл и сохраните его как .xlsx.") from error
        finally:
            workbook.close()
        source_format = "XLSX"
    else:
        raise ValueError("Поддерживаются файлы .xlsx и .csv. Старый формат .xls сначала сохраните как .xlsx.")

    if len(rows) < 2:
        raise ValueError("В файле должны быть строка заголовков и хотя бы одна запись.")
    header_row, headers, suggested_mapping = _guess_header_row(rows)
    data_rows: list[tuple[int, dict[str, str]]] = []
    for row_number, values in rows:
        if row_number <= header_row:
            continue
        if len(values) > len(headers) and any(values[len(headers):]):
            raise ValueError(f"Строка {row_number}: значений больше, чем колонок в заголовке.")
        padded = values + [""] * max(0, len(headers) - len(values))
        data_rows.append((row_number, {header: padded[index] for index, header in enumerate(headers)}))
    if not data_rows:
        raise ValueError("После строки заголовков в файле нет записей.")
    return {
        "headers": headers,
        "rows": data_rows,
        "suggested_mapping": suggested_mapping,
        "header_row": header_row,
        "source_format": source_format,
        "sheet_name": sheet_name,
    }


def parse_non_negative_int(value: object, error_message: str, default: int = 0) -> int:
    raw = str(value if value is not None else default).strip()
    if not raw:
        return default
    try:
        return max(0, int(raw))
    except ValueError as error:
        raise ValueError(error_message) from error

def parse_object_values(
    values,
    *,
    available_categories: list[str] | None = None,
    existing: dict[str, object] | None = None,
) -> dict[str, object]:
    available_category_values = list(available_categories or list_categories())
    default_category = (
        str(existing.get("category", "")).strip()
        if existing and str(existing.get("category", "")).strip()
        else (available_category_values[0] if available_category_values else CATEGORIES[0])
    )
    default_district = (
        str(existing.get("district", "")).strip()
        if existing and str(existing.get("district", "")).strip()
        else DISTRICTS[0]
    )
    default_status = (
        str(existing.get("status", "")).strip()
        if existing and str(existing.get("status", "")).strip()
        else STATUSES[0]
    )

    def field_value(name: str, default: object = "") -> str:
        fallback = existing.get(name, default) if existing else default
        return str(values.get(name, fallback) or "").strip()

    def photo_field_value(name: str, fallback: object = "") -> str:
        value = values.get(name)
        if value is None or not str(value).strip():
            value = fallback
        return str(value or "").strip()

    name = field_value("name")
    category = field_value("category", default_category) or default_category
    district = field_value("district", default_district) or default_district
    locality = field_value("locality")
    approximate_address = field_value("approximate_address")
    status = field_value("status", default_status) or default_status
    year = field_value("year")
    stage = field_value("stage")
    registry_id = str(values.get(REGISTRY_ID_FIELD) or (existing.get(REGISTRY_ID_FIELD, "") if existing else "")).strip()[:180]
    source_name = field_value("source_name")[:240]
    source_url = field_value("source_url")[:1000]
    source_date = field_value("source_date")[:40]
    verification_status = field_value("verification_status", existing.get("verification_status", "unverified") if existing else "unverified").lower()
    coordinate_method = field_value(
        "coordinate_method",
        existing.get("coordinate_method", "unknown") if existing else "unknown",
    ).lower() or "unknown"

    if not name:
        raise ValueError("Название объекта обязательно.")
    if not category:
        raise ValueError("Укажите категорию.")
    if available_category_values and category not in available_category_values and len(category) < 2:
        raise ValueError("Название категории слишком короткое.")
    if district not in DISTRICTS:
        raise ValueError("Муниципалитет выбран некорректно.")
    if status not in STATUSES:
        raise ValueError("Статус выбран некорректно.")
    if not locality:
        raise ValueError("Укажите населённый пункт.")
    if not year:
        raise ValueError("Укажите год.")
    if not stage:
        raise ValueError("Укажите текущий этап.")
    if verification_status not in {"unverified", "verified", "demo"}:
        raise ValueError("Выберите корректный статус проверки данных.")
    if coordinate_method not in COORDINATE_METHODS:
        raise ValueError("Выберите корректное основание координатной привязки.")
    if verification_status == "verified" and (not source_name or not source_date):
        raise ValueError("Для подтверждённой записи укажите источник и дату документа.")
    if source_url and not source_url.lower().startswith(("https://", "http://")):
        raise ValueError("Ссылка на источник должна начинаться с http:// или https://.")

    progress_default = existing.get("progress", 0) if existing else 0
    progress = min(100, parse_non_negative_int(values.get("progress", progress_default), "Прогресс должен быть числом от 0 до 100."))

    tags_source = field_value("tags", ", ".join(str(tag).strip() for tag in list(existing.get("tags", []) or []) if str(tag).strip()) if existing else "")
    tags = [
        token.strip()
        for token in tags_source.replace(";", ",").split(",")
        if token.strip()
    ]

    existing_photos = list(existing.get("photos", []) or []) if existing else []
    while len(existing_photos) < PHOTO_SLOT_COUNT:
        existing_photos.append(blank_photo_slot())
    photos: list[dict[str, str]] = []
    for index in range(PHOTO_SLOT_COUNT):
        slot = index + 1
        base_photo = existing_photos[index] or {}
        photo = {
            "src": photo_field_value(f"photo_{slot}_src", base_photo.get("src", "")),
            "type": "video" if photo_field_value(f"photo_{slot}_type", base_photo.get("type", "image")).lower() in {"video", "видео", "ролик"} else "image",
            "poster": photo_field_value(f"photo_{slot}_poster", base_photo.get("poster", "")),
            "alt": photo_field_value(f"photo_{slot}_alt", base_photo.get("alt", "")),
            "caption": photo_field_value(f"photo_{slot}_caption", base_photo.get("caption", "")),
            "updated_at": photo_field_value(f"photo_{slot}_updated_at", base_photo.get("updated_at", "")),
            "stage": photo_field_value(f"photo_{slot}_stage", base_photo.get("stage", "")) or stage,
        }
        if any(photo.values()):
            if not photo["alt"]:
                photo["alt"] = name
            if not photo["caption"]:
                photo["caption"] = f"{name} · {locality}"
            photos.append(photo)

    latitude_raw = field_value("latitude", "" if not existing or existing.get("latitude") is None else existing.get("latitude"))
    longitude_raw = field_value("longitude", "" if not existing or existing.get("longitude") is None else existing.get("longitude"))
    try:
        latitude = float(latitude_raw.replace(",", ".")) if latitude_raw else None
        longitude = float(longitude_raw.replace(",", ".")) if longitude_raw else None
    except ValueError as error:
        raise ValueError("Широта и долгота должны быть числами.") from error

    if latitude is not None and not (45.0 <= latitude <= 55.0):
        raise ValueError("Широта выходит за допустимые границы ЕАО.")
    if longitude is not None and not (128.0 <= longitude <= 136.0):
        raise ValueError("Долгота выходит за допустимые границы ЕАО.")
    if (latitude is None) != (longitude is None):
        raise ValueError("Укажите обе координаты или оставьте обе пустыми.")
    if verification_status == "demo":
        coordinate_method = "demo"
    elif latitude is None or coordinate_method == "demo":
        coordinate_method = "unknown"

    likes_default = existing.get("likes", 0) if existing else 0
    dislikes_default = existing.get("dislikes", 0) if existing else 0

    return {
        "name": name,
        "category": category,
        "district": district,
        "locality": locality,
        "status": status,
        "year": year,
        "stage": stage,
        REGISTRY_ID_FIELD: registry_id,
        "description": field_value("description"),
        "responsible": field_value("responsible"),
        "customer": field_value("customer"),
        "supervisor": field_value("supervisor"),
        "contractor": field_value("contractor"),
        "progress": progress,
        "start_date": field_value("start_date"),
        "deadline": field_value("deadline"),
        "updated_at": field_value("updated_at"),
        "budget": field_value("budget"),
        "risk": field_value("risk"),
        "approximate_address": approximate_address,
        "source_name": source_name,
        "source_url": source_url,
        "source_date": source_date,
        "verification_status": verification_status,
        "coordinate_method": coordinate_method,
        "tags": tags,
        "photos": photos,
        "likes": parse_non_negative_int(values.get("likes", likes_default), "Количество лайков должно быть числом.", likes_default),
        "dislikes": parse_non_negative_int(values.get("dislikes", dislikes_default), "Количество дизлайков должно быть числом.", dislikes_default),
        "map_x": None,
        "map_y": None,
        "latitude": latitude,
        "longitude": longitude,
    }

def _normalize_import_category(value: str) -> str:
    normalized = _normalize_header(value)
    for category in CATEGORIES:
        if _normalize_header(category) == normalized:
            return category
    keyword_groups = (
        (("образован", "школ", "детсад", "детскийсад"), "Образование"),
        (("здрав", "медицин", "фельдшер", "фап", "поликлиник", "больниц"), "Здравоохранение"),
        (("дорог", "мост", "уличнодорожн"), "Дороги"),
        (("жкх", "водоснаб", "водоотвед", "теплоснаб", "коммуналь", "канализац", "газификац"), "ЖКХ"),
        (("культур", "библиотек", "домкультур", "дк"), "Культура"),
        (("спорт", "спортивн", "стадион", "спортплощад"), "Спорт"),
        (("благоустрой", "общественн", "парк", "сквер", "площадь"), "Общественные пространства"),
    )
    matches = {category for keywords, category in keyword_groups if any(keyword in normalized for keyword in keywords)}
    if len(matches) == 1:
        return matches.pop()
    return value


def _normalize_import_district(value: str) -> str:
    normalized = _normalize_header(value)
    if "биробиджан" in normalized and ("город" in normalized or "округ" in normalized or normalized in {"биробиджан", "гбиробиджан"}):
        return DISTRICTS[0]
    matches = []
    for district in DISTRICTS[1:]:
        root = _normalize_header(district.split()[0])
        if normalized == _normalize_header(district) or (root and root in normalized):
            matches.append(district)
    if len(matches) == 1:
        return matches[0]
    return value


def _normalize_import_status(value: str) -> str:
    normalized = _normalize_header(value)
    for status in STATUSES:
        if _normalize_header(status) == normalized:
            return status
    if normalized.startswith(("заверш", "выполн", "реализован", "сдан", "введен")):
        return "Завершен"
    if normalized.startswith(("вработе", "строительств", "реализуется", "выполняется", "впроцессе")):
        return "В работе"
    if normalized.startswith(("план", "запланирован", "предусмотрен")):
        return "План"
    if normalized.startswith(("пауза", "приостановлен")):
        return "Пауза"
    synonyms = {
        "завершен": "Завершен", "завершено": "Завершен", "выполнен": "Завершен",
        "реализован": "Завершен", "сдан": "Завершен", "введен": "Завершен",
        "строительство": "В работе", "реализуется": "В работе", "выполняется": "В работе",
        "запланирован": "План", "планируется": "План", "предусмотрен": "План",
        "приостановлен": "Пауза", "приостановлено": "Пауза",
    }
    return synonyms.get(normalized, value)


def import_objects_csv(
    file_storage,
    *,
    commit: bool = True,
    field_mapping: dict[str, str] | None = None,
) -> dict[str, object]:
    imported = _read_import_upload(file_storage)
    headers = list(imported["headers"])
    suggested_mapping = dict(imported["suggested_mapping"])
    mapping = dict(suggested_mapping)
    valid_fields = set(CSV_IMPORT_TEMPLATE_FIELDS)
    for raw_field, raw_header in (field_mapping or {}).items():
        field = str(raw_field)
        header = str(raw_header or "")
        if field not in valid_fields:
            continue
        if not header:
            mapping.pop(field, None)
        elif header in IMPORT_CONSTANT_FIELDS.get(field, {}):
            mapping[field] = header
        elif header not in headers:
            raise ValueError(f"Выбранная колонка для поля «{IMPORT_FIELD_LABELS.get(field, field)}» не найдена в файле.")
        else:
            mapping[field] = header

    missing_fields = [field for field in IMPORT_REQUIRED_FIELDS if field not in mapping]
    photo_mapping_reviewed = any(field in PHOTO_SOURCE_FIELDS for field in (field_mapping or {}))
    registry_mapping_reviewed = REGISTRY_ID_FIELD in (field_mapping or {})
    mapped_headers = set(mapping.values())
    unmapped_media_headers = [
        header for header in headers
        if header not in mapped_headers and _looks_like_media_header(header)
    ]
    needs_photo_mapping = bool(unmapped_media_headers) and not photo_mapping_reviewed
    unmapped_registry_headers = [
        header for header in headers
        if header not in mapped_headers and _looks_like_registry_id_header(header)
    ]
    needs_registry_mapping = bool(unmapped_registry_headers) and not registry_mapping_reviewed
    metadata = {
        "source_format": imported["source_format"],
        "sheet_name": imported["sheet_name"],
        "header_row": imported["header_row"],
        "total_rows": len(imported["rows"]),
        "headers": headers,
        "mapping": mapping,
        "field_labels": IMPORT_FIELD_LABELS,
        "photo_source_fields": list(PHOTO_SOURCE_FIELDS),
        "unmapped_media_headers": unmapped_media_headers,
        "registry_id_field": REGISTRY_ID_FIELD,
        "unmapped_registry_headers": unmapped_registry_headers,
    }
    if missing_fields or needs_photo_mapping or needs_registry_mapping:
        if commit:
            if missing_fields:
                labels = ", ".join(IMPORT_FIELD_LABELS.get(field, field) for field in missing_fields)
                raise ValueError(f"Не сопоставлены обязательные колонки: {labels}. Откройте импорт в современной панели и укажите соответствие.")
            raise ValueError("Проверьте сопоставление ID реестра и медиаколонок в современной панели импорта.")
        return {
            "needs_mapping": True,
            "missing_fields": missing_fields,
            "needs_photo_mapping": needs_photo_mapping,
            "needs_registry_mapping": needs_registry_mapping,
            "suggested_mapping": suggested_mapping,
            **metadata,
        }

    existing_object_list = fetch_objects_for_map()
    existing_objects = {int(item["db_id"]): item for item in existing_object_list}
    existing_by_registry_id = {
        str(item.get(REGISTRY_ID_FIELD, "")).strip(): item
        for item in existing_object_list
        if str(item.get(REGISTRY_ID_FIELD, "")).strip()
    }
    seen_object_ids: set[int] = set()
    seen_registry_ids: set[str] = set()
    available_categories = list_categories()
    queued_updates: list[tuple[int | None, dict[str, object]]] = []
    created = 0
    updated = 0
    skipped = 0
    geocoded = 0
    verified = 0
    updated_by_registry_id = 0
    created_without_registry_id = 0
    with_photos = 0
    with_videos = 0
    preview_rows: list[dict[str, object]] = []

    for line_number, raw_row in imported["rows"]:
        row = {
            field: IMPORT_CONSTANT_FIELDS.get(field, {}).get(header, str(raw_row.get(header, "") or "").strip())
            for field, header in mapping.items()
        }
        if row.get("category"):
            row["category"] = _normalize_import_category(row["category"])
        if row.get("district"):
            row["district"] = _normalize_import_district(row["district"])
        if row.get("status"):
            row["status"] = _normalize_import_status(row["status"])
        if row.get("year"):
            years = list(dict.fromkeys(re.findall(r"20\d{2}", row["year"])))
            if len(years) > 1:
                raise ValueError(f"Строка {line_number}: в поле года указан диапазон ({row['year']}). Укажите год реализации отдельным значением.")
            if years:
                row["year"] = years[0]
        if not row.get("stage") and row.get("status"):
            row["stage"] = row["status"]
        if not any(row.values()):
            skipped += 1
            continue
        object_id: int | None = None
        existing = None
        registry_id_raw = str(row.get(REGISTRY_ID_FIELD, "") or "").strip()
        if registry_id_raw:
            if registry_id_raw in seen_registry_ids:
                raise ValueError(f"Строка {line_number}: ID реестра «{registry_id_raw}» повторяется в файле.")
            seen_registry_ids.add(registry_id_raw)
        registry_match = existing_by_registry_id.get(registry_id_raw) if registry_id_raw else None
        object_id_raw = row.get("db_id", "")
        if object_id_raw:
            try:
                object_id = int(object_id_raw)
            except ValueError as error:
                raise ValueError(f"Строка {line_number}: некорректный db_id.") from error
            if registry_match and int(registry_match["db_id"]) != object_id:
                raise ValueError(f"Строка {line_number}: db_id и ID реестра указывают на разные объекты.")
            if object_id in seen_object_ids:
                raise ValueError(f"Строка {line_number}: db_id={object_id} повторяется в CSV.")
            seen_object_ids.add(object_id)
            existing = existing_objects.get(object_id)
            if not existing:
                raise ValueError(f"Строка {line_number}: объект с db_id={object_id} не найден.")
        elif registry_match:
            object_id = int(registry_match["db_id"])
            existing = registry_match
            if object_id in seen_object_ids:
                raise ValueError(f"Строка {line_number}: ID реестра соответствует уже указанному db_id={object_id}.")
            seen_object_ids.add(object_id)
        else:
            for required_value in ("category", "district", "status"):
                if not row.get(required_value):
                    raise ValueError(
                        f"Строка {line_number}: заполните поле {required_value} для новой записи."
                    )
        try:
            payload = parse_object_values(row, available_categories=available_categories, existing=existing)
        except ValueError as error:
            raise ValueError(f"Строка {line_number}: {error}") from error
        if payload["category"] not in available_categories:
            available_categories.append(str(payload["category"]))
        queued_updates.append((object_id, payload))
        action = "update" if object_id is not None else "create"
        created += action == "create"
        updated += action == "update"
        updated_by_registry_id += action == "update" and not object_id_raw and bool(registry_id_raw)
        created_without_registry_id += action == "create" and not registry_id_raw
        has_coordinates = payload.get("latitude") is not None and payload.get("longitude") is not None
        counted_coordinates = has_coordinates and payload.get("coordinate_method") in COUNTED_COORDINATE_METHODS
        geocoded += counted_coordinates
        verified += payload.get("verification_status") == "verified"
        object_photos = [photo for photo in payload.get("photos", []) if str(photo.get("src", "")).strip()]
        photo_count = sum(1 for photo in object_photos if photo.get("type") != "video")
        video_count = sum(1 for photo in object_photos if photo.get("type") == "video")
        with_photos += photo_count > 0
        with_videos += video_count > 0
        if len(preview_rows) < 8:
            preview_rows.append({
                "line": line_number,
                "action": action,
                "name": payload["name"],
                "locality": payload["locality"],
                "district": payload["district"],
                "category": payload["category"],
                "year": payload["year"],
                "verification_status": payload["verification_status"],
                "has_coordinates": has_coordinates,
                "counted_coordinates": counted_coordinates,
                "coordinate_method": payload["coordinate_method"],
                "photo_count": photo_count,
                "video_count": video_count,
            })

    if not queued_updates:
        raise ValueError("В таблице нет заполненных строк для импорта.")

    if commit:
        for object_id, payload in queued_updates:
            if object_id:
                update_object(object_id, payload)
            else:
                create_object(payload)

    return {
        "created": created,
        "updated": updated,
        "updated_by_registry_id": updated_by_registry_id,
        "created_without_registry_id": created_without_registry_id,
        "skipped": skipped,
        "geocoded": geocoded,
        "verified": verified,
        "with_photos": with_photos,
        "with_videos": with_videos,
        "preview": preview_rows,
        "needs_mapping": False,
        **metadata,
    }

def blank_object_form_state() -> dict[str, object]:
    available_categories = list_categories()
    return {
        "db_id": None,
        "name": "",
        "category": available_categories[0] if available_categories else CATEGORIES[0],
        "district": DISTRICTS[0],
        "locality": "",
        "approximate_address": "",
        REGISTRY_ID_FIELD: "",
        "source_name": "",
        "source_url": "",
        "source_date": "",
        "verification_status": "unverified",
        "coordinate_method": "unknown",
        "status": STATUSES[0],
        "year": "2026",
        "stage": "",
        "description": "",
        "responsible": "",
        "customer": "",
        "supervisor": "",
        "contractor": "",
        "progress": 0,
        "start_date": "",
        "deadline": "",
        "updated_at": "",
        "budget": "",
        "risk": "",
        "tags_text": "",
        "latitude": "",
        "longitude": "",
        "photos": [blank_photo_slot() for _ in range(PHOTO_SLOT_COUNT)],
    }

def blank_photo_slot() -> dict[str, str]:
    return {"src": "", "type": "image", "poster": "", "alt": "", "caption": "", "updated_at": "", "stage": ""}

def object_form_state(item: dict[str, object]) -> dict[str, object]:
    state = blank_object_form_state()
    state.update(
        {
            "db_id": item.get("db_id"),
            "name": item.get("name", ""),
            "category": item.get("category", state["category"]),
            "district": item.get("district", DISTRICTS[0]),
            "locality": item.get("locality", ""),
            "approximate_address": item.get("approximate_address", ""),
            REGISTRY_ID_FIELD: item.get(REGISTRY_ID_FIELD, ""),
            "source_name": item.get("source_name", ""),
            "source_url": item.get("source_url", ""),
            "source_date": item.get("source_date", ""),
            "verification_status": item.get("verification_status", "unverified"),
            "coordinate_method": item.get("coordinate_method", "unknown"),
            "status": item.get("status", STATUSES[0]),
            "year": item.get("year", ""),
            "stage": item.get("stage", ""),
            "description": item.get("description", ""),
            "responsible": item.get("responsible", ""),
            "customer": item.get("customer", ""),
            "supervisor": item.get("supervisor", ""),
            "contractor": item.get("contractor", ""),
            "progress": item.get("progress", 0),
            "start_date": item.get("start_date", ""),
            "deadline": item.get("deadline", ""),
            "updated_at": item.get("updated_at", ""),
            "budget": item.get("budget", ""),
            "risk": item.get("risk", ""),
            "tags_text": ", ".join(item.get("tags", []) or []),
            "latitude": "" if item.get("latitude") is None else item.get("latitude"),
            "longitude": "" if item.get("longitude") is None else item.get("longitude"),
        }
    )
    photos = list(item.get("photos", []) or [])
    while len(photos) < PHOTO_SLOT_COUNT:
        photos.append(blank_photo_slot())
    state["photos"] = photos[:PHOTO_SLOT_COUNT]
    return state

def object_form_state_from_request(form, object_id: int | None = None) -> dict[str, object]:
    state = blank_object_form_state()
    available_categories = list_categories()
    default_category = available_categories[0] if available_categories else CATEGORIES[0]
    state.update(
        {
            "db_id": object_id,
            "name": str(form.get("name", "")).strip(),
            "category": str(form.get("category", default_category)).strip() or default_category,
            "district": str(form.get("district", DISTRICTS[0])).strip() or DISTRICTS[0],
            "locality": str(form.get("locality", "")).strip(),
            "approximate_address": str(form.get("approximate_address", "")).strip(),
            REGISTRY_ID_FIELD: str(form.get(REGISTRY_ID_FIELD, "")).strip()[:180],
            "source_name": str(form.get("source_name", "")).strip(),
            "source_url": str(form.get("source_url", "")).strip(),
            "source_date": str(form.get("source_date", "")).strip(),
            "verification_status": str(form.get("verification_status", "unverified")).strip(),
            "coordinate_method": str(form.get("coordinate_method", "unknown")).strip(),
            "status": str(form.get("status", STATUSES[0])).strip() or STATUSES[0],
            "year": str(form.get("year", "")).strip(),
            "stage": str(form.get("stage", "")).strip(),
            "description": str(form.get("description", "")).strip(),
            "responsible": str(form.get("responsible", "")).strip(),
            "customer": str(form.get("customer", "")).strip(),
            "supervisor": str(form.get("supervisor", "")).strip(),
            "contractor": str(form.get("contractor", "")).strip(),
            "progress": str(form.get("progress", "0")).strip() or "0",
            "start_date": str(form.get("start_date", "")).strip(),
            "deadline": str(form.get("deadline", "")).strip(),
            "updated_at": str(form.get("updated_at", "")).strip(),
            "budget": str(form.get("budget", "")).strip(),
            "risk": str(form.get("risk", "")).strip(),
            "tags_text": str(form.get("tags_text", "")).strip(),
            "latitude": str(form.get("latitude", "")).strip(),
            "longitude": str(form.get("longitude", "")).strip(),
        }
    )
    state["photos"] = []
    for index in range(PHOTO_SLOT_COUNT):
        slot_number = index + 1
        state["photos"].append(
            {
                "src": str(form.get(f"photo_{slot_number}_src", "")).strip(),
                "type": str(form.get(f"photo_{slot_number}_type", "image")).strip(),
                "poster": str(form.get(f"photo_{slot_number}_poster", "")).strip(),
                "alt": str(form.get(f"photo_{slot_number}_alt", "")).strip(),
                "caption": str(form.get(f"photo_{slot_number}_caption", "")).strip(),
                "updated_at": str(form.get(f"photo_{slot_number}_updated_at", "")).strip(),
                "stage": str(form.get(f"photo_{slot_number}_stage", "")).strip(),
            }
        )
    return state

def parse_object_form(form, existing: dict[str, object] | None = None) -> dict[str, object]:
    form_values = dict(form.items())
    form_values["tags"] = str(form.get("tags_text", "")).strip()
    return parse_object_values(form_values, available_categories=list_categories(), existing=existing)

def admin_json_form(payload: dict[str, object]) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_key, raw_value in payload.items():
        key = str(raw_key)
        if key == "photos" or isinstance(raw_value, dict):
            continue
        if key == "tags":
            if "tags_text" in payload:
                continue
            key = "tags_text"
        if isinstance(raw_value, list):
            raw_value = ", ".join(str(item) for item in raw_value)
        values[key] = "" if raw_value is None else str(raw_value)

    photos = payload.get("photos")
    if isinstance(photos, list):
        for index in range(PHOTO_SLOT_COUNT):
            photo = photos[index] if index < len(photos) and isinstance(photos[index], dict) else {}
            for field in ("src", "type", "poster", "alt", "caption", "updated_at", "stage"):
                values[f"photo_{index + 1}_{field}"] = str(photo.get(field, "") or "")
    return values
