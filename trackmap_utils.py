"""Resolve Pro Motocross (MX) track map images from static files."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, List, Optional, Sequence

# Competition.name (DB) -> tokens to match filenames in pro motocross folder
MX_NAME_MATCH_TOKENS: dict[str, list[str]] = {
    "Fox Raceway National": ["fox", "foxraceway", "fox_raceway", "pala"],
    "Hangtown Classic": ["hangtown"],
    "Thunder Valley National": ["thundervalley", "thunder", "thunder_valley"],
    "High Point National": ["highpoint", "high_point"],
    "RedBud National": ["redbud"],
    "Southwick National": ["southwick"],
    "Spring Creek National": ["springcreek", "spring_creek"],
    "Washougal National": ["washougal"],
    "Unadilla National": ["unadilla"],
    "Budds Creek National": ["buddscreek", "budds", "budd"],
    "Ironman National": ["ironman"],
}

# Official 2027 SX track maps (Racer X / SMX League gallery, Oct 2026).
# Daytona uses the speedway aerial layout (user-supplied; yellow sector dots TBD).
SX_2027_TRACKMAP_FILES: dict[str, list[str]] = {
    "Anaheim 1": ["trackmaps/2027/anaheim1.jpg"],
    "San Diego": ["trackmaps/2027/sandiego.jpg"],
    "Anaheim 2": ["trackmaps/2027/anaheim2.jpg"],
    "San Antonio": ["trackmaps/2027/sanantonio.jpg"],
    "Tampa": ["trackmaps/2027/tampa.jpg"],
    "Glendale": ["trackmaps/2027/glendale.jpg"],
    "Detroit": ["trackmaps/2027/detroit.jpg"],
    "Arlington": ["trackmaps/2027/arlington.jpg"],
    "Daytona": ["trackmaps/2027/daytona.jpg"],
    "Indianapolis": ["trackmaps/2027/indianapolis.jpg"],
    "Seattle": ["trackmaps/2027/seattle.jpg"],
    "Foxborough": ["trackmaps/2027/foxborough.jpg"],
    "Baltimore": ["trackmaps/2027/baltimore.jpg"],
    "East Rutherford": ["trackmaps/2027/eastrutherford.jpg"],
    "Pittsburgh": ["trackmaps/2027/pittsburgh.jpg"],
    "Denver": ["trackmaps/2027/denver.jpg"],
    "Salt Lake City": ["trackmaps/2027/saltlakecity.jpg"],
}


def competition_event_year(competition) -> Optional[int]:
    ed = getattr(competition, "event_date", None)
    if ed is None:
        return None
    try:
        return int(ed.year)
    except Exception:
        return None


def resolve_sx_2027_trackmap_urls(competition_name: str) -> list[str]:
    name = (competition_name or "").strip()
    rels = SX_2027_TRACKMAP_FILES.get(name) or []
    return [r for r in rels if (Path("static") / r).is_file()]


def ensure_sx_2027_trackmap_images() -> dict[str, Any]:
    """Attach released 2027 SX track maps to CompetitionImage (year-scoped)."""
    from models import Competition, CompetitionImage, Series, db

    sx = Series.query.filter_by(name="Supercross", year=2027).first()
    if not sx:
        return {"ok": False, "reason": "no_sx_2027_series"}

    created = 0
    updated = 0
    for name, rels in SX_2027_TRACKMAP_FILES.items():
        existing_files = [r for r in rels if (Path("static") / r).is_file()]
        if not existing_files:
            continue
        image_url = existing_files[0]
        comp = Competition.query.filter_by(name=name, series_id=sx.id).first()
        if not comp:
            continue
        rows = (
            CompetitionImage.query.filter_by(competition_id=comp.id)
            .order_by(CompetitionImage.sort_order)
            .all()
        )
        if not rows:
            db.session.add(
                CompetitionImage(
                    competition_id=comp.id,
                    image_url=image_url,
                    sort_order=0,
                )
            )
            created += 1
            continue
        primary = rows[0]
        if (primary.image_url or "").strip() != image_url:
            primary.image_url = image_url
            updated += 1
        # Drop extras that point at old compressed 2026 maps for this 2027 row
        for extra in rows[1:]:
            db.session.delete(extra)

    if created or updated:
        db.session.commit()
    print(f"[TRACKMAP-2027] SX maps created={created} updated={updated}")
    return {"ok": True, "created": created, "updated": updated}


# Official 2026 SMX playoff maps from supermotocross.com/playoffs/
# Paris Plenitude Arena — aerial layout photos (lördag / söndag, same build).
PARIS_TRACKMAP_FILES: dict[str, list[str]] = {
    "paris_sat": [
        "trackmaps/paris/paris_ladefense_aerial_1.jpg",
        "trackmaps/paris/paris_ladefense_aerial_2.jpg",
    ],
    "paris_sun": [
        "trackmaps/paris/paris_ladefense_aerial_2.jpg",
        "trackmaps/paris/paris_ladefense_aerial_1.jpg",
    ],
}
PARIS_TRACKMAP_DEFAULT: list[str] = [
    "trackmaps/paris/paris_ladefense_aerial_1.jpg",
    "trackmaps/paris/paris_ladefense_aerial_2.jpg",
]

SMX_TRACKMAP_FILES: dict[str, list[str]] = {
    "SMX Playoff 1": [
        "trackmaps/smx/smx_playoff1_columbus.jpg",
        "trackmaps/smx/smx_playoff1_columbus_poster.jpg",
    ],
    "SMX Playoff 2": [
        "trackmaps/smx/smx_playoff2_carson.jpg",
        "trackmaps/smx/smx_playoff2_carson_poster.jpg",
    ],
    "SMX Final": [
        "trackmaps/smx/smx_final_ridgedale.jpg",
        "trackmaps/smx/smx_final_ridgedale_poster.jpg",
    ],
}

# Official 2026 SMX playoffs — supermotocross.com/playoffs/
SMX_RACES_2026: list[dict[str, Any]] = [
    {"name": "SMX Playoff 1", "date": "2026-09-12", "phase": "playoff1", "multiplier": 1.0},
    {"name": "SMX Playoff 2", "date": "2026-09-19", "phase": "playoff2", "multiplier": 2.0},
    {"name": "SMX Final", "date": "2026-09-26", "phase": "final", "multiplier": 3.0},
]

SMX_RACE_META: dict[str, dict[str, Any]] = {
    # start_time = gate drop (visas som racestart).
    # first_quali = när picks låses (absolut lokal tid) — samma princip som MXoN/kval.
    "SMX Playoff 1": {
        "venue": "Historic Crew Stadium",
        "city": "Columbus, OH",
        "timezone": "America/New_York",
        "start_time": (15, 0),
        "first_quali": (12, 50),  # 250 unseeded (historical)
        "gate_label": "15:00 ET",
    },
    "SMX Playoff 2": {
        "venue": "Dignity Health Sports Park",
        "city": "Carson, CA",
        "timezone": "America/Los_Angeles",
        "start_time": (16, 0),
        "first_quali": (9, 50),  # 250 Unseeded Qualifying
        "gate_label": "16:00 PT",
    },
    "SMX Final": {
        "venue": "Thunder Ridge Nature Arena",
        "city": "Ridgedale, MO",
        "timezone": "America/Chicago",
        "start_time": (18, 0),  # Gate Drop — Peacock 01:00 CEST = 18:00 CT
        "first_quali": (12, 0),  # Race Day Live / Qualifying — Peacock 19:00 CEST = 12:00 CT
        "gate_label": "18:00 CT",
    },
}

SMX_VENUE_LABELS: dict[str, str] = {
    name: f"{meta['venue']} · {meta['city']} · gate {meta['gate_label']}"
    for name, meta in SMX_RACE_META.items()
}


def get_smx_race_meta(competition_name: str, event_year: int | None = None) -> Optional[dict[str, Any]]:
    name = (competition_name or "").strip()
    if event_year and int(event_year) >= 2027:
        try:
            from ama_2027_calendar import SMX_RACE_META_2027

            meta = SMX_RACE_META_2027.get(name)
            if meta:
                return meta
        except Exception:
            pass
    return SMX_RACE_META.get(name)


def competition_venue_label(competition) -> Optional[str]:
    """Venue + city for schedule/hero (SMX playoffs)."""
    name = (getattr(competition, "name", None) or "").strip()
    ed = getattr(competition, "event_date", None)
    year = ed.year if ed is not None else None
    meta = get_smx_race_meta(name, year)
    if not meta:
        return None
    return f"{meta['venue']} · {meta['city']}"


def competition_gate_label(competition) -> Optional[str]:
    """Local gate-drop time label (SMX playoffs)."""
    name = (getattr(competition, "name", None) or "").strip()
    ed = getattr(competition, "event_date", None)
    year = ed.year if ed is not None else None
    meta = get_smx_race_meta(name, year)
    if meta:
        return meta.get("gate_label")
    return None


def competition_schedule_venue_label(competition) -> Optional[str]:
    """Venue column for series schedule tables."""
    venue = competition_venue_label(competition)
    gate = competition_gate_label(competition)
    if venue and gate:
        return f"{venue} · gate {gate}"
    return venue

# URL-safe path first (Render/nginx struggle with spaces in static paths)
MX_TRACKMAP_DIR_CANDIDATES = (
    Path("static/trackmaps/pro_motocross"),
    Path("static/trackmaps pro motocross"),
    Path("static/trackmaps/pro motocross"),
    Path("static/trackmaps/promotocross"),
    Path("static/trackmaps/mx"),
)

# Local files under static/trackmaps/MXGP/ (venue stems; match Competition.name)
MXGP_TRACKMAP_DIR = Path("static/trackmaps/MXGP")
MXGP_TRACKMAP_TOKENS: dict[str, list[str]] = {
    "MXGP of Andalucia": ["almonte"],
    "MXGP of Argentina": ["bariloche"],
    "MXGP of Italy": ["montevarchi"],
    "MXGP of Sardegna": ["riola_sardo", "riolasardo"],
    "MXGP of Trentino": ["pietramurata"],
    "MXGP of China": ["shanghai"],
    "MXGP of Latvia": ["kegums"],
    "MXGP of Germany": ["teutschenthal"],
    "MXGP of Great Britain": ["foxhills"],
    "MXGP of Czech Republic": ["loket"],
    "MXGP of Flanders": ["lommel"],
    "MXGP of Sweden": ["uddevalla"],
    "MXGP of The Netherlands": ["arnhem"],
    "MXGP of Turkiye": ["afyon", "afyonkarahisar"],
    "MXGP of Australia": ["darwin_hidden_valley", "darwin", "hiddenvalley"],
    # 2026-only / confirmed venue leftovers (not on 2027 provisional calendar)
    "MXGP of South Africa": ["johannesburg"],
    "MXGP Admin Test GP": ["uddevalla", "lommel"],
    # TBA / venue changed for 2027 (St Jean, Portugal TBA, Switzerland TBA) — no map yet
}

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def _normalize_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _rel_static_prefix(track_dir: Path) -> str:
    rel = track_dir.as_posix().replace("\\", "/")
    if rel.startswith("static/"):
        rel = rel[7:]
    return rel


def find_mx_trackmap_dir() -> Optional[Path]:
    """Directory with the most MX track images (not just first existing folder)."""
    best: Optional[Path] = None
    best_count = 0
    for d in MX_TRACKMAP_DIR_CANDIDATES:
        if not d.is_dir():
            continue
        count = sum(
            1
            for f in d.iterdir()
            if f.is_file() and f.suffix.lower() in _IMAGE_EXTS
        )
        if count > best_count:
            best_count = count
            best = d
    return best if best_count else None


def _tokens_for_competition(competition_name: str) -> list[str]:
    explicit = MX_NAME_MATCH_TOKENS.get(competition_name)
    if explicit:
        return explicit
    base = (
        competition_name.lower()
        .replace(" national", "")
        .replace(" classic", "")
        .strip()
    )
    slug = _normalize_slug(base)
    return [slug] if slug else []


def _score_file(fname: str, tokens: Sequence[str]) -> int:
    stem = _normalize_slug(Path(fname).stem)
    best = 0
    for tok in tokens:
        t = _normalize_slug(tok)
        if not t:
            continue
        if stem == t:
            best = max(best, 100)
        elif t in stem:
            best = max(best, 80 + min(len(t), 20))
        elif stem in t:
            best = max(best, 60)
    return best


def is_paris_competition(competition) -> bool:
    series = (getattr(competition, "series", None) or "").strip().upper()
    if series == "PARIS":
        return True
    phase = (getattr(competition, "phase", None) or "").strip().lower()
    if phase in PARIS_TRACKMAP_FILES:
        return True
    name_l = (getattr(competition, "name", None) or "").strip().lower()
    return "paris supercross" in name_l or name_l.startswith("paris sx")


def resolve_paris_trackmap_urls(competition) -> list[str]:
    """Static-relative paths for Paris SX weekend (Plenitude Arena aerials)."""
    phase = (getattr(competition, "phase", None) or "").strip().lower()
    name_l = (getattr(competition, "name", None) or "").strip().lower()
    if not phase:
        if "söndag" in name_l or "sunday" in name_l:
            phase = "paris_sun"
        elif "lördag" in name_l or "saturday" in name_l:
            phase = "paris_sat"
    rels = PARIS_TRACKMAP_FILES.get(phase) or PARIS_TRACKMAP_DEFAULT
    out: list[str] = []
    for rel in rels:
        if (Path("static") / rel).is_file():
            out.append(rel)
    return out


def is_smx_competition(competition) -> bool:
    series = (getattr(competition, "series", None) or "").strip().upper()
    if series == "SMX":
        return True
    name = (getattr(competition, "name", None) or "").strip()
    return name in SMX_TRACKMAP_FILES


def is_mxgp_competition(competition) -> bool:
    series = (getattr(competition, "series", None) or "").strip().upper()
    if series == "MXGP":
        return True
    name = (getattr(competition, "name", None) or "").strip()
    return name in MXGP_TRACKMAP_TOKENS or name.startswith("MXGP of ")


def resolve_smx_trackmap_urls(competition_name: str) -> List[str]:
    """Static-relative paths for SMX Playoff/Final maps (local files under trackmaps/smx/)."""
    name = (competition_name or "").strip()
    files = SMX_TRACKMAP_FILES.get(name) or []
    out: list[str] = []
    for rel in files:
        if (Path("static") / rel).is_file():
            out.append(rel)
    return out


def resolve_mxgp_trackmap_urls(competition_name: str) -> List[str]:
    """Static-relative paths for MXGP venue maps under trackmaps/MXGP/."""
    name = (competition_name or "").strip()
    if not name or not MXGP_TRACKMAP_DIR.is_dir():
        return []

    tokens = list(MXGP_TRACKMAP_TOKENS.get(name) or [])
    if not tokens:
        # Fallback: "MXGP of Flanders" → flanders (weak) — prefer venue tokens above
        base = name.lower().replace("mxgp of ", "").strip()
        slug = _normalize_slug(base)
        if slug:
            tokens = [slug, base.replace(" ", "_")]

    scored: list[tuple[str, int, str]] = []
    rel_prefix = _rel_static_prefix(MXGP_TRACKMAP_DIR)
    for f in MXGP_TRACKMAP_DIR.iterdir():
        if not f.is_file() or f.suffix.lower() not in _IMAGE_EXTS:
            continue
        score = _score_file(f.name, tokens)
        if score > 0:
            scored.append((f"{rel_prefix}/{f.name}", score, f.name))

    if not scored:
        return []
    scored.sort(key=lambda x: (-x[1], x[2]))
    best = scored[0][1]
    return [rel for rel, score, _ in scored if score >= best - 15]


def is_mx_competition(competition) -> bool:
    """MX by series flag or known Pro Motocross venue name."""
    series = (getattr(competition, "series", None) or "").strip().upper()
    if series == "MX":
        return True
    # A named series is authoritative. "fox" must not turn SX Foxborough into MX.
    if series:
        return False
    name = (getattr(competition, "name", None) or "").strip()
    if not name:
        return False
    if name in MX_NAME_MATCH_TOKENS:
        return True
    slug = _normalize_slug(
        name.lower().replace(" national", "").replace(" classic", "")
    )
    lower = name.lower()
    for key, tokens in MX_NAME_MATCH_TOKENS.items():
        key_slug = _normalize_slug(key)
        if slug == key_slug or (slug and (slug in key_slug or key_slug in slug)):
            return True
        for tok in tokens:
            if tok in lower:
                return True
    return False


def resolve_mx_trackmap_urls(competition_name: str) -> List[str]:
    """
    Return static-relative paths (e.g. trackmaps pro motocross/fox.webp)
    for the given MX competition, searching all candidate folders.
    """
    tokens = _tokens_for_competition(competition_name)
    if not tokens:
        return []

    scored: list[tuple[str, int, str]] = []
    seen_paths: set[str] = set()

    for track_dir in MX_TRACKMAP_DIR_CANDIDATES:
        if not track_dir.is_dir():
            continue
        rel_prefix = _rel_static_prefix(track_dir)
        for f in track_dir.iterdir():
            if not f.is_file() or f.suffix.lower() not in _IMAGE_EXTS:
                continue
            rel = f"{rel_prefix}/{f.name}"
            if rel in seen_paths:
                continue
            seen_paths.add(rel)
            score = _score_file(f.name, tokens)
            if score > 0:
                scored.append((rel, score, f.name))

    if not scored:
        return []

    scored.sort(key=lambda x: (-x[1], x[2]))
    best_score = scored[0][1]
    urls: list[str] = []
    for rel, score, _ in scored:
        if score < best_score - 15 and urls:
            break
        urls.append(rel)
    return urls


def race_background_static_url(competition) -> Optional[str]:
    """Background image path for url_for('static', filename=...) — MX or SX/WSX compressed."""
    if not competition:
        return None
    name = getattr(competition, "name", None) or ""
    series = (getattr(competition, "series", None) or "").strip().upper()

    year = competition_event_year(competition)
    if series == "SX" and year and year >= 2027:
        urls = resolve_sx_2027_trackmap_urls(name)
        # Only official released 2027 maps — never reuse older venue heroes
        return urls[0] if urls else None

    if is_mxgp_competition(competition):
        urls = resolve_mxgp_trackmap_urls(name)
        return urls[0] if urls else None

    if is_mx_competition(competition):
        urls = resolve_mx_trackmap_urls(name)
        return urls[0] if urls else None

    if is_smx_competition(competition):
        urls = resolve_smx_trackmap_urls(name)
        # Prefer track map over poster for race background
        for u in urls:
            if "poster" not in u:
                return u
        return urls[0] if urls else None

    slug = (
        name.lower()
        .replace(" ", "")
        .replace("national", "")
        .replace("classic", "")
    )
    candidates = [slug, name.lower().replace(" ", "")]
    # WSX venues often stored as canadiangp.png / australian.jpg etc.
    if series == "WSX":
        lower = name.lower()
        if "canadian" in lower or "calgary" in lower:
            candidates.extend(["canadiangp", "canadian", "calgary"])
        elif "british" in lower or "birmingham" in lower:
            candidates.extend(["birmingham", "britishgp"])
        elif "buenos" in lower:
            candidates.extend(["buenosaireacitygp", "buenosaires"])
        elif "australian" in lower:
            candidates.extend(["australiangp", "australian"])
        elif "south african" in lower or "southafrica" in lower.replace(" ", ""):
            candidates.extend(["southafricangp", "southafrican"])
        elif "swedish" in lower:
            candidates.extend(["swedishgp", "swedish"])
        elif "zealand" in lower or "christchurch" in lower or "new zealand" in lower:
            candidates.extend(["newzealandgp", "newzealand", "auckland", "christchurch"])
        # Shared WSX fallback hero until official track maps land
        candidates.append("wsx_hero")

    if series == "MXON":
        for rel in ("images/mxon/ernee_trackmap.jpg", "images/mxon/ernee_aerial.jpg", "images/mxon/ernee_2026.jpg"):
            if Path(f"static/{rel}").is_file():
                return rel
        return None

    if is_paris_competition(competition):
        urls = resolve_paris_trackmap_urls(competition)
        return urls[0] if urls else None

    base = Path("static/trackmaps/compressed")
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        for ext in (".jpg", ".png", ".webp", ".jpeg"):
            p = base / f"{cand}{ext}"
            if p.is_file():
                return f"trackmaps/compressed/{cand}{ext}"
    if series == "WSX":
        for rel in ("images/wsx_hero.jpg", "trackmaps/compressed/wsx_hero.jpg"):
            if Path(f"static/{rel}").is_file():
                return rel
    return None


def resolve_competition_hero_static_url(competition) -> Optional[str]:
    """Hero image for emails / cards: DB CompetitionImage, else compressed fallback."""
    if not competition:
        return None
    try:
        from models import CompetitionImage

        first = (
            CompetitionImage.query.filter_by(competition_id=competition.id)
            .order_by(CompetitionImage.sort_order)
            .first()
        )
        url = (getattr(first, "image_url", None) or "").strip() if first else ""
        if url:
            if url.startswith("http://") or url.startswith("https://"):
                return url
            if (Path("static") / url).is_file():
                return url
            # Still return DB path — may exist on deploy even if missing locally
            return url
    except Exception:
        pass
    return race_background_static_url(competition)


def as_trackmap_image_objects(urls: Sequence[str]) -> list[SimpleNamespace]:
    """Template-compatible objects with .image_url (like CompetitionImage)."""
    return [SimpleNamespace(image_url=u, sort_order=i) for i, u in enumerate(urls)]


def get_trackmaps_for_competition(competition) -> list:
    """
    DB CompetitionImage rows first; for MX/SMX fall back to static trackmap folders.
    """
    from models import CompetitionImage

    images = (
        CompetitionImage.query.filter_by(competition_id=competition.id)
        .order_by(CompetitionImage.sort_order)
        .all()
    )
    def _url_exists_locally(url: str) -> bool:
        # DB stores paths used as url_for('static', filename=...)
        # Keep external URLs, but avoid 404s for missing local static files.
        url = (url or "").strip()
        if not url:
            return False
        if url.startswith("http://") or url.startswith("https://"):
            return True
        try:
            p = Path("static") / url
            return p.is_file()
        except Exception:
            return False

    valid_db = []
    for i in images:
        url = (getattr(i, "image_url", None) or "").strip()
        if not url:
            continue
        if _url_exists_locally(url):
            valid_db.append(i)

    series = (getattr(competition, "series", None) or "").strip().upper()
    if series == "MXON":
        urls: list[str] = []
        seen: set[str] = set()
        for i in valid_db:
            url = (getattr(i, "image_url", None) or "").strip()
            if url and url not in seen:
                urls.append(url)
                seen.add(url)
        for mxon_rel in (
            "images/mxon/ernee_trackmap.jpg",
            "images/mxon/ernee_aerial.jpg",
            "images/mxon/ernee_2026.jpg",
        ):
            if mxon_rel not in seen and (Path("static") / mxon_rel).is_file():
                urls.append(mxon_rel)
                seen.add(mxon_rel)
        return as_trackmap_image_objects(urls)

    if valid_db:
        return valid_db

    year = competition_event_year(competition)
    if series == "SX" and year and year >= 2027:
        urls = resolve_sx_2027_trackmap_urls(competition.name or "")
        # Only the released official maps (Anaheim 1/2, San Diego, Baltimore).
        # Do not fall back to older compressed venue images for 2027+.
        return as_trackmap_image_objects(urls) if urls else []

    if is_smx_competition(competition):
        urls = resolve_smx_trackmap_urls(competition.name or "")
        return as_trackmap_image_objects(urls)

    if is_mxgp_competition(competition):
        urls = resolve_mxgp_trackmap_urls(competition.name or "")
        return as_trackmap_image_objects(urls)

    if is_mx_competition(competition):
        urls = resolve_mx_trackmap_urls(competition.name or "")
        return as_trackmap_image_objects(urls)

    if is_paris_competition(competition):
        urls: list[str] = []
        seen: set[str] = set()
        for i in valid_db:
            url = (getattr(i, "image_url", None) or "").strip()
            if url and url not in seen:
                urls.append(url)
                seen.add(url)
        for rel in resolve_paris_trackmap_urls(competition):
            if rel not in seen:
                urls.append(rel)
                seen.add(rel)
        return as_trackmap_image_objects(urls) if urls else []

    # SX / WSX (and other stadium series): use compressed venue heroes until
    # official track maps exist — keeps series schedule cards from looking empty.
    hero = race_background_static_url(competition)
    if hero:
        return as_trackmap_image_objects([hero])
    return []


def get_picks_good_to_know(competition) -> list[str]:
    """Short tips for race picks sidebar («Bra att veta»)."""
    series = getattr(competition, "series", None) or ""
    tips: list[str] = []

    if is_mx_competition(competition):
        tips.extend(
            [
                "Utomhus-MX: banprofil och underlag (sand, lera, hårdpack) påverkar ofta resultatet mer än på SX.",
                "250-klassen kör som en gemensam klass — ingen East/West-uppdelning under Pro Motocross.",
                "Wildcard kan ge extra poäng om du träffar en outsider som presterar över förväntan.",
                "Kolla vilka förare som varit starka på just den här banan tidigare.",
                "Deadline är 2 timmar före start — spara picks i tid.",
            ]
        )
        return tips

    if is_mxgp_competition(competition):
        tips.extend(
            [
                "MXGP: tippa topp 6 MXGP + topp 6 MX2 + holeshot Race 1 + kvalvinnare (lördag).",
                "Ingen wildcard — fokusera på form och bana.",
                "Deadline är 2 timmar före start — spara picks i tid.",
            ]
        )
        return tips

    if series.upper() == "MXSM":
        tips.extend(
            [
                "MXSM: tippa topp 6 per klass + holeshot — ingen wildcard.",
                "Klasserna styrs per deltävling (MX1/MX2, ibland + U17).",
                "Deadline är 2 timmar före start — spara picks i tid.",
            ]
        )
        return tips

    if is_smx_competition(competition):
        name = (getattr(competition, "name", None) or "").strip()
        venue = SMX_VENUE_LABELS.get(name, "")
        mult = getattr(competition, "point_multiplier", None) or 1.0
        tips.extend(
            [
                "SMX Playoffs: två moto + overall (Olympic scoring) — tippa overall-placering.",
                f"Poängmultiplikator denna runda: {mult:g}× (Playoff 1 = 1×, Playoff 2 = 2×, Final = 3×).",
                "Top 20 från kombinerad SX+MX är seedade; wild cards startar på 0 i SMX-titeln.",
                "Deadline är 2 timmar före start — spara picks i tid.",
            ]
        )
        if venue:
            tips.insert(0, venue)
        return tips

    phase = (getattr(competition, "phase", None) or "").strip().lower()
    name_l = (getattr(competition, "name", None) or "").strip().lower()
    is_paris = (
        series.upper() == "PARIS"
        or phase in ("paris_sat", "paris_sun")
        or "paris supercross" in name_l
        or name_l.startswith("paris sx")
    )
    if is_paris:
        tips.append(
            "Förarlistan uppdateras vartefter — tippa gärna redan nu, "
            "men kolla tillbaka om nya namn tillkommer."
        )
        if phase == "paris_sun" or "söndag" in name_l or "sunday" in name_l:
            tips.extend(
                [
                    "Söndag: tippa finalvinnare SX1 + SX2 samt King of Paris och Prince of Paris.",
                    "Poäng: final proximity max 40/klass · King/Prince 50p vardera (hit/miss). Max ~180.",
                    "Leaderboard summerar lördag + söndag. Deadline 2 h före showstart (Paris-tid).",
                ]
            )
        else:
            tips.extend(
                [
                    "Lördag: tippa Superpole (SX1 + SX2) och finalvinnare i varje klass.",
                    "Poäng: Superpole 20+20 (+10 om båda) · final proximity max 40/klass. Max ~130.",
                    "Efter lördag syns delställning — söndag läggs på. Deadline 2 h före showstart.",
                ]
            )
        return tips

    if series == "WSX":
        name = (getattr(competition, "name", None) or "").strip()
        tips.extend(
            [
                "WSX: tippa SX1 och SX2 topp 6 — ingen wildcard-omgång.",
                "Holeshot ger extra poäng — en favorit per klass (SX1 + SX2).",
                "Deadline är 2 timmar före start — spara i tid.",
            ]
        )
        if name == "Canadian GP":
            tips[0:0] = [
                "Calgary / McMahon Stadium — öppningsrunda 2026.",
                "Fyra fill-ins (WC) kör bara denna runda: Alessi, Wilson, Chambers, Fauser.",
                "OUT-listan gömmer säsongsförare som inte står på Calgary-grinden.",
            ]
        return tips

    if series == "MXON":
        tips.extend(
            [
                "MXoN: tippa topp 5 nationer + klassfavoriter (förare i MXGP/MX2/OPEN).",
                "Picks låses 2 timmar före lördagens MXGP-kval — inte söndagens Race 1.",
                "Kval lördag sätter gate; söndag körs tre kombinationsheat för nationsställning.",
            ]
        )
        return tips

    coast = (getattr(competition, "coast_250", None) or "").lower()
    if coast in ("east", "west"):
        tips.append(
            f"250SX denna omgång: {coast.capitalize()} Coast — endast relevanta 250-förare visas."
        )
    elif coast == "both":
        tips.append("250SX Showdown: East och West möts — fler 250-alternativ i listan.")

    if getattr(competition, "is_triple_crown", False):
        tips.append(
            "Triple Crown-format: tre korta main events — form och start är extra viktigt."
        )

    try:
        from services.race_theme import is_military_appreciation_race

        if is_military_appreciation_race(competition):
            tips.insert(
                0,
                "Military Appreciation Day — lag kör ofta camo/militär-grafik. Samma tippregler som vanligt SX.",
            )
        from services.race_theme import is_st_jude_love_moto_race

        if is_st_jude_love_moto_race(competition):
            tips.insert(
                0,
                "St. Jude Love Moto Stop Cancer — specialhelg i Glendale. Samma tippregler som vanligt SX.",
            )
    except Exception:
        pass

    tips.extend(
        [
            "Holeshot-val kan skilja dig från fältet — välj en förare med bra startrit.",
            "Wildcard kan ge stora poäng om du gissar rätt på en överpresterare.",
            "Kolla senaste SX-resultat och skador/OUT-listan innan du låser picks.",
            "Deadline är 2 timmar före start.",
        ]
    )
    return tips
