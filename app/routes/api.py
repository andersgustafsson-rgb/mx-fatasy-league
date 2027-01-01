from __future__ import annotations

from flask import Blueprint, jsonify, request, session, current_app as app
from models import (
	db,
	CrossDinoHighScore,
	Rider,
	Competition,
	User,
	RacePick,
	CompetitionResult,
	CompetitionScore,
	HoleshotPick,
	HoleshotResult,
)
from datetime import datetime

from auth_helpers import is_admin_user


def _ensure_quali_start_time_column() -> None:
	"""Add competitions.quali_start_time if missing (Postgres + SQLite)."""
	try:
		db.session.execute(db.text("SELECT quali_start_time FROM competitions LIMIT 1"))
		Competition._quali_start_time_column_exists = True
		return
	except Exception:
		db.session.rollback()
	try:
		db.session.execute(
			db.text("ALTER TABLE competitions ADD COLUMN quali_start_time TIME")
		)
		db.session.commit()
		Competition._quali_start_time_column_exists = True
		print("Added competitions.quali_start_time")
	except Exception as e:
		db.session.rollback()
		if "already exists" in str(e).lower() or "duplicate column" in str(e).lower():
			Competition._quali_start_time_column_exists = True
		else:
			print(f"ensure quali_start_time: {e}")


def _ensure_is_cancelled_column() -> None:
	"""Add competitions.is_cancelled if missing (Postgres + SQLite)."""
	try:
		db.session.execute(db.text("SELECT is_cancelled FROM competitions LIMIT 1"))
		return
	except Exception:
		db.session.rollback()
	try:
		db.session.execute(
			db.text(
				"ALTER TABLE competitions ADD COLUMN is_cancelled BOOLEAN DEFAULT FALSE NOT NULL"
			)
		)
		db.session.commit()
		print("Added competitions.is_cancelled")
	except Exception as e:
		db.session.rollback()
		if "already exists" in str(e).lower() or "duplicate column" in str(e).lower():
			return
		print(f"ensure is_cancelled: {e}")


def _parse_hhmm(value):
	if value is None or value == "":
		return None
	time_str = str(value).strip()
	if not time_str:
		return None
	try:
		if len(time_str.split(":")) == 2:
			return datetime.strptime(time_str, "%H:%M").time()
		return datetime.strptime(time_str, "%H:%M:%S").time()
	except ValueError:
		return None


bp = Blueprint('api', __name__, url_prefix='/api')


@bp.get("/users/<string:username>/latest_points")
def user_latest_points(username: str):
	"""Public: senaste körda tävlingens totalpoäng för användaren.

	Optional ?series=SX|MX|SMX|WSX|MXON|MXGP scopes the result:
	- WSX / MXON / MXGP → exact competition.series
	- SX / MX / SMX → AMA tippa chain (SX+MX+SMX)
	"""
	try:
		user = User.query.filter_by(username=username).first()
		if not user:
			return jsonify({"ok": False, "error": "user_not_found"}), 404

		uid = int(user.id)
		series_raw = (request.args.get("series") or "").strip().upper().replace(" ", "")
		if series_raw.startswith("MXO"):
			series_raw = "MXON"

		comp_ids_with_results = {
			row[0]
			for row in db.session.query(CompetitionResult.competition_id).distinct().all()
			if row and row[0] is not None
		}
		if not comp_ids_with_results:
			return jsonify({"ok": True, "latest": None})

		scores = CompetitionScore.query.filter(
			CompetitionScore.user_id == uid,
			CompetitionScore.competition_id.in_(list(comp_ids_with_results)),
		).all()
		latest_by_comp: dict[int, CompetitionScore] = {}
		for s in scores:
			cid = int(s.competition_id)
			prev = latest_by_comp.get(cid)
			if prev is None or int(s.score_id or 0) > int(prev.score_id or 0):
				latest_by_comp[cid] = s

		if not latest_by_comp:
			return jsonify({"ok": True, "latest": None})

		comps = Competition.query.filter(Competition.id.in_(list(latest_by_comp.keys()))).all()

		ama_series = {"SX", "MX", "SMX", "SUPERCROSS", "MOTOCROSS"}
		tippa_only = {"WSX", "MXON", "MXGP", "MXSM"}

		def _series_code(comp: Competition) -> str:
			return (getattr(comp, "series", None) or "").strip().upper()

		if series_raw in tippa_only:
			comps = [c for c in comps if _series_code(c) == series_raw]
		else:
			# Default (no ?series=) + SX/MX/SMX/AMA: AMA fantasy chain only — not WSX/MXoN.
			comps = [c for c in comps if _series_code(c) not in tippa_only]

		comps_sorted = sorted(
			comps,
			key=lambda c: (
				c.event_date or datetime.min.date(),
				int(c.id or 0),
			),
			reverse=True,
		)
		latest_comp = comps_sorted[0] if comps_sorted else None
		if not latest_comp:
			return jsonify({"ok": True, "latest": None})

		s = latest_by_comp.get(int(latest_comp.id))
		return jsonify(
			{
				"ok": True,
				"latest": {
					"competition_id": int(latest_comp.id),
					"name": latest_comp.name,
					"event_date": latest_comp.event_date.isoformat()
					if latest_comp.event_date
					else None,
					"points": int(s.total_points or 0) if s else 0,
					"series": getattr(latest_comp, "series", None),
				},
			}
		)
	except Exception as e:
		print(f"Error in user_latest_points: {e}")
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e)}), 500


