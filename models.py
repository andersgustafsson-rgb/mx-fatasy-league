from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=True)  # E-post för lösenordsåterställning
    password_reset_token = db.Column(db.String(64), nullable=True)  # Engångstoken för återställning
    password_reset_expires = db.Column(db.DateTime, nullable=True)  # När token går ut
    # Google OAuth subject (stable user id from Google). Null = password-only account.
    google_sub = db.Column(db.String(64), unique=True, nullable=True)
    display_name = db.Column(db.String(100), nullable=True)  # Användarens riktiga namn
    profile_picture_url = db.Column(db.Text, nullable=True)  # Profilbild (base64 data)
    bio = db.Column(db.Text, nullable=True)  # Kort beskrivning om sig själv
    favorite_rider = db.Column(db.String(100), nullable=True)  # Favoritförare
    favorite_team = db.Column(db.String(100), nullable=True)  # Favoritlag
    created_at = db.Column(db.DateTime, default=datetime.utcnow)  # När kontot skapades
    is_admin = db.Column(db.Boolean, default=False)  # Admin-flagga
    # Jobbverktyg utanför spelet: kundmail, BarnIVA tidrapport/schema (ej spelet i sig)
    ops_tools = db.Column(db.Boolean, default=False, nullable=False)
    # True = vill inte ha picks-påminnelser / nyhetsmail (avregistrerad via unsubscribe-länk)
    email_opt_out = db.Column(db.Boolean, default=False, nullable=False)
    season_team = db.relationship(
        "SeasonTeam", backref="user", uselist=False, cascade="all, delete-orphan"
    )

class GlobalSimulation(db.Model):
    __tablename__ = "global_simulation"
    id = db.Column(db.Integer, primary_key=True)
    active = db.Column(db.Boolean, default=False)
    simulated_time = db.Column(db.String(50), nullable=True)
    start_time = db.Column(db.String(50), nullable=True)
    scenario = db.Column(db.String(50), nullable=True)
    active_race_id = db.Column(db.Integer, nullable=True)  # Which race is currently active for picks
    admin_message = db.Column(db.Text, nullable=True)  # Admin announcement message
    admin_message_priority = db.Column(db.String(20), nullable=True, default='info')  # 'important' or 'info'
    admin_message_active = db.Column(db.Boolean, default=False)  # Whether announcement is active

class Series(db.Model):
    __tablename__ = "series"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)  # 'Supercross', 'Motocross', 'SMX Finals'
    year = db.Column(db.Integer, nullable=False)
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    points_system = db.Column(db.String(20), default='standard')  # 'standard', 'double', 'triple'

