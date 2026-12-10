"""Public read-only podcast briefing payload for mx-fantasy.se.

Aggregates the same sources as the homepage hero countdown, fantasy standings
boards, and "Veckans Prestationer" — no auth, no private user fields.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

_PODCAST_CACHE_TTL = 300.0
_PODCAST_CACHE: tuple[float, dict[str, Any]] | None = None


def invalidate_podcast_public_cache() -> None:
    global _PODCAST_CACHE
    _PODCAST_CACHE = None


def get_podcast_public_payload(*, force_refresh: bool = False) -> dict[str, Any]:
    """Return cached podcast JSON (TTL 5 min) or rebuild."""
    global _PODCAST_CACHE
    now = time.time()
    if (
        not force_refresh
        and _PODCAST_CACHE is not None
        and now < _PODCAST_CACHE[0]
    ):
        return _PODCAST_CACHE[1]

    payload = build_podcast_public_payload()
    _PODCAST_CACHE = (now + _PODCAST_CACHE_TTL, payload)
    return payload


def build_podcast_public_payload() -> dict[str, Any]:
    next_comp = _resolve_next_race_competition()
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "nextRace": _serialize_next_race(next_comp),
        "nextRaceStartList": _build_next_race_start_list(next_comp),
        "leaderboard": _build_leaderboards(top_n=10),
        "previousSeason": _build_previous_season(top_n=10),
        "weekly": _build_weekly(),
        "lastRound": _build_last_round(top_n=5),
    }


def _public_class_label(raw: str | None) -> str:
    key = (raw or "").strip().lower()
    mapping = {
        "450cc": "450",
        "250cc": "250",
        "wsx_sx1": "SX1",
        "wsx_sx2": "SX2",
        "mxgp": "MXGP",
        "mx2": "MX2",
        "mx1": "MX1",
        "u17": "U17",
    }
    if key in mapping:
        return mapping[key]
    if key in ("450", "250"):
        return key
    return (raw or "?").strip() or "?"


def _safe_person(row: dict[str, Any] | None, *, extra: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if not row:
        return None
    out: dict[str, Any] = {
        "displayName": row.get("display_name") or row.get("displayName") or row.get("username") or "?",
        "username": row.get("username") or None,
    }
    if extra:
        out.update(extra)
    return out


def _earliest_upcoming_ama(today):
    """Chronologically next SX/MX/SMX race without results (homepage AMA chain)."""
    from models import Competition, CompetitionResult

    rows = (
        Competition.query.filter(Competition.event_date.isnot(None))
        .filter(Competition.event_date >= today)
        .filter(Competition.series.in_(("SX", "MX", "SMX")))
        .order_by(Competition.event_date.asc(), Competition.id.asc())
        .all()
    )
    for comp in rows:
        if getattr(comp, "is_cancelled", False):
            continue
        has_results = (
            CompetitionResult.query.filter_by(competition_id=comp.id).first() is not None
        )
        if not has_results:
            return comp
    return None


def _resolve_next_race_competition():
    """Chronologically next SX/MX/SMX race without results (same as homepage AMA)."""
    try:
        from models import db
        import main as main_mod

        today = main_mod.get_today()
        next_race_obj = _earliest_upcoming_ama(today)

        if next_race_obj is None:
            primary = main_mod._home_primary_competition(require_open=False)
            if primary is not None:
                ed = getattr(primary, "event_date", None)
                if ed is None or ed >= today:
                    next_race_obj = primary

        if next_race_obj is None:
            return None

        try:
            db.session.expire(next_race_obj)
        except Exception:
            pass
        return next_race_obj
    except Exception as e:
        print(f"podcast_public resolve nextRace: {e}")
        return None


def _serialize_next_race(next_race_obj) -> dict[str, Any] | None:
    if next_race_obj is None:
        return None
    try:
        from services.picks_lock import _competition_race_schedule, is_picks_locked

        schedule = _competition_race_schedule(next_race_obj)
        deadline_utc = schedule.get("deadline_utc")
        picks_deadline = None
        if isinstance(deadline_utc, datetime):
            picks_deadline = deadline_utc.replace(tzinfo=timezone.utc).isoformat()

        event_date = getattr(next_race_obj, "event_date", None)
        return {
            "id": int(next_race_obj.id),
            "name": next_race_obj.name,
            "series": getattr(next_race_obj, "series", None),
            "eventDate": event_date.isoformat() if event_date else None,
            "picksDeadline": picks_deadline,
            "picksDeadlineDisplay": schedule.get("pick_deadline_display"),
            "raceStartDisplay": schedule.get("race_start_display"),
            "picksLocked": bool(is_picks_locked(next_race_obj)),
        }
    except Exception as e:
        print(f"podcast_public nextRace: {e}")
        return None


def _build_next_race_start_list(comp) -> dict[str, Any] | None:
    """Tippa startlista for next race when curated OUT/entry status exists."""
    if comp is None:
        return None
    try:
        from models import CompetitionRiderStatus, Rider, db, rider_query_for_list_ui

        status_count = (
            CompetitionRiderStatus.query.filter_by(competition_id=int(comp.id)).count()
        )
        # No status rows → no published start list yet (full roster is not a startlista).
        if int(status_count or 0) <= 0:
            series_u = (getattr(comp, "series", None) or "").upper()
            if series_u == "PARIS":
                from paris_fantasy import paris_allowed_rider_ids

                allowed = paris_allowed_rider_ids(int(comp.id)) or set()
                if not allowed:
                    return None
                riders = (
                    rider_query_for_list_ui()
                    .filter(Rider.id.in_(list(allowed)))
                    .order_by(Rider.class_name.asc(), Rider.rider_number.asc())
                    .all()
                )
                return _serialize_start_list(comp, riders)
            return None

        out_ids = {
            int(rid)
            for (rid,) in db.session.query(CompetitionRiderStatus.rider_id)
            .filter(
                CompetitionRiderStatus.competition_id == int(comp.id),
                CompetitionRiderStatus.status == "OUT",
            )
            .all()
        }

        series_u = (getattr(comp, "series", None) or "").upper()
        riders: list = []

        if series_u == "WSX":
            from wsx_fantasy import wsx_roster_query

            riders = (
                list(wsx_roster_query("wsx_sx1").order_by(Rider.rider_number).all())
                + list(wsx_roster_query("wsx_sx2").order_by(Rider.rider_number).all())
            )
        elif series_u == "MXGP":
            from mxgp_fantasy import CLASS_MX2, CLASS_MXGP, mxgp_roster_query

            riders = (
                list(
                    mxgp_roster_query()
                    .filter(Rider.class_name == CLASS_MXGP)
                    .order_by(Rider.rider_number)
                    .all()
                )
                + list(
                    mxgp_roster_query()
                    .filter(Rider.class_name == CLASS_MX2)
                    .order_by(Rider.rider_number)
                    .all()
                )
            )
        elif series_u == "MXSM":
            from mxsm_fantasy import CLASS_MX1, CLASS_MX2, get_mxsm_tippa_classes, mxsm_roster_query

            tippa_classes = get_mxsm_tippa_classes(comp)
            tippa_q = mxsm_roster_query(classes=tippa_classes)
            riders = (
                list(tippa_q.filter(Rider.class_name == CLASS_MX1).order_by(Rider.rider_number).all())
                + list(
                    mxsm_roster_query(classes=tippa_classes)
                    .filter(Rider.class_name == CLASS_MX2)
                    .order_by(Rider.rider_number)
                    .all()
                )
            )
        elif series_u == "PARIS":
            from paris_fantasy import paris_allowed_rider_ids

            allowed = paris_allowed_rider_ids(int(comp.id)) or set()
            riders = (
                rider_query_for_list_ui()
                .filter(Rider.id.in_(list(allowed)))
                .order_by(Rider.class_name.asc(), Rider.rider_number.asc())
                .all()
                if allowed
                else []
            )
        else:
            riders_450 = (
                rider_query_for_list_ui()
                .filter_by(class_name="450cc")
                .order_by(Rider.rider_number)
                .all()
            )
            riders_250_q = rider_query_for_list_ui().filter_by(class_name="250cc")
            coast = (getattr(comp, "coast_250", None) or "").lower()
            if coast in ("east", "west"):
                riders_250_q = riders_250_q.filter(
                    (Rider.coast_250 == coast) | (Rider.coast_250 == "both")
                )
            riders_250 = riders_250_q.order_by(Rider.rider_number).all()
            riders = list(riders_450) + list(riders_250)

        riders = [r for r in riders if int(r.id) not in out_ids]
        if not riders:
            return {"competitionId": int(comp.id), "riders": []}
        return _serialize_start_list(comp, riders)
    except Exception as e:
        print(f"podcast_public nextRaceStartList: {e}")
        return None


def _serialize_start_list(comp, riders: list) -> dict[str, Any]:
    return {
        "competitionId": int(comp.id),
        "name": getattr(comp, "name", None),
        "series": getattr(comp, "series", None),
        "riders": [
            {
                "riderName": r.name,
                "class": _public_class_label(getattr(r, "class_name", None)),
                "number": int(r.rider_number) if r.rider_number is not None else None,
            }
            for r in riders
        ],
    }


def _lb_row(row: dict[str, Any], rank: int) -> dict[str, Any]:
    return {
        "rank": int(row.get("rank") or rank),
        "displayName": row.get("display_name") or row.get("username") or "?",
        "username": row.get("username") or None,
        "totalPoints": int(row.get("total_points") or 0),
    }


def _previous_season_year() -> int:
    """Calendar year before the AMA season-team / tippa target year."""
    try:
        import main as main_mod

        return int(main_mod._season_team_target_year()) - 1
    except Exception:
        return datetime.now(timezone.utc).year - 1


def _series_slug(name: str | None) -> str:
    n = (name or "").strip().lower()
    aliases = {
        "ama total": "ama",
        "supercross": "sx",
        "motocross": "mx",
        "smx finals": "smx",
        "wsx": "wsx",
        "mxon": "mxon",
        "mxgp": "mxgp",
        "mxsm": "mxsm",
        "paris sx": "paris",
        "paris": "paris",
    }
    return aliases.get(n, n.replace(" ", "_") or "series")


def _build_previous_season(*, top_n: int = 10) -> dict[str, Any]:
    """Top-10 fantasy standings per finished series for the previous season year.

    Same sources as Fantasy-arkiv: FinishedSeriesStats when present, else live
    CompetitionScore aggregates. AMA tippa is one combined board (SX+MX+SMX).
    """
    year = _previous_season_year()
    boards: list[dict[str, Any]] = []
    try:
        from models import Series
        from ama_season_totals import (
            AMA_TIPPA_SERIES_NAMES,
            AMA_TOTAL_SERIES_NAME,
            _aggregate_series_user_scores,
            _build_ama_year_total,
            _leaderboard_from_user_scores,
        )
        import main as main_mod

        series_display_name = main_mod.series_display_name
        today = main_mod.get_today()

        ama = _build_ama_year_total(year)
        if ama and ama.get("top_10"):
            top_rows = ama.get("top_10") or []
            if _board_has_points(top_rows):
                boards.append(
                    {
                        "seriesId": "ama",
                        "seriesLabel": "AMA / SMX",
                        "top": [
                            _lb_row(r, i)
                            for i, r in enumerate(top_rows[:top_n], start=1)
                        ],
                    }
                )

        # Non-AMA finished series for that year (WSX, MXoN, Paris, MXGP, MXSM, …)
        tippa_names = set(AMA_TIPPA_SERIES_NAMES) | {AMA_TOTAL_SERIES_NAME}
        series_rows = (
            Series.query.filter(Series.year == int(year))
            .order_by(Series.name.asc())
            .all()
        )
        for series in series_rows:
            name = (series.name or "").strip()
            if name in tippa_names:
                continue
            # Only include finished / inactive series (same idea as Fantasy-arkiv)
            end = series.end_date
            finished = (end is not None and end < today) or (not series.is_active)
            if not finished:
                continue
            user_scores = _aggregate_series_user_scores(series)
            leaderboard = _leaderboard_from_user_scores(user_scores)
            if not _board_has_points(leaderboard):
                continue
            label = series_display_name(name)
            if name.upper() == "MXON":
                label = "MXoN Fantasy"
            elif name.upper() == "MXGP":
                label = "MXGP Fantasy"
            elif name.upper() == "MXSM":
                label = "MXSM Fantasy"
            elif "paris" in name.lower():
                label = "Paris SX Fantasy"
            elif name.upper() == "WSX":
                label = "WSX Fantasy"
            boards.append(
                {
                    "seriesId": _series_slug(name),
                    "seriesLabel": label,
                    "top": [
                        _lb_row(r, i)
                        for i, r in enumerate(leaderboard[:top_n], start=1)
                    ],
                }
            )
    except Exception as e:
        print(f"podcast_public previousSeason: {e}")

    return {"year": year, "series": boards}


def _board_has_points(rows: list[dict[str, Any]]) -> bool:
    return any(int(r.get("total_points") or 0) > 0 for r in rows)


def _build_leaderboards(*, top_n: int = 10) -> list[dict[str, Any]]:
    boards: list[dict[str, Any]] = []
    try:
        import main as main_mod
        from mxon_fantasy import fantasy_mxon_leaderboard_for_year
        from paris_fantasy import fantasy_paris_leaderboard_payload, get_active_paris_year

        ama_rows = main_mod.calculate_leaderboard_deltas() or []
        if _board_has_points(ama_rows):
            boards.append(
                {
                    "seriesId": "ama",
                    "seriesLabel": "AMA / SMX",
                    "year": int(main_mod._season_team_target_year()),
                    "top": [
                        _lb_row(r, i)
                        for i, r in enumerate(ama_rows[:top_n], start=1)
                    ],
                }
            )

        mxon_year = 2026
        mxon_rows = fantasy_mxon_leaderboard_for_year(mxon_year) or []
        if _board_has_points(mxon_rows):
            boards.append(
                {
                    "seriesId": "mxon",
                    "seriesLabel": "MXoN Fantasy",
                    "year": mxon_year,
                    "top": [
                        _lb_row(r, i)
                        for i, r in enumerate(mxon_rows[:top_n], start=1)
                    ],
                }
            )

        mxgp_year = 2027
        mxgp_rows = main_mod.fantasy_mxgp_leaderboard_for_year(mxgp_year) or []
        if _board_has_points(mxgp_rows):
            boards.append(
                {
                    "seriesId": "mxgp",
                    "seriesLabel": "MXGP Fantasy",
                    "year": mxgp_year,
                    "top": [
                        _lb_row(r, i)
                        for i, r in enumerate(mxgp_rows[:top_n], start=1)
                    ],
                }
            )

        mxsm_year = 2026
        mxsm_rows = main_mod.fantasy_mxsm_leaderboard_for_year(mxsm_year) or []
        if _board_has_points(mxsm_rows):
            boards.append(
                {
                    "seriesId": "mxsm",
                    "seriesLabel": "MXSM Fantasy",
                    "year": mxsm_year,
                    "top": [
                        _lb_row(r, i)
                        for i, r in enumerate(mxsm_rows[:top_n], start=1)
                    ],
                }
            )

        paris_year = int(get_active_paris_year())
        paris_payload = fantasy_paris_leaderboard_payload(paris_year) or {}
        paris_rows = paris_payload.get("leaderboard") or []
        if _board_has_points(paris_rows):
            boards.append(
                {
                    "seriesId": "paris",
                    "seriesLabel": "Paris SX Fantasy",
                    "year": paris_year,
                    "top": [
                        _lb_row(r, i)
                        for i, r in enumerate(paris_rows[:top_n], start=1)
                    ],
                }
            )
    except Exception as e:
        print(f"podcast_public leaderboard: {e}")
    return boards


def _build_weekly() -> dict[str, Any]:
    try:
        import main as main_mod

        raw = main_mod.build_weekly_fun_stats_payload(None) or {}
    except Exception as e:
        print(f"podcast_public weekly: {e}")
        raw = {}

    rocket = raw.get("rocket")
    anchor = raw.get("anchor")
    perfect = raw.get("perfect_picks")
    holeshot = raw.get("holeshot_master")
    round_king = raw.get("round_king")

    return {
        "series": raw.get("series") or "AMA",
        "rocket": _safe_person(
            rocket,
            extra={
                "delta": int(rocket.get("delta") or 0) if rocket else 0,
                "weeklyPoints": int(rocket.get("weekly_points") or 0) if rocket else 0,
                "currentRank": rocket.get("current_rank") if rocket else None,
                "previousRank": rocket.get("previous_rank") if rocket else None,
            },
        )
        if rocket
        else None,
        "anchor": _safe_person(
            anchor,
            extra={
                "delta": int(anchor.get("delta") or 0) if anchor else 0,
                "weeklyPoints": int(anchor.get("weekly_points") or 0) if anchor else 0,
                "currentRank": anchor.get("current_rank") if anchor else None,
                "previousRank": anchor.get("previous_rank") if anchor else None,
            },
        )
        if anchor
        else None,
        "perfectPicks": _safe_person(
            perfect,
            extra={
                "perfectCount": int(perfect.get("perfect_count") or 0) if perfect else 0,
                "totalPerfectPoints": int(perfect.get("total_perfect_points") or 0)
                if perfect
                else 0,
            },
        )
        if perfect
        else None,
        "holeshotMaster": _safe_person(
            holeshot,
            extra={
                "totalHoleshotPoints": int(holeshot.get("total_holeshot_points") or 0)
                if holeshot
                else 0,
            },
        )
        if holeshot
        else None,
        "roundKing": _safe_person(
            round_king,
            extra={
                "roundPoints": int(round_king.get("round_points") or 0)
                if round_king
                else 0,
                "competitionName": round_king.get("competition_name")
                if round_king
                else None,
                "eventDate": round_king.get("event_date") if round_king else None,
                "title": round_king.get("title") if round_king else None,
                "isQueen": bool(round_king.get("is_queen")) if round_king else False,
            },
        )
        if round_king
        else None,
    }


def _build_rider_results(comp, *, top_n_per_class: int = 10) -> list[dict[str, Any]]:
    """Official race results: top N finishers per class with championship points."""
    from models import CompetitionResult, Rider, db
    from services.scoring import ama_championship_points

    rows = (
        db.session.query(
            CompetitionResult.position,
            CompetitionResult.rider_points,
            db.func.coalesce(CompetitionResult.class_name, Rider.class_name).label(
                "class_name"
            ),
            Rider.name.label("rider_name"),
            Rider.rider_number.label("rider_number"),
        )
        .join(Rider, Rider.id == CompetitionResult.rider_id)
        .filter(CompetitionResult.competition_id == int(comp.id))
        .order_by(CompetitionResult.position.asc())
        .all()
    )
    if not rows:
        return []

    year = None
    ed = getattr(comp, "event_date", None)
    if ed is not None and hasattr(ed, "year"):
        year = int(ed.year)
    series = getattr(comp, "series", None)

    by_class: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        pos = int(r.position or 0)
        if pos < 1:
            continue
        cls_raw = r.class_name
        cls = _public_class_label(cls_raw)
        if r.rider_points is not None:
            points = int(r.rider_points)
        else:
            points = int(ama_championship_points(pos, year=year, series=series))
        bucket = by_class.setdefault(cls, [])
        if len(bucket) >= top_n_per_class:
            continue
        bucket.append(
            {
                "position": pos,
                "riderName": r.rider_name,
                "class": cls,
                "points": points,
                "number": int(r.rider_number) if r.rider_number is not None else None,
            }
        )

    # Prefer 450/SX1/MXGP-style classes first, then 250/SX2/MX2, then rest.
    preferred = ("450", "SX1", "MXGP", "MX1", "250", "SX2", "MX2", "U17")
    ordered_keys = [k for k in preferred if k in by_class] + [
        k for k in sorted(by_class.keys()) if k not in preferred
    ]
    out: list[dict[str, Any]] = []
    for k in ordered_keys:
        out.extend(by_class[k])
    return out


def _build_holeshots(comp) -> list[dict[str, Any]]:
    from models import HoleshotResult, Rider, db

    rows = (
        db.session.query(
            HoleshotResult.class_name,
            Rider.name.label("rider_name"),
            Rider.rider_number.label("rider_number"),
        )
        .join(Rider, Rider.id == HoleshotResult.rider_id)
        .filter(HoleshotResult.competition_id == int(comp.id))
        .all()
    )
    if not rows:
        return []
    preferred = ("450cc", "wsx_sx1", "mxgp", "mx1", "250cc", "wsx_sx2", "mx2", "u17")

    def sort_key(row):
        raw = (row.class_name or "").strip().lower()
        try:
            idx = preferred.index(raw)
        except ValueError:
            idx = 99
        return (idx, raw)

    return [
        {
            "class": _public_class_label(r.class_name),
            "riderName": r.rider_name,
            "number": int(r.rider_number) if r.rider_number is not None else None,
        }
        for r in sorted(rows, key=sort_key)
    ]


def _build_last_round(*, top_n: int = 5) -> dict[str, Any] | None:
    try:
        from models import Competition, CompetitionResult, CompetitionScore, db
        from social_recap_service import _race_leaderboard
        import main as main_mod

        today = main_mod.get_today()
        # Walk back completed AMA races until we find one with fantasy scores
        # (avoids empty top[] when results exist but scores were never calculated).
        candidates = (
            db.session.query(Competition)
            .join(CompetitionResult, CompetitionResult.competition_id == Competition.id)
            .filter(Competition.event_date.isnot(None))
            .filter(Competition.event_date <= today)
            .filter(Competition.series.in_(("SX", "MX", "SMX")))
            .order_by(Competition.event_date.desc(), Competition.id.desc())
            .distinct()
            .limit(40)
            .all()
        )

        chosen = None
        rows: list[dict[str, Any]] = []
        for comp in candidates:
            scored = (
                CompetitionScore.query.filter_by(competition_id=int(comp.id)).first()
                is not None
            )
            if not scored:
                continue
            rows = _race_leaderboard(int(comp.id), top_n) or []
            if rows:
                chosen = comp
                break

        if chosen is None:
            # Fall back to latest completed AMA race even without scores
            chosen = main_mod._last_completed_competition(series=None)
            if chosen is None:
                return None
            rows = _race_leaderboard(int(chosen.id), top_n) or []

        event_date = getattr(chosen, "event_date", None)
        results = _build_rider_results(chosen, top_n_per_class=10)
        holeshots = _build_holeshots(chosen)
        return {
            "competitionId": int(chosen.id),
            "name": chosen.name,
            "series": getattr(chosen, "series", None),
            "eventDate": event_date.isoformat() if event_date else None,
            "top": [
                {
                    "rank": int(r.get("rank") or i),
                    "displayName": r.get("display_name") or r.get("username") or "?",
                    "username": r.get("username") or None,
                    "points": int(r.get("points") or 0),
                }
                for i, r in enumerate(rows[:top_n], start=1)
            ],
            "results": results,
            "holeshots": holeshots,
        }
    except Exception as e:
        print(f"podcast_public lastRound: {e}")
        return None
