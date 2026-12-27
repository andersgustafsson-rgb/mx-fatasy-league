from __future__ import annotations

import os
import traceback
from datetime import date, datetime, timedelta
from functools import wraps
import csv
import pathlib
import unicodedata

import requests
from bs4 import BeautifulSoup

from flask import (
	Blueprint,
	current_app,
	jsonify,
	redirect,
	render_template,
	request,
	Response,
	session,
	url_for,
)

from app.portrait_urls import normalize_racerx_portrait_url, score_racerx_portrait_url

from models import (
	DailyVisitorSighting,
	db,
	Competition,
	CompetitionResult,
	CompetitionScore,
	HoleshotPick,
	League,
	LeagueRequest,
	MxonNationResult,
	PicksSnapshot,
	PushSubscription,
	RacePick,
	Rider,
	SeasonTeam,
	SeasonTeamClassPromotion,
	SeasonTeamRider,
	User,
	WildcardPick,
	rider_query_for_list_ui,
)

bp = Blueprint('admin', __name__, url_prefix='')  # keep same absolute paths

from auth_helpers import is_admin_user, login_required  # noqa: E402


def get_today() -> date:
	return date.today()


def _norm_name_for_match(s: str) -> str:
	s = (s or "").strip()
	if not s:
		return ""
	# Dedup concatenated names: "Cole DaviesCole Davies" / "Cole Davies Cole Davies"
	if len(s) % 2 == 0:
		mid = len(s) // 2
		if s[:mid] == s[mid:]:
			s = s[:mid]
	words = " ".join(s.split())
	parts = words.split(" ")
	if len(parts) >= 4 and len(parts) % 2 == 0:
		half = len(parts) // 2
		if parts[:half] == parts[half:]:
			words = " ".join(parts[:half])
	s = words

	# Strip accents/diacritics and normalize
	s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
	s = s.lower().replace(".", " ")
	s = "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in s)
	return " ".join(s.split())


_RACERX_HTTP_HEADERS = {
	"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124 Safari/537.36",
	"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
	"Accept-Language": "en-US,en;q=0.9",
}


def _absolutize_racerx_img_src(src: str) -> str | None:
	s = (src or "").strip()
	if not s or "post_thumb.png" in s.lower():
		return None
	if s.startswith("//"):
		return "https:" + s
	if s.startswith("http://") or s.startswith("https://"):
		return s
	if s.startswith("/"):
		return "https://racerxonline.com" + s
	return None


def _collect_racerx_img_candidates(soup: BeautifulSoup) -> list[str]:
	out: list[str] = []
	og = soup.select_one('meta[property="og:image"], meta[name="og:image"]')
	if og and og.get("content"):
		u = _absolutize_racerx_img_src(str(og.get("content") or ""))
		if u:
			out.append(u)
	for sel in (
		".rider-hero img",
		".rider-profile img",
		".rider img",
		".profile img",
		"article img",
		".entry-content img",
	):
		for im in soup.select(sel):
			u = _absolutize_racerx_img_src((im.get("src") or "").strip())
			if u:
				out.append(u)
	return out


def _fetch_racerx_og_image(rider_name: str) -> str | None:
	"""Best-effort: fetch RacerX rider page and return a square headshot CDN URL."""
	best_url: str | None = None
	best_score = -9999
	for slug in _racerx_slug_variants(rider_name)[:6]:
		for base_path in ("rider", "riders"):
			for suffix in ("", "/news"):
				page_url = f"https://racerxonline.com/{base_path}/{slug}{suffix}"
				try:
					resp = requests.get(
						page_url,
						headers=_RACERX_HTTP_HEADERS,
						timeout=12,
						allow_redirects=True,
					)
					if resp.status_code != 200:
						continue
					soup = BeautifulSoup(resp.text, "html.parser")
					seen: set[str] = set()
					for cand in _collect_racerx_img_candidates(soup):
						if cand in seen:
							continue
						seen.add(cand)
						sc = score_racerx_portrait_url(cand)
						if sc > best_score:
							best_score = sc
							best_url = cand
					if best_score >= 50:
						return normalize_racerx_portrait_url(best_url)
				except Exception:
					continue
	return normalize_racerx_portrait_url(best_url)


def _import_racerx_portraits_step(*, limit: int = 40) -> dict:
	"""
	Server-side import: set Rider.image_url to RacerX CDN url (no downloads, no base64).
	Processes up to `limit` riders with missing image_url per call.
	"""
	CSV_IN = pathlib.Path("data/racerx_riders_2026.csv")
	if not CSV_IN.exists():
		return {"ok": False, "error": f"missing_csv:{CSV_IN.as_posix()}"}

	limit = int(limit or 40)
	limit = max(1, min(limit, 200))

	# Build candidate set: only 250/450 riders missing image_url
	missing_q = Rider.query.filter(
		((Rider.image_url == None) | (Rider.image_url == "")),  # noqa: E711
		Rider.class_name.in_(["250cc", "450cc"]),
	).order_by(Rider.class_name.asc(), Rider.rider_number.asc().nullslast(), Rider.name.asc())
	missing = missing_q.all()
	if not missing:
		return {"ok": True, "done": True, "updated": 0, "remaining": 0, "total_missing": 0}

	# Read CSV once and build normalized rows list
	csv_rows: list[dict] = []
	with CSV_IN.open(encoding="utf-8") as f:
		rdr = csv.DictReader(f)
		for row in rdr:
			img = (row.get("img_url") or "").strip()
			if not img or img.lower().endswith("post_thumb.png"):
				continue
			name_guess = (row.get("name_guess") or "").strip()
			norm = _norm_name_for_match(name_guess)
			if not norm:
				continue
			row["_norm"] = norm
			csv_rows.append(row)

	updated = 0
	remaining_before = int(len(missing))
	processed_missing = 0
	placeholders = 0
	no_match = 0
	fetched = 0
	fetched_ok = 0
	fetched_fail = 0

	# Iterate missing riders and find best match from CSV (small N, OK to be a bit fuzzy)
	unmatched_sample: list[dict] = []
	for rider in missing:
		if updated >= limit:
			break
		processed_missing += 1
		rn = _norm_name_for_match(rider.name or "")
		if not rn:
			no_match += 1
			continue

		# 1) exact normalized match
		best = next((row for row in csv_rows if row.get("_norm") == rn), None)

		# 2) substring match (either direction)
		if best is None:
			for row in csv_rows:
				cn = row.get("_norm") or ""
				if not cn:
					continue
				if rn in cn or cn in rn:
					best = row
					break

		# 3) last name match + first initial
		if best is None:
			parts = rn.split(" ")
			if len(parts) >= 2:
				first = parts[0]
				last = parts[-1]
				for row in csv_rows:
					cn = row.get("_norm") or ""
					cparts = cn.split(" ")
					if len(cparts) >= 2 and cparts[-1] == last and cparts[0].startswith(first[:1]):
						best = row
						break

		if best is None:
			# Last fallback: fetch profile page by slug and use og:image
			fetched += 1
			img = _fetch_racerx_og_image(rider.name or "")
			if img:
				rider.image_url = normalize_racerx_portrait_url(img) or img
				updated += 1
				fetched_ok += 1
				continue
			fetched_fail += 1
			no_match += 1
			if len(unmatched_sample) < 15:
				unmatched_sample.append(
					{
						"id": int(rider.id),
						"name": rider.name,
						"class": rider.class_name,
						"number": rider.rider_number,
					}
				)
			continue

		img = (best.get("img_url") or "").strip()
		if not img:
			no_match += 1
			continue

		rider.image_url = normalize_racerx_portrait_url(img) or img
		updated += 1

	db.session.commit()

	remaining = missing_q.count()
	return {
		"ok": True,
		"done": remaining == 0,
		"updated": updated,
		"remaining_before": remaining_before,
		"remaining": int(remaining),
		"stats": {
			"processed_missing": int(processed_missing),
			"placeholders_skipped": int(placeholders),
			"no_match_rows": int(no_match),
			"fetched_profile_pages": int(fetched),
			"fetched_ok": int(fetched_ok),
			"fetched_fail": int(fetched_fail),
		},
		"unmatched_sample": unmatched_sample,
	}


def _racerx_portraits_debug() -> dict:
	CSV_IN = pathlib.Path("data/racerx_riders_2026.csv")
	info: dict = {"csv_exists": CSV_IN.exists(), "csv_path": CSV_IN.as_posix()}

	# Optional: inspect a specific rider by name (for debugging UI vs DB)
	inspect_name = (request.args.get("name") or "").strip() if request else ""
	if inspect_name:
		r = (
			Rider.query.filter(db.func.lower(Rider.name) == inspect_name.lower())
			.order_by(Rider.id.asc())
			.first()
		)
		if r:
			info["inspect_rider"] = {
				"id": int(r.id),
				"name": r.name,
				"class": r.class_name,
				"number": r.rider_number,
				"image_url": getattr(r, "image_url", None),
				"has_db_portrait": bool(getattr(r, "rider_image_data", None)),
			}
		else:
			info["inspect_rider"] = {"name": inspect_name, "found": False}

	missing_q = Rider.query.filter(
		((Rider.image_url == None) | (Rider.image_url == "")),  # noqa: E711
		Rider.class_name.in_(["250cc", "450cc"]),
	)
	info["missing_count_250_450"] = int(missing_q.count())
	info["sample_missing"] = [
		{
			"id": int(r.id),
			"name": r.name,
			"class": r.class_name,
			"number": r.rider_number,
			"norm": _norm_name_for_match(r.name or ""),
		}
		for r in missing_q.order_by(Rider.class_name, Rider.rider_number).limit(15).all()
	]

	if not CSV_IN.exists():
		return {"ok": False, **info}

	try:
		rows = list(csv.DictReader(CSV_IN.open(encoding="utf-8")))
		info["csv_total_rows"] = int(len(rows))
		info["csv_sample"] = rows[:10]
	except Exception as e:
		return {"ok": False, **info, "error": f"csv_read_failed:{e}"}

	return {"ok": True, **info}

def _racerx_slug_variants(name: str) -> list[str]:
	raw = (name or "").strip()
	if not raw:
		return []
	base = " ".join(raw.split())
	toks = base.split(" ")
	suffixes = {"jr", "sr", "ii", "iii", "iv", "v"}
	variants = [base]
	if toks and toks[-1].lower().strip(".") in suffixes:
		variants.append(" ".join(toks[:-1]))
	variants.append(" ".join([t for t in toks if len(t) > 1 and not t.endswith(".")]))

	def slugify(s: str) -> str:
		s = (s or "").strip().lower()
		s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
		s = "".join(ch if (ch.isalnum() or ch.isspace()) else " " for ch in s)
		return "-".join(s.split())

	out: list[str] = []
	seen: set[str] = set()
	for v in variants:
		slug = slugify(v)
		if not slug or slug in seen:
			continue
		seen.add(slug)
		out.append(slug)
	return out


@bp.get("/admin/tools/racerx_portraits/trace")
@login_required
def admin_racerx_portraits_trace():
	"""
	Debug: show which RacerX URLs are tried for a rider name and what we find.
	Example:
	  /admin/tools/racerx_portraits/trace?name=Mikkel%20Haarup
	"""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		name = (request.args.get("name") or "").strip()
		if not name:
			return jsonify({"ok": False, "error": "missing_name"}), 400

		slugs = _racerx_slug_variants(name)
		attempts: list[dict] = []

		headers = {
			"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124 Safari/537.36",
			"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
			"Accept-Language": "en-US,en;q=0.9",
		}

		found_img = None
		found_url = None
		for slug in slugs[:6]:
			for base_path in ("rider", "riders"):
				for suffix in ("", "/news"):
					url = f"https://racerxonline.com/{base_path}/{slug}{suffix}"
					row = {"url": url, "status": None, "og_image": None, "img_src": None}
					try:
						resp = requests.get(url, headers=headers, timeout=12, allow_redirects=True)
						row["status"] = int(resp.status_code)
						if resp.status_code == 200:
							soup = BeautifulSoup(resp.text, "html.parser")
							og = soup.select_one('meta[property="og:image"], meta[name="og:image"]')
							if og and og.get("content"):
								og_img = str(og.get("content") or "").strip()
								row["og_image"] = og_img
								if og_img and "post_thumb.png" not in og_img:
									found_img = og_img
									found_url = url
							if not found_img:
								for sel in (".rider-hero img", ".rider img", ".profile img", ".entry-content img", "img"):
									im = soup.select_one(sel)
									if not im:
										continue
									src = (im.get("src") or "").strip()
									if not src or "post_thumb.png" in src:
										continue
									if src.startswith("//"):
										src = "https:" + src
									elif src.startswith("/"):
										src = "https://racerxonline.com" + src
									row["img_src"] = src
									found_img = found_img or src
									found_url = found_url or url
									break
					except Exception as e:
						row["error"] = str(e)
					attempts.append(row)
					if found_img:
						break
				if found_img:
					break
			if found_img:
				break

		return jsonify(
			{
				"ok": True,
				"name": name,
				"slugs": slugs,
				"found_image": found_img,
				"found_on_url": found_url,
				"attempts": attempts[:60],
			}
		)
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.route("/admin/social-recap")
@login_required
def social_recap_page():
	if not is_admin_user():
		return redirect(url_for("index"))
	return render_template("admin_social_recap.html")


@bp.route("/admin/hype-poster")
@login_required
def hype_poster_page():
	if not is_admin_user():
		return redirect(url_for("index"))
	return render_template("admin_hype_poster.html")


