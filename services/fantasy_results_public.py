"""Public read-only fantasy results per race.

Used by the podcast/public JSON endpoints. Does not write scores or picks.
Official race points come from stored CompetitionScore rows.
"""
from __future__ import annotations

import re
from typing import Any

AMA_SERIES_CODES = ("SX", "MX", "SMX")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def race_slug(name: str | None) -> str:
    text = (name or "").strip().lower()
    text = (
        text.replace("å", "a")
        .replace("ä", "a")
        .replace("ö", "o")
        .replace("é", "e")
    )
    return _SLUG_RE.sub("-", text).strip("-")


def _series_codes(series: str) -> tuple[str, ...] | None:
    key = (series or "").strip().upper()
    if key in ("AMA", "AMA/SMX"):
        return AMA_SERIES_CODES
    if key in ("SX", "MX", "SMX", "WSX", "MXGP", "MXSM", "MXON", "PARIS"):
        return (key,)
    return None


def _competition_year(comp) -> int | None:
    series_row = getattr(comp, "series_ref", None)
    if series_row is not None and getattr(series_row, "year", None):
        return int(series_row.year)
    event_date = getattr(comp, "event_date", None)
    if event_date is not None:
        return int(event_date.year)
    return None


def _public_name(user) -> str:
    if user is None:
        return "?"
    name = (getattr(user, "display_name", None) or getattr(user, "username", None) or "?").strip()
    return name or "?"


def list_season_races(series: str, year: int) -> dict[str, Any]:
    codes = _series_codes(series)
    if not codes:
        raise ValueError("unknown_series")

    from models import Competition, CompetitionScore, Series

    rows = (
        Competition.query.outerjoin(Series, Competition.series_id == Series.id)
        .filter(Competition.series.in_(codes))
        .filter(Competition.is_cancelled.is_(False))
        .order_by(Competition.event_date.asc(), Competition.id.asc())
        .all()
    )
    races = []
    for comp in rows:
        comp_year = _competition_year(comp)
        if comp_year != int(year):
            continue
        from models import CompetitionResult

        scored = (
            CompetitionScore.query.filter_by(competition_id=int(comp.id)).first() is not None
            or CompetitionResult.query.filter_by(competition_id=int(comp.id)).first() is not None
        )
        event_date = getattr(comp, "event_date", None)
        races.append(
            {
                "id": int(comp.id),
                "name": comp.name,
                "slug": race_slug(comp.name),
                "date": event_date.isoformat() if event_date else None,
                "series": comp.series,
                "year": comp_year,
                "scored": scored,
            }
        )
    return {"series": series.strip().upper(), "year": int(year), "races": races}


def _find_race(series: str, year: int, race: str):
    listing = list_season_races(series, year)
    needle = (race or "").strip()
    if not needle:
        return None, listing
    if needle.isdigit():
        race_id = int(needle)
        for item in listing["races"]:
            if item["id"] == race_id:
                from models import Competition

                return Competition.query.get(race_id), listing
        return None, listing
    slug = race_slug(needle)
    matches = [item for item in listing["races"] if item["slug"] == slug]
    if len(matches) == 1:
        from models import Competition

        return Competition.query.get(matches[0]["id"]), listing
    if len(matches) > 1:
        raise LookupError("ambiguous_race")
    return None, listing


def _stored_score_rows(competition_id: int) -> list[dict[str, Any]]:
    from models import CompetitionScore, User

    scores = CompetitionScore.query.filter_by(competition_id=competition_id).all()
    by_user: dict[int, Any] = {}
    for score in scores:
        uid = int(score.user_id)
        if uid not in by_user or int(score.score_id) > int(by_user[uid].score_id):
            by_user[uid] = score

    rows = []
    for uid, score in by_user.items():
        user = User.query.get(uid)
        rows.append(
            {
                "user_id": uid,
                "username": _public_name(user),
                "points": int(score.total_points or 0),
            }
        )
    rows.sort(key=lambda row: (-row["points"], row["username"].lower()))
    return rows