class Competition(db.Model):
    __tablename__ = "competitions"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    event_date = db.Column(db.Date)
    series = db.Column(db.String(10), nullable=False)
    point_multiplier = db.Column(db.Float, default=1.0)
    is_triple_crown = db.Column(db.Integer, default=0)
    coast_250 = db.Column(db.String(10), nullable=True)
    timezone = db.Column(db.String(50), nullable=True)
    series_id = db.Column(db.Integer, db.ForeignKey('series.id'), nullable=True)
    phase = db.Column(db.String(20), nullable=True)
    # MXSM (etc): CSV of tippable classes for this race, e.g. "mxsm_mx1,mxsm_mx2,mxsm_u17"
    tippa_classes = db.Column(db.String(64), nullable=True)
    is_qualifying = db.Column(db.Boolean, default=False)
    # Soft-cancel (t.ex. inställt GP) — döljs från upcoming/picks utan att radera data
    is_cancelled = db.Column(db.Boolean, default=False, nullable=False)
    series_ref = db.relationship('Series', backref='competitions', lazy=True)
    _start_time_column_exists = None
    _quali_start_time_column_exists = None

    @classmethod
    def has_start_time_column(cls):
        if cls._start_time_column_exists is None:
            try:
                db.session.execute(db.text("SELECT start_time FROM competitions LIMIT 1"))
                cls._start_time_column_exists = True
            except Exception:
                cls._start_time_column_exists = False
        return cls._start_time_column_exists

    @classmethod
    def has_quali_start_time_column(cls):
        if cls._quali_start_time_column_exists is None:
            try:
                db.session.execute(db.text("SELECT quali_start_time FROM competitions LIMIT 1"))
                cls._quali_start_time_column_exists = True
            except Exception:
                cls._quali_start_time_column_exists = False
        return cls._quali_start_time_column_exists

    @staticmethod
    def _parse_time_column(raw):
        if not raw:
            return None
        from datetime import time
        if isinstance(raw, time):
            return raw
        if isinstance(raw, str):
            s = raw.strip()
            if s and ":" in s:
                parts = s.split(":")
                return time(
                    int(parts[0]),
                    int(parts[1]),
                    int(parts[2]) if len(parts) > 2 else 0,
                )
        return None

    @staticmethod
    def _bind_time_column(value):
        from datetime import time as _time
        if isinstance(value, _time):
            return value.strftime("%H:%M:%S")
        if value is None:
            return None
        return str(value).strip() or None

    @property
    def start_time(self):
        if not self.has_start_time_column():
            return None
        try:
            result = db.session.execute(
                db.text("SELECT start_time FROM competitions WHERE id = :id"),
                {"id": self.id},
            ).fetchone()
            return self._parse_time_column(result[0] if result else None)
        except Exception:
            return None

    @start_time.setter
    def start_time(self, value):
        if not self.has_start_time_column():
            return
        try:
            db.session.execute(
                db.text("UPDATE competitions SET start_time = :start_time WHERE id = :id"),
                {"start_time": self._bind_time_column(value), "id": self.id},
            )
        except Exception:
            pass

    @property
    def quali_start_time(self):
        """Local clock when picks lock (first quali). None → use default / SMX meta."""
        if not self.has_quali_start_time_column():
            return None
        try:
            result = db.session.execute(
                db.text("SELECT quali_start_time FROM competitions WHERE id = :id"),
                {"id": self.id},
            ).fetchone()
            return self._parse_time_column(result[0] if result else None)
        except Exception:
            return None

    @quali_start_time.setter
    def quali_start_time(self, value):
        if not self.has_quali_start_time_column():
            return
        try:
            db.session.execute(
                db.text(
                    "UPDATE competitions SET quali_start_time = :quali_start_time WHERE id = :id"
                ),
                {"quali_start_time": self._bind_time_column(value), "id": self.id},
            )
        except Exception:
            pass

class Rider(db.Model):
    __tablename__ = "riders"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    class_name = db.Column("class", db.String(10), nullable=False)
    classes = db.Column(db.String(50), nullable=True)
    rider_number = db.Column(db.Integer)
    bike_brand = db.Column(db.String(50))
    image_url = db.Column(db.String(200))
    rider_image_data = db.Column(db.Text, nullable=True)  # base64 data URL, överlever deploy (Render)
    price = db.Column(db.Integer, nullable=False)
    coast_250 = db.Column(db.String(10), nullable=True)
    series_participation = db.Column(db.String(50), default='all')
    smx_qualified = db.Column(db.Boolean, default=False)
    smx_seed_points = db.Column(db.Integer, default=0)
    nickname = db.Column(db.String(100))
    hometown = db.Column(db.String(100))
    residence = db.Column(db.String(100))
    birthdate = db.Column(db.Date)
    height_cm = db.Column(db.Integer)
    weight_kg = db.Column(db.Integer)
    team = db.Column(db.String(150))
    manufacturer = db.Column(db.String(100))
    team_manager = db.Column(db.String(100))
    mechanic = db.Column(db.String(100))
    turned_pro = db.Column(db.Integer)
    instagram = db.Column(db.String(100))
    twitter = db.Column(db.String(100))
    facebook = db.Column(db.String(100))
    website = db.Column(db.String(200))
    bio = db.Column(db.Text)
    achievements = db.Column(db.Text)
    bio_sv = db.Column(db.Text, nullable=True)
    achievements_sv = db.Column(db.Text, nullable=True)
    racerx_bio_skip = db.Column(db.String(200), nullable=True)


def rider_query_for_list_ui():
    """Lista/kort: ladda inte stora blob-kolumner (rider_image_data, bio) i RAM."""
    from sqlalchemy.orm import defer

    return Rider.query.options(
        defer(Rider.rider_image_data),
        defer(Rider.bio),
        defer(Rider.achievements),
        defer(Rider.bio_sv),
        defer(Rider.achievements_sv),
    )


