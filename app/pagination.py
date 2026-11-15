from __future__ import annotations


def build_pagination_items(page: int, total_pages: int) -> list[int | None]:
    if total_pages <= 1:
        return [1]
    if total_pages <= 7:
        return list(range(1, total_pages + 1))

    items: list[int | None] = [1]
    start = max(2, page - 1)
    end = min(total_pages - 1, page + 1)

    if start > 2:
        items.append(None)
    for current in range(start, end + 1):
        items.append(current)
    if end < total_pages - 1:
        items.append(None)
    items.append(total_pages)
    return items


def parse_positive_int(value: object, default: int) -> int:
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default