def _scoring_context(comp) -> dict[str, Any]:
    """Load picks and results once. Read-only; used when archived scores were wiped."""
    from models import (
        CompetitionResult,
        HoleshotPick,
        HoleshotResult,
        QualifyingPick,
        QualifyingResult,
        RacePick,
        Rider,
        WildcardPick,
    )
    from services.scoring import holeshot_results_by_bucket

    cid = int(comp.id)
    series_u = (getattr(comp, "series", None) or "").strip().upper()
    results = CompetitionResult.query.filter_by(competition_id=cid).all()
    by_rider: dict[int, Any] = {}
    for result in results:
        rid = int(result.rider_id)
        if rid not in by_rider or int(result.result_id) > int(by_rider[rid].result_id):
            by_rider[rid] = result

    rider_ids = {int(r.rider_id) for r in by_rider.values() if r.rider_id is not None}
    race_picks = RacePick.query.filter_by(competition_id=cid).all()
    hs_picks = HoleshotPick.query.filter_by(competition_id=cid).all()
    wc_picks = WildcardPick.query.filter_by(competition_id=cid).all()
    qual_picks = QualifyingPick.query.filter_by(competition_id=cid).all()
    for pick in race_picks + hs_picks + wc_picks + qual_picks:
        if pick.rider_id is None:
            continue
        rider_ids.add(int(pick.rider_id))
    riders = {
        int(r.id): r
        for r in (Rider.query.filter(Rider.id.in_(rider_ids)).all() if rider_ids else [])
    }
    # Rider rows can be split later (AMA id vs WSX twin). Keep a name fallback
    # so archived picks still match the result that was stored on the other id.
    by_name: dict[str, Any] = {}
    for rid, result in by_rider.items():
        rider = riders.get(rid)
        key = ((rider.name if rider else "") or "").strip().lower()
        if not key:
            continue
        prev = by_name.get(key)
        if prev is None or int(result.result_id) > int(prev.result_id):
            by_name[key] = result

    hs_results = HoleshotResult.query.filter_by(competition_id=cid).all()
    for hs in hs_results:
        if hs.rider_id is not None:
            rider_ids.add(int(hs.rider_id))
    missing = rider_ids - set(riders)
    if missing:
        for rider in Rider.query.filter(Rider.id.in_(missing)).all():
            riders[int(rider.id)] = rider
    return {
        "series_u": series_u,
        "by_rider": by_rider,
        "by_name": by_name,
        "riders": riders,
        "race_picks": race_picks,
        "hs_picks": hs_picks,
        "wc_picks": wc_picks,
        "qual_picks": qual_picks,
        "hs_results": hs_results,
        "hs_by_bucket": {} if series_u == "MXSM" else holeshot_results_by_bucket(hs_results),
        "qual_results": {
            (q.class_name or "").strip().lower(): q
            for q in QualifyingResult.query.filter_by(competition_id=cid).all()
        },
        "has_results": bool(by_rider),
    }


def _unique_latest(rows, key_fn, id_fn) -> list:
    seen = {}
    for row in rows:
        key = key_fn(row)
        prev = seen.get(key)
        if prev is None or int(id_fn(row)) > int(id_fn(prev)):
            seen[key] = row
    return list(seen.values())


def _result_for_pick(ctx: dict[str, Any], rider_id: int):
    hit = ctx["by_rider"].get(int(rider_id))
    if hit is not None:
        return hit
    rider = ctx["riders"].get(int(rider_id))
    key = ((rider.name if rider else "") or "").strip().lower()
    if not key:
        return None
    return ctx.get("by_name", {}).get(key)


def _same_rider(ctx: dict[str, Any], left_id: int | None, right_id: int | None) -> bool:
    if left_id is None or right_id is None:
        return False
    if int(left_id) == int(right_id):
        return True
    left = ctx["riders"].get(int(left_id))
    right = ctx["riders"].get(int(right_id))
    if not left or not right:
        return False
    return (left.name or "").strip().lower() == (right.name or "").strip().lower()


def _result_class(ctx: dict[str, Any], result) -> str:
    stored = (getattr(result, "class_name", None) or "").strip()
    if stored:
        return stored
    rider = ctx["riders"].get(int(result.rider_id))
    return (getattr(rider, "class_name", None) or "").strip()


