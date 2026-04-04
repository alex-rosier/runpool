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

def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')
    app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URI')

    db.init_app(app)

    # Flask-Mail configuration
    app.config['MAIL_SERVER'] = 'smtp.gmail.com'
    app.config['MAIL_PORT'] = 587
    app.config['MAIL_USE_TLS'] = True
    app.config['MAIL_USERNAME'] = 'your_email@gmail.com'
    app.config['MAIL_PASSWORD'] = 'your_email_password'
    mail.init_app(app)

    # Secure session configuration
    app.config['SESSION_COOKIE_SECURE'] = True
    app.config['SESSION_COOKIE_HTTPONLY'] = True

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

@app.route('/')
def index():
    return redirect(url_for('home'))

@app.errorhandler(404)
def not_found_error(error):
    return render_template('404.html'), 404


@app.route('/dashboard')
@login_required
def dashboard():
    from datetime import datetime
    now = datetime.now()
    
    # Get user's games with enhanced information
    try:
        user_players = current_user.players if hasattr(current_user, 'players') else []
        
        # Enhance player data with game status and winner information
        enhanced_games = []
        for player in user_players:
            game = player.game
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
                    'unique_runs': player.score if player.score is not None else 0,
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
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(60), nullable=False)
    scores = db.relationship('Score', backref='user', lazy=True)
    team_id = Column(Integer, ForeignKey('team.id'))  # Add ForeignKey here
    team = relationship("Team", back_populates="users")  # Define the relationship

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
    pool_name = db.Column(db.String(100), nullable=False)  # Add pool_name field
    start_date = db.Column(db.DateTime, nullable=False)  # Change this line
    status = db.Column(db.String(20), nullable=False, default="active")
    end_date = db.Column(db.DateTime, nullable=True)
    winner_player_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=True)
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



@app.before_request
def create_tables():
    db.create_all()
    if not Team.query.first():
        teams = ['ARI', 'ATL', 'BAL', 'BOS', 'CHC', 'CWS', 'CIN', 'CLE', 'COL', 'DET', 'HOU', 'KC', 'LAA', 'LAD', 'MIA', 'MIL', 'MIN', 'NYM', 'NYY', 'OAK', 'PHI', 'PIT', 'SD', 'SF', 'SEA', 'STL', 'TB', 'TEX', 'TOR', 'WAS']
        for name in teams:
            db.session.add(Team(name=name))

    # Ensure all possible run totals exist
    for i in range(0, 13):
        if not RunTotal.query.get(i):
            db.session.add(RunTotal(value=i))

    db.session.commit()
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
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        team_id = request.form['team_id']

        # Check if password and confirm password match
        if password != confirm_password:
            flash('Passwords do not match', 'error')
            return render_template('register_email.html')

        # Check if password meets the policy
        if policy.test(password):
            flash('Password is not strong enough. Please choose a stronger password.', 'error')
            return render_template('register_email.html')

        password = bcrypt.generate_password_hash(password).decode('utf-8')

        user = User(name=name, email=email, password=password, team_id=team_id)
        db.session.add(user)

        try:
            db.session.commit()
            print("Successfully committed changes to user registration.")
            login_user(user)
            flash(f'Welcome, {user.name}!', 'success')
            return redirect(url_for('create_game'))
        except Exception as e:
            print(f"Failed to commit changes to user registration: {e}")
            db.session.rollback()  # Rollback the session to a clean state
            flash('Registration failed. Please try again.', 'error')
            return render_template('register_email.html')
    return render_template('register.html')


