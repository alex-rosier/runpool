"""Create first, sign up last: a signed-out visitor builds a pool, then saves it by signing up or logging in."""
import os
os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, User, Game, Player, Team, PendingPool


@pytest.fixture()
def client(monkeypatch):
    app.config['SESSION_COOKIE_SECURE'] = False
    monkeypatch.setattr(appmod, 'get_final_scores', lambda *a, **k: [])
    with app.app_context():
        db.drop_all(); db.create_all(); appmod.create_tables()
        teams = {t.name: t.id for t in Team.query.all()}
    return app.test_client(), teams


def build(c, teams):
    return c.post('/create_game', data={'pool_name': 'Office Pool', 'start_date': '2027-03-25', 'team_id': str(teams['NYY']),
                                         'player_names[]': ['Dana', 'Marcus'], 'team_id[]': [str(teams['TOR']), str(teams['BOS'])]})


def test_signed_out_visitor_can_open_the_wizard(client):
    c, _ = client
    assert c.get('/create_game').status_code == 200
    assert c.get('/start').headers['Location'].endswith('/create_game')


def test_build_then_sign_up_saves_the_pool(client):
    c, teams = client
    r = build(c, teams)
    assert r.status_code == 302 and r.headers['Location'].endswith('/save-pool')
    page = c.get('/save-pool').get_data(as_text=True)
    assert 'Office Pool' in page and '3 players' in page
    with app.app_context():
        assert Game.query.count() == 0 and PendingPool.query.count() == 1
    # Other pages remind them it isn't saved
    assert "isn't saved yet" in c.get('/13-run-pool-rules').get_data(as_text=True)
    r = c.post('/register', data={'name': 'Alex', 'email': 'alex@example.test', 'password': 'abcdefg1', 'confirm_password': 'abcdefg1'})
    assert r.status_code == 302 and 'created=1' in r.headers['Location']
    with app.app_context():
        g = Game.query.one()
        u = User.query.filter_by(email='alex@example.test').one()
        assert g.owner_id == u.id and Player.query.filter_by(game_id=g.id).count() == 3
        assert PendingPool.query.count() == 0


def test_build_then_log_in_saves_the_pool(client):
    c, teams = client
    with app.app_context():
        db.session.add(User(name='Old', email='old@example.test', password=appmod.bcrypt.generate_password_hash('abcdefg1').decode()))
        db.session.commit()
    build(c, teams)
    r = c.post('/login', data={'email': 'old@example.test', 'password': 'abcdefg1'})
    assert 'created=1' in r.headers['Location']
    with app.app_context():
        assert Game.query.one().pool_name == 'Office Pool'


def test_signed_in_user_creates_immediately(client):
    c, teams = client
    with app.app_context():
        u = User(name='Me', email='me@example.test', password='x' * 60)
        db.session.add(u); db.session.commit(); uid = u.id
    with c.session_transaction() as s:
        s['_user_id'] = str(uid)
    r = build(c, teams)
    assert 'created=1' in r.headers['Location']
