### copy of app_29_test_api.py to focus on error handling and validation

from dotenv import load_dotenv

load_dotenv()

from flask import Flask, render_template, request, redirect, url_for, flash, session

from flask_sqlalchemy import SQLAlchemy
import os
from sqlalchemy import Column, Integer, ForeignKey
from sqlalchemy.orm import relationship

from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_bcrypt import Bcrypt
from datetime import datetime, date, timedelta
import secrets
import requests
import re
import threading
import pdp
import json

from flask_mail import Mail, Message
import schedule
import time

from google_auth_oauthlib.flow import Flow
from google.oauth2 import id_token
from google.auth.transport import requests
import os

# Allow OAuth2 to work with HTTP for local development (only in development)
if os.getenv('FLASK_ENV') == 'development':
    os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

TEAM_NAME_MAPPING = {
    'Arizona Diamondbacks': 'ARI',
    'Atlanta Braves': 'ATL',
    'Baltimore Orioles': 'BAL',
    'Boston Red Sox': 'BOS',
    'Chicago White Sox': 'CWS',
    'Chicago Cubs': 'CHC',
    'Cincinnati Reds': 'CIN',
    'Cleveland Guardians': 'CLE',
    'Colorado Rockies': 'COL',
    'Detroit Tigers': 'DET',
    'Houston Astros': 'HOU',
    'Kansas City Royals': 'KC',
    'Los Angeles Angels': 'LAA',
    'Los Angeles Dodgers': 'LAD',
    'Miami Marlins': 'MIA',
    'Milwaukee Brewers': 'MIL',
    'Minnesota Twins': 'MIN',
    'New York Yankees': 'NYY',
    'New York Mets': 'NYM',
    'Oakland Athletics': 'OAK',
    'Athletics': 'OAK',  # MLB's name since the 2025 move; 2026 scores were missed without this
    'Philadelphia Phillies': 'PHI',
    'Pittsburgh Pirates': 'PIT',
    'San Diego Padres': 'SD',
    'San Francisco Giants': 'SF',
    'Seattle Mariners': 'SEA',
    'St. Louis Cardinals': 'STL',
    'Tampa Bay Rays': 'TB',
    'Texas Rangers': 'TEX',
    'Toronto Blue Jays': 'TOR',
    'Washington Nationals': 'WAS'
}

# Reverse mapping for display: abbreviation -> full team name
ABBREV_TO_FULL = {v: k for k, v in TEAM_NAME_MAPPING.items()}

mail = Mail()

db = SQLAlchemy()

def database_uri():
    """DATABASE_URI from the environment. SQLite locally and in tests; Postgres in production.
    Some hosts hand out postgres://, which SQLAlchemy 1.4 rejects, so normalise it."""
    uri = os.getenv('DATABASE_URI') or ''
    if uri.startswith('postgres://'):
        uri = 'postgresql://' + uri[len('postgres://'):]
    return uri


def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')
    app.config['SQLALCHEMY_DATABASE_URI'] = database_uri()
    if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgresql'):
        # Drop dead connections (Postgres restarts, idle timeouts) instead of erroring on a request.
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True, 'pool_recycle': 300}

    db.init_app(app)

    # Flask-Mail configuration
    # Any SMTP service works. Default Gmail; for Resend set MAIL_SERVER=smtp.resend.com,
    # MAIL_USERNAME=resend, MAIL_PASSWORD=<API key>, MAIL_DEFAULT_SENDER=PoolDraft <hello@pooldraft.co>.
    app.config['MAIL_SERVER'] = os.getenv('MAIL_SERVER', 'smtp.gmail.com')
    app.config['MAIL_PORT'] = int(os.getenv('MAIL_PORT', '587'))
    app.config['MAIL_USE_TLS'] = True
    app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME')
    app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD')
    app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER') or os.getenv('MAIL_USERNAME')
    mail.init_app(app)

    # Secure session configuration
    app.config['SESSION_COOKIE_SECURE'] = True
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'  # browsers won't send the session on cross-site form posts
    app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'
    app.config['REMEMBER_COOKIE_HTTPONLY'] = True

    # Only enable debug features in development
    if os.getenv('FLASK_ENV') == 'development':
        app.config['SQLALCHEMY_ECHO'] = True
        app.config['SQLALCHEMY_RECORD_QUERIES'] = True

    return app

def update_score(player_id, new_score):
    player = Player.query.get(player_id)
    if player:
        player.score = new_score
        db.session.commit()


app = create_app()

app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

login_manager = LoginManager(app)
login_manager.login_view = 'login'
bcrypt = Bcrypt(app)

@app.route('/home')
def home_legacy():
    """The homepage used to live at /home. Send old links (and Google) to the root, keeping any query string."""
    qs = request.query_string.decode()
    return redirect('/' + (('?' + qs) if qs else ''), code=301)

@app.errorhandler(404)
def not_found_error(error):
    # /13-run-pool-rules/ -> /13-run-pool-rules: a stray trailing slash in someone's link shouldn't lose the visit.
    path = request.path
    if request.method == 'GET' and len(path) > 1 and path.endswith('/'):
        try:
            app.url_map.bind('').match(path.rstrip('/'), method='GET')
            qs = request.query_string.decode()
            return redirect(path.rstrip('/') + (('?' + qs) if qs else ''), code=301)
        except Exception:
            pass
    return render_template('404.html'), 404


@app.route('/dashboard')
@login_required
def dashboard():
    from datetime import datetime
    now = datetime.now()
    
    # Get user's games with enhanced information
    try:
        user_players = current_user.players if hasattr(current_user, 'players') else []
        # Pools you play in, plus pools you run without playing (or after removing yourself).
        entries, seen = [], set()
        for player in user_players:
            if player.game and player.game.id not in seen:
                seen.add(player.game.id); entries.append((player, player.game))
        for game in Game.query.filter_by(owner_id=current_user.id).order_by(Game.id).all():
            if game.id not in seen:
                seen.add(game.id); entries.append((None, game))

        # Enhance player data with game status and winner information
        enhanced_games = []
        for player, game in entries:
            if game:
                # Get winner information if game is completed
                winner_info = None
                if game.status == "completed" and game.winner_team_id:
                    winner_team = Team.query.get(game.winner_team_id)
                    winner_player = Player.query.get(game.winner_player_id) if game.winner_player_id else None
                    
                    winner_info = {
                        'team_name': winner_team.name if winner_team else 'Unknown',
                        'player_name': winner_player.user.name if winner_player and winner_player.user else 
                                     (winner_player.non_registered_player.name if winner_player and winner_player.non_registered_player else 'Unknown')
                    }
                
                # Get progress information (unique run totals achieved)
                progress_info = {
                    'unique_runs': player.score if player and player.score is not None else 0,
                    'max_possible': 14  # 0-13 inclusive
                }
                
                enhanced_games.append({
                    'player': player,
                    'game': game,
                    'winner_info': winner_info,
                    'progress_info': progress_info
                })
    except Exception as e:
        print(f"Error loading dashboard data: {e}")
        enhanced_games = []
    
    return render_template('dashboard.html', now=now, enhanced_games=enhanced_games)


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=True, default=datetime.utcnow)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(60), nullable=False)
    scores = db.relationship('Score', backref='user', lazy=True)
    team_id = Column(Integer, ForeignKey('team.id'))  # Add ForeignKey here
    team = relationship("Team", back_populates="users")  # Define the relationship

    def get_reset_token(self):
        from itsdangerous import URLSafeTimedSerializer
        s = URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='password-reset')
        return s.dumps({'user_id': self.id, 'pw': self.password[-8:]})

    @staticmethod
    def verify_reset_token(token, max_age=3600):
        from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
        s = URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='password-reset')
        try:
            data = s.loads(token, max_age=max_age)
        except (BadSignature, SignatureExpired):
            return None
        user = User.query.get(data.get('user_id'))
        # A token stops working once the password changes.
        if not user or user.password[-8:] != data.get('pw'):
            return None
        return user

class Score(db.Model): # Stores scores from real-life MLB games
    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    run_total = db.Column(db.Integer, nullable=False)
    game_date = db.Column(db.Date, nullable=False)

class Team(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    users = db.relationship('User', back_populates='team', lazy=True)  # Define the relationship
    scores = db.relationship('Score', backref='team', lazy=True)
    run_totals = db.relationship('RunTotal', secondary='team_run_totals', back_populates='teams')

    def games_played(self, game_id):
        if game_id is None:
            return 0

        # Get the start_date of the game
        game_start_date = Game.query.get(game_id).start_date

        # Count all unique GameScore instances for this team and this game since the start of the game
        games_played = db.session.query(GameScore.api_game_id).filter(
            GameScore.team_id == self.id,
            GameScore.game_id == game_id,
            GameScore.date >= game_start_date
        ).distinct().count()

        return games_played


class Game(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)  # the organizer
    created_at = db.Column(db.DateTime, nullable=True, default=datetime.utcnow)
    pool_name = db.Column(db.String(100), nullable=False)  # Add pool_name field
    start_date = db.Column(db.DateTime, nullable=False)  # Change this line
    status = db.Column(db.String(20), nullable=False, default="active")
    end_date = db.Column(db.DateTime, nullable=True)
    winner_player_id = db.Column(db.Integer, db.ForeignKey('player.id', use_alter=True, name='fk_game_winner_player'), nullable=True)  # game <-> player cycle: added after both tables exist
    winner_team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=True)
    tiebreaker_notes = db.Column(db.Text, nullable=True)  # store JSON string
    token = db.Column(db.String(32), nullable=False, unique=True)
    players = db.relationship('Player', backref='game', lazy=True, foreign_keys='Player.game_id')
    scores = db.relationship('GameScore', backref='game', lazy=True)
    winner_player = db.relationship('Player', foreign_keys=[winner_player_id], backref='won_games')
    winner_team = db.relationship('Team', foreign_keys=[winner_team_id], backref='won_games')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.token = secrets.token_hex(16)  # Generate a random token when creating a game
        if not hasattr(self, 'status') or self.status is None:
            self.status = "active"

class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)  # Change nullable to True
    non_registered_player_id = db.Column(db.Integer, db.ForeignKey('non_registered_player.id'), nullable=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    user = db.relationship('User', backref='players')
    non_registered_player = db.relationship('NonRegisteredPlayer', backref='players')
    team = db.relationship('Team', backref='players')
    score = db.Column(db.Integer, nullable=True, default=0)  # Add the default value here

    __table_args__ = (db.UniqueConstraint('user_id', 'non_registered_player_id', 'game_id', name='unique_player'),)


class GameScore(db.Model): # stores the scores achieved in a 13 Run Pool game
    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)  # Add this line
    api_game_id = db.Column(db.Integer)  # Add this line
    score = db.Column(db.Integer, nullable=False)
    date = db.Column(db.Date, nullable=False)
    final = db.Column(db.Boolean, nullable=False, default=False)  # Add this line

class NonRegisteredPlayer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    score = db.Column(db.Integer, nullable=True, default=0)  # Add the default value here
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)


class RunTotal(db.Model): # Stores the run totals achieved by teams in 13 Run Pool games
    id = db.Column(db.Integer, primary_key=True)
    value = db.Column(db.Integer, nullable=False)
    teams = db.relationship('Team', secondary='team_run_totals', back_populates='run_totals')

team_run_totals = db.Table('team_run_totals',
    db.Column('team_id', db.Integer, db.ForeignKey('team.id'), primary_key=True),
    db.Column('run_total_id', db.Integer, db.ForeignKey('run_total.id'), primary_key=True)
)

class TeamGameRunTotal(db.Model):
    __tablename__ = 'team_game_run_totals'
    id = db.Column(db.Integer, primary_key=True)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    run_total = db.Column(db.Integer, nullable=False)

    team = db.relationship('Team', backref=db.backref('team_game_run_totals', lazy=True))
    game = db.relationship('Game', backref=db.backref('team_game_run_totals', lazy=True))



class PendingPool(db.Model):
    """A pool built by a signed-out visitor, waiting for them to sign up or log in to save it."""
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(40), unique=True, nullable=False, index=True)
    payload = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class TeamAlert(db.Model):
    """A player's email alert for their team in one pool: one email per new number, one when the pool ends."""
    __tablename__ = 'team_alert'
    id = db.Column(db.Integer, primary_key=True)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False, index=True)
    player_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    team_id = db.Column(db.Integer, db.ForeignKey('team.id'), nullable=False)
    email = db.Column(db.String(254), nullable=False)
    token = db.Column(db.String(40), unique=True, nullable=False, index=True)
    confirmed = db.Column(db.Boolean, nullable=False, default=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    notified = db.Column(db.Text, nullable=False, default='')  # numbers already emailed about, "0,3,7"
    done = db.Column(db.Boolean, nullable=False, default=False)  # final "pool is over" email sent
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ReminderSignup(db.Model):
    """G1 off-season list: people who asked for an email before Opening Day (double opt-in), plus organizers who
    saved a pool (added with source='organizer' when a campaign is sent, so they get a stop link too)."""
    __tablename__ = 'reminder_signup'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)  # stored lowercase
    token = db.Column(db.String(40), unique=True, nullable=False, index=True)
    source = db.Column(db.String(60), nullable=False, default='')  # page path it came from, or 'organizer'
    confirmed = db.Column(db.Boolean, nullable=False, default=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    sent = db.Column(db.Text, nullable=False, default='')  # campaign keys already sent, "feb20,mar18"
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class LeagueScore(db.Model):
    """One row per team per final regular-season MLB game, for the public tracker."""
    __tablename__ = 'league_score'
    id = db.Column(db.Integer, primary_key=True)
    game_pk = db.Column(db.Integer, nullable=False)
    game_date = db.Column(db.Date, nullable=False, index=True)
    season = db.Column(db.Integer, nullable=False, index=True)
    team = db.Column(db.String(8), nullable=False)
    runs = db.Column(db.Integer, nullable=False)
    __table_args__ = (db.UniqueConstraint('game_pk', 'team', name='uq_league_score_game_team'),)


def create_tables():
    db.create_all()
    if not Team.query.first():
        teams = ['ARI', 'ATL', 'BAL', 'BOS', 'CHC', 'CWS', 'CIN', 'CLE', 'COL', 'DET', 'HOU', 'KC', 'LAA', 'LAD', 'MIA', 'MIL', 'MIN', 'NYM', 'NYY', 'OAK', 'PHI', 'PIT', 'SD', 'SF', 'SEA', 'STL', 'TB', 'TEX', 'TOR', 'WAS']
        for name in teams:
            db.session.add(Team(name=name))

    # Ensure all possible run totals exist
    for i in range(0, 14):  # 0 through 13 inclusive
        if not RunTotal.query.filter_by(value=i).first():
            db.session.add(RunTotal(value=i))

    db.session.commit()


def add_missing_columns():
    """db.create_all() never alters existing tables, so add new nullable columns here."""
    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)
    wanted = {'user': ['created_at'], 'game': ['created_at', 'owner_id']}
    for table, columns in wanted.items():
        if table not in inspector.get_table_names():
            continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        for col in columns:
            if col not in existing:
                quoted = '"user"' if table == 'user' else table
                col_type = 'INTEGER' if col.endswith('_id') else 'TIMESTAMP'
                with db.engine.begin() as conn:
                    conn.execute(text(f'ALTER TABLE {quoted} ADD COLUMN {col} {col_type}'))
                print(f"Added column {table}.{col}")