def _holeshot_bucket(pick_class: str | None) -> str:
	c = (pick_class or "").strip().lower().replace(" ", "")
	if c in ("wsx_sx1", "450cc", "450", "sx450", "sx1"):
		return "450cc"
	if c in ("wsx_sx2", "250cc", "250", "sx250", "sx2", "250east", "250west"):
		return "250cc"
	return (pick_class or "").strip()


@bp.get("/users/<string:username>/achievements")
def user_achievements(username: str):
	"""
	Public: summera retro-achievements baserat på picks + resultat/poäng.
	Används i profilen för att visa progress (inte hemligt efter att resultat finns).
	"""
	try:
		user = User.query.filter_by(username=username).first()
		if not user:
			return jsonify({"ok": False, "error": "user_not_found"}), 404

		uid = int(user.id)

		# Competitions that actually have results
		comp_ids_with_results = [
			row[0]
			for row in db.session.query(CompetitionResult.competition_id).distinct().all()
			if row and row[0] is not None
		]
		if not comp_ids_with_results:
			return jsonify({"ok": True, "user": {"id": uid, "username": username}, "badges": [], "stats": {}})

		# --- Perfect picks (predicted == actual) ---
		all_picks = (
			RacePick.query.filter(RacePick.user_id == uid, RacePick.competition_id.in_(comp_ids_with_results))
			.all()
		)
		# Dedupe: one pick per (competition, rider) using latest pick_id
		by_key: dict[tuple[int, int], RacePick] = {}
		for p in all_picks:
			k = (int(p.competition_id), int(p.rider_id))
			prev = by_key.get(k)
			if prev is None or int(p.pick_id or 0) > int(prev.pick_id or 0):
				by_key[k] = p

		# Latest result per (competition, rider) using highest result_id if duplicates exist
		all_results = CompetitionResult.query.filter(CompetitionResult.competition_id.in_(comp_ids_with_results)).all()
		res_by_key: dict[tuple[int, int], CompetitionResult] = {}
		for r in all_results:
			k = (int(r.competition_id), int(r.rider_id))
			prev = res_by_key.get(k)
			if prev is None or int(r.result_id or 0) > int(prev.result_id or 0):
				res_by_key[k] = r

		perfect_picks = 0
		for (cid, rid), p in by_key.items():
			res = res_by_key.get((cid, rid))
			if not res or res.position is None or p.predicted_position is None:
				continue
			if int(p.predicted_position) == int(res.position):
				perfect_picks += 1

		# --- Holeshot correctness ---
		hs_comp_ids = [
			row[0]
			for row in db.session.query(HoleshotResult.competition_id).distinct().all()
			if row and row[0] is not None
		]
		hs_correct = 0
		if hs_comp_ids:
			hs_results = HoleshotResult.query.filter(HoleshotResult.competition_id.in_(hs_comp_ids)).all()
			hs_res_by_comp_bucket: dict[tuple[int, str], HoleshotResult] = {}
			for hr in hs_results:
				b = _holeshot_bucket(getattr(hr, "class_name", None))
				hs_res_by_comp_bucket[(int(hr.competition_id), b)] = hr

			hs_picks = (
				HoleshotPick.query.filter(HoleshotPick.user_id == uid, HoleshotPick.competition_id.in_(hs_comp_ids))
				.all()
			)
			# Latest holeshot pick per (competition, bucket) using highest id
			hs_pick_by_comp_bucket: dict[tuple[int, str], HoleshotPick] = {}
			for hp in hs_picks:
				b = _holeshot_bucket(getattr(hp, "class_name", None))
				k = (int(hp.competition_id), b)
				prev = hs_pick_by_comp_bucket.get(k)
				if prev is None or int(hp.id or 0) > int(prev.id or 0):
					hs_pick_by_comp_bucket[k] = hp

			for k, hp in hs_pick_by_comp_bucket.items():
				hr = hs_res_by_comp_bucket.get(k)
				if hr and int(getattr(hr, "rider_id", 0) or 0) == int(getattr(hp, "rider_id", 0) or 0):
					hs_correct += 1

		# --- 200p streak (per competition total points) ---
		comp_dates = {
			int(c.id): c.event_date
			for c in Competition.query.filter(Competition.id.in_(comp_ids_with_results)).all()
			if c and c.id is not None
		}
		all_scores = CompetitionScore.query.filter(
			CompetitionScore.user_id == uid, CompetitionScore.competition_id.in_(comp_ids_with_results)
		).all()
		latest_by_comp: dict[int, CompetitionScore] = {}
		for s in all_scores:
			cid = int(s.competition_id)
			prev = latest_by_comp.get(cid)
			if prev is None or int(s.score_id or 0) > int(prev.score_id or 0):
				latest_by_comp[cid] = s

		series_points = []
		for cid, s in latest_by_comp.items():
			dt = comp_dates.get(int(cid))
			if not dt:
				continue
			series_points.append((dt, int(cid), int(s.total_points or 0)))
		series_points.sort(key=lambda t: (t[0], t[1]))

		max_streak_200 = 0
		cur = 0
		for _, __, pts in series_points:
			if pts >= 200:
				cur += 1
				max_streak_200 = max(max_streak_200, cur)
			else:
				cur = 0

		def tier_badge(
			key: str,
			title: str,
			emoji: str,
			value: int,
			tiers: list[tuple[str, int]],
		) -> dict:
			# tiers: list of (label, goal) in ascending order
			current_label = None
			next_goal = tiers[0][1] if tiers else 0
			for label, goal in tiers:
				if value >= int(goal):
					current_label = label
				else:
					next_goal = int(goal)
					break
			else:
				# already above highest tier
				next_goal = int(tiers[-1][1]) if tiers else 0

			return {
				"key": key,
				"title": title,
				"emoji": emoji,
				"progress": int(value),
				"tier": current_label,  # "Brons"/"Silver"/"Guld" or None
				"tiers": [{"label": lbl, "goal": int(g)} for (lbl, g) in tiers],
				"next_goal": int(next_goal),
				"completed": current_label is not None,
			}

		badges = [
			tier_badge(
				"perfect_picks",
				"Perfekta picks",
				"🎯",
				perfect_picks,
				[("Brons", 10), ("Silver", 50), ("Guld", 100)],
			),
			tier_badge(
				"holeshot_correct",
				"Holeshot-rätt",
				"⚡",
				hs_correct,
				[("Brons", 5), ("Silver", 25), ("Guld", 50)],
			),
			tier_badge(
				"streak_200",
				"Streak ≥200p",
				"🔥",
				max_streak_200,
				[("Brons", 3), ("Silver", 5), ("Guld", 8)],
			),
		]

		return jsonify(
			{
				"ok": True,
				"user": {"id": uid, "username": user.username, "display_name": getattr(user, "display_name", None)},
				"stats": {
					"perfect_picks": perfect_picks,
					"holeshot_correct": hs_correct,
					"max_streak_200": max_streak_200,
					"scored_competitions": len(series_points),
				},
				"badges": badges,
			}
		)
	except Exception as e:
		print(f"Error in user_achievements: {e}")
		db.session.rollback()
		return jsonify({"ok": False, "error": str(e)}), 500


