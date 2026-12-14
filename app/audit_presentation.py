from __future__ import annotations

import json


AUDIT_ACTION_LABELS = {
    "login_success": "Успешный вход",
    "login_failed": "Неудачный вход",
    "logout": "Выход из админки",
    "object_create": "Создание объекта",
    "object_update": "Изменение объекта",
    "object_delete": "Удаление объекта",
    "category_create": "Создание категории",
    "category_rename": "Переименование категории",
    "category_style": "Оформление категории",
    "category_delete": "Удаление категории",
    "map_regenerate": "Пересборка карты",
    "public_feedback_vote": "Публичное голосование",
    "public_review_moderated": "Проверка отзыва",
    "public_report_updated": "Обработка сообщения",
    "poll_create": "Создание голосования",
    "poll_status_change": "Изменение голосования",
    "project_activity_create": "Добавление результата проекта",
    "project_activity_review": "Проверка результата проекта",
    "demo_reseed": "Перезагрузка демо-данных",
    "objects_csv_import": "Импорт объектов из CSV",
    "objects_csv_export": "Экспорт объектов в CSV",
    "media_upload": "Загрузка фото или видео",
    "admin_account_create": "Создание учётной записи",
    "admin_account_update": "Изменение учётной записи",
    "admin_account_delete": "Удаление учётной записи",
}

AUDIT_ENTITY_TYPE_LABELS = {
    "session": "Сессия",
    "object": "Объект",
    "category": "Категория",
    "map": "Карта",
    "seed": "Демо-данные",
    "review": "Отзыв",
    "report": "Сообщение",
    "poll": "Голосование",
    "media": "Медиафайл",
    "project_activity": "Результат проекта",
    "admin_account": "Учётная запись",
    "system": "Система",
}

AUDIT_ACTOR_LABELS = {
    "public": "Публичный доступ",
    "system": "Система",
}

AUDIT_DETAIL_KEY_LABELS = {
    "vote": "голос",
    "state": "состояние",
    "source": "источник",
    "deleted": "удалено",
    "old_name": "старое_название",
    "new_name": "новое_название",
    "merged": "объединено",
    "affected_objects": "затронуто_объектов",
    "affected_audit_rows": "затронуто_событий_аудита",
    "target_objects": "количество_объектов",
    "reason": "причина",
    "note": "примечание",
    "created_fields": "созданные_поля",
    "changed_fields": "изменённые_поля",
    "role": "роль",
    "password_reset": "пароль_сброшен",
}

AUDIT_DETAIL_VALUE_LABELS = {
    "like": "за",
    "dislike": "против",
    "created": "создано",
    "already_voted": "голос уже учтён",
    "rate_limited": "ограничено по частоте",
    "invalid_credentials": "неверный логин или пароль",
    "public_map": "публичная карта",
    "admin": "админка",
    "public": "публичный доступ",
    "true": "да",
    "false": "нет",
}


def translate_audit_action(action: str | object) -> str:
    raw = str(action or "").strip()
    return AUDIT_ACTION_LABELS.get(raw, raw or "—")


def translate_audit_entity_type(entity_type: str | object) -> str:
    raw = str(entity_type or "").strip()
    return AUDIT_ENTITY_TYPE_LABELS.get(raw, raw or "—")


def translate_audit_actor(username: str | object) -> str:
    raw = str(username or "").strip()
    if not raw:
        return "Система"
    return AUDIT_ACTOR_LABELS.get(raw, raw)


def translate_audit_detail_value(value: object) -> object:
    if isinstance(value, dict):
        return {
            AUDIT_DETAIL_KEY_LABELS.get(str(key), str(key)): translate_audit_detail_value(inner_value)
            for key, inner_value in value.items()
        }
    if isinstance(value, list):
        return [translate_audit_detail_value(item) for item in value]
    if isinstance(value, bool):
        return AUDIT_DETAIL_VALUE_LABELS["true" if value else "false"]
    if isinstance(value, str):
        return AUDIT_DETAIL_VALUE_LABELS.get(value, value)
    return value


def format_audit_details(details: object) -> str:
    translated = translate_audit_detail_value(details)
    return json.dumps(translated, ensure_ascii=False, indent=2)