def run_startup_setup():
    """Create tables, seed teams and add new columns. On Postgres every gunicorn worker runs this at
    once, so a transaction-level advisory lock makes them take turns (SQLite serialises on its own)."""
    if db.engine.dialect.name == 'postgresql':
        from sqlalchemy import text
        with db.engine.connect() as conn:
            trans = conn.begin()
            conn.execute(text('SELECT pg_advisory_xact_lock(1313)'))
            try:
                create_tables()
                add_missing_columns()
            finally:
                trans.commit()
    else:
        create_tables()
        add_missing_columns()


# Run setup once when the app starts, not on every request.
with app.app_context():
    try:
        run_startup_setup()
    except Exception as e:
        print(f"Startup table setup failed: {e}")


CANONICAL_HOST = 'pooldraft.co'
# Next regular-season Opening Day = date of the first regular-season game (same rule as the stored seasons,
# e.g. 2025-03-18 Tokyo). Update each winter. 2027: Wednesday, March 24 (one Netflix game; MLB schedule release).
OPENING_DAY = date(2027, 3, 24)
# Keep these redirects until at least Dec 2027: Google is moving pools.calculatorwise.com's rankings here (see CLAUDE.md, 2026-12-28).
LEGACY_HOSTS = {'pools.calculatorwise.com', 'www.pooldraft.co', 'runpool.onrender.com'}
GA_MEASUREMENT_ID = os.getenv('GA_MEASUREMENT_ID', 'G-01QFJ80D84')


def admin_emails():
    """Comma-separated list in the ADMIN_EMAILS env var (set in Render)."""
    return {e.strip().lower() for e in os.getenv('ADMIN_EMAILS', '').split(',') if e.strip()}


@app.before_request
def redirect_to_canonical_host():
    """Serve one site to Google: send every legacy host to pooldraft.co with a 301."""
    host = request.host.split(':')[0].lower()
    if host in LEGACY_HOSTS:
        path = request.full_path.rstrip('?')
        if path == '/home' or path.startswith('/home?'):
            path = '/' + path[len('/home'):]  # one hop straight to the new homepage URL
            path = path.replace('/?', '/?', 1)
        return redirect(f"https://{CANONICAL_HOST}{path}", code=301)


@app.context_processor
def inject_analytics():
    return {'ga_measurement_id': GA_MEASUREMENT_ID,
            # Render sets RENDER_GIT_COMMIT on each deploy; shown in a meta tag so a deploy can be confirmed.
            'build_id': (os.getenv('RENDER_GIT_COMMIT') or 'local')[:7],
            # AdSense: set ADSENSE_CLIENT (ca-pub-...) once the site is approved; ADSENSE_SLOT for manual units.
            'adsense_client': adsense_client(), 'adsense_slot': os.getenv('ADSENSE_SLOT', '')}


def ga_event(name, **params):
    """Queue a GA4 event for the next page this browser renders (templates/_ga_events.html fires it). Used for
    things that happen on the server, like sign-ups, so they're counted whichever page the visitor lands on."""
    session['ga_events'] = (session.get('ga_events') or [])[-9:] + [{'name': name, 'params': params}]


@app.context_processor
def inject_posthog():
    # POSTHOG_KEY = the project's public key (phc_...). POSTHOG_HOST defaults to PostHog US cloud.
    return {'posthog_key': os.getenv('POSTHOG_KEY', '').strip(),
            'posthog_host': os.getenv('POSTHOG_HOST', 'https://us.i.posthog.com').rstrip('/')}


@app.context_processor
def inject_ga_events():
    # Pop only when a page with the GA tag renders (every HTML page includes it via _ga_events.html).
    return {'pop_ga_events': lambda: session.pop('ga_events', None) or []}


@app.context_processor
def inject_pending_pool():
    """A signed-out visitor who built a pool but didn't save it gets a reminder bar on every page."""
    if 'pending_pool' not in session or current_user.is_authenticated or request.endpoint in ('save_pool', 'create_game'):
        return {'unsaved_pool': None}
    try:
        p = pending_pool()
        return {'unsaved_pool': json.loads(p.payload)['pool_name'] if p else None}
    except Exception:
        return {'unsaved_pool': None}


def adsense_client():
    """ADSENSE_CLIENT as the ad script wants it (ca-pub-...). Accepts the bare pub-... ID AdSense shows too."""
    v = (os.getenv('ADSENSE_CLIENT') or '').strip()
    if v.startswith('pub-'):
        v = 'ca-' + v
    return v if v.startswith('ca-pub-') else ''


@app.route('/ads.txt')
def ads_txt():
    client = adsense_client()
    if not client:
        return '', 404
    pub = client.replace('ca-', '', 1)
    return f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n", 200, {'Content-Type': 'text/plain'}


@app.route('/robots.txt')
def robots_txt():
    body = ("User-agent: *\n"
            "Disallow: /game/\n"
            "Disallow: /dashboard\n"
            "Disallow: /admin/\n"
            "Disallow: /cron/\n"
            f"Sitemap: https://{CANONICAL_HOST}/sitemap.xml\n")
    return body, 200, {'Content-Type': 'text/plain'}


SITEMAP_PATHS = ['/', '/13-run-pool-standings-today', '/13-run-pool-rules', '/how-to-run-a-13-run-pool',
                 '/13-run-pool-sheet', '/13-run-pool-history', '/13-run-pool-study', '/privacy']


@app.route('/sitemap.xml')
def sitemap_xml():
    urls = ''.join(f"<url><loc>{u}</loc></url>" for u in sitemap_urls())
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return xml, 200, {'Content-Type': 'application/xml'}


# ---- IndexNow: tells Bing (which also feeds ChatGPT search, Copilot and DuckDuckGo) and Yandex when pages change ----
# The key is public by design: it's served at /<key>.txt so the search engines can check we own the site.
INDEXNOW_KEY = '98925eb2b6127cd05777f2f0aba08dd9'
_indexnow_state = {'tracker_day': None}


@app.route(f'/{INDEXNOW_KEY}.txt')
def indexnow_key_file():
    return INDEXNOW_KEY, 200, {'Content-Type': 'text/plain'}


def sitemap_urls():
    return [f"https://{CANONICAL_HOST}{p}" for p in
            SITEMAP_PATHS + start_date_paths() + [f"/13-run-pool/{team_slug(t)}" for t in sorted(TEAM_NAMES)]]


def indexnow_ping(urls, post=None):
    """Submit changed URLs. Never raises: a failed ping only means Bing finds the change a bit later."""
    post = post or requests.post
    try:
        r = post('https://api.indexnow.org/indexnow', timeout=15, json={
            'host': CANONICAL_HOST, 'key': INDEXNOW_KEY,
            'keyLocation': f"https://{CANONICAL_HOST}/{INDEXNOW_KEY}.txt", 'urlList': list(urls)[:10000]})
        print(f"IndexNow: {len(urls)} URLs -> {r.status_code}")
        return r.status_code
    except Exception as e:
        print(f"IndexNow ping failed: {e}")
        return None


def indexnow_after_deploy(delay=90):
    """On Render (RENDER_GIT_COMMIT is set), submit every sitemap URL once the new build is serving.
    Each gunicorn worker may send it once per deploy; IndexNow accepts repeats."""
    if not os.getenv('RENDER_GIT_COMMIT'):
        return

    def run():
        time.sleep(delay)
        with app.app_context(), app.test_request_context():
            indexnow_ping(sitemap_urls())
    threading.Thread(target=run, daemon=True).start()


def indexnow_tracker_daily(today=None):
    """Cron calls this after new league scores land: ping the live tracker at most once a day per worker."""
    today = today or datetime.now().date()
    if _indexnow_state['tracker_day'] == today:
        return None
    _indexnow_state['tracker_day'] = today
    return indexnow_ping([f"https://{CANONICAL_HOST}/13-run-pool-standings-today"])


@app.route('/llms.txt')
def llms_txt():
    """Plain-text site summary for AI search/answer engines (llmstxt.org format). Facts come from the same
    data files as the pages, so they stay in step with them."""
    h = load_history()
    top = sorted(h['recent']['team_win_share_pct'].items(), key=lambda kv: -kv[1])[:3]
    top_txt = ', '.join(f"{TEAM_NAMES.get(t, t)} ({v:.1f}%)" for t, v in top)
    base = f"https://{CANONICAL_HOST}"
    body = f"""# PoolDraft

> PoolDraft (pooldraft.co) is a free web app for running a 13 run baseball pool. An organizer creates a pool,
> up to 30 players each get an MLB team, scores update automatically after every final, and the first team to
> score every run total from 0 through 13 wins. Players don't need an account. PoolDraft never handles money.

## How a 13 run pool works
- Each player is assigned one MLB team (usually by random draw).
- After each final regular-season game, the team's run total (0-13) is marked off; totals over 13 don't count.
- The first team to collect all 14 numbers (0, 1, 2 ... 13) wins. Ties go to the team that needed fewer games.
- Across {h['pools_simulated']:,} pools replayed from MLB seasons since 2000, the median pool lasted {h['days_to_winner']['median']} days;
  8 in 10 ended between day {h['days_to_winner']['p10']} and day {h['days_to_winner']['p90']}. The winner's last number was 13 in {h['last_number_needed_pct']['13']}% of pools.
- Teams that won the most replayed pools, 2015-2025: {top_txt}. An even share is 3.3%.

## Key pages
- [Start a free 13 run pool]({base}/): the app's homepage.
- [13 run pool standings today]({base}/13-run-pool-standings-today): every MLB team's 0-13 card this season, updated every 20 minutes during games.
- [13 run pool results by start date]({base}/13-run-pool-results): pick the day a pool started and see all 30 teams' cards and the winner.
- [13 run pool rules]({base}/13-run-pool-rules): rules, tiebreakers and FAQs.
- [How to run a 13 run pool]({base}/how-to-run-a-13-run-pool): step-by-step organizer guide.
- [13 run pool odds by team]({base}/13-run-pool-history): which MLB teams win 13 run pools most often, from Retrosheet data since 2000.
- [13 run pool data study]({base}/13-run-pool-study): findings and free charts from 27 seasons of MLB scores: how long pools last, the hardest numbers, best teams to draw.
- [Printable 13 run pool sheet]({base}/13-run-pool-sheet): free printable grid for all 30 teams.
- Team pages, e.g. [New York Yankees 13 run pool odds]({base}/13-run-pool/new-york-yankees): one per MLB team.

## Notes
- Historical data: obtained free of charge from and copyrighted by Retrosheet (www.retrosheet.org).
- Contact: hello@pooldraft.co
"""
    return body, 200, {'Content-Type': 'text/plain; charset=utf-8'}


indexnow_after_deploy()


@app.route('/favicon.ico')
def favicon():
    return app.send_static_file('favicon.ico')


TEAM_NAMES = {
    'ARI': 'Arizona Diamondbacks', 'ATH': 'Athletics', 'ATL': 'Atlanta Braves', 'BAL': 'Baltimore Orioles',
    'BOS': 'Boston Red Sox', 'CHC': 'Chicago Cubs', 'CIN': 'Cincinnati Reds', 'CLE': 'Cleveland Guardians',
    'COL': 'Colorado Rockies', 'CWS': 'Chicago White Sox', 'DET': 'Detroit Tigers', 'HOU': 'Houston Astros',
    'KC': 'Kansas City Royals', 'LAA': 'Los Angeles Angels', 'LAD': 'Los Angeles Dodgers', 'MIA': 'Miami Marlins',
    'MIL': 'Milwaukee Brewers', 'MIN': 'Minnesota Twins', 'NYM': 'New York Mets', 'NYY': 'New York Yankees',
    'PHI': 'Philadelphia Phillies', 'PIT': 'Pittsburgh Pirates', 'SD': 'San Diego Padres', 'SEA': 'Seattle Mariners',
    'SF': 'San Francisco Giants', 'STL': 'St. Louis Cardinals', 'TB': 'Tampa Bay Rays', 'TEX': 'Texas Rangers',
    'TOR': 'Toronto Blue Jays', 'WAS': 'Washington Nationals',
}
_history_cache = {}


def load_history():
    if 'data' not in _history_cache:
        path = os.path.join(app.root_path, 'static', 'data', 'history.json')
        with open(path) as f:
            _history_cache['data'] = json.load(f)
    return _history_cache['data']


