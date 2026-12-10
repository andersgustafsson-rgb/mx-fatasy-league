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
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "nextRace": _build_next_race(),
        "leaderboard": _build_leaderboards(top_n=10),
        "weekly": _build_weekly(),
        "lastRound": _build_last_round(top_n=5),
    }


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


def _build_next_race() -> dict[str, Any] | None:
    try:
        from models import db
        from services.picks_lock import _competition_race_schedule, is_picks_locked
        import main as main_mod

        today = main_mod.get_today()

        # Chronologically next AMA race without results (SX/MX/SMX).
        # Important: do NOT pick "current MX tippa round" while an earlier SX
        # date (e.g. Anaheim 1) is still upcoming — that mismatched Muse/prod.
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


def _lb_row(row: dict[str, Any], rank: int) -> dict[str, Any]:
    return {
        "rank": int(row.get("rank") or rank),
        "displayName": row.get("display_name") or row.get("username") or "?",
        "username": row.get("username") or None,
        "totalPoints": int(row.get("total_points") or 0),
    }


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
        }
    except Exception as e:
        print(f"podcast_public lastRound: {e}")
        return None
