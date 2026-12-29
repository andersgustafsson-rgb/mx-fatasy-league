"""Internal admin follow-up page. Hidden from the public site."""
from __future__ import annotations

from datetime import datetime

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from auth_helpers import _redirect_to_login, is_admin_user
from models import FollowupTab, FollowupTask, db
from services.followup import (
    STATUSES,
    export_backup,
    next_code,
    date_of,
    normalize_status,
    order_number_of,
    parse_pasted_list,
    type_of,
    report_text,
    tab_to_dict,
    task_to_dict,
    today_tab_title,
)

bp = Blueprint("followup", __name__)


def _admin_page_gate():
    if "user_id" not in session and "username" not in session:
        return _redirect_to_login()
    if not is_admin_user():
        return redirect(url_for("index"))
    return None


def _admin_api_gate():
    if "user_id" not in session and "username" not in session:
        return jsonify({"error": "Unauthorized"}), 401
    if not is_admin_user():
        return jsonify({"error": "Forbidden"}), 403
    return None


def _actor() -> str:
    return (session.get("username") or "")[:80]


def _touch(tab: FollowupTab | None = None, task: FollowupTask | None = None) -> None:
    now = datetime.utcnow()
    if task is not None:
        task.updated_at = now
        task.updated_by = _actor()
        if tab is None:
            tab = task.tab
    if tab is not None:
        tab.updated_at = now


def _tabs(archived: bool):
    return (
        FollowupTab.query.filter_by(archived=archived)
        .order_by(FollowupTab.created_at.desc(), FollowupTab.id.desc())
        .all()
    )


@bp.get("/uppfoljning")
@bp.get("/uppföljning")
def followup_page():
    denied = _admin_page_gate()
    if denied:
        return denied
    return render_template(
        "uppfoljning.html",
        username=session.get("username") or "",
    )


@bp.get("/uppfoljning/api/state")
def followup_state():
    denied = _admin_api_gate()
    if denied:
        return denied
    return jsonify(
        {
            "ok": True,
            "server_time": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
            "tabs": [tab_to_dict(tab) for tab in _tabs(False)],
            "archived_tabs": [tab_to_dict(tab) for tab in _tabs(True)],
        }
    )


@bp.post("/uppfoljning/api/tabs")
def followup_create_tab():
    denied = _admin_api_gate()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    title = str(data.get("title") or "").strip() or today_tab_title()
    tab = FollowupTab(title=title[:120], archived=False)
    db.session.add(tab)
    db.session.commit()
    return jsonify({"ok": True, "tab": tab_to_dict(tab)}), 201


@bp.patch("/uppfoljning/api/tabs/<int:tab_id>")
def followup_update_tab(tab_id: int):
    denied = _admin_api_gate()
    if denied:
        return denied
    tab = FollowupTab.query.get(tab_id)
    if not tab:
        return jsonify({"error": "Fliken finns inte"}), 404
    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = str(data.get("title") or "").strip()
        if not title:
            return jsonify({"error": "Titel saknas"}), 400
        tab.title = title[:120]
    if "archived" in data:
        tab.archived = bool(data.get("archived"))
    _touch(tab)
    db.session.commit()
    return jsonify({"ok": True, "tab": tab_to_dict(tab)})


@bp.delete("/uppfoljning/api/tabs/<int:tab_id>")
def followup_delete_tab(tab_id: int):
    denied = _admin_api_gate()
    if denied:
        return denied
    tab = FollowupTab.query.get(tab_id)
    if not tab:
        return jsonify({"error": "Fliken finns inte"}), 404
    task_count = len(tab.tasks or [])
    title = tab.title
    db.session.delete(tab)
    db.session.commit()
    return jsonify(
        {
            "ok": True,
            "deleted": tab_id,
            "title": title,
            "task_count": task_count,
        }
    )


@bp.post("/uppfoljning/api/tabs/<int:tab_id>/tasks")
def followup_create_task(tab_id: int):
    denied = _admin_api_gate()
    if denied:
        return denied
    tab = FollowupTab.query.get(tab_id)
    if not tab or tab.archived:
        return jsonify({"error": "Fliken finns inte"}), 404
    data = request.get_json(silent=True) or {}
    codes = [t.code for t in tab.tasks]
    code = str(data.get("id") or data.get("code") or "").strip().upper() or next_code(codes)
    if FollowupTask.query.filter_by(tab_id=tab.id, code=code).first():
        return jsonify({"error": f"Punkten {code} finns redan"}), 400
    task = FollowupTask(
        tab_id=tab.id,
        code=code[:20],
        order_number=order_number_of(data),
        date=date_of(data),
        category=str(data.get("category") or "")[:120],
        description=str(data.get("description") or ""),
        status=normalize_status(data.get("status")),
        owner=str(data.get("owner") or "")[:80],
        comment=str(data.get("comment") or ""),
        item_type=type_of(data),
        sort_order=(max((t.sort_order for t in tab.tasks), default=0) + 1),
        updated_by=_actor(),
    )
    db.session.add(task)
    _touch(tab, task)
    db.session.commit()
    return jsonify({"ok": True, "task": task_to_dict(task), "tab": tab_to_dict(tab)}), 201


