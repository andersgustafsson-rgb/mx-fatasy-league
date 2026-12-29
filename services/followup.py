"""Internal admin follow-up lists: parse, serialize, import, report."""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

STATUSES = ("Ej påbörjad", "Pågår", "Väntar", "Klar")
ITEM_TYPES = ("task", "info")
MONTHS_SV = (
    "jan",
    "feb",
    "mar",
    "apr",
    "maj",
    "jun",
    "jul",
    "aug",
    "sep",
    "okt",
    "nov",
    "dec",
)

_CODE_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:punkt\s*)?([A-Za-zÅÄÖåäö]{1,3}\d{1,3})\b[\.\:\)\-–]?\s*(.*)$",
    re.IGNORECASE,
)
_CATEGORY_RE = re.compile(r"^\s*(?:kategori|category)\s*[:\-]\s*(.+)$", re.IGNORECASE)
_ORDER_RE = re.compile(
    r"\b(?:order(?:nummer|nr)?|ordernr)\s*[:.#]?\s*([A-Za-z0-9][A-Za-z0-9\-]{2,})",
    re.IGNORECASE,
)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_INFO_HEADING_RE = re.compile(
    r"^\s*(?:bra att veta|information|bakgrund|info|förklaring(?:ar)?|"
    r"priser|prislista|pris)\s*[:.\-–]?\s*(.*)$",
    re.IGNORECASE,
)


def today_tab_title(today: date | None = None) -> str:
    d = today or date.today()
    return f"{d.day} {MONTHS_SV[d.month - 1]}"


def normalize_status(value: Any) -> str:
    text = str(value or "").strip()
    for status in STATUSES:
        if text.lower() == status.lower():
            return status
    return "Ej påbörjad"


