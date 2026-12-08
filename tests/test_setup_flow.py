"""The 3-step setup flow (Pool -> Players -> Save): step bar, draft restore when going back from Save, roster on Save."""
import json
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


def wizard_config(html):
    """The JSON the wizard's JavaScript reads."""
    start = html.index('id="wizard-config">') + len('id="wizard-config">')
    return json.loads(html[start:html.index('</script>', start)])


def segments(html):
    """How many segments the step bar has."""
    return html.count('<span class="sf-bar-seg')


def build(c, teams, names=('Dana', 'Marcus'), pool='Office Pool'):
    others = [t for k, t in sorted(teams.items()) if k != 'NYY']
    return c.post('/create_game', data={'pool_name': pool, 'start_date': '2027-03-25', 'team_id': str(teams['NYY']),
                                         'player_names[]': list(names), 'team_id[]': [str(others[i]) for i in range(len(names))]})


def test_signed_out_wizard_has_three_steps_and_no_old_questions(client):
    c, _ = client
    html = c.get('/create_game').get_data(as_text=True)
    cfg = wizard_config(html)
    assert cfg['steps'] == ['Pool', 'Players', 'Save'] and cfg['signedIn'] is False and cfg['draft'] is None
    assert segments(html) == 3 and 'Step 1 of 3 · Pool' in html
    assert 'Draw Again' in html and 'Opening Day · Mar 25' in html
    # The old 6-step wizard's extra questions are gone.
    assert 'Add more people to your pool now?' not in html and 'Choose your team' not in html
    assert len(cfg['teams']) == 30


def test_signed_in_wizard_has_two_steps(client):
    c, _ = client
    with app.app_context():
        u = User(name='Sam', email='sam@example.test', password='x' * 60)
        db.session.add(u); db.session.commit(); uid = u.id
    with c.session_transaction() as s:
        s['_user_id'] = str(uid)
    html = c.get('/create_game').get_data(as_text=True)
    cfg = wizard_config(html)
    assert cfg['steps'] == ['Pool', 'Players'] and cfg['signedIn'] is True and cfg['creatorName'] == 'Sam'
    assert segments(html) == 2 and 'Create My Pool' in html


def test_save_step_shows_step_bar_and_roster(client):
    c, teams = client
    build(c, teams, names=('Dana', 'Marcus', 'Priya', 'Chris', 'Jo'))
    html = c.get('/save-pool').get_data(as_text=True)
    assert 'Step 3 of 3 · Save' in html and html.count('sf-bar-seg is-done') == 3
    assert 'Office Pool' in html and '6 players' in html
    assert 'New York Yankees' in html and 'Dana' in html     # organizer's team + first players listed
    assert '+ 2 more players' in html and 'Jo</span>' not in html  # the rest are counted, not listed
    assert 'Continue with Google' in html and 'Save and Get My Link' in html


def test_going_back_from_save_restores_the_draft_and_replaces_it(client):
    c, teams = client
    build(c, teams)
    cfg = wizard_config(c.get('/create_game').get_data(as_text=True))
    assert cfg['draft']['pool_name'] == 'Office Pool' and [p[0] for p in cfg['draft']['players']] == ['Dana', 'Marcus']
    # Change it and continue again: one draft, the new one.
    build(c, teams, names=('Dana', 'Marcus', 'Priya'), pool='Office Pool 2')
    with app.app_context():
        assert PendingPool.query.count() == 1
    assert 'Office Pool 2' in c.get('/save-pool').get_data(as_text=True)
    r = c.post('/register', data={'name': 'Alex', 'email': 'alex@example.test', 'password': 'abcdefg1', 'confirm_password': 'abcdefg1'})
    assert 'created=1' in r.headers['Location']
    with app.app_context():
        g = Game.query.one()
        assert g.pool_name == 'Office Pool 2' and Player.query.filter_by(game_id=g.id).count() == 4
        assert PendingPool.query.count() == 0


def test_signed_in_user_never_sees_someone_elses_draft(client):
    c, teams = client
    build(c, teams)
    with app.app_context():
        u = User(name='Sam', email='sam@example.test', password='x' * 60)
        db.session.add(u); db.session.commit(); uid = u.id
    with c.session_transaction() as s:
        s['_user_id'] = str(uid)
    assert wizard_config(c.get('/create_game').get_data(as_text=True))['draft'] is None


def test_pool_with_only_the_organizer_still_works(client):
    c, teams = client
    r = build(c, teams, names=())
    assert r.headers['Location'].endswith('/save-pool')
    assert '1 player ' in c.get('/save-pool').get_data(as_text=True).replace('1 player<', '1 player <')
