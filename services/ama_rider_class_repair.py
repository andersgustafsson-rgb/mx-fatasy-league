"""Repair AMA tippa riders whose class was stolen by early Paris SX seed.

Root cause (Paris seed 9fd07ac, Oct 2026):
  ``_find_riders_by_names`` did:
      r = Rider.query.filter(name).first()   # often the ONLY AMA 450 row
      r.class_name = "wsx_sx1"             # destroyed AMA tippa identity

  Provisional Paris roster included Jett/Hunter Lawrence, Plessinger, Shimoda,
  Stewart, Webb, etc. Later commits stopped flipping AMA rows and removed the
  Lawrences from the Paris list — but production data was never restored.

Effect: Anaheim / SX tippa builds lists with ``class_name == "450cc"`` only, so
stars vanish from dropdowns while saved picks still show their names (same id).

This repair is idempotent.
"""
from __future__ import annotations

from typing import Any

from models import (
    Competition,
    HoleshotPick,
    QualifyingPick,
    RacePick,
    Rider,
    WildcardPick,
    db,
)

# AMA tippa class we restore stolen championship rows into.
AMA_450 = "450cc"
AMA_250 = "250cc"
WSX_CLASSES = frozenset({"wsx_sx1", "wsx_sx2"})

# Prefer these as 450 when restoring (known AMA 450 stars).
# Do NOT put Paris SX1 names here just because they raced Paris —
# Paris SX1 ≠ AMA 450 (Jo Shimoda is the cautionary tale).
FORCE_450_NAMES = frozenset(
    {
        "Jett Lawrence",
        "Hunter Lawrence",
        "Aaron Plessinger",
        "Malcolm Stewart",
        "Cooper Webb",
        "Ken Roczen",
        "Chase Sexton",
        "Jason Anderson",
        "Justin Barcia",
        "Justin Cooper",
        "Haiden Deegan",
        "Kyle Chisholm",  # AMA 2027 national #11 — 450 tippa (not 250)
        "Luke Clout",
        "Jordon Smith",  # Triumph 450 2027
        "Mitchell Harrison",  # PRMX Yamaha 450 2027
    }
)

# Hard block: never restore / force these into 450 (AMA 250 tippa).
FORCE_250_NAMES = frozenset(
    {
        "Jo Shimoda",
        "Cole Davies",
        "Seth Hammaker",
        "Nate Thrasher",
        "Julien Beaumer",
        "Kayden Minear",
        "Chance Hymas",
        "Michael Mosiman",
        "Sacha Coenen",
        "Henry Miller",
        "Hamden Hudson",
        "Cameron McAdoo",
        "Levi Kitchen",
        "Ryder DiFrancesco",
    }
)


def _official_wsx_names() -> set[str]:
    try:
        from wsx_fantasy import _WSX_2026_ROSTER_NAMES_BY_CLASS

        return set(_WSX_2026_ROSTER_NAMES_BY_CLASS.get("wsx_sx1") or set()) | set(
            _WSX_2026_ROSTER_NAMES_BY_CLASS.get("wsx_sx2") or set()
        )
    except Exception:
        return set()


def _ama_national_names() -> set[str]:
    try:
        from ama_2027_national_numbers import (
            AMA_2027_NAME_ALIASES,
            AMA_2027_NATIONAL_NUMBERS,
            normalize_ama_name,
        )

        names = set(AMA_2027_NATIONAL_NUMBERS.keys())
        names.update(AMA_2027_NAME_ALIASES.values())
        names.update(AMA_2027_NAME_ALIASES.keys())
        # Normalize common casing
        return {normalize_ama_name(n) for n in names} | names
    except Exception:
        return set(FORCE_450_NAMES)


def _expected_number(name: str) -> int | None:
    try:
        from ama_2027_national_numbers import expected_number_for_name

        return expected_number_for_name(name)
    except Exception:
        return None


def _ama_series_codes() -> tuple[str, ...]:
    return ("SX", "MX", "SMX")


def _remap_ama_comp_picks(from_id: int, to_id: int) -> int:
    """Move SX/MX/SMX tippa rows from stolen wsx id → restored AMA id."""
    if from_id == to_id:
        return 0
    ama_comp_ids = [
        c.id
        for c in Competition.query.filter(
            Competition.series.in_(_ama_series_codes())
        ).all()
    ]
    if not ama_comp_ids:
        return 0
    moved = 0
    for model in (RacePick, HoleshotPick, WildcardPick, QualifyingPick):
        rows = (
            model.query.filter(model.rider_id == from_id)
            .filter(model.competition_id.in_(ama_comp_ids))
            .all()
        )
        for row in rows:
            # Avoid unique collisions if to_id already has a pick on same slot
            try:
                row.rider_id = to_id
                moved += 1
            except Exception:
                db.session.rollback()
    return moved


