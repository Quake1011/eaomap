from __future__ import annotations


DELETE_CONFIRM_WORD = "УДАЛИТЬ"


def delete_confirmation_matches(value: object) -> bool:
    normalized = " ".join(str(value or "").strip().upper().split())
    return normalized == DELETE_CONFIRM_WORD