class SeasonTeam(db.Model):
    __tablename__ = "season_teams"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False
    )
    team_name = db.Column(db.String(100), nullable=False)
    total_points = db.Column(db.Integer, default=0)
    # When the team was first created — races before this date do not count
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=True)
    riders = db.relationship(
        "SeasonTeamRider", backref="team", cascade="all, delete-orphan"
    )


class SeasonTeamArchive(db.Model):
    """Snapshot of all season teams before a season reset (e.g. after SMX Finals)."""
    __tablename__ = "season_team_archives"
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(80), nullable=False)  # e.g. "SMX 2026"
    archived_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    team_count = db.Column(db.Integer, nullable=False, default=0)
    payload = db.Column(db.Text, nullable=False)  # JSON: teams + riders + points


class LeagueSeasonArchive(db.Model):
    """Frozen league standings for one AMA tippa season (before score wipe)."""
    __tablename__ = "league_season_archives"
    id = db.Column(db.Integer, primary_key=True)
    season_year = db.Column(db.Integer, nullable=False, index=True)
    label = db.Column(db.String(80), nullable=False)  # e.g. "AMA 2026"
    archived_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    league_count = db.Column(db.Integer, nullable=False, default=0)
    source = db.Column(db.String(32), nullable=False, default="live")  # live | finished_stats
    payload = db.Column(db.Text, nullable=False)  # JSON: leagues + standings
    __table_args__ = (
        db.UniqueConstraint("season_year", "label", name="uq_league_season_archive_year_label"),
    )


class SeasonTeamRider(db.Model):
    __tablename__ = "season_team_riders"
    entry_id = db.Column(db.Integer, primary_key=True)
    season_team_id = db.Column(db.Integer, db.ForeignKey("season_teams.id"))
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"))