@bp.get('/cross_dino/highscores')
def get_cross_dino_highscores():
	try:
		highscores = (
			CrossDinoHighScore.query
			.order_by(CrossDinoHighScore.score.desc())
			.limit(5)
			.all()
		)
		return jsonify([score.to_dict() for score in highscores])
	except Exception as e:
		print(f"Error getting highscores: {e}")
		return jsonify([])


@bp.post('/cross_dino/highscores')
def submit_cross_dino_highscore():
	try:
		data = request.get_json() or {}
		player_name = data.get('player_name', 'Anonym')
		try:
			score = int(data.get('score', 0))
		except Exception:
			score = 0
		if score <= 0:
			return jsonify({"error": "Invalid score"}), 400

		highscore = CrossDinoHighScore(player_name=player_name, score=score)
		db.session.add(highscore)
		db.session.commit()

		highscores = (
			CrossDinoHighScore.query
			.order_by(CrossDinoHighScore.score.desc())
			.limit(5)
			.all()
		)
		return jsonify([score.to_dict() for score in highscores])
	except Exception as e:
		print(f"Error submitting highscore: {e}")
		db.session.rollback()
		return jsonify({"error": "Failed to submit highscore"}), 500


@bp.post('/cross_dino/reset_highscores')
def reset_cross_dino_highscores():
	try:
		if "user_id" not in session:
			return jsonify({"error": "Not authenticated"}), 401
		CrossDinoHighScore.query.delete()
		db.session.commit()
		return jsonify({"success": True, "message": "All highscores have been reset"})
	except Exception as e:
		print(f"Error resetting highscores: {e}")
		db.session.rollback()
		return jsonify({"error": "Failed to reset highscore"}), 500


# --- Riders management ---

def _suggest_rider_number(class_name: str) -> int:
	used = [
		r.rider_number
		for r in Rider.query.filter_by(class_name=class_name).all()
		if r.rider_number is not None
	]
	return (max(used) + 1) if used else 99


def _default_rider_price(class_name: str) -> int:
	if class_name == "450cc" or class_name == "wsx_sx1":
		return 450000
	if class_name == "250cc" or class_name == "wsx_sx2":
		return 50000
	return 100000


def _resolve_bike_brand(data: dict) -> str:
	"""Använd fritext när klient skickar bike_brand=custom + bike_brand_custom."""
	brand = (data.get('bike_brand') or '').strip()
	if brand.lower() == 'custom':
		brand = (data.get('bike_brand_custom') or '').strip()
	return brand or 'Unknown'


