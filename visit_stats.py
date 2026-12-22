"""Daily visit counters for the fantasy game (not tools / not staff)."""
from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from flask import Request, Response, g, has_request_context, session
from sqlalchemy.exc import IntegrityError

from models import (
    DailySiteStats,
    DailyVisitorBinding,
    DailyVisitorSighting,
    SiteVisitEvent,
    User,
    db,
)

COOKIE_NAME = "mx_vid"
COOKIE_MAX_AGE = 60 * 60 * 24 * 400  # ~13 months
_EVENT_KEEP_DAYS = 14
_LAST_PRUNE_DAY: date | None = None

# Staff accounts — never count (kundmail / admin / testing noise).
_STAFF_USERNAMES = {
    "anders",
    "spliffan",
    "ture",
    "hampus",
    "jennie",
    "jennie bengtsson",
    "johan",
    "print",
    "test",
    "admin",
}

# Only count public "game" HTML pages (not tools, APIs, random SEO scrapes of everything).
_GAME_EXACT = {
    "/",
    "/start",
    "/om",
    "/om-spelet",
    "/manual",
    "/riders",
    "/finished_series",
    "/dino_game",
    "/cross_jump_modern",
    "/motocross_quiz",
    "/trackmaps",
    "/tippa-supercross",
    "/tippa-motocross",
    "/tippa-smx",
    "/tippa-wsx",
    "/tippa-mxgp",
    "/tippa-mxon",
    "/my_scores",
    "/leagues",
    "/bulletin_board",
    "/bulletin",
    "/profile",
    "/login",
    "/register",
}

_GAME_PREFIXES = (
    "/start",
    "/tippa-",
    "/riders/",
    "/finished_series",
    "/race_picks",
    "/picks",
    "/leagues/",
    "/season_team",
    "/competition",
    "/series",
    "/wsx",
    "/dino",
    "/cross_jump",
    "/motocross_quiz",
    "/trackmaps",
    "/manual",
    "/om",
    "/profile",
)

_BOT_BITS = (
    "bot",
    "spider",
    "crawl",
    "slurp",
    "facebookexternalhit",
    "facebookcatalog",
    "meta-externalagent",
    "meta-externalfetcher",
    "wget",
    "curl/",
    "python-requests",
    "python-urllib",
    "aiohttp",
    "httpclient",
    "okhttp",
    "go-http-client",
    "libwww",
    "scrapy",
    "semrush",
    "ahrefs",
    "petalbot",
    "bytespider",
    "gptbot",
    "claudebot",
    "uptime",
    "pingdom",
    "headless",
    "phantom",
    "lighthouse",
    "gtmetrix",
    "pagespeed",
    "yandex",
    "baidu",
    "duckduck",
    "bingpreview",
    "monitoring",
    "render.com",
    "inspectiontool",
    "googleother",
    "storebot",
    "apis-google",
    "mediapartners-google",
    "adsbot",
    "feedfetcher",
    "ia_archiver",
    "archive.org",
    "ccbot",
    "amazonbot",
    "playwright",
    "puppeteer",
    "selenium",
    "webdriver",
    "phantomjs",
    "postman",
    "insomnia",
    "censys",
    "zgrab",
    "masscan",
)

_TABLE_READY = False


def today_stockholm() -> date:
    try:
        return datetime.now(ZoneInfo("Europe/Stockholm")).date()
    except Exception:
        # Windows / slim images without tzdata — UTC+2 approx (CEST).
        return (datetime.utcnow() + timedelta(hours=2)).date()


def _stockholm_tz():
    try:
        return ZoneInfo("Europe/Stockholm")
    except Exception:
        return None


def _ensure_table() -> None:
    global _TABLE_READY
    if _TABLE_READY:
        return
    try:
        DailySiteStats.__table__.create(bind=db.engine, checkfirst=True)
        DailyVisitorSighting.__table__.create(bind=db.engine, checkfirst=True)
        DailyVisitorBinding.__table__.create(bind=db.engine, checkfirst=True)
        SiteVisitEvent.__table__.create(bind=db.engine, checkfirst=True)
        _TABLE_READY = True
    except Exception as e:
        print(f"daily_site_stats ensure table: {e}")