@app.route('/13-run-pool-history')
def history_page():
    """Public, indexable: every season since 2000 replayed as 13-run pools (Retrosheet data)."""
    h = load_history()
    all_time = h['team_win_share_pct']
    recent = h['recent']['team_win_share_pct']
    teams = sorted(TEAM_NAMES, key=lambda t: -recent.get(t, 0))
    team_rows = [{'abbrev': t, 'name': TEAM_NAMES[t], 'slug': team_slug(t), 'recent': recent.get(t, 0.0), 'all_time': all_time.get(t, 0.0)}
                 for t in teams]
    max_share = max(r['recent'] for r in team_rows) or 1
    run_rows = [(k, v) for k, v in h['run_total_pct'].items()]
    last_rows = sorted(((int(k), v) for k, v in h['last_number_needed_pct'].items()), key=lambda x: -x[1])
    return render_template('history.html', h=h, team_rows=team_rows, max_share=max_share,
                           run_rows=run_rows, last_rows=last_rows,
                           opening=list(reversed(h['opening_day_pools'])), team_names=TEAM_NAMES)


@app.route('/13-run-pool-study')
def study_page():
    """Data study for writers to cite. Every number comes from static/data/study.json (tools/data_study.py)."""
    if 'study' not in _history_cache:
        with open(os.path.join(app.root_path, 'static', 'data', 'study.json')) as f:
            _history_cache['study'] = json.load(f)
    s = _history_cache['study']
    return render_template('study.html', s=s, team_names=TEAM_NAMES, slugs={t: team_slug(t) for t in TEAM_NAMES},
                           droughts=[{**d, 'from': date.fromisoformat(d['from']), 'to': date.fromisoformat(d['to'])} for d in s['droughts']],
                           fastest={**s['fastest'], 'start': date.fromisoformat(s['fastest']['start'])},
                           slowest={**s['slowest'], 'start': date.fromisoformat(s['slowest']['start'])})


def team_slug(abbrev):
    return TEAM_NAMES[abbrev].lower().replace('.', '').replace(' ', '-')


SLUG_TO_TEAM = {team_slug(t): t for t in TEAM_NAMES}


def load_team_stats():
    if 'teams' not in _history_cache:
        with open(os.path.join(app.root_path, 'static', 'data', 'teams.json')) as f:
            _history_cache['teams'] = json.load(f)
    return _history_cache['teams']


@app.context_processor
def inject_team_links():
    return {'team_links': sorted(((TEAM_NAMES[t], team_slug(t)) for t in TEAM_NAMES))}


@app.route('/13-run-pool/<slug>')
def team_page(slug):
    abbrev = SLUG_TO_TEAM.get(slug)
    if not abbrev:
        return render_template('404.html'), 404
    data = load_team_stats()
    t = data['teams'][abbrev]
    ranked = sorted(TEAM_NAMES, key=lambda x: -data['teams'][x]['win_share_recent'])
    rank = ranked.index(abbrev) + 1
    league = data['league_run_pct_since_2015']
    numbers = [{'n': n, 'team': t['run_pct_since_2015'][str(n)], 'league': league[str(n)]} for n in range(14)]
    best_high = max(t['high_numbers_vs_league'].items(), key=lambda kv: kv[1])
    worst_high = min(t['high_numbers_vs_league'].items(), key=lambda kv: kv[1])
    # Related teams instead of the same 30-link list on every page (that boilerplate made Google treat
    # the team pages as duplicates of each other): the division, and the teams just above/below in odds.
    division_name, division = next((d, ts) for d, ts in DIVISIONS.items() if abbrev in ts)
    neighbours = [x for x in ranked[max(0, rank - 3):rank + 2] if x != abbrev]
    link = lambda x: {'name': TEAM_NAMES[x], 'slug': team_slug(x), 'rank': ranked.index(x) + 1}
    return render_template('team.html', abbrev=abbrev, name=TEAM_NAMES[abbrev], t=t, rank=rank,
                           numbers=numbers, best_high=best_high, worst_high=worst_high,
                           fair_share=round(100 / 30, 1), slug=slug, season=team_season(abbrev),
                           division_name=division_name,
                           division=[link(x) for x in division if x != abbrev],
                           neighbours=[link(x) for x in neighbours])


DIVISIONS = {
    'AL East': ['BAL', 'BOS', 'NYY', 'TB', 'TOR'], 'AL Central': ['CWS', 'CLE', 'DET', 'KC', 'MIN'],
    'AL West': ['ATH', 'HOU', 'LAA', 'SEA', 'TEX'], 'NL East': ['ATL', 'MIA', 'NYM', 'PHI', 'WAS'],
    'NL Central': ['CHC', 'CIN', 'MIL', 'PIT', 'STL'], 'NL West': ['ARI', 'COL', 'LAD', 'SD', 'SF'],
}
_team_season_cache = {}


def team_season(abbrev):
    """One team's latest stored season from the league tracker (LeagueScore), for its team page.

    Stored data only: never starts a backfill. Returns None when there's no data. Computed once per
    (season, row count) for all teams, so 30 team pages cost one query each after the first.
    """
    try:
        season = db.session.query(db.func.max(LeagueScore.season)).scalar()
        if not season:
            return None
        count = LeagueScore.query.filter_by(season=season).count()
        if _team_season_cache.get('key') != (season, count):
            rows = (db.session.query(LeagueScore.game_date, LeagueScore.team, LeagueScore.runs)
                    .filter(LeagueScore.season == season).order_by(LeagueScore.game_date).all())
            finished, _current = league_pools(rows)
            opening = rows[0][0]
            data = {}
            for d, team, runs in rows:
                s = data.setdefault(team, {'games': 0, 'runs': 0, 'hits': set(), 'thirteens': 0,
                                           'completed_on': None, 'completed_games': None})
                s['games'] += 1
                s['runs'] += runs
                s['thirteens'] += runs == 13
                if 0 <= runs <= 13 and runs not in s['hits']:
                    s['hits'].add(runs)
                    if len(s['hits']) == 14:
                        s['completed_on'], s['completed_games'] = d, s['games']
            for team, s in data.items():
                s.update(season=season, opening_day=opening, through=rows[-1][0],
                         over=datetime.now().date() >= date(season, 10, 1),
                         missing=[n for n in range(14) if n not in s['hits']],
                         avg_runs=round(s['runs'] / s['games'], 2) if s['games'] else 0,
                         pools_won=sum(1 for p in finished if team in p['winners']),
                         pools_total=len(finished))
            _team_season_cache.update(key=(season, count), data=data)
        # The tracker stores the A's as OAK (the team row predates the move); teams.json uses ATH.
        return _team_season_cache['data'].get('OAK' if abbrev == 'ATH' else abbrev)
    except Exception as e:
        print(f"team_season failed: {e}")
        return None


@app.route('/13-run-pool-rules')
def rules_page():
    h = load_history()
    return render_template('rules.html', h=h)


@app.route('/privacy')
def privacy_page():
    return render_template('privacy.html')


@app.route('/how-to-run-a-13-run-pool')
def guide_page():
    return render_template('guide.html', h=load_history())


@app.route('/13-run-pool-sheet')
def printable_sheet():
    """Free printable 13 run pool sheet (all 30 teams, 0-13 grid). Lead magnet for 'template' searches."""
    title = (request.args.get('name') or '').strip()[:60]
    teams = sorted(TEAM_NAMES.values())
    return render_template('sheet.html', title=title, teams=teams)


# ---------------------------------------------------------------------------
# League-wide tracker: every MLB team's 13 run card, run as back-to-back pools
# from Opening Day. Powers /13-run-pool-standings-today. Separate from user pools.
# ---------------------------------------------------------------------------

def store_league_schedule(mlb_schedule):
    """Save final regular-season results from a statsapi.schedule() list. Returns rows added."""
    added = 0
    for g in mlb_schedule or []:
        try:
            if g.get('status') not in FINAL_STATUSES or g.get('game_type', 'R') != 'R':
                continue
            gdate = datetime.strptime(g['game_date'], '%Y-%m-%d').date()
            for side in ('away', 'home'):
                abbrev = TEAM_NAME_MAPPING.get(g[f'{side}_name'])
                if not abbrev:
                    continue
                if LeagueScore.query.filter_by(game_pk=g['game_id'], team=abbrev).first():
                    continue
                db.session.add(LeagueScore(game_pk=g['game_id'], game_date=gdate, season=gdate.year,
                                           team=abbrev, runs=int(g[f'{side}_score'])))
                added += 1
        except Exception as e:
            print(f"League tracker: skipped game {g.get('game_id')}: {e}")
    db.session.commit()
    return added


LEAGUE_FIELDS = ('dates,date,games,gamePk,gameType,officialDate,status,detailedState,'
                 'teams,away,home,team,name,score')


def schedule_to_rows(raw):
    """Flatten a raw /schedule response (only the fields above) into store_league_schedule() rows."""
    out = []
    for d in (raw or {}).get('dates', []):
        for g in d.get('games', []):
            try:
                out.append({'game_id': g['gamePk'], 'game_type': g.get('gameType', 'R'),
                            'game_date': g.get('officialDate') or d.get('date'),
                            'status': (g.get('status') or {}).get('detailedState'),
                            'away_name': g['teams']['away']['team']['name'], 'away_score': g['teams']['away'].get('score', 0),
                            'home_name': g['teams']['home']['team']['name'], 'home_score': g['teams']['home'].get('score', 0)})
            except (KeyError, TypeError):
                continue
    return out


def update_league_scores(season=None, today=None, fetch=None):
    """Fetch finals from the last stored day (or the season's start) through today, ONE WEEK PER REQUEST.

    Uses the bare /schedule endpoint with only the fields we need. statsapi.schedule() hydrates
    pitchers and line scores for every game: a whole season that way ran a 512 MB instance out of memory.
    """
    today = today or datetime.now().date()
    season = season or today.year
    last = db.session.query(db.func.max(LeagueScore.game_date)).filter(LeagueScore.season == season).scalar()
    start = last or date(season, 3, 1)
    end = min(today, date(season, 10, 31))
    fetch = fetch or (lambda a, b: statsapi.get('schedule', {
        'sportId': 1, 'gameTypes': 'R', 'startDate': a.strftime('%Y-%m-%d'), 'endDate': b.strftime('%Y-%m-%d'),
        'fields': LEAGUE_FIELDS}))
    added = 0
    while start <= end:
        chunk_end = min(start + timedelta(days=6), end)
        try:
            added += store_league_schedule(schedule_to_rows(fetch(start, chunk_end)))
        except Exception as e:
            print(f"League tracker fetch failed for {start}..{chunk_end}: {e}")
            db.session.rollback()
            break
        start = chunk_end + timedelta(days=1)
    return added


_league_backfill = {'running': set()}
_league_lock = threading.Lock()


def ensure_league_season(season, today=None):
    """True when the season's data is ready to show. If it's missing or a finished season is incomplete,
    load it in a background thread (one small request per week) and return False until that's done."""
    today = today or datetime.now().date()
    last = db.session.query(db.func.max(LeagueScore.game_date)).filter(LeagueScore.season == season).scalar()
    season_done = today > date(season, 10, 31)
    if last and (not season_done or last >= date(season, 9, 20)):
        return season not in _league_backfill['running']
    with _league_lock:
        if season in _league_backfill['running']:
            return False
        _league_backfill['running'].add(season)

    def run():
        with app.app_context():
            try:
                update_league_scores(season=season, today=min(datetime.now().date(), date(season, 10, 31)))
            except Exception as e:
                print(f"League backfill failed: {e}")
            finally:
                _league_backfill['running'].discard(season)
    threading.Thread(target=run, daemon=True).start()
    return False


def league_pools(rows):
    """Replay a season as back-to-back 13 run pools.

    rows: (game_date, team, runs) sorted by date. Pool 1 starts on Opening Day. When a team
    collects 0-13, the pool ends that day (ties: fewest games, then all tied teams share it)
    and the next pool starts the following day. Returns (finished_pools, current_pool).
    """
    by_day = {}
    for d, team, runs in rows:
        by_day.setdefault(d, []).append((team, runs))
    days = sorted(by_day)
    finished, i = [], 0
    while i < len(days):
        start = days[i]
        hits, gp, first_seen = {}, {}, {}
        done = None
        while i < len(days):
            d = days[i]
            for team, runs in by_day[d]:
                gp[team] = gp.get(team, 0) + 1
                if 0 <= runs <= 13:
                    h = hits.setdefault(team, set())
                    if runs not in h:
                        h.add(runs)
                        first_seen.setdefault(team, {})[runs] = d
            complete = [t for t in hits if len(hits[t]) == 14]
            i += 1
            if complete:
                best = min(gp[t] for t in complete)
                winners = sorted(t for t in complete if gp[t] == best)
                done = {'start': start, 'end': d, 'winners': winners, 'games': best,
                        'days': (d - start).days + 1}
                break
        pool = {'start': start, 'hits': hits, 'gp': gp, 'first_seen': first_seen,
                'last_day': days[i - 1] if i else start}
        if done:
            pool.update(done)
            finished.append(pool)
        else:
            return finished, pool
    return finished, None


def league_board(pool, latest_day):
    teams = sorted(set(TEAM_NAME_MAPPING.values()))
    board = []
    for t in teams:
        hits = pool['hits'].get(t, set()) if pool else set()
        new = {n for n, d in (pool['first_seen'].get(t, {}) if pool else {}).items() if d == latest_day}
        board.append({'abbrev': t, 'team': ABBREV_TO_FULL.get(t, t), 'hits': hits, 'new': new,
                      'count': len(hits), 'gp': pool['gp'].get(t, 0) if pool else 0,
                      'missing': [n for n in range(14) if n not in hits]})
    board.sort(key=lambda r: (-r['count'], r['gp'], r['team']))
    prev, rank = None, 0
    for i, r in enumerate(board):
        if (r['count'], r['gp']) != prev:
            rank, prev = i + 1, (r['count'], r['gp'])
        r['rank'] = rank
    for r in board:
        r['tied'] = sum(1 for x in board if x['rank'] == r['rank']) > 1
    return board