class SeasonTeamRosterEntry(db.Model):
    """When a rider sat in a season team — results only count while on the roster.

    rider_id has no FK on purpose: rider rows get merged/deleted, history must survive.
    """
    __tablename__ = "season_team_roster_entries"
    id = db.Column(db.Integer, primary_key=True)
    season_team_id = db.Column(
        db.Integer,
        db.ForeignKey("season_teams.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rider_id = db.Column(db.Integer, nullable=False, index=True)
    added_at = db.Column(db.DateTime, nullable=False)
    removed_at = db.Column(db.DateTime, nullable=True)


class SeasonTeamClassPromotion(db.Model):
    """Gratis säsongsteam-byte när förare går 250 → 450 (MX)."""
    __tablename__ = "season_team_class_promotions"

    id = db.Column(db.Integer, primary_key=True)
    from_rider_id = db.Column(
        db.Integer, db.ForeignKey("riders.id"), nullable=False, unique=True
    )
    to_rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    note = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    from_rider = db.relationship("Rider", foreign_keys=[from_rider_id])
    to_rider = db.relationship("Rider", foreign_keys=[to_rider_id])


class League(db.Model):
    __tablename__ = "leagues"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    creator_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    invite_code = db.Column(db.String(10), unique=True, nullable=False)
    image_url = db.Column(db.String(200))
    image_data = db.Column(db.Text)
    image_mime_type = db.Column(db.String(50))
    description = db.Column(db.String(255))
    is_public = db.Column(db.Boolean, default=True)
    total_points = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class LeagueMembership(db.Model):
    __tablename__ = "league_memberships"
    id = db.Column(db.Integer, primary_key=True)
    league_id = db.Column(db.Integer, db.ForeignKey("leagues.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    joined_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('league_id', 'user_id', name='uq_league_user'),)

class LeagueRequest(db.Model):
    __tablename__ = "league_requests"
    id = db.Column(db.Integer, primary_key=True)
    league_id = db.Column(db.Integer, db.ForeignKey("leagues.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    message = db.Column(db.String(500))
    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    processed_at = db.Column(db.DateTime)
    __table_args__ = (db.UniqueConstraint('league_id', 'user_id', name='uq_league_request'),)


class LeagueChallenge(db.Model):
    """1v1 league duel — challenger picks opponent, challenged picks duel type."""
    __tablename__ = "league_challenges"
    id = db.Column(db.Integer, primary_key=True)
    league_id = db.Column(db.Integer, db.ForeignKey("leagues.id"), nullable=False, index=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    challenger_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    challenged_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # pending_type | pending_answers | locked | resolved | tie | declined | cancelled
    status = db.Column(db.String(24), nullable=False, default="pending_type", index=True)
    # h2h | head_to_head | brand_battle
    challenge_type = db.Column(db.String(24), nullable=True)
    class_name = db.Column(db.String(16), nullable=True)  # 450cc | 250cc
    # head_to_head pair (set by challenged)
    rider_a_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=True)
    rider_b_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=True)
    # brand_battle (set by challenged)
    brand_a = db.Column(db.String(50), nullable=True)
    brand_b = db.Column(db.String(50), nullable=True)
    # challenger answers
    challenger_rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=True)
    challenger_position = db.Column(db.Integer, nullable=True)
    challenger_guess_rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=True)
    challenger_brand_pick = db.Column(db.String(50), nullable=True)
    challenger_answered_at = db.Column(db.DateTime, nullable=True)
    # challenged answers
    challenged_rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=True)
    challenged_position = db.Column(db.Integer, nullable=True)
    challenged_brand_pick = db.Column(db.String(50), nullable=True)
    challenged_answered_at = db.Column(db.DateTime, nullable=True)
    winner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    result_summary = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)
    __table_args__ = (
        db.Index("ix_league_challenges_pair_race", "league_id", "competition_id", "challenger_id", "challenged_id"),
    )


class UserLeagueChallengeBadge(db.Model):
    """One cosmetic badge slot per user per league per race week."""
    __tablename__ = "user_league_challenge_badges"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    league_id = db.Column(db.Integer, db.ForeignKey("leagues.id"), nullable=False, index=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    badge_key = db.Column(db.String(32), nullable=False)
    kind = db.Column(db.String(16), nullable=False)  # glory | shame
    wins = db.Column(db.Integer, default=0)
    losses = db.Column(db.Integer, default=0)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (
        db.UniqueConstraint("user_id", "league_id", "competition_id", name="uq_user_league_race_badge"),
    )


class BulletinPost(db.Model):
    __tablename__ = "bulletin_posts"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    content = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(20), default="general")
    parent_id = db.Column(db.Integer, db.ForeignKey("bulletin_posts.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False)
    user = db.relationship("User", backref="bulletin_posts")
    parent = db.relationship("BulletinPost", remote_side=[id], backref="replies")
    reactions = db.relationship("BulletinReaction", backref="post", cascade="all, delete-orphan")

class BulletinReaction(db.Model):
    __tablename__ = "bulletin_reactions"
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("bulletin_posts.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    emoji = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User", backref="bulletin_reactions")
    __table_args__ = (db.UniqueConstraint('post_id', 'user_id', 'emoji', name='unique_user_post_emoji'),)

class RacePick(db.Model):
    __tablename__ = "race_picks"
    pick_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"))
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"))
    predicted_position = db.Column(db.Integer)

class PicksSnapshot(db.Model):
    """
    Immutable snapshot of a user's picks for a competition.
    Created automatically when picks become locked (deadline passed), so we can always
    show what was submitted even if live pick rows are later changed/duplicated/deleted.
    """
    __tablename__ = "picks_snapshots"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    payload_json = db.Column(db.Text, nullable=False)  # JSON string (race/holeshot/wildcard)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    source = db.Column(db.String(30), default="auto_lock", nullable=False)
    __table_args__ = (
        db.UniqueConstraint("user_id", "competition_id", name="uq_picks_snapshot_user_comp"),
        db.Index("idx_picks_snapshot_comp_created", "competition_id", "created_at"),
    )

class CompetitionScore(db.Model):
    __tablename__ = "competition_scores"
    score_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"))
    total_points = db.Column(db.Integer)
    race_points = db.Column(db.Integer, default=0)
    holeshot_points = db.Column(db.Integer, default=0)
    wildcard_points = db.Column(db.Integer, default=0)

class LeaderboardHistory(db.Model):
    __tablename__ = "leaderboard_history"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    ranking = db.Column(db.Integer, nullable=False)
    total_points = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (
        db.Index('idx_leaderboard_history_user_created', 'user_id', 'created_at'),
    )

class CompetitionRiderStatus(db.Model):
    __tablename__ = "competition_rider_status"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="OUT")
    __table_args__ = (
        db.UniqueConstraint("competition_id", "rider_id", name="uq_comp_rider"),
    )

class CompetitionResult(db.Model):
    __tablename__ = "competition_results"
    result_id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"))
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"))
    position = db.Column(db.Integer, nullable=False)
    rider_points = db.Column(db.Integer, nullable=True)  # Total points for WSX riders (manual entry)
    moto_1_position = db.Column(db.Integer, nullable=True)
    moto_2_position = db.Column(db.Integer, nullable=True)
    # Snapshot of rider class at time of result entry. Needed so class switches don't rewrite history.
    class_name = db.Column("class", db.String(10), nullable=True)
    competition = db.relationship('Competition', backref='results', lazy=True)
    rider = db.relationship('Rider', backref='results', lazy=True)
    __table_args__ = (
        db.UniqueConstraint('competition_id', 'rider_id', name='uq_comp_rider_result'),
    )

class HoleshotPick(db.Model):
    __tablename__ = "holeshot_picks"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"))
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"))
    class_name = db.Column("class", db.String(10))

class HoleshotResult(db.Model):
    __tablename__ = "holeshot_results"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"))
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"))
    class_name = db.Column("class", db.String(10))

class WildcardPick(db.Model):
    __tablename__ = "wildcard_picks"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"))
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"))
    position = db.Column(db.Integer)


class QualifyingPick(db.Model):
    """MXGP Saturday qualifying race winner tip (one rider per class)."""
    __tablename__ = "qualifying_picks"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=False)
    class_name = db.Column("class", db.String(10), nullable=False)


class QualifyingResult(db.Model):
    """Official MXGP/MX2 qualifying race winner (Saturday)."""
    __tablename__ = "qualifying_results"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=False)
    class_name = db.Column("class", db.String(10), nullable=False)