def _client_ip(req: Request) -> str:
    xff = (req.headers.get("X-Forwarded-For") or "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return (req.remote_addr or "").strip()


def _visitor_fingerprint(req: Request) -> str:
    raw = f"{_client_ip(req)}|{(req.headers.get('User-Agent') or '')[:240]}"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:40]


def _ip_hash(req: Request) -> str:
    raw = _client_ip(req) or "-"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _cookie_visitor_id(req: Request) -> str:
    raw = (req.cookies.get(COOKIE_NAME) or "").strip()
    if not raw:
        return ""
    try:
        return str(uuid.UUID(raw))
    except Exception:
        return ""


def _norm_path(path: str) -> str:
    p = (path or "/").split("?", 1)[0].lower().rstrip("/")
    return p or "/"


def _is_game_page(path: str) -> bool:
    p = _norm_path(path)
    if p in _GAME_EXACT:
        return True
    return any(p == pref.rstrip("/") or p.startswith(pref) for pref in _GAME_PREFIXES)


def _is_staff_session() -> bool:
    if not has_request_context():
        return False
    uname = (session.get("username") or "").strip().lower()
    if uname and uname in _STAFF_USERNAMES:
        return True
    # Also catch display-like usernames with extra spaces
    if uname and re.sub(r"\s+", " ", uname) in _STAFF_USERNAMES:
        return True
    return False


def should_count_request(req: Request, response: Response | None = None) -> bool:
    if req.method != "GET":
        return False
    if _is_staff_session():
        return False

    path = req.path or "/"
    if not _is_game_page(path):
        return False

    # Real Chrome/Firefox/Safari send Fetch Metadata. Many FB/IG in-app browsers
    # omit them entirely — requiring the headers zeroed out race-day traffic.
    dest = (req.headers.get("Sec-Fetch-Dest") or "").lower()
    mode = (req.headers.get("Sec-Fetch-Mode") or "").lower()
    if dest or mode:
        if dest and dest not in ("document", "iframe"):
            return False
        if mode and mode not in ("navigate", "nested-navigate"):
            return False

    accept = (req.headers.get("Accept") or "").lower()
    # Some WebViews send */* only — still allow if other checks pass.
    if accept and "text/html" not in accept and "*/*" not in accept:
        return False

    # Simple scrapers often omit both Fetch Metadata and Accept-Language.
    # Real browsers and FB/IG in-app views send a language.
    if not dest and not mode:
        lang = (req.headers.get("Accept-Language") or "").strip()
        if not lang:
            return False

    ua = (req.headers.get("User-Agent") or "").lower()
    if not ua or len(ua) < 20:
        return False
    if not any(b in ua for b in ("mozilla", "chrome", "safari", "firefox", "edg/", "applewebkit")):
        return False
    if any(b in ua for b in _BOT_BITS):
        return False

    if response is not None:
        if response.status_code >= 400:
            return False
        if 300 <= response.status_code < 400:
            return False
        ct = (response.content_type or "").lower()
        if ct and "text/html" not in ct:
            return False
    return True


def _get_or_create_day_row(day: date) -> DailySiteStats | None:
    row = DailySiteStats.query.filter_by(day=day).first()
    if row:
        return row
    try:
        with db.session.begin_nested():
            row = DailySiteStats(day=day, pageviews=0, unique_visitors=0)
            db.session.add(row)
            db.session.flush()
            return row
    except IntegrityError:
        return DailySiteStats.query.filter_by(day=day).first()


def _recount_uniques(day: date) -> int:
    return int(db.session.query(DailyVisitorSighting).filter_by(day=day).count())


def _lookup_binding(day: date, fingerprint: str) -> str:
    row = DailyVisitorBinding.query.filter_by(day=day, fingerprint=fingerprint).first()
    if not row:
        return ""
    try:
        return str(uuid.UUID(str(row.visitor_id)))
    except Exception:
        return ""