@app.route('/13-run-pool-standings-today')
def standings_today():
    """Public, indexable, updates every 20 minutes in season: the whole league as one running pool."""
    today = datetime.now().date()
    in_season = 3 <= today.month <= 10
    season = today.year if in_season else (today.year - 1 if today.month < 3 else today.year)
    if in_season and not LeagueScore.query.filter_by(season=season).first() and today < date(season, 4, 1):
        season -= 1  # before the first final of the year, show last season
    ready = ensure_league_season(season)
    rows = [] if not ready else (db.session.query(LeagueScore.game_date, LeagueScore.team, LeagueScore.runs)
            .filter(LeagueScore.season == season).order_by(LeagueScore.game_date).all())
    finished, current = league_pools(rows)
    latest_day = rows[-1][0] if rows else None
    shown = current or (finished[-1] if finished else None)
    board = league_board(shown, latest_day)
    last_night = []
    if latest_day:
        last_night = sorted(((ABBREV_TO_FULL.get(t, t), r) for d, t, r in rows if d == latest_day), key=lambda x: x[0])
    season_over = bool(rows) and (not in_season or season < today.year)
    return render_template('standings_today.html', season=season, ready=ready, board=board,
                           current=current, finished=finished, latest_day=latest_day, last_night=last_night,
                           season_over=season_over, today=today, first_day=rows[0][0] if rows else None)


# Standings by start date. Searchers want "my pool started on X, who's ahead?", so every start date in a
# stored season has a page. Only Opening Day and the first of each month are indexable (and in the sitemap):
# neighbouring dates are near-duplicates, so the rest are noindex but still work from the date picker.
# These pages read stored LeagueScore rows only; they never start a backfill.

def league_rows(season):
    """(game_date, team, runs) for one stored season, oldest first."""
    return (db.session.query(LeagueScore.game_date, LeagueScore.team, LeagueScore.runs)
            .filter(LeagueScore.season == season).order_by(LeagueScore.game_date).all())


def latest_league_season():
    return db.session.query(db.func.max(LeagueScore.season)).scalar()


def indexable_start_dates(first_day, latest_day):
    """Opening Day plus the first of each later month that already has results."""
    firsts = [date(first_day.year, m, 1) for m in range(first_day.month + 1, 10)]
    return [first_day] + [d for d in firsts if d <= latest_day]


def pool_from(rows, start):
    """One 13 run pool starting on `start`. Returns (pool, finished): pool stops on the day a team wins."""
    finished, current = league_pools([r for r in rows if r[0] >= start])
    return (finished[0], True) if finished else (current, False)


def finish_order(rows, start):
    """Every team that collected 0-13 counting games from `start` on, in finishing order (date, then games)."""
    hits, games, done = {}, {}, []
    for d, team, runs in rows:
        if d < start or len(hits.get(team, ())) == 14:
            continue
        games[team] = games.get(team, 0) + 1
        if 0 <= runs <= 13:
            hits.setdefault(team, set()).add(runs)
            if len(hits[team]) == 14:
                done.append({'team': ABBREV_TO_FULL.get(team, team), 'date': d, 'games': games[team],
                             'days': (d - start).days + 1})
    return sorted(done, key=lambda f: (f['date'], f['games'], f['team']))


def season_is_over(season, today=None):
    today = today or datetime.now().date()
    return season < today.year or today > date(season, 10, 1)


def start_date_paths():
    """Sitemap paths for the indexable start-date pages, from stored data. Never raises."""
    try:
        season = latest_league_season()
        if not season:
            return []
        first, latest = (db.session.query(db.func.min(LeagueScore.game_date), db.func.max(LeagueScore.game_date))
                         .filter(LeagueScore.season == season).one())
        return ['/13-run-pool-results'] + [f"/13-run-pool-standings/{d.isoformat()}"
                                           for d in indexable_start_dates(first, latest)]
    except Exception as e:
        print(f"start_date_paths failed: {e}")
        db.session.rollback()
        return []


@app.route('/13-run-pool-results')
def pool_results():
    """Hub: pick your pool's start date, or see who won for each key start date. ?start= is the picker."""
    picked = request.args.get('start')
    if picked:
        try:
            return redirect(url_for('standings_from', start=date.fromisoformat(picked).isoformat()))
        except ValueError:
            return redirect(url_for('pool_results'))
    season = latest_league_season()
    rows = league_rows(season) if season else []
    results = []
    if rows:
        for d in indexable_start_dates(rows[0][0], rows[-1][0]):
            pool, done = pool_from(rows, d)
            results.append({'start': d, 'opening': d == rows[0][0], 'done': done, 'pool': pool,
                            'winners': [ABBREV_TO_FULL.get(t, t) for t in pool['winners']] if done else [],
                            'leader': None if done else league_board(pool, rows[-1][0])[0]})
    return render_template('pool_results.html', season=season, results=results,
                           first_day=rows[0][0] if rows else None, latest_day=rows[-1][0] if rows else None,
                           season_over=bool(season) and season_is_over(season))


@app.route('/13-run-pool-standings/<start>')
def standings_from(start):
    """All 30 teams' cards for a pool that started on one date (YYYY-MM-DD)."""
    try:
        day = date.fromisoformat(start)
    except ValueError:
        return render_template('404.html'), 404
    if day.isoformat() != start:  # e.g. 20260401: one address per date
        return redirect(url_for('standings_from', start=day.isoformat()), code=301)
    rows = league_rows(day.year)
    if not rows or day > rows[-1][0]:
        return redirect(url_for('pool_results'))  # no results yet from that date (302: there may be later)
    first_day, latest_day = rows[0][0], rows[-1][0]
    if day < first_day:
        return redirect(url_for('standings_from', start=first_day.isoformat()))
    pool, done = pool_from(rows, day)
    through = pool['end'] if done else latest_day
    starts = indexable_start_dates(first_day, latest_day)
    return render_template('standings_from.html', season=day.year, start=day, pool=pool, done=done,
                           board=league_board(pool, through), through=through, first_day=first_day,
                           latest_day=latest_day, opening=day == first_day, starts=starts,
                           indexable=day in starts, order=finish_order(rows, day),
                           season_over=season_is_over(day.year))


@app.route('/admin/stats')
@login_required
def admin_stats():
    """Private numbers for the weekly report. Only emails in ADMIN_EMAILS can see it."""
    if (current_user.email or '').lower() not in admin_emails():
        return render_template('404.html'), 404
    from sqlalchemy import func
    from markupsafe import escape
    week_ago = datetime.utcnow() - timedelta(days=7)
    stats = {
        'Accounts': User.query.count(),
        'Accounts created, last 7 days': User.query.filter(User.created_at >= week_ago).count(),
        'Pools': Game.query.count(),
        'Pools created, last 7 days': Game.query.filter(Game.created_at >= week_ago).count(),
        'Active pools': Game.query.filter_by(status='active').count(),
        'Completed pools': Game.query.filter_by(status='completed').count(),
        'Players in pools': Player.query.count(),
        'Scores stored': GameScore.query.count(),
        'Latest score date': db.session.query(func.max(GameScore.date)).scalar() or 'none',
    }
    pools = Game.query.order_by(Game.id.desc()).limit(50).all()
    rows = ''.join(f'<tr><td>{k}</td><td>{escape(v)}</td></tr>' for k, v in stats.items())
    pool_rows = ''.join(
        f'<tr><td>{g.id}</td><td>{escape(g.pool_name)}</td><td>{g.status}</td>'
        f'<td>{g.start_date:%Y-%m-%d}</td><td>{len(g.players)}</td>'
        f'<td>{g.created_at or ""}</td></tr>' for g in pools)
    return ('<!doctype html><meta name="robots" content="noindex"><title>PoolDraft stats</title>'
            '<body style="font-family:sans-serif;max-width:760px;margin:2rem auto">'
            f'<h1>PoolDraft stats</h1><table border="1" cellpadding="6">{rows}</table>'
            '<h2>Latest pools</h2><table border="1" cellpadding="6">'
            '<tr><th>ID</th><th>Name</th><th>Status</th><th>Start</th><th>Players</th><th>Created</th></tr>'
            f'{pool_rows}</table><p>Generated {datetime.utcnow():%Y-%m-%d %H:%M} UTC</p></body>')


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


from password_strength import PasswordPolicy

policy = PasswordPolicy.from_names(
    length=8,  # min length: 8
    numbers=1,  # need min. 2 digits
    nonletters=1,  # need min. 2 non-letter characters (digits, specials, anything)
)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = (request.form.get('name') or '').strip()[:80]
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        confirm_password = request.form.get('confirm_password') or ''
        team_id = request.form.get('team_id') or None

        if not name or not email:
            flash('Please enter your name and email.', 'error')
            return redirect(url_for('start'))
        if User.query.filter(db.func.lower(User.email) == email.lower()).first():
            flash('There is already an account with that email. Log in instead, or use Continue with Google.', 'error')
            return redirect(url_for('login'))
        # Check if password and confirm password match
        if password != confirm_password:
            flash("The passwords don't match.", 'error')
            return redirect(url_for('start'))

        # Check if password meets the policy
        if policy.test(password):
            flash('Use at least 8 characters, including a number.', 'error')
            return redirect(url_for('start'))

        password = bcrypt.generate_password_hash(password).decode('utf-8')

        user = User(name=name, email=email, password=password, team_id=team_id)
        db.session.add(user)

        try:
            db.session.commit()
            print("Successfully committed changes to user registration.")
            login_user(user)
            ga_event('sign_up', method='email')
            game = finalize_pending_pool(user)
            if game:
                return redirect(url_for('view_scorecard', game_token=game.token, created=1))
            flash(f'Welcome, {user.name}!', 'success')
            return redirect(url_for('create_game'))
        except Exception as e:
            print(f"Failed to commit changes to user registration: {e}")
            db.session.rollback()  # Rollback the session to a clean state
            flash('Registration failed. Please try again.', 'error')
            return redirect(url_for('start'))
    return redirect(url_for('start'))