@bp.route('/riders/quick-from-result', methods=['POST'])
def quick_add_rider_from_result():
	"""Lägg till förare från bulk preview (namn + klass, minimal input)."""
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	data = request.get_json(force=True) or {}
	name = (data.get('name') or '').strip()
	class_name = (data.get('class_name') or '').strip()
	if not name or not class_name:
		return jsonify({'error': 'name och class_name krävs'}), 400

	rider_number = data.get('rider_number')
	if rider_number is not None:
		try:
			rider_number = int(rider_number)
		except (TypeError, ValueError):
			return jsonify({'error': 'Ogiltigt startnummer'}), 400
	else:
		rider_number = _suggest_rider_number(class_name)

	bike_brand = _resolve_bike_brand(data)
	coast_250 = data.get('coast_250')
	if class_name == '250cc' and not coast_250:
		coast_250 = 'west'

	existing = Rider.query.filter_by(name=name, class_name=class_name).first()
	if existing:
		return jsonify({
			'success': True,
			'id': existing.id,
			'updated': False,
			'message': f'{name} finns redan i databasen ({class_name})',
		})

	number_conflict = Rider.query.filter_by(
		rider_number=rider_number,
		class_name=class_name,
	).first()
	if number_conflict:
		return jsonify({
			'error': 'conflict',
			'message': f"Nummer {rider_number} används av {number_conflict.name}",
			'existing_rider': {
				'id': number_conflict.id,
				'name': number_conflict.name,
				'rider_number': number_conflict.rider_number,
			},
		}), 409

	rider = Rider(
		name=name,
		class_name=class_name,
		classes=class_name,
		rider_number=rider_number,
		bike_brand=bike_brand,
		coast_250=coast_250 if class_name == '250cc' else None,
		price=data.get('price') or _default_rider_price(class_name),
		series_participation=data.get('series_participation') or 'all',
	)
	db.session.add(rider)
	db.session.commit()
	return jsonify({
		'success': True,
		'id': rider.id,
		'created': True,
		'rider_number': rider_number,
		'message': f'Lade till {name} (#{rider_number}, {class_name})',
	})


@bp.route('/riders', methods=['POST'])
def add_rider():
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	season_warning = None
	try:
		from main import is_season_active  # reuse existing logic
		if is_season_active():
			season_warning = "⚠️ VARNING: Säsong är igång. Nya förare kan påverka befintliga picks och säsongsteam."
	except Exception:
		pass

	data = request.get_json() if request.is_json else request.form.to_dict()
	data['bike_brand'] = _resolve_bike_brand(data)

	# Optional image upload – spara både till fil (lokalt) och som base64 i DB (överlever deploy på Render)
	image_url = None
	rider_image_data = None
	if 'rider_image' in request.files:
		file = request.files['rider_image']
		if file and file.filename:
			try:
				import os
				import base64
				from werkzeug.utils import secure_filename
				file_bytes = file.read()
				file.seek(0)
				riders_dir = os.path.join(app.static_folder, 'riders')
				os.makedirs(riders_dir, exist_ok=True)
				original_ext = os.path.splitext(file.filename)[1].lower() or '.jpg'
				filename = secure_filename(f"{data['name'].replace(' ', '_')}_{data['rider_number']}{original_ext}")
				file_path = os.path.join(riders_dir, filename)
				file.save(file_path)
				image_url = f"riders/{filename}"
				# Spara även som base64 så bilden överlever deploy (Render har tillfällig disk)
				mime = file.content_type or 'image/jpeg'
				if not mime.startswith('image/'):
					mime = 'image/jpeg'
				rider_image_data = f"data:{mime};base64,{base64.b64encode(file_bytes).decode()}"
			except Exception as e:
				print(f"Error saving rider image: {e}")

	# MASTER LIST: Check if rider with same name+class already exists
	# If exists, UPDATE it instead of creating new (one master per name+class)
	existing_rider = Rider.query.filter_by(
		name=data['name'],
		class_name=data.get('class_name', data.get('classes', '250cc').split(',')[0].strip() if data.get('classes') else '250cc')
	).first()
	
	if existing_rider:
		# Rider exists - UPDATE the master instead of creating duplicate
		existing_rider.rider_number = data['rider_number']
		existing_rider.bike_brand = data['bike_brand']
		if image_url:
			existing_rider.image_url = image_url
		if rider_image_data is not None:
			existing_rider.rider_image_data = rider_image_data
		if 'price' in data:
			existing_rider.price = data['price']
		if 'coast_250' in data:
			existing_rider.coast_250 = data['coast_250']
		if 'classes' in data:
			existing_rider.classes = data['classes']
		if 'series_participation' in data:
			existing_rider.series_participation = data['series_participation']
		
		# Update all other fields if provided
		for field in ['nickname','hometown','residence','team','manufacturer','team_manager','mechanic','instagram','twitter','facebook','website','bio','achievements']:
			if field in data:
				setattr(existing_rider, field, data[field])
		
		db.session.commit()
		response = {'success': True, 'id': existing_rider.id, 'updated': True, 'message': 'Förare uppdaterad (master-lista)'}
		if season_warning:
			response['warning'] = season_warning
		return jsonify(response)
	
	# Check for number conflict (different rider with same number+class)
	number_conflict = Rider.query.filter_by(
		rider_number=data['rider_number'],
		class_name=data.get('class_name', data.get('classes', '250cc').split(',')[0].strip() if data.get('classes') else '250cc')
	).first()
	if number_conflict:
		return jsonify({
			'error': 'conflict',
			'message': f"Nummer {data['rider_number']} finns redan för {number_conflict.name} ({number_conflict.class_name})",
			'existing_rider': {
				'id': number_conflict.id,
				'name': number_conflict.name,
				'class_name': number_conflict.class_name,
				'rider_number': number_conflict.rider_number,
				'bike_brand': number_conflict.bike_brand
			}
		}), 409

	# New rider - create it
	classes = data.get('classes', data.get('class_name', '250cc'))
	class_name = data.get('class_name', classes.split(',')[0].strip() if classes else '250cc')
	coast_250 = (data.get('coast_250') or '').strip() or None
	if class_name == '250cc' and not coast_250:
		return jsonify({
			'error': 'coast_required',
			'message': 'Välj coast (East eller West) för 250cc — annars syns inte föraren på /riders',
		}), 400
	price = data.get('price') or (450000 if class_name == '450cc' else 50000)

	rider = Rider(
		name=data['name'],
		class_name=class_name,
		classes=classes,
		rider_number=data['rider_number'],
		bike_brand=data['bike_brand'],
		coast_250=coast_250,
		price=price,
		image_url=image_url,
		rider_image_data=rider_image_data,
		series_participation=data.get('series_participation')
	)
	db.session.add(rider)
	db.session.commit()
	response = {'success': True, 'id': rider.id, 'created': True}
	if season_warning:
		response['warning'] = season_warning
	return jsonify(response)