def _save_binding(day: date, fingerprint: str, visitor_id: str) -> None:
    existing = DailyVisitorBinding.query.filter_by(day=day, fingerprint=fingerprint).first()
    if existing:
        if existing.visitor_id != visitor_id:
            existing.visitor_id = visitor_id
        return
    try:
        with db.session.begin_nested():
            db.session.add(
                DailyVisitorBinding(
                    day=day, fingerprint=fingerprint, visitor_id=visitor_id
                )
            )
            db.session.flush()
    except IntegrityError:
        pass


def _resolve_visitor_id(req: Request, day: date) -> tuple[str, str | None, bool]:
    """
    Return (visitor_id, cookie_to_set, had_cookie).

    Prefer the first-party cookie. Cookieless clients reuse today's fingerprint
    binding so a scraper that ignores Set-Cookie still counts as one visitor.
    """
    cookie_id = _cookie_visitor_id(req)
    fingerprint = _visitor_fingerprint(req)
    if cookie_id:
        _save_binding(day, fingerprint, cookie_id)
        return cookie_id, None, True

    bound = _lookup_binding(day, fingerprint)
    if bound:
        return bound, bound, False

    new_id = str(uuid.uuid4())
    _save_binding(day, fingerprint, new_id)
    return new_id, new_id, False


def _legacy_fingerprint_seen(day: date, fingerprint: str) -> bool:
    """Old unique keys were f:{fingerprint}. Avoid double-counting the switch day."""
    return (
        DailyVisitorSighting.query.filter_by(
            day=day, visitor_key=f"f:{fingerprint}"
        ).first()
        is not None
    )


def _insert_sighting(day: date, visitor_key: str) -> None:
    try:
        with db.session.begin_nested():
            db.session.add(DailyVisitorSighting(day=day, visitor_key=visitor_key))
            db.session.flush()
    except IntegrityError:
        pass


def _prune_old_events(today: date) -> None:
    global _LAST_PRUNE_DAY
    if _LAST_PRUNE_DAY == today:
        return
    cutoff = today - timedelta(days=_EVENT_KEEP_DAYS)
    try:
        SiteVisitEvent.query.filter(SiteVisitEvent.day < cutoff).delete(
            synchronize_session=False
        )
        DailyVisitorBinding.query.filter(DailyVisitorBinding.day < cutoff).delete(
            synchronize_session=False
        )
        _LAST_PRUNE_DAY = today
    except Exception as e:
        print(f"visit_stats prune: {e}")


def _log_event(
    req: Request,
    day: date,
    visitor_key: str,
    had_cookie: bool,
) -> None:
    path = _norm_path(req.path or "/")[:200]
    ua = (req.headers.get("User-Agent") or "")[:240]
    db.session.add(
        SiteVisitEvent(
            day=day,
            seen_at=datetime.utcnow(),
            path=path,
            user_agent=ua,
            visitor_key=visitor_key,
            ip_hash=_ip_hash(req),
            had_cookie=had_cookie,
        )
    )


def record_visit(req: Request) -> str | None:
    """
    Count a game-page visit.

    Uniques = distinct visitor cookies that day. Cookieless hits reuse a
    fingerprint binding so ignored cookies do not create a new unique per page.
    """
    try:
        _ensure_table()
        day = today_stockholm()
        fingerprint = _visitor_fingerprint(req)
        visitor_id, cookie_to_set, had_cookie = _resolve_visitor_id(req, day)
        visitor_key = f"c:{visitor_id}"

        row = _get_or_create_day_row(day)
        if not row:
            return cookie_to_set

        # Same calendar day as the fingerprint→cookie switch: keep the old key.
        if _legacy_fingerprint_seen(day, fingerprint):
            visitor_key = f"f:{fingerprint}"
        else:
            _insert_sighting(day, visitor_key)

        _log_event(req, day, visitor_key, had_cookie)
        _prune_old_events(day)

        row = DailySiteStats.query.filter_by(day=day).first() or row
        row.pageviews = int(row.pageviews or 0) + 1
        row.unique_visitors = _recount_uniques(day)
        db.session.commit()
        return cookie_to_set
    except Exception as e:
        try:
            db.session.rollback()
        except Exception:
            pass
        print(f"visit_stats record_visit: {e}")
        return None