def _score_user_from_context(comp, user_id: int, ctx: dict[str, Any], *, include_picks: bool) -> tuple[int, list[dict[str, Any]]]:
    """Recompute one user's race total with the same rules as scoring.calculate_scores."""
    from services.scoring import (
        TIPPA_ONLY_SERIES,
        calculate_paris_final_points,
        calculate_race_pick_points,
        holeshot_pick_class_for_result,
    )

    series_u = ctx["series_u"]
    riders = ctx["riders"]
    by_rider = ctx["by_rider"]
    picks_out: list[dict[str, Any]] = []
    race_points = 0
    holeshot_points = 0
    wildcard_points = 0

    race_picks = _unique_latest(
        [p for p in ctx["race_picks"] if p.user_id is not None and int(p.user_id) == user_id and p.rider_id is not None],
        lambda p: int(p.rider_id),
        lambda p: p.pick_id,
    )
    for pick in race_picks:
        rider = riders.get(int(pick.rider_id))
        actual = _result_for_pick(ctx, int(pick.rider_id))
        actual_pos = int(actual.position) if actual is not None else None
        predicted = int(pick.predicted_position or 0)
        if series_u == "PARIS":
            if actual_pos is None and predicted == 1:
                points = 5
            else:
                points = calculate_paris_final_points(predicted, actual_pos)
        else:
            points = calculate_race_pick_points(predicted, actual_pos)
        race_points += int(points)
        if include_picks:
            picks_out.append(
                {
                    "kind": "race",
                    "rider": rider.name if rider else "?",
                    "predicted": predicted,
                    "actual": actual_pos,
                    "points": int(points),
                }
            )

    hs_picks = _unique_latest(
        [p for p in ctx["hs_picks"] if p.user_id is not None and int(p.user_id) == user_id and p.rider_id is not None],
        lambda p: (p.class_name or "").strip().lower(),
        lambda p: p.id,
    )
    if series_u == "MXSM":
        try:
            from mxsm_fantasy import get_mxsm_tippa_classes

            tippa_hs = set(get_mxsm_tippa_classes(comp))
        except Exception:
            tippa_hs = {"mxsm_mx1", "mxsm_mx2"}
        actual_by_cls = {
            (getattr(hs, "class_name", None) or "").strip().lower(): hs
            for hs in ctx["hs_results"]
        }
        correct_classes: set[str] = set()
        for pick in hs_picks:
            cls = (pick.class_name or "").strip().lower()
            rider = riders.get(int(pick.rider_id))
            hit = False
            if cls in tippa_hs:
                actual_hs = actual_by_cls.get(cls)
                hit = bool(actual_hs and _same_rider(ctx, actual_hs.rider_id, pick.rider_id))
                if hit:
                    correct_classes.add(cls)
                    holeshot_points += 10
            if include_picks:
                picks_out.append(
                    {
                        "kind": "holeshot",
                        "rider": rider.name if rider else "?",
                        "class": pick.class_name,
                        "points": 10 if hit else 0,
                    }
                )
        if tippa_hs and correct_classes >= tippa_hs and len(tippa_hs) >= 2:
            holeshot_points = 10 * len(tippa_hs) + 5
            if include_picks:
                picks_out.append({"kind": "holeshot_bonus", "points": 5})
    elif series_u == "PARIS":
        sp_sx1 = False
        sp_sx2 = False
        for pick in hs_picks:
            rider = riders.get(int(pick.rider_id))
            bucket = holeshot_pick_class_for_result(pick.class_name)
            actual_hs = ctx["hs_by_bucket"].get(bucket)
            hit = bool(actual_hs and _same_rider(ctx, actual_hs.rider_id, pick.rider_id))
            points = 20 if hit else 0
            if hit and bucket == "450cc":
                sp_sx1 = True
            elif hit and bucket == "250cc":
                sp_sx2 = True
            holeshot_points += points
            if include_picks:
                picks_out.append(
                    {
                        "kind": "holeshot",
                        "rider": rider.name if rider else "?",
                        "class": pick.class_name,
                        "points": points,
                    }
                )
        if sp_sx1 and sp_sx2:
            holeshot_points = 50
            if include_picks:
                picks_out.append({"kind": "holeshot_bonus", "points": 10})
    else:
        hs_450 = False
        hs_250 = False
        for pick in hs_picks:
            rider = riders.get(int(pick.rider_id))
            bucket = holeshot_pick_class_for_result(pick.class_name)
            actual_hs = ctx["hs_by_bucket"].get(bucket)
            hit = bool(actual_hs and _same_rider(ctx, actual_hs.rider_id, pick.rider_id))
            points = 10 if hit else 0
            if hit and bucket == "450cc":
                hs_450 = True
            elif hit and bucket == "250cc":
                hs_250 = True
            holeshot_points += points
            if include_picks:
                picks_out.append(
                    {
                        "kind": "holeshot",
                        "rider": rider.name if rider else "?",
                        "class": pick.class_name,
                        "points": points,
                    }
                )
        if hs_450 and hs_250:
            holeshot_points = 25
            if include_picks:
                picks_out.append({"kind": "holeshot_bonus", "points": 5})

    if series_u not in TIPPA_ONLY_SERIES:
        wc_rows = [p for p in ctx["wc_picks"] if p.user_id is not None and int(p.user_id) == user_id and p.rider_id is not None]
        wc = max(wc_rows, key=lambda p: int(p.id)) if wc_rows else None
        if wc:
            rider = riders.get(int(wc.rider_id))
            actual_wc = None
            for result in by_rider.values():
                result_class = _result_class(ctx, result)
                if result_class in ("450cc", "450", "sx1") and int(result.position) == int(wc.position or 0):
                    actual_wc = result
                    break
            hit = bool(actual_wc and _same_rider(ctx, actual_wc.rider_id, wc.rider_id))
            if hit:
                wildcard_points += 15
            if include_picks:
                picks_out.append(
                    {
                        "kind": "wildcard",
                        "rider": rider.name if rider else "?",
                        "predicted": int(wc.position or 0),
                        "points": 15 if hit else 0,
                    }
                )

    if series_u == "MXGP":
        for pick in ctx["qual_picks"]:
            if pick.user_id is None or int(pick.user_id) != user_id or pick.rider_id is None:
                continue
            cls = (pick.class_name or "").strip().lower()
            actual_q = ctx["qual_results"].get(cls)
            hit = bool(actual_q and _same_rider(ctx, actual_q.rider_id, pick.rider_id))
            if hit:
                wildcard_points += 10
            if include_picks:
                rider = riders.get(int(pick.rider_id))
                picks_out.append(
                    {
                        "kind": "qualifying",
                        "rider": rider.name if rider else "?",
                        "class": pick.class_name,
                        "points": 10 if hit else 0,
                    }
                )

    if series_u == "PARIS":
        from paris_fantasy import OVERALL_CLASS_SX1, OVERALL_CLASS_SX2

        king_ok = False
        prince_ok = False
        for pick in ctx["qual_picks"]:
            if pick.user_id is None or int(pick.user_id) != user_id or pick.rider_id is None:
                continue
            cls = (pick.class_name or "").strip().lower()
            actual_q = ctx["qual_results"].get(cls)
            hit = bool(actual_q and _same_rider(ctx, actual_q.rider_id, pick.rider_id))
            if hit and cls == OVERALL_CLASS_SX1:
                king_ok = True
                wildcard_points += 50
            elif hit and cls == OVERALL_CLASS_SX2:
                prince_ok = True
                wildcard_points += 50
            if include_picks:
                rider = riders.get(int(pick.rider_id))
                picks_out.append(
                    {
                        "kind": "overall",
                        "rider": rider.name if rider else "?",
                        "class": pick.class_name,
                        "points": 50 if hit else 0,
                    }
                )
        if king_ok and prince_ok:
            wildcard_points = 125
            if include_picks:
                picks_out.append({"kind": "overall_bonus", "points": 25})

    return race_points + holeshot_points + wildcard_points, picks_out