@bp.route('/riders/<int:rider_id>', methods=['PUT'])
def update_rider(rider_id: int):
	try:
		if not is_admin_user():
			return jsonify({'error': 'Unauthorized'}), 401
		rider = Rider.query.get_or_404(rider_id)
		data = request.get_json() if request.is_json else request.form.to_dict()
		data['bike_brand'] = _resolve_bike_brand(data)

		# Validate required fields
		if 'name' not in data:
			return jsonify({'error': 'Namn krävs'}), 400
		if 'rider_number' not in data or not data['rider_number']:
			return jsonify({'error': 'Förarenummer krävs'}), 400
		if 'bike_brand' not in data:
			return jsonify({'error': 'Märke krävs'}), 400

		# Convert rider_number to int if it's a string
		try:
			rider_number = int(data['rider_number'])
		except (ValueError, TypeError):
			return jsonify({'error': 'Ogiltigt förarenummer'}), 400

		season_warning = None
		try:
			from main import is_season_active
			if is_season_active():
				season_warning = "⚠️ VARNING: Säsong är igång. Ändringar kan påverka befintliga picks och säsongsteam."
		except Exception:
			pass

		# Optional new image – spara till fil och som base64 (överlever deploy på Render)
		if 'rider_image' in request.files:
			file = request.files['rider_image']
			if file and file.filename:
				try:
					import os
					import base64
					from werkzeug.utils import secure_filename
					file_bytes = file.read()
					file.seek(0)
					riders_dir = os.path.join(app.static_folder, 'riders')
					os.makedirs(riders_dir, exist_ok=True)
					original_ext = os.path.splitext(file.filename)[1].lower() or '.jpg'
					filename = secure_filename(f"{data['name'].replace(' ', '_')}_{rider_number}{original_ext}")
					file_path = os.path.join(riders_dir, filename)
					file.save(file_path)
					rider.image_url = f"riders/{filename}"
					mime = file.content_type or 'image/jpeg'
					if not mime.startswith('image/'):
						mime = 'image/jpeg'
					rider.rider_image_data = f"data:{mime};base64,{base64.b64encode(file_bytes).decode()}"
				except Exception as e:
					print(f"Error saving rider image: {e}")

		new_class_name = rider.class_name
		if 'classes' in data and data['classes']:
			new_class_name = data['classes'].split(',')[0].strip()
		elif 'class_name' in data:
			new_class_name = data['class_name']

		if rider_number != rider.rider_number or new_class_name != rider.class_name:
			existing_rider = Rider.query.filter_by(
				rider_number=rider_number,
				class_name=new_class_name
			).filter(Rider.id != rider_id).first()
			if existing_rider:
				return jsonify({
					'error': 'conflict',
					'message': f"Nummer {rider_number} finns redan för {existing_rider.name} ({existing_rider.class_name}). Du måste ändra nummer på den andra föraren först.",
					'existing_rider': {
						'id': existing_rider.id,
						'name': existing_rider.name,
						'class_name': existing_rider.class_name,
						'rider_number': existing_rider.rider_number,
						'bike_brand': existing_rider.bike_brand
					}
				}), 409

		# Update the master rider (this one)
		rider.name = data['name']
		rider.rider_number = rider_number
		rider.bike_brand = data['bike_brand']
		if 'classes' in data:
			rider.classes = data['classes']
			rider.class_name = data['classes'].split(',')[0].strip() if data['classes'] else '250cc'
			if '250cc' not in data['classes']:
				rider.coast_250 = None
		if 'price' in data:
			rider.price = data['price']
		if 'coast_250' in data:
			rider.coast_250 = data['coast_250']
		for field in ['nickname','hometown','residence','team','manufacturer','team_manager','mechanic','instagram','twitter','facebook','website','bio','achievements']:
			if field in data:
				setattr(rider, field, data[field])
		if 'series_participation' in data:
			rider.series_participation = data['series_participation'] or rider.series_participation
		if 'birthdate' in data:
			try:
				from datetime import datetime as _dt
				rider.birthdate = _dt.strptime(data['birthdate'], '%Y-%m-%d').date() if data['birthdate'] else None
			except Exception:
				pass
		for k in ['height_cm','weight_kg','turned_pro']:
			if k in data:
				try:
					setattr(rider, k, int(data[k]) if data[k] else None)
				except Exception:
					pass
		
		# IMPORTANT: Update ALL other riders with the same name+class to match the master
		# This ensures there's only one "master" version and all duplicates get updated automatically
		duplicate_riders = Rider.query.filter_by(
			name=rider.name,
			class_name=rider.class_name
		).filter(Rider.id != rider.id).all()
		
		if duplicate_riders:
			print(f"🔄 Updating {len(duplicate_riders)} duplicate riders for {rider.name} ({rider.class_name})")
			for dup in duplicate_riders:
				# Update all fields to match master
				dup.rider_number = rider.rider_number
				dup.bike_brand = rider.bike_brand
				dup.price = rider.price
				dup.coast_250 = rider.coast_250
				dup.classes = rider.classes
				dup.image_url = rider.image_url
				# Update all other fields too
				for field in ['nickname','hometown','residence','team','manufacturer','team_manager','mechanic','instagram','twitter','facebook','website','bio','achievements','series_participation','birthdate','height_cm','weight_kg','turned_pro']:
					if hasattr(rider, field):
						setattr(dup, field, getattr(rider, field))
		
		db.session.commit()
		response = {'success': True}
		if season_warning:
			response['warning'] = season_warning
		return jsonify(response)
	except KeyError as e:
		db.session.rollback()
		return jsonify({'error': f'Saknat fält: {str(e)}'}), 400
	except Exception as e:
		db.session.rollback()
		print(f"Error updating rider {rider_id}: {e}")
		import traceback
		traceback.print_exc()
		return jsonify({'error': f'Fel vid uppdatering: {str(e)}'}), 500