@bp.patch("/uppfoljning/api/tasks/<int:task_id>")
def followup_update_task(task_id: int):
    denied = _admin_api_gate()
    if denied:
        return denied
    task = FollowupTask.query.get(task_id)
    if not task or (task.tab and task.tab.archived):
        return jsonify({"error": "Punkten finns inte"}), 404
    data = request.get_json(silent=True) or {}
    if "id" in data or "code" in data:
        code = str(data.get("id") or data.get("code") or "").strip().upper()
        if not code:
            return jsonify({"error": "Punkt saknar id"}), 400
        clash = FollowupTask.query.filter_by(tab_id=task.tab_id, code=code).first()
        if clash and clash.id != task.id:
            return jsonify({"error": f"Punkten {code} finns redan"}), 400
        task.code = code[:20]
    if "orderNumber" in data or "order_number" in data:
        task.order_number = order_number_of(data)
    if "date" in data:
        task.date = date_of(data)
    if "category" in data:
        task.category = str(data.get("category") or "")[:120]
    if "description" in data:
        task.description = str(data.get("description") or "")
    if "status" in data:
        status = str(data.get("status") or "").strip()
        if status not in STATUSES:
            return jsonify({"error": "Ogiltig status"}), 400
        task.status = status
    if "owner" in data:
        task.owner = str(data.get("owner") or "")[:80]
    if "comment" in data:
        task.comment = str(data.get("comment") or "")
    if "type" in data or "item_type" in data:
        task.item_type = type_of(data)
    _touch(task.tab, task)
    db.session.commit()
    return jsonify({"ok": True, "task": task_to_dict(task), "tab": tab_to_dict(task.tab)})


@bp.post("/uppfoljning/api/parse")
def followup_parse():
    denied = _admin_api_gate()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    tasks = parse_pasted_list(str(data.get("text") or ""))
    return jsonify({"ok": True, "title": today_tab_title(), "tasks": tasks})


@bp.post("/uppfoljning/api/import-list")
def followup_import_list():
    denied = _admin_api_gate()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    drafts = data.get("tasks")
    if not isinstance(drafts, list) or not drafts:
        drafts = parse_pasted_list(str(data.get("text") or ""))
    if not drafts:
        return jsonify({"error": "Inga punkter att spara"}), 400
    title = str(data.get("title") or "").strip() or today_tab_title()
    tab = FollowupTab(title=title[:120], archived=False)
    db.session.add(tab)
    db.session.flush()
    used: set[str] = set()
    for idx, raw in enumerate(drafts, start=1):
        if not isinstance(raw, dict):
            continue
        code = str(raw.get("id") or raw.get("code") or f"P{idx}").strip().upper()[:20]
        if not code or code in used:
            continue
        used.add(code)
        db.session.add(
            FollowupTask(
                tab_id=tab.id,
                code=code,
                order_number=order_number_of(raw),
                date=date_of(raw),
                category=str(raw.get("category") or "")[:120],
                description=str(raw.get("description") or ""),
                status=normalize_status(raw.get("status")),
                owner=str(raw.get("owner") or "")[:80],
                comment=str(raw.get("comment") or ""),
                item_type=type_of(raw),
                sort_order=idx,
                updated_by=_actor(),
            )
        )
    if not used:
        db.session.rollback()
        return jsonify({"error": "Inga punkter att spara"}), 400
    db.session.commit()
    return jsonify({"ok": True, "tab": tab_to_dict(tab)}), 201


@bp.get("/uppfoljning/api/export")
def followup_export():
    denied = _admin_api_gate()
    if denied:
        return denied
    tabs = FollowupTab.query.order_by(FollowupTab.id.asc()).all()
    return jsonify(export_backup(tabs))


@bp.post("/uppfoljning/api/import-json")
def followup_import_json():
    denied = _admin_api_gate()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    tabs_in = data.get("tabs")
    if not isinstance(tabs_in, list) or not tabs_in:
        return jsonify({"error": "JSON saknar tabs"}), 400
    created = []
    for raw_tab in tabs_in:
        if not isinstance(raw_tab, dict):
            continue
        title = str(raw_tab.get("tabTitle") or raw_tab.get("title") or "").strip() or today_tab_title()
        tab = FollowupTab(title=title[:120], archived=False)
        db.session.add(tab)
        db.session.flush()
        used: set[str] = set()
        for idx, raw in enumerate(raw_tab.get("tasks") or [], start=1):
            if not isinstance(raw, dict):
                continue
            code = str(raw.get("id") or f"P{idx}").strip().upper()[:20]
            if not code or code in used:
                continue
            used.add(code)
            db.session.add(
                FollowupTask(
                    tab_id=tab.id,
                    code=code,
                    order_number=order_number_of(raw),
                    date=date_of(raw),
                    category=str(raw.get("category") or "")[:120],
                    description=str(raw.get("description") or ""),
                    status=normalize_status(raw.get("status")),
                    owner=str(raw.get("owner") or "")[:80],
                    comment=str(raw.get("comment") or ""),
                    item_type=type_of(raw),
                    sort_order=idx,
                    updated_by=_actor(),
                )
            )
        created.append(tab)
    if not created:
        db.session.rollback()
        return jsonify({"error": "Inga flikar att importera"}), 400
    db.session.commit()
    return jsonify({"ok": True, "tabs": [tab_to_dict(tab) for tab in created]}), 201


@bp.get("/uppfoljning/api/tabs/<int:tab_id>/report")
def followup_report(tab_id: int):
    denied = _admin_api_gate()
    if denied:
        return denied
    tab = FollowupTab.query.get(tab_id)
    if not tab:
        return jsonify({"error": "Fliken finns inte"}), 404
    return jsonify({"ok": True, "text": report_text(tab)})