def _recomputed_score_rows(comp, *, include_picks: bool) -> list[dict[str, Any]]:
    from models import User

    series_u = (getattr(comp, "series", None) or "").strip().upper()
    if series_u == "MXON":
        return []
    ctx = _scoring_context(comp)
    if not ctx["has_results"]:
        return []
    user_ids = {int(p.user_id) for p in ctx["race_picks"] if p.user_id is not None}
    user_ids.update(int(p.user_id) for p in ctx["hs_picks"] if p.user_id is not None)
    user_ids.update(int(p.user_id) for p in ctx["wc_picks"] if p.user_id is not None)
    user_ids.update(int(p.user_id) for p in ctx["qual_picks"] if p.user_id is not None)
    rows = []
    for uid in user_ids:
        points, picks = _score_user_from_context(comp, uid, ctx, include_picks=include_picks)
        user = User.query.get(uid)
        row = {
            "user_id": uid,
            "username": _public_name(user),
            "points": int(points),
        }
        if include_picks:
            row["picks"] = picks
        rows.append(row)
    rows.sort(key=lambda row: (-row["points"], row["username"].lower()))
    return rows


def build_race_results(series: str, year: int, race: str, *, include_picks: bool = True) -> dict[str, Any]:
    comp, _listing = _find_race(series, year, race)
    if comp is None:
        raise LookupError("race_not_found")

    stored = _stored_score_rows(int(comp.id))
    series_u = (getattr(comp, "series", None) or "").strip().upper()
    if stored:
        rows = stored
        points_source = "stored"
        ctx = None
        if include_picks and series_u != "MXON":
            ctx = _scoring_context(comp)
    else:
        rows = _recomputed_score_rows(comp, include_picks=include_picks)
        points_source = "recomputed" if rows else "none"
        ctx = None
    leader_points = rows[0]["points"] if rows else 0
    fantasy_results = []
    for index, row in enumerate(rows):
        nxt = rows[index + 1]["points"] if index + 1 < len(rows) else None
        item = {
            "rank": index + 1,
            "username": row["username"],
            "points": row["points"],
            "margin_to_leader": leader_points - row["points"],
            "margin_to_next": None if nxt is None else row["points"] - nxt,
        }
        if include_picks and series_u != "MXON":
            if "picks" in row:
                item["picks"] = row["picks"]
            elif ctx is not None:
                _points, picks = _score_user_from_context(
                    comp, row["user_id"], ctx, include_picks=True
                )
                item["picks"] = picks
        fantasy_results.append(item)

    summary = None
    if rows:
        runner = rows[1] if len(rows) > 1 else None
        summary = {
            "winner": {"username": rows[0]["username"], "points": rows[0]["points"]},
            "runner_up": (
                {"username": runner["username"], "points": runner["points"]} if runner else None
            ),
            "winning_margin": (rows[0]["points"] - runner["points"]) if runner else None,
            "number_of_players": len(rows),
            "average_points": round(sum(row["points"] for row in rows) / len(rows), 1),
        }

    event_date = getattr(comp, "event_date", None)
    return {
        "series": series.strip().upper(),
        "year": int(year),
        "race": {
            "id": int(comp.id),
            "name": comp.name,
            "slug": race_slug(comp.name),
            "date": event_date.isoformat() if event_date else None,
            "series": comp.series,
            "year": _competition_year(comp),
        },
        "scored": bool(rows),
        "points_source": points_source,
        "summary": summary,
        "fantasy_results": fantasy_results,
    }