class CompetitionImage(db.Model):
    __tablename__ = "competition_images"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False)
    image_url = db.Column(db.String(300), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    competition = db.relationship("Competition",
        backref=db.backref("images", cascade="all, delete-orphan", lazy="dynamic")
    )

class CrossDinoHighScore(db.Model):
    __tablename__ = 'cross_dino_highscores'
    id = db.Column(db.Integer, primary_key=True)
    player_name = db.Column(db.String(100), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.player_name,
            'score': self.score,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class FinishedSeriesStats(db.Model):
    """Archive table for finished series statistics"""
    __tablename__ = "finished_series_stats"
    id = db.Column(db.Integer, primary_key=True)
    series_id = db.Column(db.Integer, db.ForeignKey("series.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    total_points = db.Column(db.Integer, nullable=False, default=0)
    race_points = db.Column(db.Integer, nullable=False, default=0)
    holeshot_points = db.Column(db.Integer, nullable=False, default=0)
    wildcard_points = db.Column(db.Integer, nullable=False, default=0)
    competitions_participated = db.Column(db.Integer, nullable=False, default=0)
    archived_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (
        db.UniqueConstraint('series_id', 'user_id', name='uq_finished_series_user'),
        db.Index('idx_finished_series_stats_series', 'series_id'),
        db.Index('idx_finished_series_stats_user', 'user_id'),
    )


class AdminAnnouncement(db.Model):
    """Race Control — admin broadcast med historik."""
    __tablename__ = "admin_announcements"
    id = db.Column(db.Integer, primary_key=True)
    body = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(20), nullable=False, default="info")
    is_active = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    created_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)


class UserAnnouncementDismissal(db.Model):
    """Användare stängde popup / markerade announcement som läst."""
    __tablename__ = "user_announcement_dismissals"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    announcement_id = db.Column(
        db.Integer, db.ForeignKey("admin_announcements.id"), primary_key=True
    )
    dismissed_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class UserRaceRecapDismissal(db.Model):
    """Användare har sett «Din kväll»-sammanfattningen för ett race."""
    __tablename__ = "user_race_recap_dismissals"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), primary_key=True)
    dismissed_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class MessageThread(db.Model):
    __tablename__ = "message_threads"
    id = db.Column(db.Integer, primary_key=True)
    user_a_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    user_b_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    messages = db.relationship(
        "Message", backref="thread", lazy="dynamic", cascade="all, delete-orphan"
    )
    __table_args__ = (
        db.UniqueConstraint("user_a_id", "user_b_id", name="uq_message_thread_pair"),
    )