@app.route('/register_email')
def register_email():
    return redirect(url_for('start'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        user = User.query.filter(db.func.lower(User.email) == email.lower()).first() if email else None

        ok = False
        if user and user.password:
            try:
                ok = bcrypt.check_password_hash(user.password, password)
            except ValueError:  # e.g. a Google-only account without a bcrypt hash
                ok = False
        if ok:
            login_user(user)
            ga_event('login', method='email')
            game = finalize_pending_pool(user)
            if game:
                return redirect(url_for('view_scorecard', game_token=game.token, created=1))
            flash(f'Welcome, {user.name}!', 'success')
            nxt = request.args.get('next') or ''
            if nxt.startswith('/') and not nxt.startswith('//'):
                return redirect(nxt)
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password', 'error')
            return render_template('login_new.html')
    return render_template('login_new.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    return render_template('forgot_password.html')

def pool_owner_id(game):
    """The organizer's user id. Older pools have no owner_id: their creator is the first registered player."""
    if game.owner_id:
        return game.owner_id
    first = (Player.query.filter(Player.game_id == game.id, Player.user_id.isnot(None))
             .order_by(Player.id.asc()).first())
    return first.user_id if first else None


def is_pool_owner(game):
    return current_user.is_authenticated and pool_owner_id(game) == current_user.id


def wizard_config():
    """Everything the setup flow's JavaScript needs (templates/create_game_new.html)."""
    teams = Team.query.all()
    signed_in = current_user.is_authenticated
    # A signed-out visitor who comes back from the Save step gets their draft back to edit.
    draft = None
    if not signed_in:
        pending = pending_pool()
        if pending:
            try:
                draft = json.loads(pending.payload)
            except ValueError:
                draft = None
    return teams, {'teams': [{'id': t.id, 'name': t.name, 'fullName': ABBREV_TO_FULL.get(t.name, t.name)} for t in teams],
                   'createGameUrl': url_for('create_game'),
                   'signedIn': signed_in,
                   'creatorName': current_user.name if signed_in else 'You',
                   # Signed-in organizers skip Save: the pool is created straight from the Players step.
                   'steps': ['Pool', 'Players'] if signed_in else ['Pool', 'Players', 'Save'],
                   'draft': draft,
                   'openingDay': OPENING_DAY.isoformat(), 'openingDayLabel': OPENING_DAY.strftime('%b %-d, %Y'),
                   'openingDayShort': OPENING_DAY.strftime('%b %-d')}


def parse_pool_form(form):
    """Validate the wizard's form. Returns (data, None) or (None, error message)."""
    pool_name = (form.get('pool_name') or '').strip()[:100]
    try:
        start_date = datetime.strptime(form.get('start_date') or '', '%Y-%m-%d').date()
    except ValueError:
        return None, 'Please pick a start date.'
    creator_team = str(form.get('team_id') or '')
    named = [(n.strip()[:80], str(tid)) for n, tid in zip(form.getlist('player_names[]'), form.getlist('team_id[]')) if n.strip()]
    all_team_ids = [creator_team] + [tid for _, tid in named]
    valid_ids = {str(t.id) for t in Team.query.all()}
    if not pool_name or len(named) > 29 or any(tid not in valid_ids for tid in all_team_ids):
        return None, 'Every player needs a different team, and a pool can have at most 30 players.'
    if len(all_team_ids) != len(set(all_team_ids)):
        return None, 'Each team can only be picked once. Please assign unique teams to all players.'
    return {'pool_name': pool_name, 'start_date': start_date.isoformat(), 'team_id': creator_team, 'players': named}, None


def create_pool(user, data):
    """Create a pool owned by `user` from parse_pool_form() data, then fill in finals since its start date."""
    game = Game(pool_name=data['pool_name'], start_date=datetime.strptime(data['start_date'], '%Y-%m-%d'), owner_id=user.id)
    db.session.add(game)
    db.session.flush()
    db.session.add(Player(user_id=user.id, team_id=int(data['team_id']), game_id=game.id))
    for name, team_id in data['players']:
        nrp = NonRegisteredPlayer(name=name, team_id=int(team_id))
        db.session.add(nrp)
        db.session.flush()
        db.session.add(Player(user_id=None, non_registered_player_id=nrp.id, team_id=int(team_id), game_id=game.id))
    db.session.commit()
    try:
        today = datetime.now().date()
        day = game.start_date.date()
        if day < today:
            while day <= today - timedelta(days=1):
                get_final_scores(day.strftime('%m/%d/%Y'), game.id)
                day += timedelta(days=1)
            update_scorecard()
            update_player_scores()
    except Exception as e:
        print(f"Warning: could not fetch past scores for new pool {game.id}: {e}")
    return game


def pending_pool():
    """The pool a signed-out visitor built and hasn't saved yet (kept in the session), or None."""
    token = session.get('pending_pool')
    return PendingPool.query.filter_by(token=token).first() if token else None


def finalize_pending_pool(user):
    """Right after sign-up or log-in: turn a saved draft into a real pool owned by `user`."""
    pending = pending_pool()
    if not pending:
        return None
    session.pop('pending_pool', None)
    try:
        data = json.loads(pending.payload)
        db.session.delete(pending)
        db.session.commit()
        return create_pool(user, data)
    except Exception as e:
        print(f"Could not finish a saved pool: {e}")
        db.session.rollback()
        return None


@app.route('/create_game', methods=['GET', 'POST'])
def create_game():
    """The setup flow (Pool -> Players -> Save). Anyone can build a pool; signed-out visitors save it to an account at the end."""
    if request.method == 'POST':
        data, error = parse_pool_form(request.form)
        if error:
            flash(error, 'error')
            teams, config = wizard_config()
            return render_template('create_game_new.html', teams=teams, wizard_config=config)
        if not current_user.is_authenticated:
            previous = pending_pool()  # they went back from Save and changed something: replace the draft
            if previous:
                db.session.delete(previous)
            pending = PendingPool(token=secrets.token_urlsafe(16), payload=json.dumps(data))
            db.session.add(pending)
            db.session.commit()
            session['pending_pool'] = pending.token
            session.permanent = True
            return redirect(url_for('save_pool'))
        try:
            game = create_pool(current_user, data)
        except Exception as e:
            print(f"Failed to create pool: {e}")
            db.session.rollback()
            flash('Something went wrong creating your pool. Please try again.', 'error')
            teams, config = wizard_config()
            return render_template('create_game_new.html', teams=teams, wizard_config=config)
        # Straight to the standings with the share panel open: sharing is the next job.
        return redirect(url_for('view_scorecard', game_token=game.token, created=1))
    teams, config = wizard_config()
    return render_template('create_game_new.html', teams=teams, wizard_config=config)


@app.route('/save-pool')
def save_pool():
    """Last step for signed-out organizers: the pool is built; save it to an account to get the link."""
    if current_user.is_authenticated:
        game = finalize_pending_pool(current_user)
        return redirect(url_for('view_scorecard', game_token=game.token, created=1) if game else url_for('dashboard'))
    pending = pending_pool()
    if not pending:
        return redirect(url_for('create_game'))
    data = json.loads(pending.payload)
    full_names = {str(t.id): ABBREV_TO_FULL.get(t.name, t.name) for t in Team.query.all()}
    # Organizer first, then everyone else, as (name, team) for the summary card.
    roster = [('You', full_names.get(str(data['team_id']), ''))]
    roster += [(name, full_names.get(str(team_id), '')) for name, team_id in data['players']]
    return render_template('save_pool.html', pool=data, player_count=len(roster), roster=roster,
                           start=datetime.strptime(data['start_date'], '%Y-%m-%d'), now_date=datetime.now().date())


@app.route('/game/<int:game_id>')
@login_required
def view_game(game_id):
    game = Game.query.get_or_404(game_id)
    if not is_pool_owner(game):
        return render_template('404.html'), 404
    teams = Team.query.all()
    players = Player.query.filter_by(game_id=game_id).all()

    for player in players:
        if player.user_id is None and player.non_registered_player_id is not None:
            player.score = player.non_registered_player.score

    scorecard_token = request.args.get('scorecard_token', '')
    taken_team_ids = [p.team_id for p in players]
    return render_template('game.html', game=game, teams=teams, players=players, taken_team_ids=taken_team_ids, scorecard_token=scorecard_token, team_full=ABBREV_TO_FULL, today_date=datetime.now().date())


def build_standings(game):
    """Rows for the standings page, best first: most numbers collected, then fewest games played.

    Same data as the classic scorecard. 'new_last_night' marks numbers first collected on the most
    recent day any score was recorded for this pool.
    """
    players = Player.query.filter_by(game_id=game.id).all()
    latest_date = db.session.query(db.func.max(GameScore.date)).filter(GameScore.game_id == game.id).scalar()
    rows = []
    for p in players:
        if p.user:
            name = p.user.name
        elif p.non_registered_player:
            name = p.non_registered_player.name
        else:
            name = 'Unknown'
        team = p.team
        hits = set()
        first_seen = {}
        for gs in GameScore.query.filter_by(game_id=game.id, team_id=team.id).all():
            if 0 <= gs.score <= 13 and (game.start_date is None or gs.date >= game.start_date.date()):
                hits.add(gs.score)
                if gs.score not in first_seen or gs.date < first_seen[gs.score]:
                    first_seen[gs.score] = gs.date
        new = {n for n, d in first_seen.items() if latest_date is not None and d == latest_date}
        rows.append({
            'player_id': p.id, 'name': name, 'team_abbrev': team.name,
            'team': ABBREV_TO_FULL.get(team.name, team.name),
            'gp': team.games_played(game.id), 'hits': hits, 'count': len(hits),
            'new': new, 'missing': [n for n in range(14) if n not in hits],
        })
    rows.sort(key=lambda r: (-r['count'], r['gp'], r['name'].lower()))
    # Rank with ties: same numbers and same games played share a rank ("T-2").
    prev, rank = None, 0
    for i, r in enumerate(rows):
        key = (r['count'], r['gp'])
        if key != prev:
            rank = i + 1
            prev = key
        r['rank'] = rank
    for r in rows:
        r['tied'] = sum(1 for x in rows if x['rank'] == r['rank']) > 1
    return rows, latest_date


@app.route('/game/<string:game_token>/scorecard')
def view_scorecard(game_token):
    game = Game.query.filter_by(token=game_token).first_or_404()
    rows, latest_date = build_standings(game)
    winner = None
    if game.status == 'completed' and game.winner_player_id:
        wp = Player.query.get(game.winner_player_id)
        if wp:
            notes = {}
            try:
                notes = json.loads(game.tiebreaker_notes or '{}')
            except ValueError:
                pass
            winner = {
                'name': wp.user.name if wp.user else (wp.non_registered_player.name if wp.non_registered_player else 'Unknown'),
                'team': ABBREV_TO_FULL.get(wp.team.name, wp.team.name),
                'end_date': game.end_date, 'games': notes.get('games_played'),
                'day': (game.end_date.date() - game.start_date.date()).days + 1 if game.end_date and game.start_date else None,
            }
    today = datetime.now().date()
    started = game.start_date.date() <= today if game.start_date else True
    # Day count runs to the latest scored day (not today), so it stops when the season or pool does.
    day_number = None
    if started and game.start_date and game.status == 'active':
        through = min(today, latest_date) if latest_date else today
        day_number = (through - game.start_date.date()).days + 1
    any_new = any(r['new'] for r in rows)
    is_owner = is_pool_owner(game)
    headline = f"{winner['name']} won with the {winner['team']}." if winner else standings_headline(game, rows)
    return render_template('scorecard.html', game=game, rows=rows, latest_date=latest_date, winner=winner,
                           started=started, day_number=day_number, any_new=any_new, headline=headline,
                           just_created=bool(request.args.get('created')) and is_owner,
                           is_owner=is_owner, show_ads=bool(os.getenv('ADS_ENABLED')),
                           alerts_on=mail_configured(), alert_status=request.args.get('alert'))


OG_FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'fonts')


def render_standings_card(title, subtitle, rows, footer='pooldraft.co'):
    """1200x630 PNG for link previews (iMessage, Slack, WhatsApp...). rows: dicts with name, team, hits, new, count."""
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1200, 630
    ink, green, mint, newc, empty, muted = (11, 27, 43), (11, 125, 62), (61, 220, 132), (166, 232, 92), (30, 57, 84), (169, 189, 209)
    img = Image.new('RGB', (W, H), ink)
    d = ImageDraw.Draw(img)
    bold = lambda size: ImageFont.truetype(os.path.join(OG_FONT_DIR, 'Inter-ExtraBold.otf'), size)
    med = lambda size: ImageFont.truetype(os.path.join(OG_FONT_DIR, 'Inter-Medium.otf'), size)

    def fit(text, font, width):
        while d.textlength(text, font=font) > width and len(text) > 1:
            text = text[:-2] + '…'
        return text
    d.text((60, 44), 'PoolDraft', font=bold(30), fill=mint)
    d.text((60, 92), fit(title, bold(58), 1080), font=bold(58), fill=(255, 255, 255))
    d.text((60, 166), fit(subtitle, med(28), 1080), font=med(28), fill=muted)
    y, cell, gap = 228, 36, 5
    grid_x = W - 60 - 14 * cell - 13 * gap - 90
    for r in rows[:5]:
        d.rounded_rectangle((44, y - 8, W - 44, y + 62), radius=16, fill=(19, 40, 61))
        d.text((64, y + 2), fit(r['name'], bold(26), grid_x - 90), font=bold(26), fill=(255, 255, 255))
        d.text((64, y + 33), fit(r['team'], med(19), grid_x - 90), font=med(19), fill=muted)
        for n in range(14):
            x = grid_x + n * (cell + gap)
            fill, tc = (empty, (127, 149, 171))
            if n in r['new']:
                fill, tc = newc, (16, 49, 10)
            elif n in r['hits']:
                fill, tc = green, (255, 255, 255)
            d.rounded_rectangle((x, y + 9, x + cell, y + 9 + cell), radius=7, fill=fill)
            t = str(n)
            d.text((x + (cell - d.textlength(t, font=bold(16))) / 2, y + 17), t, font=bold(16), fill=tc)
        cnt = f"{r['count']}/14"
        d.text((W - 64 - d.textlength(cnt, font=bold(28)), y + 12), cnt, font=bold(28), fill=(255, 255, 255))
        y += 78
    if not rows:
        d.text((60, 260), 'Standings fill in after the first final score.', font=med(30), fill=muted)
    d.text((60, H - 56), footer, font=med(22), fill=muted)
    buf = BytesIO()
    img.save(buf, 'PNG', optimize=True)
    return buf.getvalue()


@app.route('/game/<string:game_token>/preview.png')
def scorecard_preview_image(game_token):
    game = Game.query.filter_by(token=game_token).first_or_404()
    rows, latest_date = build_standings(game)
    sub = f"{len(rows)} player{'s' if len(rows) != 1 else ''}"
    if latest_date:
        sub += f" · Scores through {latest_date.strftime('%b %-d')}"
    elif game.start_date:
        sub += f" · Starts {game.start_date.strftime('%b %-d, %Y')}"
    png = render_standings_card(game.pool_name, sub, rows, footer='Live standings · pooldraft.co')
    return png, 200, {'Content-Type': 'image/png', 'Cache-Control': 'public, max-age=900'}


def standings_headline(game, rows):
    """One line for link previews: who's leading, in plain words."""
    if not rows or rows[0]['count'] == 0:
        return 'Live 13 run pool standings. Updated after every final.'
    lead = [r for r in rows if r['rank'] == 1]
    r = lead[0]
    if len(lead) > 1:
        return f"{len(lead)} players tied for the lead with {r['count']} of 14 numbers."
    need = ', '.join(str(n) for n in r['missing'])
    return f"{r['name']} ({r['team']}) leads with {r['count']} of 14" + (f", needs {need}." if need else ".")


@app.route('/game/<int:game_id>/add_player', methods=['POST'])
@login_required
def add_player(game_id):
    game = Game.query.get_or_404(game_id)
    if not is_pool_owner(game):
        return render_template('404.html'), 404
    team_id = request.form['team_id']
    player_name = request.form['player_name']

    if Player.query.filter_by(game_id=game_id, team_id=team_id).first():
        flash('That team is already taken. Please choose a different team.', 'error')
        return redirect(url_for('view_game', game_id=game_id))

    if not player_name.strip():
        flash('Please enter a name.', 'error')
        return redirect(url_for('view_game', game_id=game_id))
    # Players added by the organizer are always plain names. Matching an existing account by
    # name could attach a stranger who happens to share it.
    non_registered_player = NonRegisteredPlayer(name=player_name.strip(), team_id=team_id)
    db.session.add(non_registered_player)
    db.session.flush()
    player = Player(non_registered_player_id=non_registered_player.id, team_id=team_id, game_id=game.id)

    db.session.add(player)
    db.session.commit()

    return redirect(url_for('view_game', game_id=game.id))


@app.route('/start')
def start():
    """Every 'Start a pool' button: straight into the wizard (no account needed until the pool is built)."""
    if pending_pool() and not current_user.is_authenticated:
        return redirect(url_for('save_pool'))
    return redirect(url_for('create_game'))


@app.route('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.args.get('classic'):
        return render_template('home_classic.html')
    teams = load_team_stats()['teams']
    top = sorted(TEAM_NAMES, key=lambda t: -teams[t]['win_share_recent'])[:3]
    top_teams = [{'name': TEAM_NAMES[t], 'slug': team_slug(t), 'share': teams[t]['win_share_recent']} for t in top]
    today = datetime.now().date()
    days_to_opening = (OPENING_DAY - today).days
    return render_template('home.html', top_teams=top_teams, days_to_opening=days_to_opening,
                           all_teams=sorted((TEAM_NAMES[t], team_slug(t)) for t in TEAM_NAMES),
                           opening_day=OPENING_DAY, league=league_snapshot())


def league_snapshot():
    """Top of the live league pool for the homepage, from stored data only (never starts a backfill)."""
    try:
        season = db.session.query(db.func.max(LeagueScore.season)).scalar()
        if not season:
            return None
        rows = (db.session.query(LeagueScore.game_date, LeagueScore.team, LeagueScore.runs)
                .filter(LeagueScore.season == season).order_by(LeagueScore.game_date).all())
        finished, current = league_pools(rows)
        shown = current or (finished[-1] if finished else None)
        if not shown:
            return None
        board = league_board(shown, rows[-1][0])[:3]
        return {'season': season, 'through': rows[-1][0], 'pool_number': len(finished) + (1 if current else 0),
                'board': board, 'live': datetime.now().date().year == season and 3 <= datetime.now().month <= 10}
    except Exception as e:
        print(f"league_snapshot failed: {e}")
        return None


@app.route('/user_profile', methods=['GET', 'POST'])
@login_required
def user_profile():
    if request.method == 'POST':
        # Update basic profile information
        current_user.name = request.form['name']
        current_user.email = request.form['email']
        
        # Handle team selection
        team_id = request.form.get('team_id')
        if team_id and team_id != '0':
            team = Team.query.get(team_id)
            if team:
                current_user.team = team
            else:
                flash('Invalid team selected', 'error')
                return redirect(url_for('user_profile'))
        elif team_id == '0':
            current_user.team = None

        # Check if current password and new password are provided
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        if current_password and new_password:
            # Verify current password
            if bcrypt.check_password_hash(current_user.password, current_password):
                # Update password
                current_user.password = bcrypt.generate_password_hash(new_password).decode('utf-8')
                flash('Password updated successfully!', 'success')
            else:
                flash('Incorrect current password', 'error')
                return redirect(url_for('user_profile'))
        elif current_password or new_password:
            # User provided one but not both
            flash('Please provide both current and new password', 'error')
            return redirect(url_for('user_profile'))

        try:
            db.session.commit()
            flash('Profile updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('Failed to update profile. Please try again.', 'error')
            
        return redirect(url_for('user_profile'))

    # Get all teams for selection
    teams = Team.query.all()
    return render_template('profile.html', user=current_user, teams=teams)


def mail_configured():
    return bool(app.config.get('MAIL_USERNAME') and app.config.get('MAIL_PASSWORD'))


@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password_request():
    if request.method == 'GET':
        return redirect(url_for('forgot_password'))
    email = (request.form.get('email') or '').strip()
    if not mail_configured():
        flash("Password reset by email isn't available yet. If you signed up with Google, use Continue with Google.", 'error')
        return redirect(url_for('forgot_password'))
    user = User.query.filter(db.func.lower(User.email) == email.lower()).first() if email else None
    if not user:
        print(f"Password reset: no account for that email")
    if user:
        try:
            token = user.get_reset_token()
            msg = Message('Reset your PoolDraft password', recipients=[user.email])
            msg.body = ("To reset your password, open this link within an hour:\n"
                        f"{url_for('reset_password', token=token, _external=True)}\n\n"
                        "If you didn't ask for this, you can ignore this email.")
            mail.send(msg)
            print(f"Password reset email sent to user {user.id}")
        except Exception as e:
            print(f"Password reset email failed: {e}")
    flash('If an account exists for that email, a reset link is on its way.', 'success')
    return redirect(url_for('login'))


@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    user = User.verify_reset_token(token)
    if not user:
        flash('That reset link is invalid or has expired. Please request a new one.', 'error')
        return redirect(url_for('forgot_password'))
    if request.method == 'POST':
        new_password = request.form.get('new_password') or ''
        if new_password != (request.form.get('confirm_password') or ''):
            flash("The passwords don't match. Please try again.", 'error')
            return render_template('reset_password.html', token=token)
        if policy.test(new_password):
            flash('Password is not strong enough. Please choose a stronger password.', 'error')
            return render_template('reset_password.html', token=token)
        user.password = bcrypt.generate_password_hash(new_password).decode('utf-8')
        db.session.commit()
        flash('Your password has been reset. Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('reset_password.html', token=token)


@app.route('/auth/google')
def google_auth():
    # Check if required environment variables are set
    client_id = os.getenv('GOOGLE_CLIENT_ID')
    client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
    redirect_uri = os.getenv('GOOGLE_REDIRECT_URI')
    
    if not all([client_id, client_secret, redirect_uri]):
        flash('Google OAuth configuration is incomplete. Please check your environment variables.', 'error')
        return redirect(url_for('login'))
    
    try:
        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [redirect_uri]
                }
            },
            scopes=['openid', 'https://www.googleapis.com/auth/userinfo.email', 'https://www.googleapis.com/auth/userinfo.profile']
        )
        
        # Set the redirect URI explicitly
        flow.redirect_uri = redirect_uri
        
        authorization_url, state = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='true'
        )
        
        session['state'] = state
        print(f"Google OAuth redirect URI: {flow.redirect_uri}")
        print(f"Authorization URL: {authorization_url}")
        return redirect(authorization_url)
        
    except Exception as e:
        print(f"Error in Google OAuth: {e}")
        flash('Failed to initialize Google OAuth. Please try again.', 'error')
        return redirect(url_for('login'))


@app.route('/auth/google/callback')
def google_callback():
    try:
        print("=== Google OAuth Callback Started ===")
        
        # Check if required environment variables are set
        client_id = os.getenv('GOOGLE_CLIENT_ID')
        client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
        redirect_uri = os.getenv('GOOGLE_REDIRECT_URI')
        
        if not all([client_id, client_secret, redirect_uri]):
            print("Missing environment variables")
            flash('Google OAuth configuration is incomplete. Please check your environment variables.', 'error')
            return redirect(url_for('login'))
        
        print(f"Environment variables loaded successfully")
        
        flow = Flow.from_client_config(
            {
                "web": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [redirect_uri]
                }
            },
            scopes=['openid', 'https://www.googleapis.com/auth/userinfo.email', 'https://www.googleapis.com/auth/userinfo.profile']
        )
        
        # Set the redirect URI explicitly
        flow.redirect_uri = redirect_uri
        
        print(f"Callback redirect URI: {flow.redirect_uri}")
        print(f"Request URL: {request.url}")
        
        print("Fetching token from authorization response...")
        flow.fetch_token(authorization_response=request.url)
        print("Token fetched successfully")
        
        # Get user info from Google
        print("Verifying OAuth token...")
        id_info = id_token.verify_oauth2_token(
            flow.credentials.id_token, 
            requests.Request(), 
            client_id
        )
        print(f"Token verified. User info: {id_info}")
        
        email = id_info['email']
        name = id_info.get('name', email.split('@')[0])
        
        print(f"Processing user: {name} ({email})")
        
        # Check if user already exists
        print("Checking if user exists in database...")
        user = User.query.filter(db.func.lower(User.email) == email.lower()).first()
        
        if user:
            print(f"User exists: {user.name} (ID: {user.id})")
            # User exists, log them in
            login_user(user)
            ga_event('login', method='google')
            print("User logged in successfully")
            flash(f'Welcome, {user.name}!', 'success')
        else:
            print("User does not exist, creating new user...")
            # Create new user
            try:
                print("Creating User object...")
                user = User(
                    name=name,
                    email=email,
                    password=bcrypt.generate_password_hash(secrets.token_urlsafe(32)).decode('utf-8')
                )
                print(f"User object created: {user}")
                print(f"User attributes - name: {user.name}, email: {user.email}, password length: {len(user.password)}")
                
                print("Adding user to database session...")
                db.session.add(user)
                print("User added to session")
                
                print("Committing to database...")
                db.session.commit()
                print(f"User committed to database. New user ID: {user.id}")
                
                print("Logging in user...")
                login_user(user)
                ga_event('sign_up', method='google')
                print("New user logged in successfully")
                flash(f'Welcome, {user.name}!', 'success')
                
            except Exception as user_creation_error:
                print(f"Error creating user: {user_creation_error}")
                print(f"Error type: {type(user_creation_error).__name__}")
                import traceback
                print(f"User creation traceback: {traceback.format_exc()}")
                db.session.rollback()
                raise user_creation_error
        
        game = finalize_pending_pool(user)
        if game:
            return redirect(url_for('view_scorecard', game_token=game.token, created=1))
        if Player.query.filter_by(user_id=user.id).first():
            print("Returning user with games, redirecting to dashboard...")
            return redirect(url_for('dashboard'))
        else:
            print("New user or no games, redirecting to create game...")
            return redirect(url_for('create_game'))
        
    except Exception as e:
        print(f"=== Google OAuth callback error: {e} ===")
        print(f"Error type: {type(e).__name__}")
        import traceback
        print(f"Full traceback: {traceback.format_exc()}")
        flash('Google authentication failed. Please try again.', 'error')
        return redirect(url_for('login'))