def attach_visitor_cookie(response: Response, visitor_id: str) -> Response:
    from flask import request as flask_request

    secure = False
    if has_request_context():
        secure = bool(flask_request.is_secure) or (os.getenv("RENDER") or "").lower() in (
            "1",
            "true",
            "yes",
        )
    response.set_cookie(
        COOKIE_NAME,
        visitor_id,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=secure,
        path="/",
    )
    return response


def _signup_stats(start: date, end: date) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Count new accounts per Stockholm calendar day; list today's signups."""
    tz = _stockholm_tz()
    # created_at is stored as naive UTC — pad the window for timezone skew.
    window_start = datetime.combine(start - timedelta(days=1), datetime.min.time())
    window_end = datetime.combine(end + timedelta(days=1), datetime.max.time())
    users = (
        User.query.with_entities(User.id, User.username, User.created_at)
        .filter(
            User.created_at.isnot(None),
            User.created_at >= window_start,
            User.created_at <= window_end,
        )
        .order_by(User.created_at.desc())
        .all()
    )
    counts: dict[str, int] = {}
    today_users: list[dict[str, Any]] = []
    for u in users:
        ca = u.created_at
        if ca is None:
            continue
        try:
            if tz is not None:
                if ca.tzinfo is None:
                    from datetime import timezone as _tz

                    ca = ca.replace(tzinfo=_tz.utc)
                local_day = ca.astimezone(tz).date()
            else:
                # No tzdata: naive UTC → Stockholm ≈ UTC+2 (CEST)
                local_day = (ca + timedelta(hours=2)).date()
        except Exception:
            local_day = (ca.replace(tzinfo=None) + timedelta(hours=2)).date()
        if local_day < start or local_day > end:
            continue
        key = local_day.isoformat()
        counts[key] = counts.get(key, 0) + 1
        if local_day == end:
            today_users.append({"id": u.id, "username": u.username})
    return counts, today_users


def get_visit_summary(days: int = 14) -> dict[str, Any]:
    _ensure_table()
    days = max(1, min(int(days or 14), 90))
    end = today_stockholm()
    start = end - timedelta(days=days - 1)
    rows = (
        DailySiteStats.query.filter(DailySiteStats.day >= start, DailySiteStats.day <= end)
        .order_by(DailySiteStats.day.desc())
        .all()
    )
    signup_counts, today_signups = _signup_stats(start, end)
    by_day = {
        r.day.isoformat(): {
            "day": r.day.isoformat(),
            "pageviews": int(r.pageviews or 0),
            "unique_visitors": int(r.unique_visitors or 0),
            "new_signups": int(signup_counts.get(r.day.isoformat(), 0)),
        }
        for r in rows
    }
    series = []
    cursor = end
    while cursor >= start:
        key = cursor.isoformat()
        series.append(
            by_day.get(
                key,
                {
                    "day": key,
                    "pageviews": 0,
                    "unique_visitors": 0,
                    "new_signups": int(signup_counts.get(key, 0)),
                },
            )
        )
        cursor -= timedelta(days=1)

    today = by_day.get(
        end.isoformat(),
        {
            "day": end.isoformat(),
            "pageviews": 0,
            "unique_visitors": 0,
            "new_signups": int(signup_counts.get(end.isoformat(), 0)),
        },
    )
    today["new_signups"] = int(signup_counts.get(end.isoformat(), 0))
    today["new_signup_users"] = today_signups
    last7 = series[:7]

    peak_row = (
        DailySiteStats.query.order_by(
            DailySiteStats.unique_visitors.desc(),
            DailySiteStats.day.desc(),
        ).first()
    )
    peak = None
    if peak_row and int(peak_row.unique_visitors or 0) > 0:
        peak = {
            "day": peak_row.day.isoformat(),
            "unique_visitors": int(peak_row.unique_visitors or 0),
            "pageviews": int(peak_row.pageviews or 0),
        }

    return {
        "today": today,
        "peak": peak,
        "last_7_days": {
            "pageviews": sum(d["pageviews"] for d in last7),
            "unique_visitors": sum(d["unique_visitors"] for d in last7),
            "new_signups": sum(int(d.get("new_signups") or 0) for d in last7),
        },
        "days": series,
        "unique_note": (
            "Unika = samma besökscookie under kalenderdagen (Stockholm). "
            "Crawlers filtreras. Loggen visar sökväg och webbläsare."
        ),
    }