@bp.route('/riders/<int:rider_id>', methods=['DELETE'])
def delete_rider(rider_id: int):
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	try:
		season_warning = None
		try:
			from main import is_season_active
			if is_season_active():
				season_warning = "⚠️ VARNING: Säsong är igång. Borttagning kan påverka befintliga picks och säsongsteam."
		except Exception:
			pass
		rider = Rider.query.get_or_404(rider_id)
		from models import SeasonTeamRider
		from sqlalchemy import text

		teams_with_rider = SeasonTeamRider.query.filter_by(rider_id=rider_id).count()
		try:
			db.session.execute(text("DELETE FROM competition_results WHERE rider_id = :rider_id"), {'rider_id': rider_id})
			db.session.execute(text("DELETE FROM holeshot_results WHERE rider_id = :rider_id"), {'rider_id': rider_id})
			# Behåll säsongsteam-raden (spelaren ser "saknad plats" + kan få MX-klassbyte)
			db.session.execute(text("DELETE FROM race_picks WHERE rider_id = :rider_id"), {'rider_id': rider_id})
			db.session.execute(text("DELETE FROM holeshot_picks WHERE rider_id = :rider_id"), {'rider_id': rider_id})
			db.session.execute(text("DELETE FROM wildcard_picks WHERE rider_id = :rider_id"), {'rider_id': rider_id})
			db.session.execute(text("DELETE FROM competition_rider_status WHERE rider_id = :rider_id"), {'rider_id': rider_id})
			db.session.commit()
		except Exception as e:
			print(f"Error deleting associated data for rider {rider_id}: {e}")
			db.session.rollback()
			raise
		db.session.delete(rider)
		db.session.commit()
		response = {"success": True, "season_teams_kept_slot": teams_with_rider}
		if teams_with_rider:
			response["info"] = (
				f"Föraren är borttagen från listan men platsen finns kvar på "
				f"{teams_with_rider} säsongsteam. Spelarna kan fylla platsen eller göra MX-klassbyte."
			)
		if season_warning:
			response["warning"] = season_warning
		return jsonify(response)
	except Exception as e:
		print(f"Error deleting rider {rider_id}: {e}")
		db.session.rollback()
		return jsonify({'error': f'Error deleting rider: {str(e)}'}), 500

# --- Competitions management (core CRUD used by admin UI) ---