@app.route('/game/<int:game_id>/delete_player/<int:player_id>', methods=['POST'])
@login_required
def delete_player(game_id, player_id):
    game = Game.query.get_or_404(game_id)
    if not is_pool_owner(game):
        return render_template('404.html'), 404
    player = Player.query.get_or_404(player_id)
    if player.game_id == game_id:
        TeamAlert.query.filter_by(player_id=player.id).delete()
        db.session.delete(player)
        db.session.commit()
    return redirect(url_for('view_game', game_id=game_id))

@app.route('/game/<int:game_id>/delete', methods=['POST'])
@login_required
def delete_game(game_id):
    game = Game.query.get_or_404(game_id)
    if not is_pool_owner(game):
        return render_template('404.html'), 404

    TeamAlert.query.filter_by(game_id=game.id).delete()
    game.winner_player_id = None
    db.session.flush()
    # Delete all players associated with the game
    Player.query.filter_by(game_id=game.id).delete()
    GameScore.query.filter_by(game_id=game.id).delete()

    # Delete all TeamGameRunTotal instances associated with the game
    TeamGameRunTotal.query.filter_by(game_id=game.id).delete()

    db.session.delete(game)
    db.session.commit()
    return redirect(url_for('dashboard'))


import hmac


# ---- Team alerts: players follow their team and get one email per new number ----

ALERT_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
MAX_ALERTS_PER_POOL = 200


def site_link(endpoint, **values):
    """Absolute https link on the canonical host (emails go out from cron calls on any host)."""
    from flask import has_request_context
    if has_request_context():
        return f"https://{CANONICAL_HOST}{url_for(endpoint, **values)}"
    with app.test_request_context():  # background jobs have no request to build links from
        return f"https://{CANONICAL_HOST}{url_for(endpoint, **values)}"


def team_hits(game, team_id):
    """Numbers 0-13 the team has hit in this pool (same rule as the standings page)."""
    start = game.start_date.date() if isinstance(game.start_date, datetime) else game.start_date
    return {gs.score for gs in GameScore.query.filter_by(game_id=game.id, team_id=team_id).all()
            if 0 <= gs.score <= 13 and (start is None or gs.date >= start)}


def _numbers(text_value):
    return {int(x) for x in (text_value or '').split(',') if x.strip().isdigit()}


def _alert_player_name(alert):
    p = Player.query.get(alert.player_id)
    if p and p.user:
        return p.user.name
    if p and p.non_registered_player:
        return p.non_registered_player.name
    return 'Your'


def _send_alert_email(alert, subject, lines):
    stop = site_link('stop_alert', token=alert.token)
    msg = Message(subject, recipients=[alert.email],
                  extra_headers={'List-Unsubscribe': f'<{stop}>', 'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click'})
    msg.body = '\n'.join(lines + ['', '--', 'You asked PoolDraft for these alerts. Stop them: ' + stop])
    mail.send(msg)


def send_team_alerts():
    """Email every confirmed follower about numbers their team hit since the last email, and once when the pool
    ends. Safe to run every cron tick: an alert only records numbers after its email actually sends."""
    if not mail_configured():
        return 0
    sent = 0
    alerts = TeamAlert.query.filter_by(confirmed=True, active=True, done=False).all()
    for alert in alerts:
        game = Game.query.get(alert.game_id)
        team = Team.query.get(alert.team_id)
        if not game or not team:
            continue
        team_name = ABBREV_TO_FULL.get(team.name, team.name)
        standings = site_link('view_scorecard', game_token=game.token)
        hits = team_hits(game, alert.team_id)
        new = sorted(hits - _numbers(alert.notified))
        try:
            if new:
                missing = [n for n in range(14) if n not in hits]
                nums = ', '.join(str(n) for n in new)
                if not missing:
                    subject = f"{team_name} hit all 14 numbers!"
                else:
                    subject = f"{team_name} hit {nums} · {len(hits)} of 14"
                lines = [f"{team_name} just hit {nums} in {game.pool_name}.",
                         f"That's {len(hits)} of 14 numbers." + (f" Still needs: {', '.join(map(str, missing))}." if missing else ''),
                         '', f"See the standings: {standings}"]
                _send_alert_email(alert, subject, lines)
                alert.notified = ','.join(str(n) for n in sorted(hits))
                sent += 1
            if game.status == 'completed':
                winner = Player.query.get(game.winner_player_id) if game.winner_player_id else None
                wname = (winner.user.name if winner and winner.user else
                         winner.non_registered_player.name if winner and winner.non_registered_player else None)
                wteam = ABBREV_TO_FULL.get(Team.query.get(game.winner_team_id).name, '') if game.winner_team_id else ''
                if game.winner_team_id != alert.team_id:
                    line = f"{game.pool_name} is over: {wname or 'the winner'} won with the {wteam}." if wteam else f"{game.pool_name} is over."
                    _send_alert_email(alert, f"{game.pool_name} is over", [line, '', f"Final standings: {standings}",
                                      '', 'Start the next one free: ' + site_link('start')])
                    sent += 1
                alert.done = True
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            print(f"Team alert {alert.id} failed: {e}")
    return sent


@app.route('/game/<string:game_token>/alerts', methods=['POST'])
def subscribe_alert(game_token):
    game = Game.query.filter_by(token=game_token).first_or_404()
    back = lambda status: redirect(url_for('view_scorecard', game_token=game.token, alert=status) + '#alerts')
    if request.form.get('website'):  # honeypot: people never see this field
        return back('sent')
    email = (request.form.get('email') or '').strip()[:254]
    try:
        player = Player.query.get(int(request.form.get('player_id') or 0))
    except ValueError:
        player = None
    if not player or player.game_id != game.id or not ALERT_EMAIL_RE.match(email):
        return back('invalid')
    if not mail_configured():
        return back('unavailable')
    alert = TeamAlert.query.filter(TeamAlert.player_id == player.id,
                                   db.func.lower(TeamAlert.email) == email.lower()).first()
    if alert and alert.confirmed and alert.active:
        return back('exists')
    if not alert:
        if TeamAlert.query.filter_by(game_id=game.id).count() >= MAX_ALERTS_PER_POOL:
            return back('full')
        alert = TeamAlert(game_id=game.id, player_id=player.id, team_id=player.team_id, email=email,
                          token=secrets.token_urlsafe(24))
        db.session.add(alert)
    alert.active = True
    db.session.commit()
    team_name = ABBREV_TO_FULL.get(player.team.name, player.team.name)
    try:
        msg = Message(f"Confirm alerts for the {team_name}", recipients=[email])
        msg.body = (f"Someone (hopefully you) asked for email alerts about the {team_name} in {game.pool_name} on PoolDraft.\n\n"
                    f"Confirm here: {site_link('confirm_alert', token=alert.token)}\n\n"
                    "You'll get one email each time your team hits a new number, and one when the pool ends. "
                    "If you didn't ask for this, ignore this email and nothing will be sent.")
        mail.send(msg)
    except Exception as e:
        print(f"Alert confirmation email failed: {e}")
        return back('unavailable')
    return back('sent')