@app.route('/register_email')
def register_email():
    return render_template('register_email.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        user = User.query.filter_by(email=email).first()

        if user and bcrypt.check_password_hash(user.password, password):
            login_user(user)
            flash(f'Welcome, {user.name}!', 'success')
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
    if request.method == 'POST':
        # Implement your password reset logic here
        pass
    return render_template('forgot_password.html')

@app.route('/create_game', methods=['GET', 'POST'])
@login_required
def create_game():
    if request.method == 'POST':
        pool_name = request.form['pool_name']
        start_date = datetime.strptime(request.form['start_date'], '%Y-%m-%d')
        current_user_team_id = request.form['team_id']
        player_names = request.form.getlist('player_names[]')
        team_ids = request.form.getlist('team_id[]')

        # Validate no duplicate team picks
        all_team_ids = [current_user_team_id] + [
            tid for name, tid in zip(player_names, team_ids) if name.strip()
        ]
        if len(all_team_ids) != len(set(all_team_ids)):
            teams = Team.query.all()
            flash('Each team can only be picked once. Please assign unique teams to all players.', 'error')
            wizard_config = {'teams': [{'id': t.id, 'name': t.name, 'fullName': ABBREV_TO_FULL.get(t.name, t.name)} for t in teams], 'createGameUrl': url_for('create_game'), 'creatorName': current_user.name}
            return render_template('create_game_new.html', teams=teams, wizard_config=wizard_config)

        game = Game(pool_name=pool_name, start_date=start_date)
        print(f"Game before commit: {game.__dict__}")
        db.session.add(game)
        db.session.commit()
        print(f"Inserted game with ID: {game.id}")
        print(f"Game after commit: {game.__dict__}")

        # Add current user as first player
        current_user_player = Player(user_id=current_user.id, team_id=current_user_team_id, game_id=game.id)
        print(f"Current user player's game_id: {current_user_player.game_id}")
        db.session.add(current_user_player)

        # Create additional players and add them to the game
        for name, team_id in zip(player_names, team_ids):
            if name.strip():  # Only process non-empty names
                # Create NonRegisteredPlayer first
                non_registered_player = NonRegisteredPlayer(name=name.strip(), team_id=team_id)
                db.session.add(non_registered_player)
                db.session.flush()  # Get the ID without committing
                
                # Create Player instance linking to NonRegisteredPlayer
                additional_player = Player(
                    user_id=None,  # No registered user
                    non_registered_player_id=non_registered_player.id,
                    team_id=team_id, 
                    game_id=game.id
                )
                print(f"Additional player: {name}, team_id: {team_id}, game_id: {game.id}")
                db.session.add(additional_player)

        # Attempt to commit all changes to the database
        try:
            db.session.commit()
            print(f"Successfully created game {game.id} with {len(player_names) + 1} players")
            
            # Immediately fetch any existing MLB scores for this game's start date and update scorecard
            try:
                game_start_date = game.start_date
                current_date = datetime.now().date()
                
                # Only fetch scores if the game started before today
                if game_start_date.date() < current_date:
                    print(f"Fetching existing MLB scores for game {game.id} from {game_start_date.date()} to {current_date}")
                    
                    # Fetch scores for each day from game start to yesterday
                    start_date = game_start_date.date()
                    end_date = current_date - timedelta(days=1)  # Yesterday
                    
                    current_check_date = start_date
                    while current_check_date <= end_date:
                        date_str = current_check_date.strftime('%m/%d/%Y')
                        print(f"Checking for scores on {date_str}")
                        
                        # Fetch scores for this date
                        scores = get_final_scores(date_str, game.id)
                        if scores:
                            print(f"Found {len(scores)} scores for {date_str}")
                        
                        current_check_date += timedelta(days=1)
                    
                    # Update the scorecard and player scores with any new data
                    update_scorecard()
                    update_player_scores()
                    print(f"Scorecard and player scores updated for newly created game {game.id}")
                else:
                    print(f"Game {game.id} starts today, no historical scores to fetch")
                    
            except Exception as score_error:
                print(f"Warning: Could not fetch historical scores for new game: {score_error}")
                # Don't fail the game creation if score fetching fails
            
            flash(f'Game created successfully!', 'success')
            # Redirect to the scorecard page with the new game token
            return redirect(url_for('view_scorecard', game_token=game.token))
        except Exception as e:
            print(f"Failed to commit changes to game creation: {e}")
            db.session.rollback()
            flash('Failed to create game. Please try again.', 'error')
            teams = Team.query.all()
            wizard_config = {'teams': [{'id': t.id, 'name': t.name, 'fullName': ABBREV_TO_FULL.get(t.name, t.name)} for t in teams], 'createGameUrl': url_for('create_game'), 'creatorName': current_user.name}
            return render_template('create_game_new.html', teams=teams, wizard_config=wizard_config)

    # Add the following lines to print all game tokens in the database
    all_games = Game.query.all()
    for g in all_games:
        print(f"Game ID: {g.id}, Game token: {g.token}")

    teams = Team.query.all()
    wizard_config = {'teams': [{'id': t.id, 'name': t.name, 'fullName': ABBREV_TO_FULL.get(t.name, t.name)} for t in teams], 'createGameUrl': url_for('create_game'), 'creatorName': current_user.name}
    return render_template('create_game_new.html', teams=teams, wizard_config=wizard_config)



@app.route('/game/<int:game_id>')
@login_required
def view_game(game_id):
    game = Game.query.get_or_404(game_id)
    teams = Team.query.all()
    players = Player.query.filter_by(game_id=game_id).all()

    for player in players:
        if player.user_id is None and player.non_registered_player_id is not None:
            player.score = player.non_registered_player.score

    scorecard_token = request.args.get('scorecard_token', '')
    taken_team_ids = [p.team_id for p in players]
    for team in teams:
        print(f'Team {team.name} games played: {team.games_played(game_id)}')
    return render_template('game.html', game=game, teams=teams, players=players, taken_team_ids=taken_team_ids, scorecard_token=scorecard_token)


@app.route('/game/<string:game_token>/scorecard')
def view_scorecard(game_token):
    game = Game.query.filter_by(token=game_token).first_or_404()
    teams = Team.query.all()  # Fetch all teams from the database
    players = Player.query.filter_by(game_id=game.id).all()
    team_run_totals = {}  # Create a new dictionary to store the run totals for each team

    # Fetch only the players that are part of the current game
    players = Player.query.filter_by(game_id=game.id).all()

    for player in players:
        if player.user_id is None and player.non_registered_player_id is not None:
            player.score = player.non_registered_player.score

    # Print the player scores
    for player in players:
        print(f"Player {player.id}: score = {player.score}")

    team_run_totals = {}  # Create a new dictionary to store the run totals for each team

    for team in teams:
        run_totals = db.session.query(TeamGameRunTotal.run_total).filter_by(
            team_id=team.id, 
            game_id=game.id
        ).all()
        run_totals = [total[0] for total in run_totals]  # Convert list of tuples to list of integers
        team_run_totals[team.id] = run_totals  # Store the run totals in the dictionary
        print(f'Team {team.name} run_totals: {run_totals}')

    return render_template('scorecard.html', game=game, teams=teams, players=players, team_run_totals=team_run_totals)



@app.route('/game/<int:game_id>/add_player', methods=['POST'])
@login_required
def add_player(game_id):
    game = Game.query.get_or_404(game_id)
    team_id = request.form['team_id']
    player_name = request.form['player_name']

    if Player.query.filter_by(game_id=game_id, team_id=team_id).first():
        flash('That team is already taken. Please choose a different team.', 'error')
        return redirect(url_for('view_game', game_id=game_id))

    user = User.query.filter_by(name=player_name).first()
    if user:
        player = Player(user_id=user.id, team_id=team_id, game_id=game.id)  # Add score=0 here
        print(f"Player's game_id: {player.game_id}")
    else:
        non_registered_player = NonRegisteredPlayer(name=player_name, team_id=team_id)
        db.session.add(non_registered_player)
        db.session.flush()  # Flush the session to get the non_registered_player.id
        player = Player(non_registered_player_id=non_registered_player.id, team_id=team_id, game_id=game.id)  # Add score=0 here

    db.session.add(player)
    db.session.commit()

    return redirect(url_for('view_game', game_id=game.id))


@app.route('/home')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('home.html')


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


@app.route('/reset_password', methods=['GET', 'POST'])
def reset_password_request():
    if request.method == 'POST':
        email = request.form['email']
        user = User.query.filter_by(email=email).first()
        if user:
            token = user.get_reset_token()
            msg = Message('Password Reset Request',
                          sender='noreply@demo.com',
                          recipients=[user.email])
            msg.body = f'''To reset your password, visit the following link:
{url_for('reset_password', token=token, _external=True)}
If you did not make this request, please ignore this email.
'''
            mail.send(msg)
        return "If an account with this email exists, a password reset link has been sent."
    return render_template('reset_password_request.html')


@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    user = User.verify_reset_token(token)
    if not user:
        return "The token is invalid or has expired."
    if request.method == 'POST':
        new_password = request.form['new_password']
        user.password = bcrypt.generate_password_hash(new_password).decode('utf-8')
        db.session.commit()
        return "Your password has been reset."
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
        user = User.query.filter_by(email=email).first()
        
        if user:
            print(f"User exists: {user.name} (ID: {user.id})")
            # User exists, log them in
            login_user(user)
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
                print("New user logged in successfully")
                flash(f'Welcome, {user.name}!', 'success')
                
            except Exception as user_creation_error:
                print(f"Error creating user: {user_creation_error}")
                print(f"Error type: {type(user_creation_error).__name__}")
                import traceback
                print(f"User creation traceback: {traceback.format_exc()}")
                db.session.rollback()
                raise user_creation_error
        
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
    player = Player.query.get_or_404(player_id)
    if player.game_id == game_id:
        db.session.delete(player)
        db.session.commit()
    return redirect(url_for('view_game', game_id=game_id))

@app.route('/game/<int:game_id>/delete', methods=['POST'])
@login_required
def delete_game(game_id):
    game = Game.query.get_or_404(game_id)

    # Delete all players associated with the game
    Player.query.filter_by(game_id=game.id).delete()
    GameScore.query.filter_by(game_id=game.id).delete()

    # Delete all TeamGameRunTotal instances associated with the game
    TeamGameRunTotal.query.filter_by(game_id=game.id).delete()

    db.session.delete(game)
    db.session.commit()
    return redirect(url_for('dashboard'))


@app.route('/test_gamescore')
def test_gamescore():
    # Create a new GameScore instance
    team = Team.query.first()  # Get the first team in the database
    game = Game.query.first()  # Get the first game in the database
    gamescore = GameScore(team_id=team.id, game_id=game.id, score=10, date=datetime.today())

    # Add it to the database
    db.session.add(gamescore)
    db.session.commit()
    
    # Fetch it back from the database
    fetched_gamescore = GameScore.query.first()
    
    # Return a string representation of the fetched GameScore
    return f'Team ID: {fetched_gamescore.team_id}, Score: {fetched_gamescore.score}, Date: {fetched_gamescore.date}'

@app.route('/test_update_player_scores')
def test_update_player_scores():
    with app.app_context():
        update_player_scores()
    players = Player.query.all()
    return '\n'.join(str(player.id) + ': ' + str(player.score) for player in players)

@app.route('/manual_update_scorecard/<int:game_id>')
def manual_update_scorecard(game_id):
    """Manually trigger scorecard update for a specific game"""
    try:
        game = Game.query.get(game_id)
        if not game:
            return f"Game {game_id} not found", 404
        
        print(f"Manually updating scorecard for game {game_id} ({game.pool_name})")
        
        # Update the scorecard
        update_scorecard()
        
        # Get the updated run totals
        run_totals = TeamGameRunTotal.query.filter_by(game_id=game_id).all()
        
        return {
            'status': 'success',
            'message': f'Scorecard updated for game {game_id}',
            'game_name': game.pool_name,
            'run_totals_count': len(run_totals),
            'run_totals': [
                {'team_id': rt.team_id, 'run_total': rt.run_total} 
                for rt in run_totals
            ]
        }
        
    except Exception as e:
        return {
            'status': 'error',
            'message': f'Failed to update scorecard: {str(e)}'
        }, 500

@app.route('/manual_update_all_scorecards')
def manual_update_all_scorecards():
    """Manually trigger scorecard update for all games"""
    try:
        print("Manually updating scorecards for all games")
        
        # Update all scorecards
        update_scorecard()
        
        # Get count of all run totals
        total_run_totals = TeamGameRunTotal.query.count()
        
        return {
            'status': 'success',
            'message': 'All scorecards updated',
            'total_run_totals': total_run_totals
        }
        
    except Exception as e:
        return {
            'status': 'error',
            'message': f'Failed to update scorecards: {str(e)}'
        }, 500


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

    if not provided_secret or provided_secret != cron_secret:
        return {'status': 'error', 'message': 'Unauthorized'}, 401

    try:
        results = run_score_update_pipeline()
        return {'status': 'success', **results}
    except Exception as e:
        return {'status': 'error', 'message': str(e)}, 500


@app.route('/test_gamescores/<int:game_id>/<date>')
def test_gamescores(game_id, date):
    # Convert the date string to a datetime.date object
    date = datetime.strptime(date, '%Y-%m-%d').date()

    # Fetch all GameScore instances for the given game_id and date
    gamescores = GameScore.query.filter_by(game_id=game_id, date=date).all()

    # Create a string representation of each GameScore
    gamescore_strings = [f'Team ID: {gamescore.team_id}, Score: {gamescore.score}, Date: {gamescore.date}' for gamescore in gamescores]

    # Join all the strings with newline characters and return the result
    return '\n'.join(gamescore_strings)

@app.route('/test_gamescore/<int:game_id>/<int:team_id>/<date>')
def test_gamescored(game_id, team_id, date):
    # Convert the date string to a datetime.date object
    date = datetime.strptime(date, '%Y-%m-%d').date()

    # Fetch all GameScore instances for the given game_id, team_id and date
    gamescores = GameScore.query.filter_by(game_id=game_id, team_id=team_id, date=date).all()

    # Create a string representation of each GameScore
    gamescore_strings = [f'Team ID: {gamescore.team_id}, Score: {gamescore.score}, Date: {gamescore.date}' for gamescore in gamescores]

    # Join all the strings with newline characters and return the result
    return '\n'.join(gamescore_strings)


@app.route('/test_team_gamescores/<int:team_id>/<date>')
def test_team_gamescores(team_id, date):
    # Convert the date string to a datetime.date object
    date = datetime.strptime(date, '%Y-%m-%d').date()

    # Fetch all GameScore instances for the given team_id and date
    gamescores = GameScore.query.filter_by(team_id=team_id, date=date).all()

    # Create a string representation of each GameScore
    gamescore_strings = [f'Team ID: {gamescore.team_id}, Score: {gamescore.score}, Date: {gamescore.date}' for gamescore in gamescores]

    # Join all the strings with newline characters and return the result
    return '\n'.join(gamescore_strings)

@app.route('/test_gamescore_count/<int:game_id>/<int:team_id>')
def test_gamescore_count(game_id, team_id):
    # Count all GameScore instances for the given game_id and team_id
    gamescore_count = GameScore.query.filter_by(game_id=game_id, team_id=team_id).count()

    # Return the count
    return f'Number of GameScore instances for game ID {game_id} and team ID {team_id}: {gamescore_count}'


@app.route('/test_oauth_config')
def test_oauth_config():
    """Test route to verify OAuth configuration"""
    config = {
        'GOOGLE_CLIENT_ID': os.getenv('GOOGLE_CLIENT_ID'),
        'GOOGLE_CLIENT_SECRET': os.getenv('GOOGLE_CLIENT_SECRET'),
        'GOOGLE_REDIRECT_URI': os.getenv('GOOGLE_REDIRECT_URI'),
        'SECRET_KEY': os.getenv('SECRET_KEY'),
        'DATABASE_URI': os.getenv('DATABASE_URI')
    }
    
    # Mask sensitive values
    if config['GOOGLE_CLIENT_SECRET']:
        config['GOOGLE_CLIENT_SECRET'] = config['GOOGLE_CLIENT_SECRET'][:10] + '...'
    if config['SECRET_KEY']:
        config['SECRET_KEY'] = config['SECRET_KEY'][:10] + '...'
    
    return {
        'status': 'success',
        'config': config,
        'missing_vars': [k for k, v in config.items() if not v]
    }


@app.route('/test_mlb_api')
def test_mlb_api():
    """Test route to verify MLB API is working"""
    try:
        # Test with today's date
        from datetime import datetime
        today = datetime.now().strftime('%m/%d/%Y')
        
        # Test the statsapi.schedule function
        mlb_schedule = statsapi.schedule(date=today, sportId=1)
        
        if mlb_schedule:
            # Get some sample game data
            sample_game = mlb_schedule[0] if len(mlb_schedule) > 0 else None
            
            return {
                'status': 'success',
                'message': 'MLB API is working',
                'date_tested': today,
                'games_found': len(mlb_schedule),
                'sample_game': sample_game
            }
        else:
            return {
                'status': 'success',
                'message': 'MLB API is working but no games scheduled for today',
                'date_tested': today,
                'games_found': 0
            }
            
    except ImportError as e:
        return {
            'status': 'error',
            'message': 'MLB-StatsAPI library not installed',
            'error': str(e)
        }
    except Exception as e:
        return {
            'status': 'error',
            'message': 'MLB API test failed',
            'error': str(e),
            'error_type': type(e).__name__
        }


@app.route('/test_mlb_api_date/<date>')
def test_mlb_api_date(date):
    """Test MLB API with a specific date (format: MM/DD/YYYY)"""
    try:
        # Test the statsapi.schedule function with the specified date
        mlb_schedule = statsapi.schedule(date=date, sportId=1)
        
        if mlb_schedule:
            # Get some sample game data
            sample_games = mlb_schedule[:3] if len(mlb_schedule) > 3 else mlb_schedule
            
            return {
                'status': 'success',
                'message': 'MLB API is working',
                'date_tested': date,
                'games_found': len(mlb_schedule),
                'sample_games': sample_games
            }
        else:
            return {
                'status': 'success',
                'message': 'MLB API is working but no games scheduled for this date',
                'date_tested': date,
                'games_found': 0
            }
            
    except ImportError as e:
        return {
            'status': 'error',
            'message': 'MLB-StatsAPI library not installed',
            'error': str(e)
        }
    except Exception as e:
        return {
            'status': 'error',
            'message': 'MLB API test failed',
            'error': str(e),
            'error_type': type(e).__name__
        }


@app.route('/test_get_final_scores/<date>/<int:game_id>')
def test_get_final_scores(date, game_id):
    """Test the get_final_scores function with a specific date and game ID"""
    try:
        # Test the get_final_scores function
        scores = get_final_scores(date, game_id)
        
        return {
            'status': 'success',
            'message': 'get_final_scores function executed successfully',
            'date_tested': date,
            'game_id_tested': game_id,
            'scores_returned': len(scores),
            'scores': [
                {
                    'team_id': score.team_id,
                    'game_id': score.game_id,
                    'api_game_id': score.api_game_id,
                    'score': score.score,
                    'date': score.date.isoformat() if score.date else None,
                    'final': score.final
                } for score in scores
            ] if scores else []
        }
            
    except Exception as e:
        return {
            'status': 'error',
            'message': 'get_final_scores function failed',
            'error': str(e),
            'error_type': type(e).__name__,
            'date_tested': date,
            'game_id_tested': game_id
        }


@app.route('/all_scores')
def all_scores():
    scores = GameScore.query.all()
    return '\n'.join(str(score.id) + ': ' + str(score.score) for score in scores)


@app.route('/test_scores')
def test_scores():
    scores = Score.query.all()
    return '\n'.join(str(score.id) + ': ' + str(score.score) for score in scores)

@app.route('/all_gamescores')
def all_gamescores():
    gamescores = GameScore.query.all()
    return '\n'.join(f'ID: {gamescore.id}, Team ID: {gamescore.team_id}, Game ID: {gamescore.game_id}, Score: {gamescore.score}, Date: {gamescore.date}' for gamescore in gamescores)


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
                unique_scores = set(gamescore.score for gamescore in gamescores)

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
                    print(f"Processing GameScore: {gamescore}, team_id: {gamescore.team_id}, score: {gamescore.score}")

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


def get_final_scores(date, game_id):
    print(f"get_final_scores called with date={date} and game_id={game_id}")
    print(f"Fetching scores for {date}")
    
    if game_id is None:
        print("Error: game_id is None")
        return []

    # Get the game ID and start_date of the 13 Run Pool game
    game = Game.query.get(game_id)
    if not game:
        print(f"Error: Game with ID {game_id} not found")
        return []
        
    game_start_date = game.start_date
    print(f"Game ID: {game_id}")
    print(f"Game start date: {game_start_date}")

    # Get the schedule for the specified date
    try:
        mlb_schedule = statsapi.schedule(date=date, sportId=1)
    except Exception as e:
        print(f"Error fetching MLB schedule: {e}")
        return []

    # Check if there are any games scheduled for the specified date
    if not mlb_schedule:
        print(f"No games scheduled for {date}.")
        return []
    
    # Create a list to store the scores
    scores = []
    date_obj = datetime.strptime(date, '%m/%d/%Y')

    # Loop through each game in the schedule
    for mlb_game in mlb_schedule:
        try:
            # Get the unique game ID from the API
            api_game_id = mlb_game['game_id']
            print(f"API Game ID: {api_game_id}")
            
            # Check if the game was completed after the creation of the 13 Run Pool game
            game_datetime = datetime.strptime(mlb_game['game_datetime'], '%Y-%m-%dT%H:%M:%SZ')
            if game_start_date is not None and game_datetime <= game_start_date:
                print(f"Skipping game {api_game_id} - completed before pool game start")
                continue

            # Parse the summary string to get the team names and scores
            summary = mlb_game['summary']
            print(f"Game summary: {summary}")

            # Skip games that are "Scheduled"
            if 'Scheduled' in summary:
                print(f"Skipping scheduled game {api_game_id}")
                continue
            
            parts = summary.split(' - ')
            if len(parts) < 2:
                print(f"Could not parse summary: {summary}")
                continue
                
            team1_info, team2_info = parts[1].split(' @ ')
            
            # Check if the team info strings contain a score
            if ' (' not in team1_info or ' (' not in team2_info:
                print(f"Could not parse scores from summary: {summary}")
                continue

            team1_name, team1_score = team1_info.split(' (')
            team2_name, team2_score = team2_info.split(' (', 1)

            team1_name = team1_name.strip()
            team2_name = team2_name.strip()
            team1_score = team1_score.rstrip(')')
            team2_score = team2_score.rstrip(') (Final)')

            print(f"Team 1: {team1_name}, Score: {team1_score}")
            print(f"Team 2: {team2_name}, Score: {team2_score}")

            # Get the Team instances for the two teams
            team1 = Team.query.filter_by(name=TEAM_NAME_MAPPING.get(team1_name)).first()
            team2 = Team.query.filter_by(name=TEAM_NAME_MAPPING.get(team2_name)).first()

            if team1 is None or team2 is None:
                print(f"Could not find team(s) in database: {team1_name}, {team2_name}")
                continue

            # Check if GameScore instances already exist for the same team, game, date, and score
            existing_gamescore1 = GameScore.query.filter_by(
                team_id=team1.id, 
                game_id=game_id, 
                date=date_obj, 
                api_game_id=api_game_id, 
                score=int(team1_score)
            ).first()
            
            existing_gamescore2 = GameScore.query.filter_by(
                team_id=team2.id, 
                game_id=game_id, 
                date=date_obj, 
                api_game_id=api_game_id, 
                score=int(team2_score)
            ).first()

            # Create new GameScore instances only if they don't exist
            if existing_gamescore1 is None:
                try:
                    valid, message = validate_gamescore_data(team1.id, game_id, int(team1_score), date_obj)
                    if not valid:
                        print(f"Validation failed for team1: {message}")
                        continue

                    gamescore1 = GameScore(
                        team_id=team1.id, 
                        game_id=game_id, 
                        api_game_id=api_game_id, 
                        score=int(team1_score), 
                        date=date_obj
                    )
                    print(f"Adding GameScore to database: {gamescore1}")
                    db.session.add(gamescore1)
                    scores.append(gamescore1)
                except Exception as e:
                    print(f"Error creating GameScore for team1: {e}")
                    continue

            if existing_gamescore2 is None:
                try:
                    valid, message = validate_gamescore_data(team2.id, game_id, int(team2_score), date_obj)
                    if not valid:
                        print(f"Validation failed for team2: {message}")
                        continue

                    gamescore2 = GameScore(
                        team_id=team2.id, 
                        game_id=game_id, 
                        api_game_id=api_game_id, 
                        score=int(team2_score), 
                        date=date_obj
                    )
                    print(f"Adding GameScore to database: {gamescore2}")
                    db.session.add(gamescore2)
                    scores.append(gamescore2)
                except Exception as e:
                    print(f"Error creating GameScore for team2: {e}")
                    continue

        except Exception as e:
            print(f"Error processing MLB game: {e}")
            continue

    # Commit all changes at once
    if scores:
        try:
            db.session.commit()
            print(f"Successfully committed {len(scores)} new GameScore instances")
        except Exception as e:
            print(f"Failed to commit GameScore changes: {e}")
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

    active_games = Game.query.filter_by(status="active").all()

    if not active_games:
        results['message'] = 'No active games to process'
        return results

    for game in active_games:
        try:
            game_start = game.start_date.date() if isinstance(game.start_date, datetime) else game.start_date

            if game_start > yesterday:
                continue

            latest_score_date = db.session.query(
                db.func.max(GameScore.date)
            ).filter(
                GameScore.game_id == game.id
            ).scalar()

            if latest_score_date:
                backfill_start = latest_score_date + timedelta(days=1)
            else:
                backfill_start = game_start

            earliest_allowed = yesterday - timedelta(days=max_backfill_days)
            if backfill_start < earliest_allowed:
                backfill_start = earliest_allowed

            if backfill_start > yesterday:
                results['games_processed'] += 1
                continue

            current_date = backfill_start
            while current_date <= yesterday:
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