def _local_iso(seen_at: datetime | None) -> str:
    if seen_at is None:
        return ""
    tz = _stockholm_tz()
    try:
        if seen_at.tzinfo is None:
            from datetime import timezone as _tz

            seen_at = seen_at.replace(tzinfo=_tz.utc)
        if tz is not None:
            return seen_at.astimezone(tz).strftime("%H:%M:%S")
        return (seen_at + timedelta(hours=1)).strftime("%H:%M:%S")
    except Exception:
        return str(seen_at)


def get_visit_log(day: date | None = None, limit: int = 40) -> dict[str, Any]:
    """Today's counted hits, grouped so admin can see crawlers vs real browsing."""
    _ensure_table()
    day = day or today_stockholm()
    limit = max(10, min(int(limit or 40), 100))
    events = (
        SiteVisitEvent.query.filter_by(day=day)
        .order_by(SiteVisitEvent.seen_at.desc())
        .all()
    )
    path_hits: dict[str, dict[str, Any]] = {}
    ua_hits: dict[str, dict[str, Any]] = {}
    cookie_hits = 0
    cookieless_hits = 0
    for ev in events:
        path = ev.path or "/"
        ua = ev.user_agent or ""
        key = ev.visitor_key or ""
        p = path_hits.setdefault(path, {"path": path, "hits": 0, "uniques": set()})
        p["hits"] += 1
        p["uniques"].add(key)
        short_ua = ua[:140] or "(tom user-agent)"
        u = ua_hits.setdefault(short_ua, {"user_agent": short_ua, "hits": 0, "uniques": set()})
        u["hits"] += 1
        u["uniques"].add(key)
        if ev.had_cookie:
            cookie_hits += 1
        else:
            cookieless_hits += 1

    def _rank(rows: dict[str, dict[str, Any]], field: str) -> list[dict[str, Any]]:
        out = []
        for row in rows.values():
            out.append(
                {
                    field: row[field],
                    "hits": int(row["hits"]),
                    "uniques": len(row["uniques"]),
                }
            )
        out.sort(key=lambda r: (-r["hits"], -r["uniques"], str(r[field])))
        return out[:12]

    recent = []
    for ev in events[:limit]:
        recent.append(
            {
                "time": _local_iso(ev.seen_at),
                "path": ev.path,
                "user_agent": (ev.user_agent or "")[:160],
                "had_cookie": bool(ev.had_cookie),
                "visitor": (ev.visitor_key or "")[:10],
            }
        )

    return {
        "day": day.isoformat(),
        "logged_hits": len(events),
        "cookie_hits": cookie_hits,
        "cookieless_hits": cookieless_hits,
        "top_paths": _rank(path_hits, "path"),
        "top_agents": _rank(ua_hits, "user_agent"),
        "recent": recent,
        "note": (
            "Loggen börjar när den nya räknaren är live. "
            "Äldre dagar har bara totalsiffror."
        ),
    }


def reset_today_stats() -> dict[str, Any]:
    _ensure_table()
    day = today_stockholm()
    DailyVisitorSighting.query.filter_by(day=day).delete()
    DailyVisitorBinding.query.filter_by(day=day).delete()
    SiteVisitEvent.query.filter_by(day=day).delete()
    row = DailySiteStats.query.filter_by(day=day).first()
    if not row:
        row = DailySiteStats(day=day, pageviews=0, unique_visitors=0)
        db.session.add(row)
    else:
        row.pageviews = 0
        row.unique_visitors = 0
    db.session.commit()
    return {
        "day": day.isoformat(),
        "pageviews": 0,
        "unique_visitors": 0,
    }


def track_after_request(req: Request, response: Response) -> Response:
    if not should_count_request(req, response):
        return response
    if getattr(g, "_visit_counted", False):
        return response
    g._visit_counted = True
    new_id = record_visit(req)
    if new_id:
        attach_visitor_cookie(response, new_id)
    return response
