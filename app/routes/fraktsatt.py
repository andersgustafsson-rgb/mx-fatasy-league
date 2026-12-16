"""Fraktväljare — lagerverktyg (ops_tools)."""
from __future__ import annotations

from flask import Blueprint, jsonify, redirect, render_template, request, session, url_for

from auth_helpers import require_ops_tools_api, require_ops_tools_page

bp = Blueprint("fraktsatt", __name__)


@bp.get("/fraktsatt")
def fraktsatt_page():
    denied = require_ops_tools_page()
    if denied:
        return denied
    return render_template(
        "fraktsatt.html",
        username=session.get("username") or "",
        is_logged_in=True,
    )


@bp.get("/fraktsätt")
def fraktsatt_swedish_alias():
    denied = require_ops_tools_page()
    if denied:
        return denied
    return redirect(url_for("fraktsatt.fraktsatt_page"), code=302)


@bp.post("/api/fraktsatt/evaluate")
def fraktsatt_evaluate_api():
    denied = require_ops_tools_api()
    if denied:
        return denied
    data = request.get_json(silent=True) or {}
    from services.fraktsatt_eval import evaluate_all

    return jsonify(evaluate_all(data))