@app.route('/alerts/confirm/<token>')
def confirm_alert(token):
    alert = TeamAlert.query.filter_by(token=token).first_or_404()
    game = Game.query.get_or_404(alert.game_id)
    if not alert.confirmed:
        alert.confirmed = True
        alert.notified = ','.join(str(n) for n in sorted(team_hits(game, alert.team_id)))  # only news from now on
    alert.active = True
    db.session.commit()
    team = Team.query.get(alert.team_id)
    return render_template('alert_status.html', game=game, team_name=ABBREV_TO_FULL.get(team.name, team.name),
                           state='confirmed', token=token)


@app.route('/alerts/stop/<token>', methods=['GET', 'POST'])
def stop_alert(token):
    alert = TeamAlert.query.filter_by(token=token).first_or_404()
    game = Game.query.get_or_404(alert.game_id)
    team = Team.query.get(alert.team_id)
    state = 'ask'
    if request.method == 'POST':  # the button below, or a mail app's one-click unsubscribe
        alert.active = False
        db.session.commit()
        state = 'stopped'
    return render_template('alert_status.html', game=game, team_name=ABBREV_TO_FULL.get(team.name, team.name),
                           state=state, token=token)


# ---- G1 reminder list: "Email me before Opening Day" (ROADMAP §13.2) ----

def reminder_window(today=None):
    """The signup form shows from ~6 months before Opening Day until Opening Day (update OPENING_DAY each winter)."""
    today = today or datetime.now().date()
    return OPENING_DAY - timedelta(days=180) <= today < OPENING_DAY


@app.context_processor
def inject_reminder():
    return {'reminder_on': reminder_window() and mail_configured(),
            'opening_day_label': OPENING_DAY.strftime('%B %-d'),
            'reminder_status': request.args.get('remind', '') if request else ''}


def _safe_next(path):
    """Only relative paths on this site (no //host or scheme), so the form can't be used as an open redirect."""
    path = (path or '/').split('#')[0]
    return path if path.startswith('/') and not path.startswith('//') and '\\' not in path else '/'


@app.route('/remind-me', methods=['POST'])
def reminder_signup():
    nxt = _safe_next(request.form.get('next'))
    back = lambda status: redirect(nxt + ('&' if '?' in nxt else '?') + 'remind=' + status + '#remind')
    if request.form.get('website'):  # honeypot
        return back('sent')
    email = (request.form.get('email') or '').strip().lower()[:254]
    if not ALERT_EMAIL_RE.match(email):
        return back('invalid')
    if not mail_configured():
        return back('unavailable')
    row = ReminderSignup.query.filter_by(email=email).first()
    if row and row.confirmed and row.active:
        return back('exists')
    if not row:
        row = ReminderSignup(email=email, token=secrets.token_urlsafe(24), source=nxt.split('?')[0][:60])
        db.session.add(row)
    row.active = True
    db.session.commit()
    try:
        msg = Message("Confirm your Opening Day reminder", recipients=[email])
        msg.body = ("Someone (hopefully you) asked PoolDraft for a reminder before MLB Opening Day "
                    f"({OPENING_DAY.strftime('%B %-d, %Y')}) to set up a 13 run pool.\n\n"
                    f"Confirm here: {site_link('confirm_reminder', token=row.token)}\n\n"
                    "You'll get at most three emails: about 5 weeks before Opening Day, the week before, and one "
                    "shortly after. If you didn't ask for this, ignore this email and nothing will be sent.")
        mail.send(msg)
    except Exception as e:
        print(f"Reminder confirmation email failed: {e}")
        return back('unavailable')
    return back('sent')


@app.route('/remind-me/confirm/<token>')
def confirm_reminder(token):
    row = ReminderSignup.query.filter_by(token=token).first_or_404()
    row.confirmed, row.active = True, True
    db.session.commit()
    return render_template('reminder_status.html', state='confirmed', token=token, opening_day=OPENING_DAY)


@app.route('/remind-me/stop/<token>', methods=['GET', 'POST'])
def stop_reminder(token):
    row = ReminderSignup.query.filter_by(token=token).first_or_404()
    state = 'ask'
    if request.method == 'POST':  # the button, or a mail app's one-click unsubscribe
        row.active = False
        db.session.commit()
        state = 'stopped'
    return render_template('reminder_status.html', state=state, token=token, opening_day=OPENING_DAY)


# Campaign copy (ROADMAP §13.2 G1). Alex approves wording before each send; edit here.
REMINDER_CAMPAIGNS = {
    'feb20': {
        'label': 'Feb 20: 5 weeks out',
        'subject': 'Opening Day is 5 weeks away: set up your 13 run pool',
        'lines': ["MLB Opening Day is {opening}. If your group is doing a 13 run pool this year, now's a good time "
                  "to set it up and send the link around.",
                  "",
                  "On PoolDraft it's free for up to 30 players, nobody else needs an account, and every final score "
                  "gets marked for you.",
                  "",
                  "Start your pool: {start}"]},
    'mar18': {
        'label': 'Mar 18: one week out',
        'subject': 'One week to Opening Day',
        'lines': ["Opening Day is {opening}, one week from today. Set up your 13 run pool now, share one link, "
                  "and the cards fill themselves in from the first pitch.",
                  "",
                  "Start your pool: {start}"]},
    'apr8': {
        'label': 'Apr 8: not too late',
        'subject': "It's not too late to start a 13 run pool",
        'lines': ["The season's underway, but a 13 run pool can start any day. Pick today as the start date "
                  "(or any date since Opening Day, and PoolDraft fills in every final since then).",
                  "",
                  "Start your pool: {start}"]},
}


def reminder_recipients():
    """Confirmed, active signups, after adding every organizer who saved a pool (once; a stop is respected)."""
    owners = (db.session.query(User.email).join(Game, Game.owner_id == User.id)
              .filter(User.email.isnot(None)).distinct().all())
    known = {r.email for r in ReminderSignup.query.all()}
    for (email,) in owners:
        e = (email or '').strip().lower()
        if e and ALERT_EMAIL_RE.match(e) and e not in known:
            db.session.add(ReminderSignup(email=e, token=secrets.token_urlsafe(24), source='organizer',
                                          confirmed=True, active=True))
            known.add(e)
    db.session.commit()
    return ReminderSignup.query.filter_by(confirmed=True, active=True).all()


_reminder_job = {'running': None, 'sent': 0, 'failed': 0}


def send_reminder_campaign(key, delay=0.6):
    """Send one campaign to everyone who hasn't had it. Idempotent: each row records the campaign only after its
    email sends, so a re-run picks up where it stopped. delay keeps under Resend's free-tier rate limit."""
    c = REMINDER_CAMPAIGNS[key]
    sent = failed = 0
    for row in reminder_recipients():
        if key in row.sent.split(','):
            continue
        stop = site_link('stop_reminder', token=row.token)
        body = [ln.format(opening=OPENING_DAY.strftime('%B %-d'), start=site_link('create_game', utm_source='reminder',
                                                                                     utm_medium='email', utm_campaign=key))
                for ln in c['lines']]
        try:
            msg = Message(c['subject'], recipients=[row.email],
                          extra_headers={'List-Unsubscribe': f'<{stop}>', 'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click'})
            msg.body = '\n'.join(body + ['', '--', 'You asked PoolDraft for Opening Day reminders, or you organize a pool '
                                         'on PoolDraft. Stop these emails: ' + stop])
            mail.send(msg)
            row.sent = ','.join(x for x in row.sent.split(',') + [key] if x)
            db.session.commit()
            sent += 1
        except Exception as e:
            db.session.rollback()
            failed += 1
            print(f"Reminder {key} to row {row.id} failed: {e}")
        _reminder_job.update(sent=sent, failed=failed)
        if delay:
            time.sleep(delay)
    return sent, failed


@app.route('/admin/reminders', methods=['GET', 'POST'])
@login_required
def admin_reminders():
    """Admin-only: list size by source, and a button per campaign. Sending runs in a background thread."""
    if (current_user.email or '').lower() not in admin_emails():
        return render_template('404.html'), 404
    from markupsafe import escape
    note = ''
    if request.method == 'POST':
        key = request.form.get('campaign')
        if key not in REMINDER_CAMPAIGNS or request.form.get('confirm') != 'SEND':
            note = 'Not sent: type SEND to confirm.'
        elif not mail_configured():
            note = 'Not sent: email is not configured.'
        elif _reminder_job['running']:
            note = f"Already sending {_reminder_job['running']}."
        else:
            _reminder_job.update(running=key, sent=0, failed=0)

            def run():
                with app.app_context():
                    try:
                        send_reminder_campaign(key)
                    finally:
                        _reminder_job['running'] = None
            threading.Thread(target=run, daemon=True).start()
            note = f'Sending {key} in the background. Refresh to see progress.'
    rows = ReminderSignup.query.all()
    live = [r for r in rows if r.confirmed and r.active]
    by_source = {}
    for r in live:
        by_source[r.source or '?'] = by_source.get(r.source or '?', 0) + 1
    out = ['<!doctype html><meta name="robots" content="noindex"><meta name="viewport" content="width=device-width">',
           '<title>Reminders</title><body style="font-family:system-ui;max-width:640px;margin:24px auto;padding:0 16px">',
           '<h1>Opening Day reminders</h1>', f'<p><b>{escape(note)}</b></p>' if note else '',
           f'<p>Confirmed and active: <b>{len(live)}</b> · unconfirmed: {sum(1 for r in rows if not r.confirmed)} · '
           f'stopped: {sum(1 for r in rows if r.confirmed and not r.active)}</p>',
           '<p>Organizers who saved a pool are added automatically when a campaign sends.</p><ul>']
    out += [f'<li>{escape(k)}: {v}</li>' for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])]
    out.append('</ul>')
    if _reminder_job['running']:
        out.append(f"<p>Sending {_reminder_job['running']}: {_reminder_job['sent']} sent, {_reminder_job['failed']} failed.</p>")
    for key, c in REMINDER_CAMPAIGNS.items():
        done = sum(1 for r in live if key in r.sent.split(','))
        out.append(f'<h2>{escape(c["label"])}</h2><p><i>{escape(c["subject"])}</i> · sent to {done}</p>'
                   f'<form method="post"><input type="hidden" name="campaign" value="{key}">'
                   f'<input name="confirm" placeholder="Type SEND" autocomplete="off"> <button>Send to everyone not yet sent</button></form>')
    return ''.join(out)


@app.route('/cron/update-scores', methods=['GET', 'POST'])
def cron_update_scores():
    """
    Production endpoint for triggering the full score update pipeline.
    Protected by CRON_SECRET. Call from Render Cron, cron-job.org, GitHub Actions, etc.

    Auth: pass the secret as either:
      - Authorization: Bearer <secret>   (header)
      - ?secret=<secret>                 (query param, for simple cron services)
    """
    cron_secret = os.getenv('CRON_SECRET')
    if not cron_secret:
        return {'status': 'error', 'message': 'CRON_SECRET not configured on server'}, 500

    auth_header = request.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        provided_secret = auth_header[7:]
    else:
        provided_secret = request.args.get('secret', '')

    if not provided_secret or not hmac.compare_digest(provided_secret, cron_secret):
        return {'status': 'error', 'message': 'Unauthorized'}, 401

    try:
        results = run_score_update_pipeline()
        try:
            results['league_rows_added'] = update_league_scores()
            if results['league_rows_added'] and os.getenv('RENDER_GIT_COMMIT'):
                indexnow_tracker_daily()
        except Exception as e:
            results['league_error'] = str(e)
        return {'status': 'success', **results}
    except Exception as e:
        return {'status': 'error', 'message': str(e)}, 500


def display_score(score):
    if score is None:
        return "N/A"
    else:
        return str(score)

app.jinja_env.filters['display_score'] = display_score

## UPDATE PLAYER SCORE SECTION
# This function should be called after fetching and processing MLB game scores.

def update_player_scores():
    print("Updating player scores")
    
    try:
        # Get all players
        players = Player.query.all()

        # Loop through each player
        for player in players:
            try:
                # Print the player's score before the update
                print(f"Before update: Player {player.id}: score = {player.score}")
                
                # Get the player's team and game
                team = player.team
                game = player.game

                # Get all unique final scores of the player's team since the start of the game
                gamescores = GameScore.query.filter(
                    GameScore.team_id == team.id, 
                    GameScore.game_id == game.id, 
                    GameScore.date >= game.start_date
                ).all()
                unique_scores = set(gamescore.score for gamescore in gamescores if 0 <= gamescore.score <= 13)

                # Calculate the player's score
                new_score = len(unique_scores)

                # If the player is a registered user, update the score in the Player model
                if player.user_id is not None:
                    player.score = new_score
                # If the player is a non-registered user, update the score in the NonRegisteredPlayer model
                elif player.non_registered_player_id is not None:
                    non_registered_player = NonRegisteredPlayer.query.get(player.non_registered_player_id)
                    if non_registered_player:
                        non_registered_player.score = new_score

                # Print the player's score after the update
                print(f"After update: Player {player.id}: score = {new_score}")

            except Exception as e:
                print(f"Error updating player {player.id}: {e}")
                continue

        # Commit all changes at once
        db.session.commit()
        print("Successfully committed all player score changes to database.")
        
    except Exception as e:
        print(f"Failed to update player scores: {e}")
        db.session.rollback()