def default_year(series: str) -> int | None:
    """Newest year that has at least one race for this series code."""
    codes = _series_codes(series)
    if not codes:
        return None
    from models import Competition, Series

    years: set[int] = set()
    rows = (
        Competition.query.outerjoin(Series, Competition.series_id == Series.id)
        .filter(Competition.series.in_(codes))
        .filter(Competition.is_cancelled.is_(False))
        .all()
    )
    for comp in rows:
        year = _competition_year(comp)
        if year:
            years.add(year)
    return max(years) if years else None


def latest_year_for_race(series: str, race: str) -> int | None:
    """Newest year where this race id or slug exists."""
    if _series_codes(series) is None:
        return None
    from models import Competition, Series

    years: set[int] = set()
    scored_years: set[int] = set()
    rows = (
        Competition.query.outerjoin(Series, Competition.series_id == Series.id)
        .filter(Competition.series.in_(_series_codes(series) or ()))
        .filter(Competition.is_cancelled.is_(False))
        .all()
    )
    needle = (race or "").strip()
    slug = race_slug(needle)
    from models import CompetitionResult, CompetitionScore

    for comp in rows:
        year = _competition_year(comp)
        if not year:
            continue
        matched = (needle.isdigit() and int(comp.id) == int(needle)) or (
            race_slug(comp.name) == slug
        )
        if not matched:
            continue
        years.add(year)
        if (
            CompetitionScore.query.filter_by(competition_id=int(comp.id)).first() is not None
            or CompetitionResult.query.filter_by(competition_id=int(comp.id)).first() is not None
        ):
            scored_years.add(year)
    if scored_years:
        return max(scored_years)
    return max(years) if years else None


def fantasy_results_payload(series: str | None, year: str | None, race: str | None) -> tuple[dict[str, Any], int]:
    series_key = (series or "").strip()
    year_key = (year or "").strip()
    if not series_key or not year_key:
        return {"error": "Ange series och year, till exempel series=AMA&year=2026"}, 400
    try:
        year_n = int(year_key)
    except ValueError:
        return {"error": "year måste vara ett årtal"}, 400
    if _series_codes(series_key) is None:
        return {"error": "Okänd serie"}, 400
    try:
        if race and str(race).strip():
            return build_race_results(series_key, year_n, str(race).strip()), 200
        return list_season_races(series_key, year_n), 200
    except LookupError as exc:
        code = str(exc)
        if code == "ambiguous_race":
            return {"error": "Flera race matchar namnet"}, 400
        return {"error": "Racet finns inte"}, 404
    except ValueError:
        return {"error": "Okänd serie"}, 400