@bp.route('/competitions/list', methods=['GET'])
def list_competitions():
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	try:
		_ensure_quali_start_time_column()
		_ensure_is_cancelled_column()
		# Detect presence of optional start_time column
		try:
			db.session.execute(db.text("SELECT start_time FROM competitions LIMIT 1"))
			has_start_time = True
		except Exception:
			has_start_time = False
		has_quali = Competition.has_quali_start_time_column()
		competitions = Competition.query.order_by(Competition.event_date).all()
		result = []
		for comp in competitions:
			# Normalize coast_250: convert "showdown" to "both" for frontend consistency
			coast_250 = comp.coast_250
			if coast_250 == 'showdown':
				coast_250 = 'both'
			
			comp_data = {
				'id': comp.id,
				'name': comp.name,
				'event_date': comp.event_date.isoformat() if comp.event_date else None,
				'series': comp.series,
				'coast_250': coast_250,
				'point_multiplier': comp.point_multiplier,
				'is_triple_crown': comp.is_triple_crown,
				'timezone': comp.timezone,
				'is_cancelled': bool(getattr(comp, 'is_cancelled', False)),
			}
			if has_start_time and hasattr(comp, 'start_time'):
				comp_data['start_time'] = comp.start_time.isoformat() if comp.start_time else None
			else:
				comp_data['start_time'] = None
			if has_quali:
				qst = comp.quali_start_time
				comp_data['quali_start_time'] = qst.isoformat() if qst else None
			else:
				comp_data['quali_start_time'] = None
			result.append(comp_data)
		return jsonify(result)
	except Exception as e:
		print(f"Error in list_competitions: {e}")
		return jsonify({'error': str(e)}), 500


@bp.route('/competitions/create', methods=['POST'])
def create_competition():
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	data = request.get_json()
	try:
		_ensure_quali_start_time_column()
		_ensure_is_cancelled_column()
		# Normalize coast_250: accept both "both" and "showdown", store as "showdown"
		coast_250 = data.get('coast_250')
		if coast_250 == 'both':
			coast_250 = 'showdown'
		
		# Handle is_triple_crown: accept both boolean and integer
		is_triple_crown = data.get('is_triple_crown', False)
		if isinstance(is_triple_crown, bool):
			is_triple_crown = 1 if is_triple_crown else 0
		elif isinstance(is_triple_crown, (int, str)):
			is_triple_crown = int(is_triple_crown)
		
		competition_data = {
			'name': data['name'],
			'event_date': datetime.strptime(data['event_date'], '%Y-%m-%d').date() if data['event_date'] else None,
			'series': data['series'],
			'coast_250': coast_250,
			'point_multiplier': data.get('point_multiplier', 1.0),
			'is_triple_crown': is_triple_crown,
			'timezone': data.get('timezone')
		}
		start_time_obj = _parse_hhmm(data.get('start_time'))
		quali_time_obj = _parse_hhmm(data.get('quali_start_time'))
		competition = Competition(**competition_data)
		db.session.add(competition)
		db.session.flush()
		if start_time_obj is not None:
			competition.start_time = start_time_obj
		if quali_time_obj is not None:
			competition.quali_start_time = quali_time_obj
		db.session.commit()
		return jsonify({'success': True, 'id': competition.id})
	except Exception as e:
		db.session.rollback()
		return jsonify({'error': str(e)}), 500


@bp.route('/competitions/update/<int:competition_id>', methods=['PUT'])
def update_competition(competition_id: int):
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	comp = Competition.query.get_or_404(competition_id)
	data = request.get_json()
	try:
		_ensure_quali_start_time_column()
		_ensure_is_cancelled_column()
		comp.name = data['name']
		comp.event_date = datetime.strptime(data['event_date'], '%Y-%m-%d').date() if data.get('event_date') else None
		comp.series = data.get('series', comp.series)
		
		# Normalize coast_250: accept both "both" and "showdown", store as "showdown"
		coast_250 = data.get('coast_250')
		if coast_250 == 'both':
			coast_250 = 'showdown'
		comp.coast_250 = coast_250
		
		comp.point_multiplier = data.get('point_multiplier', comp.point_multiplier)
		
		# Handle is_triple_crown: accept both boolean and integer
		is_triple_crown = data.get('is_triple_crown', comp.is_triple_crown)
		if isinstance(is_triple_crown, bool):
			is_triple_crown = 1 if is_triple_crown else 0
		elif isinstance(is_triple_crown, (int, str)):
			is_triple_crown = int(is_triple_crown)
		comp.is_triple_crown = is_triple_crown
		
		comp.timezone = data.get('timezone')
		
		# Update start_time using direct SQL to ensure it's committed properly
		if 'start_time' in data:
			start_time_obj = _parse_hhmm(data.get('start_time'))
			from sqlalchemy import text
			db.session.execute(
				text("UPDATE competitions SET start_time = :start_time WHERE id = :id"),
				{'start_time': start_time_obj, 'id': comp.id}
			)

		if 'quali_start_time' in data:
			quali_time_obj = _parse_hhmm(data.get('quali_start_time'))
			from sqlalchemy import text
			db.session.execute(
				text("UPDATE competitions SET quali_start_time = :quali_start_time WHERE id = :id"),
				{'quali_start_time': quali_time_obj, 'id': comp.id}
			)
		
		db.session.commit()
		
		# Expire the object so properties (like start_time) are re-read from database
		db.session.expire(comp)
		
		return jsonify({'success': True})
	except Exception as e:
		db.session.rollback()
		return jsonify({'error': str(e)}), 500