class Message(db.Model):
    __tablename__ = "messages"
    id = db.Column(db.Integer, primary_key=True)
    thread_id = db.Column(
        db.Integer, db.ForeignKey("message_threads.id"), nullable=False, index=True
    )
    from_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    read_at = db.Column(db.DateTime, nullable=True)


class InboxNotification(db.Model):
    """Notisrad för klockan (DM m.m.)."""
    __tablename__ = "inbox_notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    kind = db.Column(db.String(30), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    preview = db.Column(db.String(500), nullable=True)
    link_url = db.Column(db.String(300), nullable=True)
    ref_type = db.Column(db.String(30), nullable=True)
    ref_id = db.Column(db.Integer, nullable=True)
    read_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class PushSubscription(db.Model):
    """Web Push-prenumeration per användare (topic=inbox — alla Pit Lane-notiser)."""
    __tablename__ = "push_subscriptions"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    endpoint = db.Column(db.Text, nullable=False)
    p256dh = db.Column(db.Text, nullable=False)
    auth_key = db.Column(db.Text, nullable=False)
    topic = db.Column(db.String(32), nullable=False, default="inbox", index=True)
    user_agent = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (
        db.UniqueConstraint("user_id", "endpoint", name="uq_push_user_endpoint"),
    )


class UserReminder(db.Model):
    """Personlig schemalagd push-påminnelse (t.ex. från Kundmail-sidan)."""
    __tablename__ = "user_reminders"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(120), nullable=False)
    body = db.Column(db.String(300), nullable=True)
    time_local = db.Column(db.String(5), nullable=False)  # HH:MM
    repeat_mode = db.Column(db.String(16), nullable=False, default="weekdays")
    days_mask = db.Column(db.String(7), nullable=True)  # mån–sön, 1/0 (custom)
    timezone = db.Column(db.String(64), nullable=False, default="Europe/Stockholm")
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    last_sent_on = db.Column(db.Date, nullable=True)
    link_url = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class UserChecklistItem(db.Model):
    """Personlig checklista per användare (Kundmail / jobb)."""
    __tablename__ = "user_checklist_items"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    text = db.Column(db.String(500), nullable=False)
    done = db.Column(db.Boolean, nullable=False, default=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DailySiteStats(db.Model):
    """Aggregerade sidvisningar / unika besokare per kalenderdag (Europe/Stockholm)."""
    __tablename__ = "daily_site_stats"
    day = db.Column(db.Date, primary_key=True)
    pageviews = db.Column(db.Integer, nullable=False, default=0)
    unique_visitors = db.Column(db.Integer, nullable=False, default=0)

class DailyVisitorSighting(db.Model):
    # One row per unique visitor key per day (cookie id, fallback fingerprint).
    __tablename__ = "daily_visitor_sightings"
    day = db.Column(db.Date, primary_key=True)
    visitor_key = db.Column(db.String(64), primary_key=True)


class DailyVisitorBinding(db.Model):
    """Maps a cookieless fingerprint to the visitor cookie issued that day."""
    __tablename__ = "daily_visitor_bindings"
    day = db.Column(db.Date, primary_key=True)
    fingerprint = db.Column(db.String(40), primary_key=True)
    visitor_id = db.Column(db.String(36), nullable=False)


class SiteVisitEvent(db.Model):
    """Per-hit log so admin can explain a traffic spike (path + UA, no raw IP)."""
    __tablename__ = "site_visit_events"
    id = db.Column(db.Integer, primary_key=True)
    day = db.Column(db.Date, nullable=False, index=True)
    seen_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    path = db.Column(db.String(200), nullable=False)
    user_agent = db.Column(db.String(240), nullable=False, default="")
    visitor_key = db.Column(db.String(64), nullable=False, default="")
    ip_hash = db.Column(db.String(16), nullable=False, default="")
    had_cookie = db.Column(db.Boolean, nullable=False, default=False)
    # human | suspect | bot — raw row is kept; admin default counts only human.
    visitor_class = db.Column(db.String(16), nullable=False, default="human")
    bot_reason = db.Column(db.String(160), nullable=False, default="")
    logged_in = db.Column(db.Boolean, nullable=False, default=False)


# --- Motocross of Nations (MXoN) fantasy ---


class MxonNation(db.Model):
    """Nation / team entry for Motocross of Nations tippa."""
    __tablename__ = "mxon_nations"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(8), nullable=False, unique=True)  # SWE, USA, LAM, …
    name = db.Column(db.String(80), nullable=False)
    flag_emoji = db.Column(db.String(16), nullable=True)
    sort_order = db.Column(db.Integer, default=0, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)