def find_stolen_ama_riders() -> list[dict[str, Any]]:
    """AMA-named riders stuck as wsx_* without a usable AMA tippa twin."""
    official_wsx = _official_wsx_names()
    ama_names_l = {n.lower() for n in (_ama_national_names() | FORCE_450_NAMES)}
    stolen: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    rows = Rider.query.filter(Rider.class_name.in_(list(WSX_CLASSES))).all()
    for r in rows:
        name = (r.name or "").strip()
        if not name or name.lower() in seen_names:
            continue
        part = (getattr(r, "series_participation", None) or "").strip().lower()
        if part == "paris":
            continue
        if name.lower() not in ama_names_l:
            continue

        has_450 = (
            Rider.query.filter(
                Rider.name == name, Rider.class_name == AMA_450
            ).first()
            is not None
        )
        has_250 = (
            Rider.query.filter(
                Rider.name == name, Rider.class_name == AMA_250
            ).first()
            is not None
        )
        # FORCE_450 stars must have a 450cc row (250 twin is not enough for SX tippa)
        if name in FORCE_250_NAMES:
            if has_250:
                continue
            needs = True
        elif name in FORCE_450_NAMES:
            if has_450:
                continue
            needs = True
        else:
            if has_450 or has_250:
                continue
            needs = True

        if not needs:
            continue

        seen_names.add(name.lower())
        on_wsx_roster = name in official_wsx
        # Target AMA class: explicit 250/450 forces first; WSX SX2 → 250; else 450.
        if name in FORCE_250_NAMES:
            target_class = AMA_250
        elif name in FORCE_450_NAMES:
            target_class = AMA_450
        elif (r.class_name or "") == "wsx_sx2":
            target_class = AMA_250
        else:
            target_class = AMA_450
        # If they are on the real WSX roster, keep wsx row and create AMA twin.
        # Otherwise this wsx class is a Paris theft — reclass back to AMA tippa class.
        if on_wsx_roster:
            action = (
                "create_450_twin" if target_class == AMA_450 else "create_250_twin"
            )
        else:
            action = (
                "reclass_to_450" if target_class == AMA_450 else "reclass_to_250"
            )
        stolen.append(
            {
                "id": int(r.id),
                "name": name,
                "class_name": r.class_name,
                "rider_number": r.rider_number,
                "series_participation": part or None,
                "on_official_wsx_roster": on_wsx_roster,
                "has_450": has_450,
                "action": action,
                "target_class": target_class,
                "expected_number": _expected_number(name),
            }
        )
    stolen.sort(key=lambda x: x["name"])
    return stolen


def repair_stolen_ama_rider_classes(*, dry_run: bool = True) -> dict[str, Any]:
    """Restore AMA tippa identity for riders stolen by Paris→wsx reclass."""
    stolen = find_stolen_ama_riders()
    actions: list[dict[str, Any]] = []

    for item in stolen:
        rider = Rider.query.get(item["id"])
        if not rider:
            continue
        name = item["name"]
        target = item["target_class"]
        exp_num = item.get("expected_number")

        if item["action"] in ("reclass_to_450", "reclass_to_250"):
            actions.append(
                {
                    "action": "reclass",
                    "id": rider.id,
                    "name": name,
                    "from": rider.class_name,
                    "to": target,
                    "number": exp_num or rider.rider_number,
                }
            )
            if not dry_run:
                rider.class_name = target
                if target == AMA_450:
                    rider.coast_250 = None
                if exp_num is not None:
                    rider.rider_number = int(exp_num)
                if (getattr(rider, "series_participation", None) or "").lower() in (
                    "wsx",
                    "paris",
                    "",
                ):
                    rider.series_participation = "all"
            continue

        # create_*_twin: keep wsx row, add AMA tippa row, remap AMA picks
        existing_ama = Rider.query.filter_by(name=name, class_name=target).first()
        if existing_ama:
            actions.append(
                {
                    "action": "skip_twin_exists",
                    "id": rider.id,
                    "name": name,
                    "ama_id": existing_ama.id,
                    "target_class": target,
                }
            )
            if not dry_run and int(existing_ama.id) != int(rider.id):
                _remap_ama_comp_picks(int(rider.id), int(existing_ama.id))
            continue

        actions.append(
            {
                "action": "create_twin",
                "wsx_id": rider.id,
                "name": name,
                "target_class": target,
                "number": exp_num or rider.rider_number,
            }
        )
        if not dry_run:
            twin_kwargs = dict(
                name=name,
                class_name=target,
                rider_number=int(exp_num)
                if exp_num is not None
                else rider.rider_number,
                bike_brand=rider.bike_brand,
                team=rider.team,
                price=int(rider.price or 200000),
                series_participation="all",
                image_url=rider.image_url,
            )
            if hasattr(Rider, "manufacturer"):
                twin_kwargs["manufacturer"] = getattr(rider, "manufacturer", None)
            twin = Rider(**twin_kwargs)
            if target == AMA_250 and not getattr(twin, "coast_250", None):
                twin.coast_250 = "both"
            db.session.add(twin)
            db.session.flush()
            moved = _remap_ama_comp_picks(int(rider.id), int(twin.id))
            actions[-1]["ama_id"] = twin.id
            actions[-1]["picks_remapped"] = moved

    # Eli Tomac retired after 2026 — do not recreate for 2027 tippa/season team.

    if not dry_run and actions:
        db.session.commit()

    return {
        "dry_run": dry_run,
        "stolen_found": len(stolen),
        "actions": actions,
        "summary": {
            "reclass": sum(1 for a in actions if a["action"] == "reclass"),
            "create_twin": sum(1 for a in actions if a["action"] == "create_twin"),
            "create_missing": sum(1 for a in actions if a["action"] == "create_missing"),
            "skip": sum(1 for a in actions if a["action"].startswith("skip")),
        },
    }


def harden_paris_rider_lookup_doc() -> str:
    """Documentation pointer for the Paris guard (see paris_fantasy._find_riders_by_names)."""
    return (
        "Paris must never assign class_name=wsx_* onto an existing AMA 450/250 row. "
        "Create a separate Paris/WSX class row instead."
    )