def _podcast_cors(resp):
	resp.headers["Access-Control-Allow-Origin"] = "*"
	resp.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
	resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
	resp.headers["Cache-Control"] = "public, max-age=300"
	return resp


@bp.route("/public/podcast-data", methods=["OPTIONS"])
def podcast_data_options():
	"""CORS preflight for the public podcast briefing endpoint."""
	from flask import make_response

	return _podcast_cors(make_response(("", 204)))


@bp.get("/public/podcast-latest")
def podcast_latest():
	"""Latest Spotify episode id for homepage «new podcast» glow (public, cached)."""
	try:
		from services.podcast_spotify_latest import get_podcast_latest_payload

		payload = get_podcast_latest_payload()
		if not payload:
			return _podcast_cors(jsonify({"ok": False, "episodeId": None}))
		return _podcast_cors(jsonify({"ok": True, **payload}))
	except Exception as e:
		print(f"podcast_latest: {e}")
		return _podcast_cors(jsonify({"ok": False, "episodeId": None}))


@bp.get("/public/fantasy-results")
@bp.get("/public/fantasy-results.json")
def fantasy_results_api():
	"""Alias of the public fantasy-results JSON, same payload as /public/fantasy-results.json."""
	from app.routes.public import _fantasy_results_response

	try:
		return _fantasy_results_response()
	except Exception as e:
		print(f"fantasy_results_api: {e}")
		return _podcast_cors(jsonify({"error": "failed_to_build"})), 500


@bp.get("/public/podcast-data")
def podcast_data():
	"""Public read-only briefing for podcast assistants (no auth, no PII).

	Aggregates next race, top-10 standings per homepage board, weekly
	highlights, and last completed AMA round top-5 fantasy scores.
	"""
	try:
		from services.podcast_public import get_podcast_public_payload

		payload = get_podcast_public_payload()
		return _podcast_cors(jsonify(payload))
	except Exception as e:
		print(f"podcast_data: {e}")
		return _podcast_cors(
			jsonify(
				{
					"generatedAt": datetime.utcnow().replace(tzinfo=None).isoformat() + "Z",
					"nextRace": None,
					"leaderboard": [],
					"weekly": {
						"series": "AMA",
						"rocket": None,
						"anchor": None,
						"perfectPicks": None,
						"holeshotMaster": None,
						"roundKing": None,
					},
					"lastRound": None,
					"nextRaceStartList": None,
					"previousSeason": {"year": None, "series": []},
					"error": "failed_to_build",
				}
			)
		), 500


@bp.route('/competitions/<int:competition_id>/cancel', methods=['POST'])
def cancel_competition(competition_id: int):
	"""Soft-cancel or restore an event (e.g. cancelled GP). Keeps picks/data."""
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	_ensure_is_cancelled_column()
	comp = Competition.query.get_or_404(competition_id)
	data = request.get_json(silent=True) or {}
	cancelled = data.get('cancelled', True)
	if isinstance(cancelled, str):
		cancelled = cancelled.strip().lower() in ('1', 'true', 'yes')
	else:
		cancelled = bool(cancelled)
	try:
		comp.is_cancelled = cancelled
		db.session.commit()
		try:
			# Drop homepage series-status cache so cancelled races disappear promptly
			from services.series_status import invalidate_series_status_cache

			invalidate_series_status_cache()
		except Exception:
			pass
		label = 'cancelled' if cancelled else 'återställd'
		return jsonify({
			'success': True,
			'is_cancelled': cancelled,
			'message': f'{comp.name} är {label}',
		})
	except Exception as e:
		db.session.rollback()
		return jsonify({'error': str(e)}), 500


@bp.route('/competitions/delete/<int:competition_id>', methods=['DELETE'])
def delete_competition(competition_id: int):
	if not is_admin_user():
		return jsonify({'error': 'Unauthorized'}), 401
	try:
		from sqlalchemy import text
		force = request.args.get('force') == 'true'
		if force:
			# Best-effort cascading clean-up similar to main.py
			db.session.execute(text("DELETE FROM competition_results WHERE competition_id = :id"), {'id': competition_id})
			db.session.execute(text("DELETE FROM race_picks WHERE competition_id = :id"), {'id': competition_id})
			db.session.execute(text("DELETE FROM holeshot_picks WHERE competition_id = :id"), {'id': competition_id})
			db.session.execute(text("DELETE FROM wildcard_picks WHERE competition_id = :id"), {'id': competition_id})
			db.session.execute(text("DELETE FROM competition_rider_status WHERE competition_id = :id"), {'id': competition_id})
			db.session.commit()
		comp = Competition.query.get_or_404(competition_id)
		db.session.delete(comp)
		db.session.commit()
		return jsonify({'success': True})
	except Exception as e:
		db.session.rollback()
		return jsonify({'error': str(e)}), 500