@bp.get("/admin/api/smx-seed-poster.png")
@login_required
def smx_seed_poster_png():
	"""PNG: SMX Combined seeding (seed 1–20 + LCQ 21–30). layout=facebook|story|story250"""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	layout = (request.args.get("layout") or "facebook").strip().lower()
	try:
		from smx_seed_poster_service import render_smx_seed_poster_png

		png = render_smx_seed_poster_png(layout=layout)
		return Response(png, mimetype="image/png")
	except Exception as e:
		current_app.logger.exception("smx_seed_poster_png failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.get("/admin/api/season-champion-poster")
@login_required
def season_champion_poster_api():
	"""JSON: AMA year total champion data + FB caption."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	year = request.args.get("year", type=int) or 2026
	try:
		from season_champion_poster_service import build_season_champion_poster_data

		data = build_season_champion_poster_data(year=year)
		return jsonify(data)
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("season_champion_poster_api failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.get("/admin/api/season-champion-poster.png")
@login_required
def season_champion_poster_png():
	"""PNG: AMA Totalställning champion hype — layout=facebook|story."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	year = request.args.get("year", type=int) or 2026
	layout = (request.args.get("layout") or "facebook").strip().lower()
	try:
		from season_champion_poster_service import render_season_champion_poster_png

		png = render_season_champion_poster_png(year=year, layout=layout)
		return Response(png, mimetype="image/png")
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("season_champion_poster_png failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.get("/admin/api/hype-poster")
@login_required
def hype_poster_api():
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	if not comp_id:
		return jsonify({"error": "competition_id_required"}), 400
	try:
		from hype_poster_service import build_hype_poster_data

		data = build_hype_poster_data(comp_id)
		return jsonify(data)
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("hype_poster_api failed: %s", e)
		payload = {"error": str(e) or type(e).__name__, "error_type": type(e).__name__}
		if (os.getenv("ADMIN_API_TRACEBACK", "") or "").strip().lower() in ("1", "true", "yes"):
			payload["traceback"] = traceback.format_exc()
		return jsonify(payload), 500


@bp.get("/admin/api/hype-poster.png")
@login_required
def hype_poster_png():
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	if not comp_id:
		return jsonify({"error": "competition_id_required"}), 400
	layout = (request.args.get("layout") or "facebook").strip().lower()
	try:
		from hype_poster_service import build_hype_poster_data, render_hype_poster_png

		data = build_hype_poster_data(comp_id)
		png = render_hype_poster_png(data, layout=layout)
		return Response(png, mimetype="image/png")
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("hype_poster_png failed: %s", e)
		payload = {"error": str(e) or type(e).__name__, "error_type": type(e).__name__}
		if (os.getenv("ADMIN_API_TRACEBACK", "") or "").strip().lower() in ("1", "true", "yes"):
			payload["traceback"] = traceback.format_exc()
		return jsonify(payload), 500


@bp.route("/admin/mxon-power-ranking-poster")
@bp.route("/admin/power-ranking-poster")
@login_required
def mxon_power_ranking_poster_page():
	if not is_admin_user():
		return redirect(url_for("index"))
	return render_template("admin_mxon_power_ranking_poster.html")


@bp.get("/admin/api/mxon-power-ranking-poster")
@bp.get("/admin/api/power-ranking-poster")
@login_required
def mxon_power_ranking_poster_api():
	"""JSON: power ranking poster data + FB caption (any series)."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	try:
		from mxon_power_ranking_poster_service import build_power_ranking_poster_data

		data = build_power_ranking_poster_data(comp_id)
		return jsonify(data)
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("power_ranking_poster_api failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.get("/admin/api/mxon-power-ranking-poster.png")
@bp.get("/admin/api/power-ranking-poster.png")
@login_required
def mxon_power_ranking_poster_png():
	"""PNG: power rankings — layout=facebook|story. competition_id required for non-MXoN."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	layout = (request.args.get("layout") or "facebook").strip().lower()
	try:
		from mxon_power_ranking_poster_service import (
			build_power_ranking_poster_data,
			render_power_ranking_poster_png,
		)

		data = build_power_ranking_poster_data(comp_id)
		png = render_power_ranking_poster_png(data, layout=layout)
		return Response(png, mimetype="image/png")
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("power_ranking_poster_png failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.route("/admin/mxon-results-recap-poster")
@login_required
def mxon_results_recap_poster_page():
	"""Post-race MXoN recap poster studio (nations + Sweden + fantasy)."""
	if not is_admin_user():
		return redirect(url_for("index"))
	return render_template("admin_mxon_results_recap_poster.html")


@bp.get("/admin/api/mxon-results-recap-poster")
@login_required
def mxon_results_recap_poster_api():
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	try:
		from mxon_results_recap_poster_service import build_mxon_results_recap_data

		data = build_mxon_results_recap_data(comp_id)
		return jsonify(data)
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("mxon_results_recap_poster_api failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.get("/admin/api/mxon-results-recap-poster.png")
@login_required
def mxon_results_recap_poster_png():
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	layout = (request.args.get("layout") or "facebook").strip().lower()
	try:
		from mxon_results_recap_poster_service import (
			build_mxon_results_recap_data,
			render_mxon_results_recap_png,
		)

		data = build_mxon_results_recap_data(comp_id)
		png = render_mxon_results_recap_png(data, layout=layout)
		return Response(png, mimetype="image/png")
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("mxon_results_recap_poster_png failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500


@bp.get("/admin/api/social-recap")
@login_required
def social_recap_api():
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	if not comp_id:
		return jsonify({"error": "competition_id_required"}), 400

	# MXoN uses dedicated results-recap poster (nations + fantasy)
	try:
		from models import Competition

		comp = Competition.query.get(comp_id)
		if comp and (getattr(comp, "series", None) or "").upper() == "MXON":
			from mxon_results_recap_poster_service import build_mxon_results_recap_data

			data = build_mxon_results_recap_data(comp_id)
			data["series"] = "MXON"
			data["competition_name"] = data.get("race_name") or "MXoN"
			data["is_mxon_results_recap"] = True
			data["has_results"] = True
			data["export_dual"] = False
			data["facebook_caption"] = data.get("caption") or ""
			return jsonify(data)
	except ValueError as e:
		return jsonify({"error": str(e), "is_mxon_results_recap": True}), 404
	except Exception as e:
		current_app.logger.exception("social_recap_api mxon branch failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__, "is_mxon_results_recap": True}), 500

	race_top = request.args.get("race_top", default=3, type=int)
	season_top = request.args.get("season_top", default=5, type=int)
	include_race = request.args.get("include_race", "1") not in ("0", "false", "no")
	include_weekly = request.args.get("include_weekly", "1") not in ("0", "false", "no")
	include_season_snippet = request.args.get("include_season_snippet", "1") not in (
		"0",
		"false",
		"no",
	)
	include_facts = request.args.get("include_facts", "1") not in ("0", "false", "no")
	include_rider_podium = request.args.get("include_rider_podium", "1") not in ("0", "false", "no")
	# Bakåtkompatibilitet
	if request.args.get("include_season", "1") in ("0", "false", "no"):
		include_season_snippet = False
	if request.args.get("include_weekly") is None and request.args.get("include_season") == "1":
		include_weekly = True
	try:
		from social_recap_service import build_social_recap_data

		data = build_social_recap_data(
			comp_id,
			race_top=race_top,
			season_top=season_top,
			include_race=include_race,
			include_weekly=include_weekly,
			include_season_snippet=include_season_snippet,
			include_facts=include_facts,
			include_rider_podium=include_rider_podium,
		)
		layout = request.args.get("layout", "facebook")
		if layout == "feed":
			layout = "facebook"
		data["export_dual"] = layout == "facebook"
		return jsonify(data)
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("social_recap_api failed: %s", e)
		payload = {"error": str(e) or type(e).__name__, "error_type": type(e).__name__}
		if (os.getenv("ADMIN_API_TRACEBACK", "") or "").strip().lower() in ("1", "true", "yes"):
			payload["traceback"] = traceback.format_exc()
		return jsonify(payload), 500


@bp.get("/admin/api/social-recap.png")
@login_required
def social_recap_png():
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	comp_id = request.args.get("competition_id", type=int)
	if not comp_id:
		return jsonify({"error": "competition_id_required"}), 400
	race_top = request.args.get("race_top", default=3, type=int)
	season_top = request.args.get("season_top", default=5, type=int)
	include_race = request.args.get("include_race", "1") not in ("0", "false", "no")
	include_weekly = request.args.get("include_weekly", "1") not in ("0", "false", "no")
	include_season_snippet = request.args.get("include_season_snippet", "1") not in (
		"0",
		"false",
		"no",
	)
	include_facts = request.args.get("include_facts", "1") not in ("0", "false", "no")
	include_rider_podium = request.args.get("include_rider_podium", "1") not in ("0", "false", "no")
	if request.args.get("include_season", "1") in ("0", "false", "no"):
		include_season_snippet = False
	layout = request.args.get("layout", "facebook")
	if layout == "feed":
		layout = "facebook"
	if layout not in ("facebook", "portrait", "story"):
		layout = "facebook"

	# MXoN → dedicated results recap PNG (single image FB/Story)
	try:
		from models import Competition

		comp = Competition.query.get(comp_id)
		if comp and (getattr(comp, "series", None) or "").upper() == "MXON":
			from mxon_results_recap_poster_service import (
				build_mxon_results_recap_data,
				render_mxon_results_recap_png,
			)

			mxon_data = build_mxon_results_recap_data(comp_id)
			png_bytes = render_mxon_results_recap_png(
				mxon_data, layout="story" if layout == "story" else "facebook"
			)
			resp = Response(png_bytes, mimetype="image/png")
			resp.headers["Cache-Control"] = "no-store, max-age=0, must-revalidate"
			return resp
	except ValueError as e:
		return jsonify({"error": str(e)}), 404
	except Exception as e:
		current_app.logger.exception("social_recap_png mxon branch failed: %s", e)
		return jsonify({"error": str(e) or type(e).__name__}), 500

	try:
		from social_recap_service import build_social_recap_data, render_social_recap_png

		data = build_social_recap_data(
			comp_id,
			race_top=race_top,
			season_top=season_top,
			include_race=include_race,
			include_weekly=include_weekly,
			include_season_snippet=include_season_snippet,
			include_facts=include_facts,
			include_rider_podium=include_rider_podium,
		)
		data["layout"] = layout
		part = request.args.get("part", "graphic")
		if layout != "facebook":
			part = "graphic"
		png_bytes = render_social_recap_png(data, layout=layout, part=part)
		resp = Response(png_bytes, mimetype="image/png")
		resp.headers["Cache-Control"] = "no-store, max-age=0, must-revalidate"
		try:
			import re
			from urllib.parse import quote

			race = str(data.get("competition_name") or data.get("race_name") or "race")
			slug = re.sub(r"[^a-zA-Z0-9]+", "-", race).strip("-").lower()[:60] or "race"
			suffix = ""
			if layout == "facebook":
				if part == "stats":
					suffix = "-statistik"
				elif part == "graphic":
					suffix = "-resultat"
			fname = f"mx-recap-{slug}{suffix}.png"
			resp.headers["Content-Disposition"] = (
				f'inline; filename="{fname}"; filename*=UTF-8\'\'{quote(fname)}'
			)
		except Exception:
			pass
		try:
			from social_recap_service import (
				RECAP_RENDERER_REV,
				RECAP_TEMPLATE_GRAPHIC,
				recap_renderer_engine,
			)

			resp.headers["X-Recap-Engine"] = recap_renderer_engine()
			resp.headers["X-Recap-Rev"] = RECAP_RENDERER_REV
			resp.headers["X-Recap-Series"] = str(data.get("series") or "")
			if RECAP_TEMPLATE_GRAPHIC.is_file():
				resp.headers["X-Recap-Template-Mtime"] = str(
					int(RECAP_TEMPLATE_GRAPHIC.stat().st_mtime)
				)
		except Exception:
			pass
		return resp
	except ValueError as e:
		msg = str(e)
		if msg == "competition_not_found":
			return jsonify({"error": msg}), 404
		current_app.logger.exception("social_recap_png render failed: %s", e)
		return jsonify({"error": msg, "error_type": type(e).__name__}), 500
	except Exception as e:
		current_app.logger.exception("social_recap_png failed: %s", e)
		payload = {"error": str(e) or type(e).__name__, "error_type": type(e).__name__}
		if (os.getenv("ADMIN_API_TRACEBACK", "") or "").strip().lower() in ("1", "true", "yes"):
			payload["traceback"] = traceback.format_exc()
		return jsonify(payload), 500


@bp.route("/admin")
@login_required
def admin_page():
	if not is_admin_user():
		return redirect(url_for("index"))
	try:
		# fetch minimal data if needed by template; current template loads via APIs
		_ = Competition.query.order_by(Competition.event_date).first()
		return render_template("admin_organized.html")
	except Exception as e:
		return f"<h1>Database Error</h1><p>{e}</p>"


@bp.route("/admin/seed_paris", methods=["GET", "POST"])
def admin_seed_paris():
	from app.routes.paris_admin import admin_seed_paris as _view

	return _view()


@bp.get("/admin/api/paris_roster/<int:competition_id>")
def admin_paris_roster_api(competition_id: int):
	from app.routes.paris_admin import admin_paris_roster_api as _view

	return _view(competition_id)


@bp.post("/admin/paris_results")
def admin_paris_results():
	from app.routes.paris_admin import admin_paris_results as _view

	return _view()


def _last_completed_tippa_competition() -> Competition | None:
	"""Newest finished tippa race (AMA / WSX / MXON / MXGP) with official results."""
	today = get_today()
	ama_ids = {
		row[0]
		for row in db.session.query(CompetitionResult.competition_id).distinct().all()
	}
	try:
		mxon_ids = {
			row[0]
			for row in db.session.query(MxonNationResult.competition_id).distinct().all()
		}
	except Exception:
		mxon_ids = set()
	ids = list(ama_ids | mxon_ids)
	if not ids:
		return None
	return (
		Competition.query.filter(Competition.id.in_(ids))
		.filter(Competition.event_date.isnot(None))
		.filter(Competition.event_date <= today)
		.order_by(Competition.event_date.desc(), Competition.id.desc())
		.first()
	)


def _recent_completed_tippa_competitions(limit: int = 6) -> list[Competition]:
	today = get_today()
	ama_ids = {
		row[0]
		for row in db.session.query(CompetitionResult.competition_id).distinct().all()
	}
	try:
		mxon_ids = {
			row[0]
			for row in db.session.query(MxonNationResult.competition_id).distinct().all()
		}
	except Exception:
		mxon_ids = set()
	ids = list(ama_ids | mxon_ids)
	if not ids:
		return []
	return (
		Competition.query.filter(Competition.id.in_(ids))
		.filter(Competition.event_date.isnot(None))
		.filter(Competition.event_date <= today)
		.order_by(Competition.event_date.desc(), Competition.id.desc())
		.limit(int(limit))
		.all()
	)


def _admin_site_health() -> dict:
	"""Season/site growth metrics for admin overview (direction + charts)."""
	from collections import defaultdict

	today = get_today()
	now = datetime.utcnow()
	d7 = now - timedelta(days=7)
	d14 = now - timedelta(days=14)
	d30 = now - timedelta(days=30)
	week_start = now - timedelta(days=84)  # ~12 weeks

	def _user_created_between(start: datetime, end: datetime | None = None) -> int:
		q = User.query.filter(User.created_at.isnot(None), User.created_at >= start)
		if end is not None:
			q = q.filter(User.created_at < end)
		try:
			return int(q.count() or 0)
		except Exception:
			return 0

	users_total = 0
	try:
		users_total = int(User.query.count() or 0)
	except Exception:
		users_total = 0

	delta_7 = _user_created_between(d7)
	delta_7_prev = _user_created_between(d14, d7)
	delta_30 = _user_created_between(d30)

	# Weekly signup series (oldest → newest)
	weekly: list[dict] = []
	try:
		recent_users = (
			User.query.filter(User.created_at.isnot(None), User.created_at >= week_start)
			.with_entities(User.created_at)
			.all()
		)
		bucket: dict[str, int] = defaultdict(int)
		for (created,) in recent_users:
			if not created:
				continue
			iso = created.isocalendar()
			key = f"{iso.year}-W{iso.week:02d}"
			bucket[key] += 1
		# Fill empty weeks for a continuous sparkline
		cursor = week_start.date() if hasattr(week_start, "date") else week_start
		if isinstance(cursor, datetime):
			cursor = cursor.date()
		end_d = today
		seen: list[str] = []
		while cursor <= end_d:
			iso = cursor.isocalendar()
			key = f"{iso.year}-W{iso.week:02d}"
			if not seen or seen[-1] != key:
				seen.append(key)
			cursor += timedelta(days=1)
		weekly = [{"week": k, "count": int(bucket.get(k, 0))} for k in seen[-12:]]
	except Exception:
		weekly = []

	# Active tippare last 30 days (any tippa activity)
	active_ids: set[int] = set()
	try:
		for model in (RacePick, HoleshotPick, WildcardPick):
			rows = (
				db.session.query(model.user_id)
				.filter(model.created_at.isnot(None), model.created_at >= d30)
				.distinct()
				.all()
			)
			active_ids.update(int(r[0]) for r in rows if r[0] is not None)
	except Exception:
		pass
	try:
		from models import MxonNationPick

		# MxonNationPick has no created_at — use competitions in the last 30 days
		cutoff_day = today - timedelta(days=30)
		mxon_comp_ids = [
			int(r[0])
			for r in db.session.query(Competition.id)
			.filter(
				db.func.upper(Competition.series) == "MXON",
				Competition.event_date.isnot(None),
				Competition.event_date >= cutoff_day,
			)
			.all()
			if r[0] is not None
		]
		if mxon_comp_ids:
			rows = (
				db.session.query(MxonNationPick.user_id)
				.filter(MxonNationPick.competition_id.in_(mxon_comp_ids))
				.distinct()
				.all()
			)
			active_ids.update(int(r[0]) for r in rows if r[0] is not None)
	except Exception:
		pass
	active_tippers_30d = len(active_ids)

	# Tippare per race (distinct users with race/MXoN picks)
	tippare_map: dict[int, int] = defaultdict(int)
	try:
		for cid, n in (
			db.session.query(RacePick.competition_id, db.func.count(db.func.distinct(RacePick.user_id)))
			.group_by(RacePick.competition_id)
			.all()
		):
			if cid is not None:
				tippare_map[int(cid)] = max(tippare_map[int(cid)], int(n or 0))
	except Exception:
		pass
	try:
		from models import MxonNationPick

		for cid, n in (
			db.session.query(
				MxonNationPick.competition_id,
				db.func.count(db.func.distinct(MxonNationPick.user_id)),
			)
			.group_by(MxonNationPick.competition_id)
			.all()
		):
			if cid is not None:
				tippare_map[int(cid)] = max(tippare_map[int(cid)], int(n or 0))
	except Exception:
		pass

	# Prefer current season year races with tippa; fall back to last N with picks
	season_year = today.year
	all_comps = (
		Competition.query.filter(
			Competition.id.in_(list(tippare_map.keys()) or [-1]),
			Competition.event_date.isnot(None),
		)
		.order_by(Competition.event_date.asc(), Competition.id.asc())
		.all()
	)
	all_comps = [c for c in all_comps if tippare_map.get(int(c.id), 0) > 0]

	# Chart: keep recent window readable; direction uses full history below
	chart_comps = list(all_comps)
	year_comps = [c for c in chart_comps if c.event_date and c.event_date.year >= season_year - 1]
	if len(year_comps) >= 4:
		chart_comps = year_comps
	chart_comps = chart_comps[-24:]

	tippare_per_race = [
		{
			"id": int(c.id),
			"name": c.name,
			"series": (c.series or "").upper(),
			"event_date": c.event_date.isoformat() if c.event_date else None,
			"tippare": int(tippare_map.get(int(c.id), 0)),
			"short": (c.name or "")[:18],
		}
		for c in chart_comps
	]

	# Completion: average complete/started over last finished races (reuse assessment)
	completion_rate = None
	completion_n = 0
	try:
		from main import _competition_picks_assessment

		rates = []
		for c in reversed(_recent_completed_tippa_competitions(6)):
			a = _competition_picks_assessment(c)
			started = int(a.get("users_started") or 0)
			complete = int(a.get("users_complete") or 0)
			if started > 0:
				rates.append(100.0 * complete / started)
		if rates:
			completion_rate = round(sum(rates) / len(rates), 1)
			completion_n = len(rates)
	except Exception:
		pass

	# Direction = long horizon (almost since start), not last few races.
	# Tippare: first half of all tippa-races vs second half → "bigger races than early days?"
	# Users: last 90d signups vs prior 90d → growth, not weekend noise / off-weeks.
	all_vals = [int(tippare_map.get(int(c.id), 0)) for c in all_comps]
	tip_score = 0
	tip_ratio = 1.0
	tip_early_avg = None
	tip_late_avg = None
	tip_races_n = len(all_vals)
	if tip_races_n >= 6:
		mid = tip_races_n // 2
		early = all_vals[:mid]
		late = all_vals[mid:]
		tip_early_avg = sum(early) / len(early)
		tip_late_avg = sum(late) / len(late)
		tip_ratio = (tip_late_avg / tip_early_avg) if tip_early_avg else 1.0
		# Soft bands — long-term needs clearer move than ±8%
		if tip_ratio >= 1.12:
			tip_score = 2
		elif tip_ratio <= 0.88:
			tip_score = -2
	elif tip_races_n >= 2:
		tip_early_avg = float(all_vals[0])
		tip_late_avg = float(all_vals[-1])
		tip_ratio = (tip_late_avg / tip_early_avg) if tip_early_avg else 1.0
		if tip_ratio >= 1.2:
			tip_score = 1
		elif tip_ratio <= 0.8:
			tip_score = -1

	d90 = now - timedelta(days=90)
	d180 = now - timedelta(days=180)
	delta_90 = _user_created_between(d90)
	delta_90_prev = _user_created_between(d180, d90)
	user_score = 0
	if delta_90_prev > 0:
		user_ratio = delta_90 / delta_90_prev
	elif delta_90 > 0:
		user_ratio = 1.25  # first growth window — treat as up
	else:
		user_ratio = 1.0
	if user_ratio >= 1.15:
		user_score = 1
	elif user_ratio <= 0.85 and delta_90_prev > 0:
		user_score = -1

	score = tip_score + user_score
	if score > 0:
		direction = "up"
		direction_label = "Uppåt"
	elif score < 0:
		direction = "down"
		direction_label = "Nedåt"
	else:
		direction = "flat"
		direction_label = "Platt"

	return {
		"ok": True,
		"direction": direction,
		"direction_label": direction_label,
		"direction_detail": {
			"horizon": "sedan start",
			"tippare_ratio": round(tip_ratio, 2),
			"tippare_early_avg": round(tip_early_avg, 1) if tip_early_avg is not None else None,
			"tippare_late_avg": round(tip_late_avg, 1) if tip_late_avg is not None else None,
			"tippare_races": tip_races_n,
			"signup_ratio": round(user_ratio, 2),
			"signups_90d": delta_90,
			"signups_90d_prev": delta_90_prev,
			"score": score,
		},
		"users": {
			"total": users_total,
			"delta_7": delta_7,
			"delta_7_prev": delta_7_prev,
			"delta_30": delta_30,
			"delta_90": delta_90,
			"weekly": weekly,
		},
		"active_tippers_30d": active_tippers_30d,
		"completion": {
			"rate": completion_rate,
			"races": completion_n,
		},
		"tippare_per_race": tippare_per_race,
	}


def _admin_last_race_stats() -> dict:
	"""Tippa engagement + scoring snapshot for the most recent finished race."""
	from main import _competition_picks_assessment

	comp = _last_completed_tippa_competition()
	if not comp:
		return {"ok": True, "competition": None}

	assessment = _competition_picks_assessment(comp)
	tippare = int(assessment.get("users_started") or 0)
	complete = int(assessment.get("users_complete") or 0)
	partial = int(assessment.get("users_partial") or 0)

	scores = CompetitionScore.query.filter_by(competition_id=int(comp.id)).all()
	scored = len(scores)
	pts = [int(s.total_points or 0) for s in scores]
	avg_pts = round(sum(pts) / len(pts), 1) if pts else 0
	max_pts = max(pts) if pts else 0
	hs_hits = sum(1 for s in scores if int(s.holeshot_points or 0) > 0)
	wc_hits = sum(1 for s in scores if int(getattr(s, "wildcard_points", 0) or 0) > 0)

	top_name = None
	top_user_id = None
	if scores:
		best = max(scores, key=lambda s: int(s.total_points or 0))
		top_user_id = int(best.user_id) if best.user_id else None
		if top_user_id:
			u = User.query.get(top_user_id)
			if u:
				top_name = (u.display_name or u.username or f"#{top_user_id}").strip()

	history = []
	for c in reversed(_recent_completed_tippa_competitions(6)):
		try:
			a = _competition_picks_assessment(c)
			n = int(a.get("users_started") or 0)
		except Exception:
			n = 0
		history.append(
			{
				"id": int(c.id),
				"name": c.name,
				"series": c.series,
				"event_date": c.event_date.isoformat() if c.event_date else None,
				"tippare": n,
			}
		)

	return {
		"ok": True,
		"competition": {
			"id": int(comp.id),
			"name": comp.name,
			"series": comp.series,
			"event_date": comp.event_date.isoformat() if comp.event_date else None,
		},
		"tippare": tippare,
		"complete": complete,
		"partial": partial,
		"scored": scored,
		"avg_points": avg_pts,
		"max_points": max_pts,
		"top_user": top_name,
		"top_user_id": top_user_id,
		"holeshot_hits": hs_hits,
		"wildcard_hits": wc_hits,
		"history": history,
	}


def _admin_dashboard_insights(
	today_uv: int,
	today_pv: int,
	today_signups: int,
	week_uv_sum: int,
	week_signups: int,
	audience: str = "humans",
) -> dict:
	"""Phase-A engagement KPIs from existing DB (no new page tracking)."""
	now = datetime.utcnow()
	d30 = now - timedelta(days=30)

	def _pct(num: float, denom: float) -> float | None:
		if denom <= 0:
			return None
		return round(100.0 * num / denom, 1)

	insights: dict = {
		"ok": True,
		"conversion": {
			"today_signup_pct": _pct(float(today_signups), float(today_uv)),
			"week_signup_pct": _pct(float(week_signups), float(week_uv_sum)),
			"today_uv": int(today_uv),
			"today_pv": int(today_pv),
			"pages_per_visitor_today": round(today_pv / today_uv, 1) if today_uv > 0 else None,
		},
		"reach": {
			"push_users": 0,
			"email_reachable": 0,
			"email_opt_out": 0,
			"google_accounts": 0,
			"google_pct": None,
		},
		"tippers": {
			"returning_30d": 0,
			"signup_picked_30d": 0,
			"signup_picked_30d_pct": None,
			"signups_30d": 0,
		},
		"visitors": {
			"unique_keys_7d": 0,
			"returning_7d": 0,
			"returning_7d_pct": None,
		},
	}

	try:
		from visit_stats import human_visitor_keys, today_stockholm

		end = today_stockholm()
		start = end - timedelta(days=6)
		if (audience or "humans") == "all":
			rows = (
				db.session.query(
					DailyVisitorSighting.visitor_key,
					db.func.count(DailyVisitorSighting.day),
				)
				.filter(
					DailyVisitorSighting.day >= start,
					DailyVisitorSighting.day <= end,
				)
				.group_by(DailyVisitorSighting.visitor_key)
				.all()
			)
			pairs = [(k, int(n or 0)) for k, n in rows]
		else:
			pairs = human_visitor_keys(start, end)
		unique_keys = len(pairs)
		returning = sum(1 for _k, n in pairs if int(n or 0) >= 2)
		insights["visitors"] = {
			"unique_keys_7d": unique_keys,
			"returning_7d": returning,
			"returning_7d_pct": _pct(float(returning), float(unique_keys)),
		}
	except Exception:
		pass

	try:
		push_users = int(
			db.session.query(db.func.count(db.func.distinct(PushSubscription.user_id))).scalar()
			or 0
		)
		insights["reach"]["push_users"] = push_users
	except Exception:
		pass

	try:
		from main import _ensure_email_opt_out_column, _ensure_google_oauth_columns

		_ensure_google_oauth_columns()
		_ensure_email_opt_out_column()
	except Exception:
		pass

	total_users = 0
	try:
		total_users = int(User.query.count() or 0)
	except Exception:
		pass

	try:
		opt_out = int(User.query.filter_by(email_opt_out=True).count() or 0)
		reachable = int(
			User.query.filter(
				User.email.isnot(None),
				User.email != "",
				User.email_opt_out.is_(False),
			).count()
			or 0
		)
		google_n = int(
			User.query.filter(User.google_sub.isnot(None), User.google_sub != "").count() or 0
		)
		insights["reach"].update(
			{
				"email_opt_out": opt_out,
				"email_reachable": reachable,
				"google_accounts": google_n,
				"google_pct": _pct(float(google_n), float(total_users)),
			}
		)
	except Exception:
		pass

	try:
		returning_tippers = (
			db.session.query(RacePick.user_id)
			.filter(RacePick.created_at.isnot(None), RacePick.created_at >= d30)
			.group_by(RacePick.user_id)
			.having(db.func.count(db.func.distinct(RacePick.competition_id)) >= 2)
			.count()
		)
		insights["tippers"]["returning_30d"] = int(returning_tippers or 0)
	except Exception:
		pass

	try:
		signups_30d = int(
			User.query.filter(User.created_at.isnot(None), User.created_at >= d30).count() or 0
		)
		picked = 0
		if signups_30d > 0:
			picked = int(
				db.session.query(db.func.count(db.func.distinct(User.id)))
				.filter(User.created_at.isnot(None), User.created_at >= d30)
				.filter(
					db.session.query(RacePick.id)
					.filter(RacePick.user_id == User.id)
					.exists()
				)
				.scalar()
				or 0
			)
		insights["tippers"].update(
			{
				"signups_30d": signups_30d,
				"signup_picked_30d": picked,
				"signup_picked_30d_pct": _pct(float(picked), float(signups_30d)),
			}
		)
	except Exception:
		pass

	return insights


@bp.get("/admin/api/dashboard")
@login_required
def admin_dashboard_stats():
	"""KPI payload for admin overview dashboard."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401

	# Local SQLite may lag migrations — don't let one missing column blank the board.
	try:
		from main import (
			_ensure_email_opt_out_column,
			_ensure_google_oauth_columns,
			_ensure_ops_tools_column,
			_sqlite_add_column_if_missing,
		)

		_ensure_google_oauth_columns()
		_ensure_email_opt_out_column()
		_ensure_ops_tools_column()
		_sqlite_add_column_if_missing(
			"competitions", "is_cancelled", "is_cancelled BOOLEAN DEFAULT 0"
		)
		_sqlite_add_column_if_missing(
			"season_teams", "created_at", "created_at DATETIME"
		)
	except Exception:
		pass

	today: dict = {}
	week: dict = {}
	peak: dict = {}
	visit_series: list = []
	visit_err = None
	visit: dict = {}
	try:
		from visit_stats import get_visit_summary

		visit = get_visit_summary(days=14, audience=request.args.get("audience", "humans"))
		today = visit.get("today") or {}
		week = visit.get("last_7_days") or {}
		peak = visit.get("peak") or {}
		# days is newest-first; take 7 for sparkline (oldest→newest)
		raw_days = list(reversed((visit.get("days") or [])[:7]))
		visit_series = [
			{
				"day": d.get("day"),
				"uv": int(d.get("unique_visitors") or 0),
				"signups": int(d.get("new_signups") or 0),
			}
			for d in raw_days
		]
	except Exception as e:
		visit_err = str(e)

	picks = None
	try:
		from main import (
			_admin_picks_stats_payload,
			_current_picks_competition,
			_next_competition_for_pick_reminders,
		)

		comp = _next_competition_for_pick_reminders() or _current_picks_competition()
		if comp:
			picks = _admin_picks_stats_payload(comp)
	except Exception as picks_err:
		picks = {"success": False, "error": str(picks_err)}

	def _safe_count(fn, default=0):
		try:
			return int(fn() or 0)
		except Exception:
			return default

	def _user_total() -> int:
		try:
			from main import _sqlite_add_column_if_missing

			_sqlite_add_column_if_missing(
				"users", "email_opt_out", "email_opt_out BOOLEAN DEFAULT 0"
			)
		except Exception:
			pass
		try:
			return int(User.query.count() or 0)
		except Exception:
			try:
				return int(
					db.session.execute(db.text("SELECT COUNT(*) FROM users")).scalar()
					or 0
				)
			except Exception:
				return 0

	def _table_count(table: str) -> int:
		try:
			return int(
				db.session.execute(db.text(f"SELECT COUNT(*) FROM {table}")).scalar()
				or 0
			)
		except Exception:
			return 0

	pending_reqs = _safe_count(
		lambda: LeagueRequest.query.filter_by(status="pending").count()
	)
	if pending_reqs == 0:
		# ORM may fail on schema drift; try raw
		pending_reqs = 0
		try:
			pending_reqs = int(
				db.session.execute(
					db.text(
						"SELECT COUNT(*) FROM league_requests WHERE status = 'pending'"
					)
				).scalar()
				or 0
			)
		except Exception:
			pending_reqs = 0

	last_race = None
	try:
		last_race = _admin_last_race_stats()
	except Exception as last_err:
		last_race = {"ok": False, "error": str(last_err)}

	site_health = None
	try:
		site_health = _admin_site_health()
	except Exception as health_err:
		site_health = {"ok": False, "error": str(health_err)}

	today_uv = int(today.get("unique_visitors") or 0)
	today_pv = int(today.get("pageviews") or 0)
	today_signups = int(today.get("new_signups") or 0)
	week_uv_sum = int(week.get("unique_visitors") or 0)
	week_signups = int(week.get("new_signups") or 0)
	insights = None
	audience = request.args.get("audience", "humans")
	try:
		insights = _admin_dashboard_insights(
			today_uv,
			today_pv,
			today_signups,
			week_uv_sum,
			week_signups,
			audience=audience,
		)
	except Exception as insights_err:
		insights = {"ok": False, "error": str(insights_err)}

	return jsonify(
		{
			"ok": True,
			"users": {
				"total": _user_total(),
				"today": today_signups,
				"today_names": [
					u.get("username")
					for u in (today.get("new_signup_users") or [])
					if u.get("username")
				],
				"week": week_signups,
			},
			"visits": {
				"today_uv": today_uv,
				"today_pv": today_pv,
				"week_uv": week_uv_sum,
				"week_pv": int(week.get("pageviews") or 0),
				"peak_uv": int(peak.get("unique_visitors") or 0),
				"peak_day": peak.get("day"),
				"series": visit_series,
				"week_uv_note": visit.get("unique_note")
				or "Unika = samma besökscookie under dagen. Summan över 7 dagar kan räkna samma person flera gånger.",
				"audience": visit.get("audience") or "humans",
				"filtered_today": visit.get("filtered_today") or {"bots": 0, "suspects": 0},
			},
			"insights": insights,
			"picks": picks,
			"last_race": last_race,
			"site_health": site_health,
			"season_teams": _table_count("season_teams"),
			"leagues": _table_count("leagues"),
			"pending_league_requests": pending_reqs,
			"visit_error": visit_err,
		}
	)


@bp.get("/admin/api/visit_stats")
@login_required
def admin_visit_stats():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from visit_stats import get_visit_summary

		days = request.args.get("days", 14, type=int)
		audience = request.args.get("audience", "humans")
		return jsonify({"ok": True, **get_visit_summary(days=days, audience=audience)})
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.get("/admin/api/visit_log")
@login_required
def admin_visit_log():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from visit_stats import get_visit_log

		limit = request.args.get("limit", 40, type=int)
		audience = request.args.get("audience", "humans")
		return jsonify({"ok": True, **get_visit_log(limit=limit, audience=audience)})
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.get("/admin/api/recent_signups")
@login_required
def admin_recent_signups():
	"""Recent accounts with spam-risk score for admin overview."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from services.spam_guard import list_recent_signups

		days = request.args.get("days", 21, type=int)
		limit = request.args.get("limit", 40, type=int)
		rows = list_recent_signups(days=days, limit=limit)
		high = sum(1 for r in rows if r.get("level") == "high")
		medium = sum(1 for r in rows if r.get("level") == "medium")
		return jsonify(
			{
				"ok": True,
				"days": days,
				"high": high,
				"medium": medium,
				"signups": rows,
			}
		)
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.get("/admin/api/gsc_summary")
@login_required
def admin_gsc_summary():
	"""Google Search Console clicks/impressions — free API."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from services.search_console import fetch_gsc_summary

		days = request.args.get("days", 28, type=int)
		force = request.args.get("refresh") == "1"
		return jsonify(fetch_gsc_summary(days=days, force=force))
	except Exception as e:
		return jsonify({"ok": False, "error": str(e), "cost": "gratis"}), 500


@bp.get("/admin/gsc/connect")
@login_required
def admin_gsc_connect():
	"""Start one-time OAuth to authorize Search Console (free)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	from public_url import get_public_base_url
	from services.search_console import build_gsc_authorize_url, gsc_oauth_configured
	import secrets

	if not gsc_oauth_configured():
		return (
			"<p>GOOGLE_CLIENT_ID/SECRET saknas. Lägg till samma Google OAuth-klient "
			"som login använder, och lägg redirect URI "
			"<code>https://mx-fantasy.se/admin/gsc/callback</code> i Google Cloud Console.</p>",
			400,
		)
	state = secrets.token_urlsafe(24)
	session["gsc_oauth_state"] = state
	# Same canonical host as Google login — avoids redirect_uri_mismatch on Render.
	redirect_uri = f"{get_public_base_url()}/admin/gsc/callback"
	session["gsc_oauth_redirect_uri"] = redirect_uri
	# ?debug=1 → show exact URI + client id Google will see
	if request.args.get("debug") == "1":
		from services.search_console import _client_id

		cid = _client_id()
		return (
			"<pre style='font:14px/1.4 monospace;padding:1.5rem;background:#0f172a;color:#e2e8f0;white-space:pre-wrap'>"
			f"redirect_uri:\n{redirect_uri}\n\n"
			f"client_id (måste vara SAMMA klient som i Cloud Console):\n{cid or '(SAKNAS)'}\n\n"
			"Jämför client_id med Credentials → OAuth client.\n"
			"Om de skiljer dig: du redigerar fel klient — eller sätt rätt GOOGLE_CLIENT_ID på Render.\n\n"
			"<a href='/admin/gsc/connect' style='color:#67e8f9'>Fortsätt anslut →</a>\n"
			"  eller använd manuell token:\n"
			"<a href='/admin/gsc/manual' style='color:#67e8f9'>/admin/gsc/manual</a>"
			"</pre>"
		)
	return redirect(build_gsc_authorize_url(redirect_uri=redirect_uri, state=state))


@bp.route("/admin/gsc/manual", methods=["GET", "POST"])
@login_required
def admin_gsc_manual():
	"""Paste a refresh token from OAuth Playground (bypasses redirect_uri_mismatch)."""
	if not is_admin_user():
		# HTML — raw JSON confused people opening the URL directly
		return (
			"<p style='font-family:system-ui;padding:1.5rem'>Du måste vara inloggad som <b>admin</b>. "
			"<a href='/login?next=/admin/gsc/manual'>Logga in</a> → öppna sen den här sidan igen.</p>",
			403,
		)
	from services.search_console import DEFAULT_SITE, get_site_url, store_refresh_token

	msg = ""
	current_site = get_site_url() or DEFAULT_SITE
	if request.method == "POST":
		token = (request.form.get("refresh_token") or "").strip()
		site = (request.form.get("site_url") or current_site or DEFAULT_SITE).strip()
		# Allow updating only site URL when token already stored
		if not token:
			try:
				from services.search_console import get_stored_refresh_token, _flag_set, GSC_SITE_KEY

				existing = get_stored_refresh_token()
				if existing and site:
					_flag_set(GSC_SITE_KEY, site)
					return (
						"<p style='font-family:system-ui;padding:1.5rem'>Site URL uppdaterad till "
						f"<code>{site}</code>. "
						"<a href='/admin'>Tillbaka till admin</a></p>"
					)
				msg = "Klistra in refresh_token (eller fyll site URL om token redan sparats)."
			except Exception as e:
				msg = str(e)
		else:
			try:
				store_refresh_token(token, site_url=site or DEFAULT_SITE)
				return (
					"<p style='font-family:system-ui;padding:1.5rem'>Search Console kopplad via manuell token. "
					"<a href='/admin'>Tillbaka till admin</a></p>"
				)
			except Exception as e:
				msg = str(e)

	return f"""
	<div style="font-family:system-ui;max-width:40rem;margin:2rem auto;padding:1.5rem;background:#0f172a;color:#e2e8f0;border-radius:12px;line-height:1.5">
	  <h1 style="font-size:1.2rem">Search Console — manuell token (gratis)</h1>
	  <ol>
	    <li>Öppna <a href="https://developers.google.com/oauthplayground/" style="color:#67e8f9" target="_blank" rel="noopener">OAuth 2.0 Playground</a></li>
	    <li>Kugghjul → egna credentials (samma som Render) → Close</li>
	    <li>Scope: <code>https://www.googleapis.com/auth/webmasters.readonly</code> → Authorize → Exchange</li>
	    <li>Kopiera <b>Refresh token</b> hit (kan lämnas tom om den redan sparats)</li>
	  </ol>
	  <p style="color:#fca5a5">{msg}</p>
	  <form method="post">
	    <label>Refresh token (valfritt om redan sparad)<br>
	      <textarea name="refresh_token" rows="4" style="width:100%;margin:0.4rem 0 0.8rem;padding:0.5rem;border-radius:8px;background:#1e293b;color:#e2e8f0;border:1px solid #334155"></textarea>
	    </label>
	    <label>Site URL (exakt som i Search Console)<br>
	      <input name="site_url" value="https://mx-fantasy.se/" style="width:100%;margin:0.4rem 0 0.8rem;padding:0.5rem;border-radius:8px;background:#1e293b;color:#e2e8f0;border:1px solid #334155">
	    </label>
	    <p style="opacity:0.7;font-size:0.85rem">Din GSC-property är URL-prefix: <code>https://mx-fantasy.se/</code> (inte sc-domain).</p>
	    <button type="submit" style="padding:0.55rem 1rem;border-radius:8px;border:0;background:#22d3ee;color:#0f172a;font-weight:700;cursor:pointer">Spara</button>
	    <a href="/admin" style="margin-left:0.75rem;color:#94a3b8">Avbryt</a>
	  </form>
	</div>
	"""


@bp.get("/admin/gsc/callback")
@login_required
def admin_gsc_callback():
	"""Store GSC refresh token after Google consent."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	from public_url import get_public_base_url
	from services.search_console import (
		DEFAULT_SITE,
		exchange_gsc_code,
		store_refresh_token,
	)

	err = request.args.get("error")
	if err:
		return f"<p>Google fel: {err}</p><p><a href='/admin'>Tillbaka</a></p>", 400
	state = request.args.get("state") or ""
	if not state or state != session.get("gsc_oauth_state"):
		return "<p>Ogiltig OAuth-state.</p>", 400
	code = request.args.get("code") or ""
	redirect_uri = session.get("gsc_oauth_redirect_uri") or (
		f"{get_public_base_url()}/admin/gsc/callback"
	)
	try:
		tok = exchange_gsc_code(code=code, redirect_uri=redirect_uri)
		refresh = tok.get("refresh_token")
		if not refresh:
			return (
				"<p>Inget refresh_token — prova igen (Google kräver "
				"<code>prompt=consent</code>, vilket vi skickar).</p>"
				"<p><a href='/admin/gsc/connect'>Försök igen</a></p>",
				400,
			)
		store_refresh_token(refresh, site_url=DEFAULT_SITE)
		session.pop("gsc_oauth_state", None)
		return (
			"<p>Search Console kopplad (gratis API). "
			"<a href='/admin'>Tillbaka till admin</a> och ladda om översikten.</p>"
		)
	except Exception as e:
		return f"<p>Kunde inte spara token: {e}</p>", 500


@bp.post("/admin/api/visit_stats/reset_today")
@login_required
def admin_visit_stats_reset_today():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from visit_stats import reset_today_stats

		return jsonify({"ok": True, **reset_today_stats()})
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.post("/admin/tools/racerx_portraits/normalize")
@login_required
def admin_racerx_portraits_normalize():
	"""Rewrite stored isCDN URLs to square face crop (fixes wide og:image banners)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		updated = 0
		rows = Rider.query.filter(
			Rider.image_url.isnot(None),
			Rider.image_url != "",
			Rider.image_url.ilike("%iscdn.net%"),
		).all()
		for rider in rows:
			new_url = normalize_racerx_portrait_url(rider.image_url)
			if new_url and new_url != rider.image_url:
				rider.image_url = new_url
				updated += 1
		db.session.commit()
		return jsonify({"ok": True, "updated": int(updated), "checked": len(rows)})
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.post("/admin/tools/racerx_portraits/apply")
@login_required
def admin_racerx_portraits_apply():
	"""Fetch RacerX og:image for one rider by name and save to image_url."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		data = request.get_json(silent=True) or {}
		name = (request.args.get("name") or data.get("name") or "").strip()
		if not name:
			return jsonify({"ok": False, "error": "missing_name"}), 400
		rider = (
			Rider.query.filter(db.func.lower(Rider.name) == name.lower())
			.order_by(Rider.id.asc())
			.first()
		)
		if not rider:
			return jsonify({"ok": False, "error": "rider_not_found", "name": name}), 404
		img = _fetch_racerx_og_image(rider.name or name)
		if not img:
			return jsonify({"ok": False, "error": "no_image_found", "name": rider.name}), 404
		rider.image_url = normalize_racerx_portrait_url(img) or img
		db.session.commit()
		return jsonify(
			{
				"ok": True,
				"id": int(rider.id),
				"name": rider.name,
				"image_url": rider.image_url,
			}
		)
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.post("/admin/tools/racerx_portraits/step")
@login_required
def admin_racerx_portraits_step():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		data = request.get_json(silent=True) or {}
		limit = int(data.get("limit") or 40)
		res = _import_racerx_portraits_step(limit=limit)
		if not res.get("ok"):
			return jsonify(res), 400
		return jsonify(res)
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.get("/admin/tools/racerx_portraits/debug")
@login_required
def admin_racerx_portraits_debug():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		return jsonify(_racerx_portraits_debug())
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.get("/admin/tools/racerx_bio/status")
@login_required
def admin_racerx_bio_status():
	"""Antal förare utan bio (för batch-knapp i förarhantering)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	from sqlalchemy import func
	from racerx_rider_bio import iter_names_needing_racerx_bio

	remaining_without_bio = Rider.query.filter(
		db.or_(Rider.bio.is_(None), Rider.bio == "")
	).count()
	skipped_names = (
		db.session.query(func.count(func.distinct(Rider.name)))
		.filter(Rider.racerx_bio_skip.isnot(None), Rider.racerx_bio_skip != "")
		.scalar()
	) or 0
	all_riders = Rider.query.order_by(Rider.class_name, Rider.rider_number, Rider.name).all()
	remaining_to_fetch = len(iter_names_needing_racerx_bio(all_riders, refresh_all=False))
	return jsonify({
		"ok": True,
		"remaining_without_bio": remaining_without_bio,
		"remaining_to_fetch": remaining_to_fetch,
		"racerx_skipped_names": int(skipped_names),
	})


@bp.get("/admin/tools/racerx_bio/preview")
@login_required
def admin_racerx_bio_preview():
	"""Test: hämta bio från RacerX för en förare (sparar inte)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from racerx_rider_bio import fetch_racerx_rider_profile

		name = (request.args.get("name") or request.args.get("rider") or "").strip()
		if not name:
			return jsonify({"ok": False, "error": "missing_name"}), 400
		return jsonify(fetch_racerx_rider_profile(name))
	except Exception as e:
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.post("/admin/tools/racerx_bio/apply")
@login_required
def admin_racerx_bio_apply():
	"""Spara RacerX-bio på en Rider i databasen (en förare)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from racerx_rider_bio import (
			apply_profile_to_rider,
			fetch_racerx_rider_profile,
			pick_primary_rider_for_name,
		)

		data = request.get_json(silent=True) or {}
		rider_id = data.get("rider_id")
		name = (data.get("name") or "").strip()
		rider = None
		if rider_id:
			rider = Rider.query.get(int(rider_id))
		elif name:
			rider = pick_primary_rider_for_name(name)
		if not rider:
			return jsonify({"ok": False, "error": "rider_not_found"}), 404

		profile = fetch_racerx_rider_profile(name or rider.name or "")
		if not profile.get("ok"):
			return jsonify(profile), 400
		synced = apply_profile_to_rider(rider, profile)
		db.session.commit()
		return jsonify({
			"ok": True,
			"rider_id": rider.id,
			"name": rider.name,
			"class_name": rider.class_name,
			"synced_rider_ids": synced,
			"bio_preview": (rider.bio or "")[:500],
			"source_url": profile.get("source_url"),
		})
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.post("/admin/tools/racerx_bio/sync_twins")
@login_required
def admin_racerx_bio_sync_twins():
	"""Kopiera bio och porträtt från 450/250 till WSX-dubletter (samma namn)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from racerx_rider_bio import sync_all_rider_name_twins

		stats = sync_all_rider_name_twins()
		db.session.commit()
		return jsonify({"ok": True, **stats})
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.get("/admin/tools/mxgp_bio/status")
@login_required
def admin_mxgp_bio_status():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		from mxgp_rider_bio import iter_mxgp_riders_needing_bio

		remaining = len(iter_mxgp_riders_needing_bio(limit=None))
		return jsonify({"ok": True, "remaining_without_bio": remaining})
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.post("/admin/tools/mxgp_bio/bulk")
@login_required
def admin_mxgp_bio_bulk():
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		import time

		t0 = time.monotonic()
		from mxgp_rider_bio import bulk_fetch_mxgp_bios

		data = request.get_json(silent=True) or {}
		limit = int(data.get("limit") or 20)
		limit = max(1, min(limit, 32))
		stats = bulk_fetch_mxgp_bios(limit=limit, pause_sec=0.35)
		stats["elapsed_seconds"] = round(time.monotonic() - t0, 1)
		return jsonify(stats)
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.post("/admin/tools/racerx_bio/bulk")
@login_required
def admin_racerx_bio_bulk():
	"""Bulk-import RacerX-bio (saknar bio först, rate-limited)."""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		import time

		t0 = time.monotonic()
		from racerx_rider_bio import (
			apply_profile_to_rider,
			copy_bio_between_riders,
			fetch_racerx_rider_profile,
			find_rider_with_bio_by_name,
			iter_names_needing_racerx_bio,
			mark_racerx_bio_skip,
			pick_primary_rider_for_name,
			sync_rider_twins,
		)

		data = request.get_json(silent=True) or {}
		limit = min(int(data.get("limit") or 25), 100)
		delay = max(0.35, float(data.get("delay") or 0.6))
		refresh_all = bool(data.get("all"))
		class_name = (data.get("class_name") or "").strip()

		all_riders = Rider.query.order_by(Rider.class_name, Rider.rider_number, Rider.name).all()
		name_keys = iter_names_needing_racerx_bio(
			all_riders,
			refresh_all=refresh_all,
			class_name=class_name,
			limit=limit,
		)

		results = []
		ok_count = 0
		for key in name_keys:
			rider = pick_primary_rider_for_name(key, riders=all_riders)
			if not rider:
				continue
			if class_name and rider.class_name != class_name:
				continue
			name = (rider.name or "").strip()
			entry = {
				"rider_id": rider.id,
				"name": name,
				"class_name": rider.class_name,
				"rider_number": rider.rider_number,
			}
			try:
				existing = find_rider_with_bio_by_name(key, riders=all_riders)
				if existing and not refresh_all and not (rider.bio or "").strip():
					copy_bio_between_riders(existing, rider)
					twins = sync_rider_twins(rider, riders=all_riders)
					db.session.commit()
					entry["ok"] = True
					entry["mode"] = "copy"
					entry["synced_rider_ids"] = twins["bio"] + twins["portrait"]
					ok_count += 1
				else:
					profile = fetch_racerx_rider_profile(name)
					if not profile.get("ok"):
						err = profile.get("error", "not_found")
						entry["ok"] = False
						entry["error"] = err
						entry["skipped"] = True
						mark_racerx_bio_skip(rider, err, riders=all_riders)
						db.session.commit()
						results.append(entry)
						time.sleep(delay)
						continue
					synced = apply_profile_to_rider(rider, profile)
					db.session.commit()
					entry["ok"] = True
					entry["mode"] = "fetch"
					entry["source_url"] = profile.get("source_url")
					entry["synced_rider_ids"] = synced
					ok_count += 1
					time.sleep(delay)
			except Exception as exc:
				db.session.rollback()
				entry["ok"] = False
				entry["error"] = str(exc)
			results.append(entry)

		remaining_without_bio = Rider.query
		if class_name:
			remaining_without_bio = remaining_without_bio.filter(Rider.class_name == class_name)
		if not refresh_all:
			remaining_without_bio = remaining_without_bio.filter(
				db.or_(Rider.bio.is_(None), Rider.bio == "")
			)
		remaining_count = remaining_without_bio.count()
		remaining_to_fetch = len(
			iter_names_needing_racerx_bio(
				all_riders,
				refresh_all=refresh_all,
				class_name=class_name,
			)
		)
		skipped_this_run = sum(1 for r in results if r.get("skipped"))

		twin_sync = {"bio_rows_updated": 0, "portrait_rows_updated": 0}
		try:
			from racerx_rider_bio import sync_all_rider_name_twins

			twin_sync = sync_all_rider_name_twins(riders=all_riders)
			db.session.commit()
		except Exception as _twin_exc:
			db.session.rollback()
			print(f"racerx_bio bulk twin sync: {_twin_exc}")

		return jsonify({
			"ok": True,
			"processed": len(results),
			"imported": ok_count,
			"skipped": skipped_this_run,
			"remaining_without_bio": remaining_count,
			"remaining_to_fetch": remaining_to_fetch,
			"elapsed_seconds": round(time.monotonic() - t0, 1),
			"twin_sync": twin_sync,
			"results": results,
		})
	except Exception as e:
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e), "traceback": traceback.format_exc()}), 500


@bp.route('/competition_management')
@login_required
def competition_management():
	if not is_admin_user():
		return redirect(url_for("index"))
	return render_template("competition_management.html")


@bp.route('/rider_management')
@login_required
def rider_management():
	if not is_admin_user():
		return redirect(url_for("index"))
	try:
		# Undvik rider_image_data / långa textfält → OOM på 512MB (Render).
		base = rider_query_for_list_ui()

		riders_smx = base.filter(
			Rider.class_name.in_(['450cc', '250cc'])
		).order_by(Rider.class_name, Rider.rider_number).all()

		riders_wsx = base.filter(
			Rider.class_name.in_(['wsx_sx1', 'wsx_sx2'])
		).order_by(Rider.class_name, Rider.rider_number).all()

		riders_mxgp = base.filter(
			Rider.series_participation == "mxgp",
			Rider.class_name.in_(["mxgp", "mx2"]),
		).order_by(Rider.class_name, Rider.rider_number).all()

		riders_mxsm = base.filter(
			Rider.series_participation == "mxsm",
			Rider.class_name.in_(["mxsm_mx1", "mxsm_mx2", "mxsm_u17"]),
		).order_by(Rider.class_name, Rider.rider_number).all()

	except Exception as e:
		return f"<h1>Database Error</h1><p>{e}</p>"

	return render_template(
		'rider_management.html',
		riders_smx=riders_smx,
		riders_wsx=riders_wsx,
		riders_mxgp=riders_mxgp,
		riders_mxsm=riders_mxsm,
	)


@bp.route("/rider_management/sync_mxgp_portraits", methods=["POST"])
@login_required
def sync_mxgp_portraits_from_static():
	"""Sätt image_url på MXGP-roster från static/riders/mxgp/*.jpg."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	try:
		from mxgp_fantasy import ensure_mxgp_2026_roster, sync_mxgp_portrait_image_urls

		ensure_mxgp_2026_roster()
		db.session.commit()
		static_root = os.path.join(current_app.root_path, "static")
		updated = sync_mxgp_portrait_image_urls(static_root, commit=True)
		return redirect(url_for("admin.rider_management", _anchor="mxgp", synced=updated))
	except Exception as e:
		db.session.rollback()
		return jsonify({"error": str(e)}), 500


@bp.route('/rider_management/bulk_update_numbers', methods=['POST'])
@login_required
def bulk_update_rider_numbers():
	"""Bulk update rider numbers for SMX riders"""
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	
	try:
		# New rider numbers mapping (from user's list - only those without *)
		NEW_NUMBERS = {
			"Seth Hammaker": 10,
			"Julien Beaumer": 13,
			"Maximus Vohland": 19,
			"Jordon Smith": 20,
			"Coty Schock": 22,
			"Michael Mosiman": 23,
			"Nate Thrasher": 25,
			"Jorge Prado": 26,
			"Chance Hymas": 29,
			"Mikkel Haarup": 31,
			"Austin Forkner": 33,
			"Ryder DiFrancesco": 34,
			"Drew Adams": 35,
			"Garrett Marchbanks": 36,
			"Cole Davies": 37,
			"Valentin Guillod": 39,
			"Parker Ross": 40,
			"Mitchell Harrison": 41,
			"Dilan Schwartz": 42,
			"Lux Turner": 43,
			"Ty Masterpool": 44,
			"Harri Kullas": 48,
			"Cullin Park": 49,
			"Lorenzo Locurcio": 50,
			"Mitchell Oldenburg": 52,
			"Henry Miller": 53,
			"Benny Bloss": 54,
			"Benoit Paturel": 55,
			"Jalek Swoll": 56,
			"Avery Long": 57,
			"Daxton Bennick": 58,
			"Casey Cochran": 59,
			"Hunter Yoder": 60,
			"Max Anstie": 61,
			"Grant Harlan": 62,
			"Fredrik Noren": 63,
			"Romain Pape": 64,
			"Marshal Weltin": 65,
			"Cole Thompson": 66,
			"Hardy Munoz": 67,
			"Enzo Lopes": 68,
			"Jack Chambers": 69,
			"Anthony Bourdon": 70,
			"Carson Mumford": 71,
			"Trevor Colip": 72,
			"Gavin Towers": 73,
			"Gage Linville": 74,
			"Lance Kobusch": 75,
			"Kyle Webster": 76,
			"Derek Kelley": 77,
			"Kevin Moranz": 78,
			"Dylan Walsh": 79,
			"Bryce Shelly": 80,
			"Jerry Robin": 81,
			"Caden Dudney": 82,
			"Justin Rodbell": 83,
			"TJ Albright": 84,
			"Alexander Fedortsov": 85,
			"Jett Reynolds": 86,
			"Jeremy Hand": 87,
			"Mark Fineis": 88,
			"Devin Simonson": 89,
			"John Short": 90,
			"Izaih Clark": 91,
			"Enzo Temmerman": 92,
			"Antonio Cairoli": 93,
			"Luke Neese": 95,
			"Brad West": 97,
			"Derek Drake": 98,
			"Kayden Minear": 99,
		}
		
		smx_riders = rider_query_for_list_ui().filter(
			Rider.class_name.in_(['450cc', '250cc'])
		).all()
		
		# Create mapping
		riders_by_name = {}
		for rider in smx_riders:
			if rider.name in NEW_NUMBERS:
				riders_by_name[rider.name] = rider
			else:
				# Case-insensitive match
				for name in NEW_NUMBERS.keys():
					if rider.name.lower() == name.lower():
						riders_by_name[name] = rider
						break
		
		# Find updates needed
		updates = []
		for name, new_number in NEW_NUMBERS.items():
			if name not in riders_by_name:
				continue
			rider = riders_by_name[name]
			if rider.rider_number != new_number:
				updates.append({
					'rider': rider,
					'current': rider.rider_number,
					'new': new_number
				})
		
		if not updates:
			return jsonify({'message': 'No riders need updates', 'updated': 0})
		
		# Check conflicts
		conflicts = []
		for update in updates:
			existing = Rider.query.filter_by(
				class_name=update['rider'].class_name,
				rider_number=update['new']
			).filter(Rider.id != update['rider'].id).first()
			
			if existing and not any(u['rider'].id == existing.id for u in updates):
				conflicts.append(update)
		
		# Use temporary numbers for conflicts
		temp_num = 9000
		for conflict in conflicts:
			conflict['rider'].rider_number = temp_num
			temp_num += 1
		
		if conflicts:
			db.session.commit()
		
		# Update all riders
		updated_count = 0
		for update in updates:
			update['rider'].rider_number = update['new']
			updated_count += 1
		
		db.session.commit()
		
		return jsonify({
			'success': True,
			'message': f'Updated {updated_count} rider numbers',
			'updated': updated_count,
			'conflicts_resolved': len(conflicts)
		})
		
	except Exception as e:
		db.session.rollback()
		import traceback
		traceback.print_exc()
		return jsonify({'error': str(e)}), 500


@bp.get("/admin/diagnostics/rider_recent_results")
@login_required
def admin_rider_recent_results():
	"""
	Admin: senaste resultat för en förare i en scope (t.ex. SX 250 West).
	Samma path som i main.py — behövs på Render där wsgi använder create_app().
	Exempel:
	  /admin/diagnostics/rider_recent_results?name=romano&series=SX&class=250cc&coast=west&limit=10
	"""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		name_q = (request.args.get("name") or "").strip().lower()
		series = (request.args.get("series") or "SX").strip()
		class_name = (request.args.get("class") or "250cc").strip().lower()
		coast = (request.args.get("coast") or "west").strip().lower()
		limit = int(request.args.get("limit") or 8)
		limit = max(1, min(limit, 30))

		if not name_q:
			return jsonify({"error": "missing_name"}), 400

		rider = (
			Rider.query.filter(db.func.lower(Rider.name).like(f"%{name_q}%"))
			.filter(Rider.class_name == class_name)
			.first()
		)
		if not rider:
			return jsonify({"error": "rider_not_found"}), 404

		comp_q = Competition.query.filter(Competition.series == series).filter(Competition.event_date.isnot(None))
		if class_name == "250cc" and coast in ("east", "west"):
			# DB kan ha "West"/"west" — jämför case-insensitive
			comp_q = comp_q.filter(
				db.func.lower(db.func.trim(Competition.coast_250)) == coast
			)
		comps = comp_q.order_by(Competition.event_date.desc(), Competition.id.desc()).limit(limit).all()

		out = []
		for c in comps:
			res = CompetitionResult.query.filter_by(competition_id=c.id, rider_id=rider.id).first()
			out.append(
				{
					"competition_id": c.id,
					"competition_name": c.name,
					"event_date": c.event_date.isoformat() if c.event_date else None,
					"series": c.series,
					"coast_250": getattr(c, "coast_250", None),
					"position": int(res.position) if res and res.position is not None else None,
					"has_result_in_db": res is not None,
				}
			)

		with_pos = sum(1 for r in out if r.get("has_result_in_db"))

		return jsonify(
			{
				"rider": {
					"id": rider.id,
					"name": rider.name,
					"class": rider.class_name,
					"coast_250": rider.coast_250,
				},
				"filters": {"series": series, "class": class_name, "coast": coast, "limit": limit},
				"competition_count": len(comps),
				"with_result_count": with_pos,
				"result_count": with_pos,
				"results": out,
				"hint": (
					"Inga tävlingar matchade filter (kolla series/coast i DB)."
					if len(comps) == 0
					else (
						"Ingen CompetitionResult-rad för denna förare i dessa race — resultat saknas i DB eller fel rider_id."
						if with_pos == 0
						else None
					)
				),
			}
		)
	except Exception as e:
		return jsonify({"error": str(e)}), 500


@bp.get("/admin/diagnostics/db_fingerprint")
@login_required
def admin_db_fingerprint():
	"""
	Admin: visa vilken DB instansen faktiskt är kopplad mot (utan hemligheter).
	Använd för att verifiera att tjänsten kör på Frankfurt-DB efter migration.
	"""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		# Generic SQLAlchemy engine URL (redacted)
		try:
			engine_url = str(db.engine.url)
			# SQLAlchemy already hides password in most str() representations, but be safe:
			engine_url = engine_url.replace(str(db.engine.url.password or ""), "***") if getattr(db.engine.url, "password", None) else engine_url
		except Exception:
			engine_url = None

		info = {"engine_url": engine_url}

		# Postgres-specific fingerprint
		try:
			row = db.session.execute(
				db.text(
					"select current_database() as db, inet_server_addr()::text as addr, inet_server_port() as port, version() as version"
				)
			).mappings().first()
			if row:
				info["postgres"] = dict(row)
		except Exception as e:
			info["postgres_error"] = str(e)

		return jsonify({"ok": True, "fingerprint": info})
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.get("/admin/diagnostics/picks_snapshots")
@login_required
def admin_picks_snapshots_diagnostics():
	"""
	Admin: verifiera att snapshots finns när picks är låsta.

	- GET /admin/diagnostics/picks_snapshots?competition_id=123
	- Lägg till &create_missing=1 för att skapa saknade snapshots (best-effort).
	"""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		comp_id = int(request.args.get("competition_id") or 0)
		if comp_id <= 0:
			return jsonify({"error": "missing_competition_id"}), 400
		create_missing = str(request.args.get("create_missing") or "").strip() in ("1", "true", "yes")

		comp = Competition.query.get(comp_id)
		if not comp:
			return jsonify({"error": "competition_not_found"}), 404

		# Users with any picks (live tables)
		user_ids = set()
		user_ids.update(
			uid
			for (uid,) in db.session.query(RacePick.user_id)
			.filter(RacePick.competition_id == comp_id)
			.distinct()
			.all()
			if uid is not None
		)
		user_ids.update(
			uid
			for (uid,) in db.session.query(HoleshotPick.user_id)
			.filter(HoleshotPick.competition_id == comp_id)
			.distinct()
			.all()
			if uid is not None
		)
		user_ids.update(
			uid
			for (uid,) in db.session.query(WildcardPick.user_id)
			.filter(WildcardPick.competition_id == comp_id)
			.distinct()
			.all()
			if uid is not None
		)

		existing = {
			int(uid)
			for (uid,) in db.session.query(PicksSnapshot.user_id)
			.filter(PicksSnapshot.competition_id == comp_id)
			.all()
		}
		missing = sorted(int(uid) for uid in user_ids if int(uid) not in existing)

		created = 0
		create_errors: list[str] = []

		if create_missing and missing:
			import json

			for uid in missing:
				try:
					# Minimal snapshot payload (same shape as in main.py)
					rp = (
						RacePick.query.filter_by(user_id=uid, competition_id=comp_id)
						.order_by(RacePick.predicted_position.asc())
						.all()
					)
					race_picks = [
						{"rider_id": int(p.rider_id), "predicted_position": int(p.predicted_position)}
						for p in rp
						if p.rider_id is not None and p.predicted_position is not None
					]

					hp = HoleshotPick.query.filter_by(user_id=uid, competition_id=comp_id).all()
					holeshot_picks = {
						(str(p.class_name).strip() if p.class_name else ""): int(p.rider_id)
						for p in hp
						if p.rider_id is not None
					}
					holeshot_picks = {k: v for k, v in holeshot_picks.items() if k}

					wc = WildcardPick.query.filter_by(user_id=uid, competition_id=comp_id).first()
					payload = {
						"user_id": int(uid),
						"competition_id": int(comp_id),
						"race_picks": race_picks,
						"holeshot_picks": holeshot_picks,
						"wildcard_pick": int(wc.rider_id) if wc and wc.rider_id is not None else None,
						"wildcard_pos": int(wc.position) if wc and wc.position is not None else None,
					}

					db.session.add(
						PicksSnapshot(
							user_id=int(uid),
							competition_id=int(comp_id),
							payload_json=json.dumps(payload, ensure_ascii=False),
							source="admin_diagnostics",
						)
					)
					created += 1
				except Exception as e:
					create_errors.append(f"user_id={uid}: {e}")

			try:
				db.session.commit()
			except Exception as e:
				db.session.rollback()
				create_errors.append(f"commit_failed: {e}")
				created = 0

			# recompute missing after create
			existing2 = {
				int(uid)
				for (uid,) in db.session.query(PicksSnapshot.user_id)
				.filter(PicksSnapshot.competition_id == comp_id)
				.all()
			}
			missing = sorted(int(uid) for uid in user_ids if int(uid) not in existing2)

		return jsonify(
			{
				"ok": True,
				"competition": {"id": comp.id, "name": comp.name, "series": comp.series, "event_date": str(comp.event_date)},
				"users_with_any_live_picks": len(user_ids),
				"snapshots_existing": len(existing),
				"snapshots_missing": len(missing),
				"missing_user_ids": missing[:50],
				"created": created,
				"create_errors": create_errors[:20],
			}
		)
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.get("/admin/diagnostics/picks_snapshots_preview")
@login_required
def admin_picks_snapshots_preview():
	"""
	Admin: visa snapshot-innehåll (summerat) för att verifiera att inga picks "försvunnit".

	- GET /admin/diagnostics/picks_snapshots_preview?competition_id=123
	- Valfritt: &limit=20
	"""
	if not is_admin_user():
		return jsonify({"error": "unauthorized"}), 401
	try:
		import json

		comp_id = int(request.args.get("competition_id") or 0)
		if comp_id <= 0:
			return jsonify({"error": "missing_competition_id"}), 400

		limit = int(request.args.get("limit") or 20)
		limit = max(1, min(limit, 200))

		comp = Competition.query.get(comp_id)
		if not comp:
			return jsonify({"error": "competition_not_found"}), 404

		rows = (
			PicksSnapshot.query.filter_by(competition_id=comp_id)
			.order_by(PicksSnapshot.created_at.desc())
			.limit(limit)
			.all()
		)

		previews = []
		for s in rows:
			try:
				payload = json.loads(s.payload_json or "{}")
			except Exception:
				payload = {}

			user = User.query.get(int(s.user_id)) if s.user_id is not None else None
			username = user.username if user else None

			race_picks = payload.get("race_picks") or []
			holeshot_picks = payload.get("holeshot_picks") or {}
			wildcard_pick = payload.get("wildcard_pick", None)
			wildcard_pos = payload.get("wildcard_pos", None)

			previews.append(
				{
					"user_id": int(s.user_id),
					"username": username,
					"snapshot_id": int(s.id),
					"created_at": (s.created_at.isoformat() if getattr(s, "created_at", None) else None),
					"source": getattr(s, "source", None),
					"counts": {
						"race_picks": (len(race_picks) if isinstance(race_picks, list) else None),
						"holeshot_picks": (len(holeshot_picks) if isinstance(holeshot_picks, dict) else None),
						"has_wildcard": (wildcard_pick is not None),
					},
					"wildcard": {"rider_id": wildcard_pick, "position": wildcard_pos},
				}
			)

		return jsonify(
			{
				"ok": True,
				"competition": {"id": comp.id, "name": comp.name, "series": comp.series, "event_date": str(comp.event_date)},
				"limit": limit,
				"snapshots_returned": len(previews),
				"previews": previews,
			}
		)
	except Exception as e:
		return jsonify({"ok": False, "error": str(e)}), 500


def _rider_option(r: Rider) -> dict:
	return {
		"id": r.id,
		"name": r.name,
		"class_name": r.class_name,
		"rider_number": r.rider_number,
		"bike_brand": r.bike_brand,
	}


@bp.route("/rider_management/class_promotions", methods=["GET"])
@login_required
def list_class_promotions():
	"""Lista MX-klassbyten (gratis säsongsteam-byte) + förare för dropdown."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	from season_team_promotions import ensure_promotions_table

	ensure_promotions_table()
	promotions = []
	for row in (
		SeasonTeamClassPromotion.query.order_by(
			SeasonTeamClassPromotion.created_at.desc()
		).all()
	):
		fr = Rider.query.get(row.from_rider_id)
		tr = Rider.query.get(row.to_rider_id)
		teams = SeasonTeamRider.query.filter_by(rider_id=row.from_rider_id).count()
		promotions.append(
			{
				"id": row.id,
				"from_rider_id": row.from_rider_id,
				"to_rider_id": row.to_rider_id,
				"from_name": fr.name if fr else f"ID {row.from_rider_id}",
				"from_number": fr.rider_number if fr else None,
				"from_class": fr.class_name if fr else "250cc",
				"to_name": tr.name if tr else f"ID {row.to_rider_id}",
				"to_number": tr.rider_number if tr else None,
				"to_class": tr.class_name if tr else "450cc",
				"is_active": row.is_active,
				"note": row.note,
				"teams_with_from": teams,
				"teams_with_250": teams,
				"created_at": row.created_at.isoformat() if row.created_at else None,
			}
		)

	riders_250 = rider_query_for_list_ui().filter_by(class_name="250cc").order_by(Rider.name).all()
	riders_450 = rider_query_for_list_ui().filter_by(class_name="450cc").order_by(Rider.name).all()
	return jsonify(
		{
			"promotions": promotions,
			"riders_250": [_rider_option(r) for r in riders_250],
			"riders_450": [_rider_option(r) for r in riders_450],
		}
	)


@bp.route("/rider_management/class_promotions/setup", methods=["POST"])
@login_required
def setup_class_promotion():
	"""
	Aktivera MX-klassbyte: koppla gammal klass → ny klass och uppdatera startnummer i målklassen.
	JSON: from_rider_id, new_number (eller new_450_number), to_rider_id (valfritt), note (valfritt)
	"""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401

	from season_team_promotions import ensure_promotions_table

	ensure_promotions_table()
	data = request.get_json(silent=True) or {}
	try:
		from_rider_id = int(data.get("from_rider_id"))
		raw_num = data.get("new_number", data.get("new_450_number"))
		new_number = int(raw_num)
	except (TypeError, ValueError):
		return jsonify({"error": "from_rider_id och new_number krävs"}), 400

	to_rider_id = data.get("to_rider_id")
	note = (data.get("note") or "").strip() or None

	from_rider = Rider.query.get(from_rider_id)
	if not from_rider:
		return jsonify({"error": "Föraren (gammal klass) hittades inte"}), 404
	if from_rider.class_name not in ("250cc", "450cc"):
		return jsonify({"error": "from_rider_id måste vara 250cc eller 450cc"}), 400

	target_class = "450cc" if from_rider.class_name == "250cc" else "250cc"
	from_short = "250" if from_rider.class_name == "250cc" else "450"
	to_short = "450" if target_class == "450cc" else "250"

	if to_rider_id:
		try:
			to_rider_id = int(to_rider_id)
		except (TypeError, ValueError):
			return jsonify({"error": "Ogiltigt to_rider_id"}), 400
		to_rider = Rider.query.get(to_rider_id)
	else:
		to_rider = (
			Rider.query.filter(
				Rider.name.ilike(from_rider.name.strip()),
				Rider.class_name == target_class,
			)
			.order_by(Rider.id.desc())
			.first()
		)

	if not to_rider:
		return jsonify(
			{
				"error": (
					f"Ingen {to_short}-förare hittades med samma namn. "
					f"Skapa {to_short}-raden först under förarlistan."
				)
			}
		), 400
	if to_rider.class_name != target_class:
		return jsonify({"error": f"to_rider_id måste vara {target_class}"}), 400
	if to_rider.class_name == from_rider.class_name:
		return jsonify({"error": "Från- och till-förare måste vara olika klasser"}), 400

	conflict = (
		Rider.query.filter_by(class_name=target_class, rider_number=new_number)
		.filter(Rider.id != to_rider.id)
		.first()
	)
	if conflict:
		return jsonify(
			{
				"error": "nummer_upptaget",
				"message": (
					f"#{new_number} i {to_short} är redan {conflict.name}. "
					"Byt nummer på den föraren först."
				),
				"existing_rider_id": conflict.id,
				"existing_rider_name": conflict.name,
			}
		), 409

	old_to_number = to_rider.rider_number
	to_rider.rider_number = new_number

	row = SeasonTeamClassPromotion.query.filter_by(from_rider_id=from_rider_id).first()
	if not row:
		row = SeasonTeamClassPromotion(
			from_rider_id=from_rider_id,
			to_rider_id=to_rider.id,
			is_active=True,
			note=note,
		)
		db.session.add(row)
	else:
		row.to_rider_id = to_rider.id
		row.is_active = True
		row.note = note

	db.session.commit()
	teams = SeasonTeamRider.query.filter_by(rider_id=from_rider_id).count()
	return jsonify(
		{
			"success": True,
			"message": (
				f"Klassbyte aktivt: {from_rider.name} "
				f"(#{from_rider.rider_number} {from_short}) → "
				f"{to_rider.name} (#{old_to_number} → #{new_number} {to_short}). "
				f"{teams} säsongsteam har fortfarande {from_short}-versionen (gratis byte)."
			),
			"promotion_id": row.id,
			"teams_with_from": teams,
			"teams_with_250": teams,
		}
	)


@bp.route("/rider_management/class_promotions/<int:promo_id>", methods=["PATCH", "DELETE"])
@login_required
def manage_class_promotion(promo_id: int):
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	from season_team_promotions import ensure_promotions_table

	ensure_promotions_table()
	row = SeasonTeamClassPromotion.query.get_or_404(promo_id)

	if request.method == "DELETE":
		db.session.delete(row)
		db.session.commit()
		return jsonify({"success": True, "message": "Klassbyte borttaget"})

	data = request.get_json(silent=True) or {}
	if "is_active" in data:
		row.is_active = bool(data["is_active"])
	if "note" in data:
		row.note = (data.get("note") or "").strip() or None
	db.session.commit()
	return jsonify({"success": True, "is_active": row.is_active})


def _entry_list_payload() -> tuple[str, str, str | None, bool, int, bool, bool, bool, bool]:
	data = request.get_json(silent=True) or {}
	text = (data.get("text") or "").strip()
	class_name = (data.get("class_name") or "250cc").strip()
	coast_raw = data.get("coast_250")
	coast_250 = (coast_raw or "").strip() or None
	if coast_250 not in ("west", "east"):
		coast_250 = None
	only_marked_new = bool(data.get("only_marked_new"))
	default_price = int(data.get("default_price") or 100_000)
	add_new = bool(data.get("add_new", False))
	update_numbers = bool(data.get("update_numbers", False))
	confirm_season_active = bool(data.get("confirm_season_active", False))
	allow_cross_class_create = bool(data.get("allow_cross_class_create", False))
	return (
		text,
		class_name,
		coast_250,
		only_marked_new,
		default_price,
		add_new,
		update_numbers,
		confirm_season_active,
		allow_cross_class_create,
	)


def _entry_list_season_active() -> bool:
	try:
		from main import is_season_active
		return bool(is_season_active())
	except Exception:
		return False


def _parse_and_diff_entry_list(
	text: str,
	class_name: str,
	coast_250: str | None,
	only_marked_new: bool,
):
	from entry_list_import import diff_against_db, normalize_class_name, parse_provisional_entry_text

	klass = normalize_class_name(class_name)
	parsed = parse_provisional_entry_text(text, klass)
	if only_marked_new:
		parsed = [p for p in parsed if p.get("is_new_in_list")]
	diff = diff_against_db(parsed, klass, coast_250, rider_query_for_list_ui())
	return klass, diff


def _serialize_diff(diff: dict) -> dict:
	def row(p: dict, extra: dict | None = None) -> dict:
		out = {
			"number": p["number"],
			"name": p["name"],
			"bike_brand": p.get("bike_brand"),
			"hometown": p.get("hometown"),
			"is_new_in_list": p.get("is_new_in_list", False),
		}
		if extra:
			out.update(extra)
		return out

	number_updates = diff.get("number_updates") or []

	other_class = diff.get("other_class") or []

	return {
		"parsed_total": diff["parsed_total"],
		"new_count": len(diff["new"]),
		"existing_count": len(diff["existing"]),
		"other_class_count": len(other_class),
		"number_updates_count": len(number_updates),
		"name_variants_count": len(diff.get("name_variants") or []),
		"number_conflicts_count": len(diff["number_conflicts"]),
		"new": [row(p) for p in diff["new"]],
		"other_class": [
			row(
				p,
				{
					"existing_id": p.get("existing_id"),
					"existing_number": p.get("existing_number"),
					"existing_class": p.get("existing_class"),
					"note": p.get("note"),
				},
			)
			for p in other_class
		],
		"number_updates": [
			row(
				p,
				{
					"existing_id": p.get("existing_id"),
					"existing_number": p.get("existing_number"),
					"number_changed": True,
				},
			)
			for p in number_updates
		],
		"existing": [
			row(
				p,
				{
					"existing_id": p.get("existing_id"),
					"existing_number": p.get("existing_number"),
					"number_changed": p.get("number_changed"),
				},
			)
			for p in diff["existing"]
		],
		"number_conflicts": [
			row(p, {"existing_id": p.get("existing_id"), "existing_name": p.get("existing_name")})
			for p in diff["number_conflicts"]
		],
	}


def _serialize_review(klass: str, diff: dict) -> list[dict]:
	from entry_list_import import build_review_items

	items = build_review_items(diff, klass)
	out = []
	for it in items:
		row = {
			"key": it["key"],
			"action": it["action"],
			"action_label": it["action_label"],
			"selectable": it["selectable"],
			"name": it["name"],
			"list": it.get("list"),
			"db": it.get("db"),
			"note": it.get("note"),
			"coast_mismatch": it.get("coast_mismatch", False),
			"is_new_in_list": it.get("is_new_in_list", False),
			"can_ignore": it.get("can_ignore", True),
		}
		out.append(row)
	return out


@bp.route("/rider_management/entry_list/preview", methods=["POST"])
@login_required
def entry_list_preview():
	"""Preview pasted provisional entry list; show only riders not already in DB."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401

	text, class_name, coast_250, only_marked_new, _, _, _, _, _ = _entry_list_payload()
	if not text:
		return jsonify({"error": "Klistra in entry list först"}), 400

	try:
		klass, diff = _parse_and_diff_entry_list(text, class_name, coast_250, only_marked_new)
		body = _serialize_diff(diff)
		body["review_items"] = _serialize_review(klass, diff)
		body["selectable_count"] = sum(1 for i in body["review_items"] if i["selectable"])
		body["success"] = True
		body["class_name"] = klass
		body["coast_250"] = coast_250
		body["filtered_marked_new_only"] = only_marked_new
		body["season_active"] = _entry_list_season_active()
		body["safety_note"] = (
			"Poäng, picks och säsongsteam följer förarens id. "
			"Importen ändrar aldrig klass och tar inte bort förare. "
			"Samma namn i annan klass (t.ex. 250→450) skapas inte automatiskt — använd MX-klassbyte."
		)
		return jsonify(body)
	except Exception as e:
		print(f"entry_list_preview error: {e}")
		traceback.print_exc()
		return jsonify({"error": str(e)}), 500


@bp.route("/rider_management/entry_list/fetch_url", methods=["POST"])
@login_required
def entry_list_fetch_url():
	"""Fetch RacerX entry list by URL and return TSV-like text for preview/import."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	data = request.get_json(silent=True) or {}
	url = (data.get("url") or "").strip()
	class_name = (data.get("class_name") or "250cc").strip()
	if not url:
		return jsonify({"error": "URL saknas"}), 400
	if "racerxonline.com" not in url.lower():
		return jsonify({"error": "Endast racerxonline.com stöds"}), 400
	try:
		from racerx_entry_list import fetch_entry_list
		from entry_list_import import normalize_class_name

		klass = normalize_class_name(class_name)
		title, rows = fetch_entry_list(url)
		# Make a pasteable text that our parser understands (tabs)
		lines = []
		for r in rows:
			new_cell = "New" if r.is_new else ""
			lines.append(f"{r.number}\t{r.name}\t{new_cell}\t{r.hometown}\t{r.bike}")
		return jsonify({
			"success": True,
			"title": title,
			"class_name": klass,
			"count": len(rows),
			"text": "\n".join(lines),
		})
	except Exception as e:
		print(f"entry_list_fetch_url error: {e}")
		traceback.print_exc()
		return jsonify({"error": str(e)}), 500


@bp.route("/rider_management/entry_list/fetch_images", methods=["POST"])
@login_required
def entry_list_fetch_images():
	"""Fetch and store rider images (data URLs) for selected riders in the current list."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	data = request.get_json(silent=True) or {}
	selected_keys = set(data.get("selected") or [])
	force = bool(data.get("force"))
	text = (data.get("text") or "").strip()
	class_name = (data.get("class_name") or "250cc").strip()
	coast_raw = data.get("coast_250")
	coast_250 = (coast_raw or "").strip() or None
	if coast_250 not in ("west", "east"):
		coast_250 = None
	only_marked_new = bool(data.get("only_marked_new"))
	if not text:
		return jsonify({"error": "Klistra in entry list först"}), 400
	if not selected_keys:
		return jsonify({"error": "Välj minst en rad"}), 400
	try:
		from racerx_entry_list import fetch_rider_image_data_url
		from entry_list_import import normalize_class_name

		klass = normalize_class_name(class_name)
		_, diff = _parse_and_diff_entry_list(text, klass, coast_250, only_marked_new)
		# Map selectable items to rider ids
		rider_ids: set[int] = set()
		for p in diff.get("number_updates", []):
			if f"update:{int(p['existing_id'])}" in selected_keys:
				rider_ids.add(int(p["existing_id"]))
		for p in diff.get("name_variants", []):
			if f"variant:{int(p['existing_id'])}" in selected_keys:
				rider_ids.add(int(p["existing_id"]))
		updated = 0
		skipped = 0
		errors: list[str] = []
		for rid in sorted(rider_ids):
			r = Rider.query.get(rid)
			if not r:
				continue
			if not force and getattr(r, "rider_image_data", None):
				skipped += 1
				continue
			# Try to build a rider URL from name (best effort) if we don't have it.
			slug = (r.name or "").strip().lower().replace(" ", "-")
			rider_url = f"https://racerxonline.com/rider/{slug}/races"
			try:
				img_data = fetch_rider_image_data_url(rider_url)
				if not img_data:
					skipped += 1
					continue
				r.rider_image_data = img_data
				updated += 1
			except Exception as e:
				errors.append(f"{r.name}: {e}")
		db.session.commit()
		return jsonify({
			"success": True,
			"updated": updated,
			"skipped": skipped,
			"errors": errors,
			"message": f"Hämtade {updated} bilder (skippade {skipped})",
		})
	except Exception as e:
		db.session.rollback()
		print(f"entry_list_fetch_images error: {e}")
		traceback.print_exc()
		return jsonify({"error": str(e)}), 500


def _norm_racerx_name(name: str) -> str:
	import re

	s = (name or "").strip()
	s = re.sub(r"\s+", " ", s)
	s = re.sub(r"\s+(Jr\.|Sr\.|III|II|IV)$", "", s, flags=re.IGNORECASE)
	return s.lower()


def _load_racerx_images_csv() -> list[dict]:
	import csv
	from pathlib import Path

	path = Path("data/racerx_riders_2026.csv")
	if not path.exists():
		return []
	with path.open(encoding="utf-8") as f:
		return list(csv.DictReader(f))


@bp.route("/rider_management/racerx_images/preview", methods=["POST"])
@login_required
def rider_images_racerx_preview():
	"""Preview which riders can get images from data/racerx_riders_2026.csv."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	try:
		rows = _load_racerx_images_csv()
		if not rows:
			return jsonify({"error": "Hittar inte data/racerx_riders_2026.csv"}), 400

		# Build quick lookup by normalized name
		by_name: dict[str, dict] = {}
		for r in rows:
			name = (r.get("name_guess") or "").strip()
			img = (r.get("img_url") or "").strip()
			profile = (r.get("profile_url") or "").strip()
			if not name or not img:
				continue
			if img.lower().endswith("post_thumb.png"):
				continue
			by_name[_norm_racerx_name(name)] = {"img_url": img, "profile_url": profile, "name_guess": name}

		ids_with_blob = {
			row[0]
			for row in db.session.query(Rider.id).filter(Rider.rider_image_data.isnot(None)).all()
		}
		candidates = []
		for rider in rider_query_for_list_ui().all():
			if rider.id in ids_with_blob:
				continue
			key = _norm_racerx_name(rider.name)
			src = by_name.get(key)
			if not src:
				continue
			candidates.append({
				"key": f"img:{rider.id}",
				"rider_id": rider.id,
				"name": rider.name,
				"class_name": rider.class_name,
				"number": rider.rider_number,
				"img_url": src["img_url"],
				"profile_url": src["profile_url"],
			})

		return jsonify({
			"success": True,
			"candidates": candidates,
			"count": len(candidates),
			"message": f"Hittade {len(candidates)} förare utan bild som kan matchas mot RacerX.",
		})
	except Exception as e:
		print(f"rider_images_racerx_preview error: {e}")
		traceback.print_exc()
		return jsonify({"error": str(e)}), 500


@bp.route("/rider_management/racerx_images/apply", methods=["POST"])
@login_required
def rider_images_racerx_apply():
	"""Apply selected image updates from RacerX CSV (stores as rider_image_data data URL)."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	data = request.get_json(silent=True) or {}
	selected = data.get("selected") or []
	force = bool(data.get("force"))
	try:
		selected_ids = []
		for k in selected:
			if isinstance(k, str) and k.startswith("img:") and k[4:].isdigit():
				selected_ids.append(int(k[4:]))
		if not selected_ids:
			return jsonify({"error": "Välj minst en rad"}), 400

		rows = _load_racerx_images_csv()
		if not rows:
			return jsonify({"error": "Hittar inte data/racerx_riders_2026.csv"}), 400

		by_name: dict[str, dict] = {}
		for r in rows:
			name = (r.get("name_guess") or "").strip()
			img = (r.get("img_url") or "").strip()
			if not name or not img:
				continue
			if img.lower().endswith("post_thumb.png"):
				continue
			by_name[_norm_racerx_name(name)] = {"img_url": img}

		import base64
		import requests

		headers = {
			"User-Agent": (
				"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
				"AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
			)
		}

		updated = 0
		skipped = 0
		errors: list[str] = []
		for rid in selected_ids:
			r = Rider.query.get(rid)
			if not r:
				continue
			if not force and getattr(r, "rider_image_data", None):
				skipped += 1
				continue
			src = by_name.get(_norm_racerx_name(r.name))
			if not src:
				skipped += 1
				continue
			try:
				resp = requests.get(src["img_url"], headers=headers, timeout=30)
				resp.raise_for_status()
				mime = (resp.headers.get("Content-Type") or "image/jpeg").split(";", 1)[0].strip()
				if not mime.startswith("image/"):
					mime = "image/jpeg"
				r.rider_image_data = f"data:{mime};base64,{base64.b64encode(resp.content).decode('ascii')}"
				updated += 1
			except Exception as e:
				errors.append(f"{r.name}: {e}")
		db.session.commit()
		return jsonify({
			"success": True,
			"updated": updated,
			"skipped": skipped,
			"errors": errors,
			"message": f"Uppdaterade {updated} bilder (skippade {skipped})",
		})
	except Exception as e:
		db.session.rollback()
		print(f"rider_images_racerx_apply error: {e}")
		traceback.print_exc()
		return jsonify({"error": str(e)}), 500


def _execute_entry_list_apply() -> tuple[dict, int]:
	from entry_list_import import (
		DEFAULT_PRICE,
		apply_name_variants,
		apply_number_updates,
		import_new_riders,
		review_item_key_create,
		review_item_key_cross_create,
		review_item_key_name_variant,
		review_item_key_update,
	)

	data = request.get_json(silent=True) or {}
	selected_keys = set(data.get("selected") or [])
	(
		text,
		class_name,
		coast_250,
		only_marked_new,
		default_price,
		_,
		_,
		confirm_season_active,
		allow_cross_class_create,
	) = _entry_list_payload()
	if not text:
		return {"error": "Klistra in entry list först"}, 400
	if not selected_keys:
		return {"error": "Välj minst en rad att spara"}, 400
	if _entry_list_season_active() and not confirm_season_active:
		return {
			"error": (
				"Säsong pågår — kryssa i bekräftelsen under listan innan du sparar "
				"(endast valda rader, samma id behåller poäng)"
			),
			"season_active": True,
		}, 400

	try:
		klass, diff = _parse_and_diff_entry_list(text, class_name, coast_250, only_marked_new)
		new_selected = [
			p for p in diff["new"]
			if review_item_key_create(p["name"]) in selected_keys
		]
		cross_selected = [
			p for p in diff.get("other_class", [])
			if review_item_key_cross_create(p["name"]) in selected_keys
		]
		updates_selected = [
			p for p in diff["number_updates"]
			if review_item_key_update(int(p["existing_id"])) in selected_keys
		]
		variants_selected = [
			p for p in diff.get("name_variants", [])
			if review_item_key_name_variant(int(p["existing_id"])) in selected_keys
		]
		errors: list[str] = []
		created: list[str] = []
		updated: list[str] = []
		conflicts_resolved = 0

		any_writes = bool(new_selected or cross_selected or updates_selected or variants_selected)
		combined = sum(1 for x in (new_selected, cross_selected, updates_selected, variants_selected) if x) > 1
		if new_selected:
			created, err_new = import_new_riders(
				new_selected,
				Rider,
				db.session,
				Rider.query,
				coast_250=coast_250,
				default_price=default_price or DEFAULT_PRICE,
				auto_commit=not combined,
				allow_cross_class_create=False,
			)
			errors.extend(err_new)
		if cross_selected and not errors:
			cross_created, err_cross = import_new_riders(
				cross_selected,
				Rider,
				db.session,
				Rider.query,
				coast_250=coast_250,
				default_price=default_price or DEFAULT_PRICE,
				auto_commit=not combined,
				allow_cross_class_create=True,
			)
			created.extend(cross_created)
			errors.extend(err_cross)
		if updates_selected and not errors:
			updated, err_num, conflicts_resolved = apply_number_updates(
				updates_selected,
				Rider,
				db.session,
				Rider.query,
				auto_commit=not combined,
			)
			errors.extend(err_num)
		if variants_selected and not errors:
			var_updated, err_var = apply_name_variants(
				variants_selected,
				Rider,
				db.session,
				auto_commit=not combined,
			)
			updated.extend(var_updated)
			errors.extend(err_var)

		if errors:
			db.session.rollback()
			return {"error": "; ".join(errors), "errors": errors}, 400
		if any_writes:
			db.session.commit()

		parts = []
		if created:
			parts.append(f"{len(created)} nya")
		if updated:
			parts.append(f"{len(updated)} nummer uppdaterade")
		message = ", ".join(parts) if parts else "Inget att ändra"
		if conflicts_resolved:
			message += f" ({conflicts_resolved} nummerkonflikt(er) lösta med temp-nummer)"

		return {
			"success": True,
			"created_count": len(created),
			"created": created,
			"updated_count": len(updated),
			"updated": updated,
			"conflicts_resolved": conflicts_resolved,
			"errors": errors,
			"message": message,
		}, 200
	except Exception as e:
		db.session.rollback()
		print(f"entry_list_apply error: {e}")
		traceback.print_exc()
		return {"error": str(e)}, 500


@bp.route("/rider_management/entry_list/apply", methods=["POST"])
@login_required
def entry_list_apply():
	"""Apply only admin-selected rows from entry list review."""
	if not is_admin_user():
		return jsonify({"error": "Unauthorized"}), 401
	body, status = _execute_entry_list_apply()
	return jsonify(body), status