def normalize_type(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in ("info", "information"):
        return "info"
    return "task"


def type_of(raw: dict[str, Any] | None) -> str:
    data = raw or {}
    if "type" not in data and "item_type" not in data:
        return "task"
    return normalize_type(data.get("type") or data.get("item_type"))


def is_info_item(task: Any) -> bool:
    if isinstance(task, dict):
        return normalize_type(task.get("type") or task.get("item_type")) == "info"
    return normalize_type(getattr(task, "item_type", None) or getattr(task, "type", None)) == "info"


def _looks_like_info_heading(line: str) -> bool:
    return bool(_INFO_HEADING_RE.match(line or ""))


def parse_pasted_list(raw: str) -> list[dict[str, str]]:
    """Split a pasted mail/document into task drafts. Does not write anything."""
    text = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []

    lines = text.split("\n")
    blocks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    found_code = False
    found_info_heading = False

    for line in lines:
        if _looks_like_info_heading(line):
            found_info_heading = True
            if current:
                blocks.append(current)
            current = {"code": "", "type": "info", "lines": [line.strip()]}
            continue
        match = _CODE_RE.match(line)
        if match:
            found_code = True
            if current:
                blocks.append(current)
            current = {
                "code": match.group(1).upper(),
                "type": "task",
                "lines": [match.group(2)] if match.group(2).strip() else [],
            }
            continue
        if current is None:
            if line.strip():
                current = {"code": "", "type": "info", "lines": [line]}
            continue
        current["lines"].append(line)

    if current:
        blocks.append(current)

    if not found_code and not found_info_heading:
        blocks = []
        chunks = re.split(r"\n\s*\n", text)
        for idx, chunk in enumerate(chunks, start=1):
            chunk = chunk.strip()
            if chunk:
                blocks.append({"code": f"P{idx}", "type": "task", "lines": chunk.split("\n")})
    elif found_code:
        for block in blocks:
            if not block.get("code"):
                block["type"] = "info"

    tasks: list[dict[str, str]] = []
    used: set[str] = set()
    info_n = 0
    for idx, block in enumerate(blocks, start=1):
        item_type = normalize_type(block.get("type"))
        raw_code = (block.get("code") or "").strip().upper()
        if raw_code:
            code = raw_code
        elif item_type == "info":
            info_n += 1
            code = f"I{info_n}"
        else:
            code = f"P{idx}"
        base = code
        n = 2
        while code in used:
            code = f"{base}-{n}"
            n += 1
        used.add(code)
        category, description, order_number, task_date = _split_fields(block.get("lines") or [])
        if not description and not category and not order_number and not task_date:
            continue
        if item_type != "info" and _looks_like_info_heading(description.split("\n", 1)[0] if description else ""):
            item_type = "info"
        tasks.append(
            {
                "id": code,
                "type": item_type,
                "orderNumber": order_number,
                "date": task_date,
                "category": category,
                "description": description,
                "status": "Ej påbörjad",
                "owner": "",
                "comment": "",
            }
        )
    return tasks


def _split_category(lines: list[str]) -> tuple[str, str]:
    category, description, _order, _date = _split_fields(lines)
    return category, description


def _split_fields(lines: list[str]) -> tuple[str, str, str, str]:
    cleaned = [ln.rstrip() for ln in lines]
    while cleaned and not cleaned[0].strip():
        cleaned.pop(0)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    category = ""
    if cleaned:
        match = _CATEGORY_RE.match(cleaned[0])
        if match:
            category = match.group(1).strip()[:120]
            cleaned = cleaned[1:]
    order_number = ""
    task_date = ""
    kept: list[str] = []
    for line in cleaned:
        text = line
        if not order_number:
            match = _ORDER_RE.search(text)
            if match:
                order_number = match.group(1).strip()[:40]
                text = (text[: match.start()] + text[match.end() :]).strip(" \t-–:.")
        if not task_date:
            match = _DATE_RE.search(text)
            if match:
                task_date = match.group(1)
                text = (text[: match.start()] + text[match.end() :]).strip(" \t-–:.")
        if text.strip():
            kept.append(text)
    if not category:
        for idx, line in enumerate(kept):
            match = _CATEGORY_RE.match(line)
            if match:
                category = match.group(1).strip()[:120]
                kept.pop(idx)
                break
    description = "\n".join(kept).strip()
    return category, description, order_number, task_date


def order_number_of(raw: dict[str, Any] | None) -> str:
    data = raw or {}
    return str(data.get("orderNumber") or data.get("order_number") or "").strip()[:40]


def date_of(raw: dict[str, Any] | None) -> str:
    data = raw or {}
    return str(data.get("date") or "").strip()[:32]


def task_to_dict(task) -> dict[str, Any]:
    return {
        "db_id": task.id,
        "id": task.code,
        "orderNumber": getattr(task, "order_number", None) or "",
        "date": getattr(task, "date", None) or "",
        "category": task.category or "",
        "description": task.description or "",
        "status": task.status or "Ej påbörjad",
        "owner": task.owner or "",
        "comment": task.comment or "",
        "type": normalize_type(getattr(task, "item_type", None)),
        "updated_at": _iso(task.updated_at),
        "updated_by": task.updated_by or "",
    }


def tab_to_dict(tab, include_tasks: bool = True) -> dict[str, Any]:
    tasks = list(tab.tasks or [])
    work = [t for t in tasks if not is_info_item(t)]
    done = sum(1 for t in work if t.status == "Klar")
    payload = {
        "db_id": tab.id,
        "id": str(tab.id),
        "title": tab.title,
        "tabTitle": tab.title,
        "archived": bool(tab.archived),
        "done": done,
        "total": len(work),
        "item_count": len(tasks),
        "updated_at": _iso(tab.updated_at),
    }
    if include_tasks:
        payload["tasks"] = [task_to_dict(t) for t in tasks]
    return payload


def export_backup(tabs) -> dict[str, Any]:
    return {
        "tabs": [
            {
                "id": str(tab.id),
                "tabTitle": tab.title,
                "tasks": [
                    {
                        "id": task.code,
                        "orderNumber": getattr(task, "order_number", None) or "",
                        "date": getattr(task, "date", None) or "",
                        "category": task.category or "",
                        "description": task.description or "",
                        "status": task.status or "Ej påbörjad",
                        "owner": task.owner or "",
                        "comment": task.comment or "",
                        "type": normalize_type(getattr(task, "item_type", None)),
                    }
                    for task in (tab.tasks or [])
                ],
            }
            for tab in tabs
        ]
    }


_REPORT_STATUS_GROUPS = (
    ("Väntar", "Väntar på beslut"),
    ("Pågår", "Pågår"),
    ("Ej påbörjad", "Ej påbörjad"),
    ("Klar", "Klar"),
)
_TASK_ID_RE = re.compile(r"^([A-Za-zÅÄÖåäö]+)(\d+)(.*)$")


def _collapse_ws(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _task_id_sort_key(code: Any, index: int) -> tuple:
    """Natural ID sort: letters, then integer, then remainder; unparsed IDs last."""
    text = str(code or "").strip()
    match = _TASK_ID_RE.match(text)
    if match:
        return (0, match.group(1).upper(), int(match.group(2)), match.group(3), index)
    return (1, text.upper(), 0, "", index)


def _format_report_line(code: Any, order: Any, owner: Any, comment: Any) -> str:
    task_id = _collapse_ws(code)
    order_number = _collapse_ws(order)
    owner_name = _collapse_ws(owner)
    note = _collapse_ws(comment)
    line = task_id
    if order_number:
        line += f" · order {order_number}"
    if note:
        if owner_name:
            line += f" [{owner_name}]"
        line += f" – {note}"
    elif owner_name:
        line += f" [{owner_name}]"
    return line


def report_text(tab) -> str:
    """Build the copy-ready follow-up report grouped by status."""
    tasks = [task for task in (tab.tasks or []) if not is_info_item(task)]
    done = sum(1 for task in tasks if (task.status or "") == "Klar")
    total = len(tasks)
    title = tab.title or ""
    lines = [f'Här kommer status på "{title}" ({done}/{total} klara):']

    grouped: dict[str, list[tuple[int, Any]]] = {
        status: [] for status, _heading in _REPORT_STATUS_GROUPS
    }
    for index, task in enumerate(tasks):
        status = task.status or "Ej påbörjad"
        if status not in grouped:
            status = "Ej påbörjad"
        grouped[status].append((index, task))

    blocks: list[str] = []
    for status, heading in _REPORT_STATUS_GROUPS:
        items = grouped[status]
        if not items:
            continue
        items.sort(
            key=lambda pair: _task_id_sort_key(getattr(pair[1], "code", None), pair[0])
        )
        block = [f"{heading} ({len(items)}):"]
        for _index, task in items:
            block.append(
                _format_report_line(
                    getattr(task, "code", None),
                    getattr(task, "order_number", None),
                    getattr(task, "owner", None),
                    getattr(task, "comment", None),
                )
            )
        blocks.append("\n".join(block))

    if blocks:
        lines.append("")
        lines.append("\n\n".join(blocks))
    return "\n".join(lines)


def next_code(existing_codes: list[str]) -> str:
    best_letter = "A"
    best_num = 0
    for code in existing_codes:
        match = re.fullmatch(r"([A-ZÅÄÖ]+)(\d+)", (code or "").upper())
        if not match:
            continue
        letter, num = match.group(1), int(match.group(2))
        if letter > best_letter or (letter == best_letter and num > best_num):
            best_letter, best_num = letter, num
    return f"{best_letter}{best_num + 1}"


def _iso(value: datetime | None) -> str:
    if not value:
        return ""
    return value.replace(microsecond=0).isoformat() + "Z"