def update_scorecard():
    print("Updating scorecard")

    # Get all games
    games = Game.query.all()

    # Loop through each game
    for game in games:
        try:
            # Get existing GameScore records for this game that haven't been processed yet
            # We'll process all GameScores that don't have corresponding TeamGameRunTotal records
            existing_gamescores = GameScore.query.filter_by(game_id=game.id).all()
            
            if existing_gamescores:
                print(f"Processing {len(existing_gamescores)} existing GameScores for game {game.id}")

                # Loop through each existing score
                for gamescore in existing_gamescores:
                    if not 0 <= gamescore.score <= 13:
                        continue  # only 0-13 count in a 13-run pool

                    # Check if the score is not already in the game's run_totals
                    existing_score = TeamGameRunTotal.query.filter_by(
                        team_id=gamescore.team_id, 
                        game_id=game.id, 
                        run_total=gamescore.score
                    ).first()
                    
                    if existing_score is None:
                        # Create new TeamGameRunTotal record
                        team_game_run_total = TeamGameRunTotal(
                            team_id=gamescore.team_id, 
                            game_id=game.id, 
                            run_total=gamescore.score
                        )
                        print(f"Adding new run total {gamescore.score} for team_id {gamescore.team_id} in game {game.id}")
                        db.session.add(team_game_run_total)
                    else:
                        print(f"Run total {gamescore.score} for team_id {gamescore.team_id} in game {game.id} already exists")
            else:
                print(f"No GameScores found for game {game.id}")

        except Exception as e:
            print(f"Error processing game {game.id}: {e}")
            continue

    # Commit all changes at once
    try:
        db.session.commit()
        print("Successfully committed changes to database for updating scorecard.")
    except Exception as e:
        print(f"Failed to update scorecard changes to database: {e}")
        db.session.rollback()


def validate_gamescore_data(team_id, game_id, score, date):
    
    # Check if team_id is not None and is an integer

    if not isinstance(team_id, int):
        return False, "Invalid team_id"

    # Check if game_id is not None and is an integer

    if not isinstance(game_id, int):
        return False, "Invalid game_id"

    # Check if score is not None and is an integer

    if not isinstance(score, int):
        return False, "Invalid score"

    # Check if date is not None and is a datetime.date instance

    if not isinstance(date, datetime):
        return False, "Invalid date"

    return True, "Valid data"


import statsapi
import schedule
import time
from datetime import datetime, timedelta


FINAL_STATUSES = {'Final', 'Game Over', 'Completed Early'}


def get_final_scores(date, game_id, mlb_schedule=None):
    """Store each team's run total for every FINISHED MLB game on `date` (MM/DD/YYYY).

    Only final games count: a 13-run pool scores final run totals, so an in-progress
    score must never be stored. Pass `mlb_schedule` to skip the API call (used in tests).
    """
    game = Game.query.get(game_id) if game_id is not None else None
    if not game:
        print(f"get_final_scores: pool {game_id} not found")
        return []

    if mlb_schedule is None:
        try:
            mlb_schedule = statsapi.schedule(date=date, sportId=1)
        except Exception as e:
            print(f"Error fetching MLB schedule for {date}: {e}")
            return []

    date_obj = datetime.strptime(date, '%m/%d/%Y')
    teams_by_abbrev = {t.name: t for t in Team.query.all()}
    scores = []

    for mlb_game in mlb_schedule or []:
        try:
            if mlb_game.get('status') not in FINAL_STATUSES:
                continue  # scheduled, in progress, postponed or suspended

            if mlb_game.get('game_type', 'R') != 'R':
                continue  # spring training, exhibitions and postseason don't count; pools are regular season only
            if game.start_date is not None:
                if mlb_game.get('game_date'):
                    # MLB's official (local) game date. The UTC start time can roll past midnight
                    # for a night game, which would wrongly count a game played the day before the pool started.
                    if datetime.strptime(mlb_game['game_date'], '%Y-%m-%d').date() < game.start_date.date():
                        continue
                else:
                    game_datetime = datetime.strptime(mlb_game['game_datetime'], '%Y-%m-%dT%H:%M:%SZ')
                    if game_datetime <= game.start_date:
                        continue  # played before this pool started

            api_game_id = mlb_game['game_id']
            for side in ('away', 'home'):
                abbrev = TEAM_NAME_MAPPING.get(mlb_game[f'{side}_name'])
                team = teams_by_abbrev.get(abbrev)
                if team is None:
                    print(f"Unknown team name from MLB: {mlb_game[f'{side}_name']!r}")
                    continue
                runs = int(mlb_game[f'{side}_score'])
                exists = GameScore.query.filter_by(
                    team_id=team.id, game_id=game_id, api_game_id=api_game_id
                ).first()
                if exists:
                    continue
                gamescore = GameScore(team_id=team.id, game_id=game_id, api_game_id=api_game_id,
                                      score=runs, date=date_obj, final=True)
                db.session.add(gamescore)
                scores.append(gamescore)
        except Exception as e:
            print(f"Error processing MLB game {mlb_game.get('game_id')}: {e}")
            continue

    if scores:
        try:
            db.session.commit()
        except Exception as e:
            print(f"Failed to commit scores: {e}")
            db.session.rollback()
            return []
    return scores

import threading

# Create a lock object
job_lock = threading.Lock()

def evaluate_game_winner(game_id: int) -> dict | None:
    """
    Evaluate the winner of a game based on run totals and tiebreaker rules.
    
    Args:
        game_id: The ID of the game to evaluate
        
    Returns:
        dict with winner information or None if no winner yet
    """
    # Load Game and ensure status == "active"
    game = Game.query.get(game_id)
    if not game or game.status != "active":
        return None
    
    # Get all teams participating in this game
    players = Player.query.filter_by(game_id=game_id).all()
    if not players:
        return None
    
    # Get unique teams from players
    teams = list(set([player.team_id for player in players]))
    
    # Track teams that have completed all 0-13 runs
    completed_teams = []
    
    for team_id in teams:
        # Get run totals achieved by this team in this game
        run_totals = db.session.query(TeamGameRunTotal.run_total).filter(
            TeamGameRunTotal.team_id == team_id,
            TeamGameRunTotal.game_id == game_id
        ).all()
        
        # Convert to set of run totals
        achieved_runs = set([rt.run_total for rt in run_totals])
        
        # Check if team has all runs from 0 to 13
        if achieved_runs.issuperset(set(range(14))):  # 0 to 13 inclusive
            completed_teams.append(team_id)
    
    # If no team has completed all runs, return None
    if not completed_teams:
        return None
    
    # Build candidate list of teams that have all 0-13
    candidates = []
    
    for team_id in completed_teams:
        # Get first achieved date for each run (0-13)
        first_achieved_dates = {}
        
        for run in range(14):
            # Find earliest GameScore date for this run
            earliest_score = db.session.query(GameScore.date).filter(
                GameScore.team_id == team_id,
                GameScore.game_id == game_id,
                GameScore.score == run
            ).order_by(GameScore.date.asc()).first()
            
            if earliest_score:
                first_achieved_dates[run] = earliest_score.date
        
        # Get games played count
        team = Team.query.get(team_id)
        games_played = team.games_played(game_id) if team else 0
        
        # Determine winner_date (latest of first_achieved_date[0-13])
        winner_date = max(first_achieved_dates.values()) if first_achieved_dates else None
        
        if winner_date:
            candidates.append({
                'team_id': team_id,
                'winner_date': winner_date,
                'games_played': games_played,
                'first_achieved_dates': first_achieved_dates
            })
    
    if not candidates:
        return None
    
    # Sort candidates by winner_date (earliest first)
    candidates.sort(key=lambda x: x['winner_date'])
    
    # Get teams with earliest winner_date
    earliest_date = candidates[0]['winner_date']
    earliest_candidates = [c for c in candidates if c['winner_date'] == earliest_date]
    
    if len(earliest_candidates) == 1:
        winner = earliest_candidates[0]
    else:
        # Multiple teams with same winner_date, compare games_played
        earliest_candidates.sort(key=lambda x: x['games_played'])
        fewest_games = earliest_candidates[0]['games_played']
        fewest_games_candidates = [c for c in earliest_candidates if c['games_played'] == fewest_games]
        
        if len(fewest_games_candidates) == 1:
            winner = fewest_games_candidates[0]
        else:
            # Still multiple teams, compare first_achieved_dates from 13 down to 0
            winner = fewest_games_candidates[0]  # Default to first one
            
            for run in range(13, -1, -1):  # 13 down to 0
                run_dates = [c['first_achieved_dates'].get(run) for c in fewest_games_candidates]
                run_dates = [d for d in run_dates if d is not None]
                
                if run_dates:
                    earliest_run_date = min(run_dates)
                    earliest_run_candidates = [c for c in fewest_games_candidates 
                                            if c['first_achieved_dates'].get(run) == earliest_run_date]
                    
                    if len(earliest_run_candidates) == 1:
                        winner = earliest_run_candidates[0]
                        break
                    elif len(earliest_run_candidates) < len(fewest_games_candidates):
                        fewest_games_candidates = earliest_run_candidates
    
    # Find the player with the winning team
    winner_player = Player.query.filter_by(
        game_id=game_id, 
        team_id=winner['team_id']
    ).first()
    
    # Build tiebreaker notes
    tiebreaker_notes = {
        'winner_date': winner['winner_date'].isoformat() if winner['winner_date'] else None,
        'games_played': winner['games_played'],
        'total_candidates': len(candidates),
        'earliest_date_candidates': len([c for c in candidates if c['winner_date'] == earliest_date]),
        'fewest_games_candidates': len([c for c in candidates if c['games_played'] == winner['games_played']])
    }
    
    return {
        "winner_team_id": winner['team_id'],
        "winner_player_id": winner_player.id if winner_player else None,
        "end_date": winner['winner_date'],
        "tiebreaker_notes": tiebreaker_notes
    }

def run_score_update_pipeline(max_backfill_days=30):
    """
    Full score update pipeline for all active games.
    Fetches MLB scores, updates scorecards, player scores, and evaluates winners.
    Automatically backfills any missed dates (up to max_backfill_days).
    Idempotent: safe to call multiple times for the same date range.
    """
    results = {
        'games_processed': 0,
        'dates_checked': 0,
        'scores_added': 0,
        'games_completed': 0,
        'errors': [],
        'timestamp': datetime.now().isoformat()
    }

    yesterday = (datetime.now() - timedelta(days=1)).date()
    today = datetime.now().date()  # finished games from today count as soon as they're final

    active_games = Game.query.filter_by(status="active").all()

    if not active_games:
        results['message'] = 'No active games to process'
        return results

    for game in active_games:
        try:
            game_start = game.start_date.date() if isinstance(game.start_date, datetime) else game.start_date

            if game_start > today:
                continue

            latest_score_date = db.session.query(
                db.func.max(GameScore.date)
            ).filter(
                GameScore.game_id == game.id
            ).scalar()

            if latest_score_date:
                # Recheck the last scored day: later games that day may have finished since.
                backfill_start = latest_score_date.date() if isinstance(latest_score_date, datetime) else latest_score_date
            else:
                backfill_start = game_start

            earliest_allowed = yesterday - timedelta(days=max_backfill_days)
            if backfill_start < earliest_allowed:
                backfill_start = earliest_allowed

            current_date = backfill_start
            while current_date <= today:
                date_str = current_date.strftime('%m/%d/%Y')
                try:
                    scores = get_final_scores(date_str, game.id)
                    results['dates_checked'] += 1
                    if scores:
                        results['scores_added'] += len(scores)
                except Exception as e:
                    results['errors'].append(f"Game {game.id}, date {date_str}: {str(e)}")
                current_date += timedelta(days=1)

            results['games_processed'] += 1

        except Exception as e:
            results['errors'].append(f"Game {game.id}: {str(e)}")

    try:
        update_scorecard()
        update_player_scores()
    except Exception as e:
        results['errors'].append(f"Scorecard/player update: {str(e)}")

    active_games = Game.query.filter_by(status="active").all()
    completed_count = 0

    for game in active_games:
        try:
            result = evaluate_game_winner(game.id)
            if result:
                print(f"Game {game.id} ({game.pool_name}) completed! Winner: Team {result['winner_team_id']}")
                game.status = "completed"
                game.end_date = result["end_date"]
                game.winner_team_id = result["winner_team_id"]
                game.winner_player_id = result["winner_player_id"]
                game.tiebreaker_notes = json.dumps(result["tiebreaker_notes"])
                completed_count += 1
        except Exception as e:
            results['errors'].append(f"Winner eval game {game.id}: {str(e)}")

    if completed_count > 0:
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            results['errors'].append(f"Failed to commit completions: {str(e)}")

    results['games_completed'] = completed_count
    try:
        results['alerts_sent'] = send_team_alerts()
    except Exception as e:
        db.session.rollback()
        results['errors'].append(f"Team alerts: {str(e)}")
    return results


def job():
    global job_lock

    if job_lock.locked():
        print("Job is already running.")
        return

    job_lock.acquire()

    try:
        print(f"Running scheduled job at {datetime.now()}")
        with app.app_context():
            results = run_score_update_pipeline()
            print(f"Pipeline complete: {results['games_processed']} games processed, "
                  f"{results['scores_added']} scores added, "
                  f"{results['games_completed']} games completed")
            if results.get('errors'):
                for error in results['errors']:
                    print(f"Pipeline error: {error}")
    except Exception as e:
        print(f"Job failed: {e}")
    finally:
        job_lock.release()

def start_scheduler():
    # Check if the job is already scheduled
    if not schedule.get_jobs():
        # Schedule the job to run every day at a specific time (e.g., 8:00 AM)
        schedule.every().day.at("21:09:10").do(job)

    # Keep the script running and execute the scheduled job
    while True:
        schedule.run_pending()
        time.sleep(1)


if __name__ == '__main__':
    # Only run scheduler and debug mode in development
    if os.getenv('FLASK_ENV') == 'development':
        # Start the scheduler in a separate thread
        scheduler_thread = threading.Thread(target=start_scheduler)
        scheduler_thread.start()
        
        # Start the Flask application on port 5001 (5000 is used by macOS AirPlay)
        app.run(debug=True, port=5001)
    else:
        # Production mode
        app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
