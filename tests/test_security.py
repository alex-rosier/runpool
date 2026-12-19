"""Ownership, signup and password-reset tests."""
import os
from datetime import datetime

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, User, Game, Player, NonRegisteredPlayer, Team


@pytest.fixture()
def setup():
    app.config['SESSION_COOKIE_SECURE'] = False
    with app.app_context():
        db.drop_all(); db.create_all(); appmod.create_tables()
        owner = User(name='Owner', email='owner@example.test', password='x' * 60)
        other = User(name='Mike', email='mike@example.test', password='y' * 60)
        db.session.add_all([owner, other]); db.session.commit()
        g = Game(pool_name='Office', start_date=datetime(2027, 3, 25), owner_id=owner.id)
        legacy = Game(pool_name='Legacy', start_date=datetime(2026, 3, 25))
        db.session.add_all([g, legacy]); db.session.commit()
        nyy = Team.query.filter_by(name='NYY').first().id
        db.session.add(Player(user_id=owner.id, team_id=nyy, game_id=g.id))
        db.session.add(Player(user_id=owner.id, team_id=nyy, game_id=legacy.id))
        db.session.commit()
        ids = dict(owner=owner.id, other=other.id, game=g.id, legacy=legacy.id, token=g.token, nyy=nyy)
    return app.test_client(), ids


def login(client, uid):
    with client.session_transaction() as s:
        s['_user_id'] = str(uid)


def test_non_owner_cannot_manage_a_pool(setup):
    c, ids = setup
    login(c, ids['other'])
    gid = ids['game']
    assert c.get(f'/game/{gid}').status_code == 404
    assert c.post(f'/game/{gid}/add_player', data={'team_id': ids['nyy'], 'player_name': 'X'}).status_code == 404
    assert c.post(f'/game/{gid}/delete').status_code == 404
    with app.app_context():
        pid = Player.query.filter_by(game_id=gid).first().id
    assert c.post(f'/game/{gid}/delete_player/{pid}').status_code == 404
    with app.app_context():
        assert Game.query.get(gid) is not None and Player.query.get(pid) is not None


def test_owner_can_manage_and_legacy_owner_is_first_registered_player(setup):
    c, ids = setup
    login(c, ids['owner'])
    assert c.get(f"/game/{ids['game']}").status_code == 200
    assert c.get(f"/game/{ids['legacy']}").status_code == 200  # no owner_id: creator is first player
    assert c.post(f"/game/{ids['legacy']}/delete").status_code == 302
    with app.app_context():
        assert Game.query.get(ids['legacy']) is None


def test_edit_button_only_for_owner(setup):
    c, ids = setup
    url = f"/game/{ids['token']}/scorecard"
    assert 'Edit Players' not in c.get(url).get_data(as_text=True)  # anonymous
    login(c, ids['other'])
    assert 'Edit Players' not in c.get(url).get_data(as_text=True)
    login(c, ids['owner'])
    assert 'Edit Players' in c.get(url).get_data(as_text=True)


def test_add_player_never_links_an_account_by_name(setup):
    c, ids = setup
    login(c, ids['owner'])
    with app.app_context():
        bos = Team.query.filter_by(name='BOS').first().id
    c.post(f"/game/{ids['game']}/add_player", data={'team_id': bos, 'player_name': 'Mike'})
    with app.app_context():
        p = Player.query.filter_by(game_id=ids['game'], team_id=bos).first()
        assert p.user_id is None and p.non_registered_player.name == 'Mike'


def test_new_pool_records_owner(setup):
    c, ids = setup
    login(c, ids['owner'])
    with app.app_context():
        tor = Team.query.filter_by(name='TOR').first().id
    r = c.post('/create_game', data={'pool_name': 'New', 'start_date': '2027-03-25', 'team_id': tor})
    assert r.status_code == 302
    with app.app_context():
        assert Game.query.filter_by(pool_name='New').first().owner_id == ids['owner']