class MxonTeamEntry(db.Model):
    """Provisional / final rider seat on a nation team (MXGP / MX2 / OPEN)."""
    __tablename__ = "mxon_team_entries"
    id = db.Column(db.Integer, primary_key=True)
    nation_id = db.Column(db.Integer, db.ForeignKey("mxon_nations.id"), nullable=False, index=True)
    class_name = db.Column(db.String(10), nullable=False)  # mxgp | mx2 | open
    rider_id = db.Column(db.Integer, db.ForeignKey("riders.id"), nullable=True)
    rider_name = db.Column(db.String(120), nullable=True)
    rider_number = db.Column(db.Integer, nullable=True)  # official MXoN bib (plate)
    is_tba = db.Column(db.Boolean, default=False, nullable=False)
    nation = db.relationship("MxonNation", backref=db.backref("team_entries", lazy="dynamic"))
    rider = db.relationship("Rider", lazy=True)
    __table_args__ = (
        db.UniqueConstraint("nation_id", "class_name", name="uq_mxon_team_nation_class"),
    )


class MxonCompetitionOut(db.Model):
    """OUT for a MXoN competition: whole nation (class_name='*') or one seat (mxgp|mx2|open)."""
    __tablename__ = "mxon_competition_outs"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    nation_id = db.Column(db.Integer, db.ForeignKey("mxon_nations.id"), nullable=False, index=True)
    class_name = db.Column(db.String(10), nullable=False, default="*")  # * | mxgp | mx2 | open
    nation = db.relationship("MxonNation", lazy=True)
    __table_args__ = (
        db.UniqueConstraint(
            "competition_id",
            "nation_id",
            "class_name",
            name="uq_mxon_out_comp_nation_class",
        ),
    )


class MxonNationPick(db.Model):
    """User tippa: ordered top-5 nations for one MXoN competition."""
    __tablename__ = "mxon_nation_picks"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False)  # 1–5
    nation_id = db.Column(db.Integer, db.ForeignKey("mxon_nations.id"), nullable=False)
    nation = db.relationship("MxonNation", lazy=True)
    __table_args__ = (
        db.UniqueConstraint("user_id", "competition_id", "position", name="uq_mxon_pick_user_comp_pos"),
        db.UniqueConstraint("user_id", "competition_id", "nation_id", name="uq_mxon_pick_user_comp_nation"),
        db.Index("idx_mxon_pick_comp_user", "competition_id", "user_id"),
    )


class MxonNationResult(db.Model):
    """Official final nation classification for scoring."""
    __tablename__ = "mxon_nation_results"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    position = db.Column(db.Integer, nullable=False)
    nation_id = db.Column(db.Integer, db.ForeignKey("mxon_nations.id"), nullable=False)
    nation = db.relationship("MxonNation", lazy=True)
    __table_args__ = (
        db.UniqueConstraint("competition_id", "position", name="uq_mxon_result_comp_pos"),
        db.UniqueConstraint("competition_id", "nation_id", name="uq_mxon_result_comp_nation"),
    )


class MxonClassPick(db.Model):
    """User tippa: favorite rider per class (stored as nation_id — one seat per nation/class)."""
    __tablename__ = "mxon_class_picks"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    class_name = db.Column(db.String(10), nullable=False)  # mxgp | mx2 | open
    nation_id = db.Column(db.Integer, db.ForeignKey("mxon_nations.id"), nullable=False)
    nation = db.relationship("MxonNation", lazy=True)
    __table_args__ = (
        db.UniqueConstraint("user_id", "competition_id", "class_name", name="uq_mxon_class_pick"),
    )