def test_email_signup_needs_no_team_id(setup):
    c, _ = setup
    r = c.post('/register', data={'name': 'Pat', 'email': 'pat@example.test', 'password': 'Str0ng!Pass',
                                  'confirm_password': 'Str0ng!Pass'})
    assert r.status_code == 302
    with app.app_context():
        assert User.query.filter_by(email='pat@example.test').first() is not None
    assert 'Team ID' not in c.get('/register_email').get_data(as_text=True)


def test_reset_token_roundtrip_and_expires_after_use(setup):
    _, ids = setup
    with app.app_context():
        u = User.query.get(ids['owner'])
        token = u.get_reset_token()
        assert User.verify_reset_token(token).id == u.id
        assert User.verify_reset_token('garbage') is None
        u.password = 'z' * 60
        db.session.commit()
        assert User.verify_reset_token(token) is None  # old link dies once the password changes


def test_forgot_password_without_mail_is_honest(setup, monkeypatch):
    monkeypatch.setitem(app.config, 'MAIL_USERNAME', None)  # a dev machine's .env may have real mail settings
    monkeypatch.setitem(app.config, 'MAIL_PASSWORD', None)
    c, _ = setup
    assert c.get('/forgot_password').status_code == 200
    r = c.post('/reset_password', data={'email': 'owner@example.test'}, follow_redirects=True)
    assert r.status_code == 200 and 'available yet' in r.get_data(as_text=True)


def test_no_fake_social_proof(setup):
    c, _ = setup
    assert '3,500' not in c.get('/').get_data(as_text=True)


def test_session_cookie_blocks_cross_site_posts():
    assert app.config['SESSION_COOKIE_SAMESITE'] == 'Lax'


def test_reset_requires_matching_passwords(setup):
    c, ids = setup
    with app.app_context():
        user = User.query.get(ids['other'])
        token = user.get_reset_token()
        old = user.password
    c.post(f'/reset_password/{token}', data={'new_password': 'newpass123', 'confirm_password': 'different1'})
    with app.app_context():
        assert User.query.get(ids['other']).password == old
    r = c.post(f'/reset_password/{token}', data={'new_password': 'newpass123', 'confirm_password': 'newpass123'})
    assert r.status_code == 302
    with app.app_context():
        assert User.query.get(ids['other']).password != old


def test_login_is_case_insensitive_and_honors_next(setup):
    c, ids = setup
    with app.app_context():
        u = User.query.get(ids['other'])
        u.password = appmod.bcrypt.generate_password_hash('secret123').decode('utf-8')
        db.session.commit()
    r = c.post('/login?next=/dashboard', data={'email': 'MIKE@example.test', 'password': 'secret123'})
    assert r.status_code == 302 and r.headers['Location'].endswith('/dashboard')
    r = c.post('/login?next=//evil.example', data={'email': 'mike@example.test', 'password': 'secret123'})
    assert 'evil.example' not in r.headers['Location']


def test_register_rejects_existing_email_and_old_pages_redirect(setup):
    c, ids = setup
    r = c.post('/register', data={'name': 'Dup', 'email': 'Owner@Example.test', 'password': 'abcdefg1', 'confirm_password': 'abcdefg1'})
    assert r.status_code == 302 and '/login' in r.headers['Location']
    with app.app_context():
        assert User.query.filter(appmod.db.func.lower(User.email) == 'owner@example.test').count() == 1
    assert c.get('/register').headers['Location'].endswith('/start')
    assert c.get('/register_email').headers['Location'].endswith('/start')


def test_dashboard_lists_owned_pools_you_are_not_playing_in(setup):
    c, ids = setup
    with app.app_context():
        db.session.add(Game(pool_name='Run Only', start_date=datetime(2027, 3, 25), owner_id=ids['owner']))
        db.session.commit()
    login(c, ids['owner'])
    html = c.get('/dashboard').get_data(as_text=True)
    assert 'Run Only' in html and 'Office' in html
    login(c, ids['other'])
    assert 'Run Only' not in c.get('/dashboard').get_data(as_text=True)