class MxonClassResult(db.Model):
    """Official class-winning rider (nation seat for MXGP / MX2 / OPEN) for scoring."""
    __tablename__ = "mxon_class_results"
    id = db.Column(db.Integer, primary_key=True)
    competition_id = db.Column(db.Integer, db.ForeignKey("competitions.id"), nullable=False, index=True)
    class_name = db.Column(db.String(10), nullable=False)  # mxgp | mx2 | open
    nation_id = db.Column(db.Integer, db.ForeignKey("mxon_nations.id"), nullable=False)
    nation = db.relationship("MxonNation", lazy=True)
    __table_args__ = (
        db.UniqueConstraint("competition_id", "class_name", name="uq_mxon_class_result"),
    )


class BarnivaSchemaWorkspace(db.Model):
    """Shared BarnIVA schedule workspace (one row per SSK/USK) for all logged-in staff."""
    __tablename__ = "barniva_schema_workspaces"
    kind = db.Column(db.String(8), primary_key=True)  # SSK | USK
    payload_json = db.Column(db.Text, nullable=False, default="{}")
    version = db.Column(db.Integer, nullable=False, default=1)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    updated_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    updated_by_username = db.Column(db.String(80), nullable=True)


class BarnivaSchemaWorkspaceVersion(db.Model):
    """Point-in-time snapshots of BarnIVA workspaces (for restore after overwrite)."""
    __tablename__ = "barniva_schema_workspace_versions"
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(8), nullable=False, index=True)  # SSK | USK
    version = db.Column(db.Integer, nullable=False)
    payload_json = db.Column(db.Text, nullable=False)
    saved_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    saved_by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    saved_by_username = db.Column(db.String(80), nullable=True)
    note = db.Column(db.String(200), nullable=True)
    edit_log_count = db.Column(db.Integer, nullable=False, default=0)
    week_count = db.Column(db.Integer, nullable=False, default=0)


class FormLabProduct(db.Model):
    """Shared FormLab nutrition products (barcode → macros), visible to all users."""
    __tablename__ = "formlab_products"
    id = db.Column(db.Integer, primary_key=True)
    barcode = db.Column(db.String(32), unique=True, nullable=True, index=True)
    name = db.Column(db.String(200), nullable=False, index=True)
    brands = db.Column(db.String(120), nullable=True)
    kcal = db.Column(db.Float, nullable=False, default=0)
    protein = db.Column(db.Float, nullable=False, default=0)
    carbs = db.Column(db.Float, nullable=False, default=0)
    fat = db.Column(db.Float, nullable=False, default=0)
    per = db.Column(db.String(16), nullable=False, default="100g")  # 100g | 100ml | unknown
    default_grams = db.Column(db.Integer, nullable=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class FormLabUserData(db.Model):
    """Per-user FormLab cloud backup (weigh-ins, food, training, …) for cross-device sync."""
    __tablename__ = "formlab_user_data"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False, index=True)
    payload_json = db.Column(db.Text, nullable=False, default="{}")
    revision = db.Column(db.Integer, nullable=False, default=1)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )


class FollowupTab(db.Model):
    """Internal admin follow-up list. Not part of the public fantasy site."""
    __tablename__ = "followup_tabs"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    archived = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    tasks = db.relationship(
        "FollowupTask",
        backref="tab",
        cascade="all, delete-orphan",
        order_by="FollowupTask.sort_order",
    )


class FollowupTask(db.Model):
    """One follow-up item on an internal admin tab."""
    __tablename__ = "followup_tasks"
    id = db.Column(db.Integer, primary_key=True)
    tab_id = db.Column(db.Integer, db.ForeignKey("followup_tabs.id"), nullable=False, index=True)
    code = db.Column(db.String(20), nullable=False)
    order_number = db.Column(db.String(40), nullable=False, default="")
    date = db.Column(db.String(32), nullable=False, default="")
    category = db.Column(db.String(120), nullable=False, default="")
    description = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(32), nullable=False, default="Ej påbörjad")
    owner = db.Column(db.String(80), nullable=False, default="")
    comment = db.Column(db.Text, nullable=False, default="")
    item_type = db.Column("type", db.String(16), nullable=False, default="task")
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(
        db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    updated_by = db.Column(db.String(80), nullable=True)
    __table_args__ = (db.UniqueConstraint("tab_id", "code", name="uq_followup_tab_code"),)

