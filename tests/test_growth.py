"""Growth features: create-pool validation, share panel, link previews, SEO pages, ads plumbing."""
import os
from datetime import datetime

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, User, Game, Player, Team



@pytest.fixture()
def setup(monkeypatch):
    app.config['SESSION_COOKIE_SECURE'] = False
    monkeypatch.setattr(appmod, 'get_final_scores', lambda *a, **k: [])
    with app.app_context():
        db.drop_all(); db.create_all(); appmod.create_tables()
        owner = User(name='Owner', email='owner@example.test', password='x' * 60)
        db.session.add(owner); db.session.commit()
        teams = {t.name: t.id for t in Team.query.all()}
        uid = owner.id
    c = app.test_client()
    with c.session_transaction() as s:
        s['_user_id'] = str(uid)
    return c, teams


def create(c, teams, others, pool='Office Pool', start='2027-03-25'):
    data = {'pool_name': pool, 'start_date': start, 'team_id': str(teams['NYY']),
            'player_names[]': [n for n, _ in others], 'team_id[]': [str(t) for _, t in others]}
    return c.post('/create_game', data=data)


def test_create_redirects_to_share_panel(setup):
    c, teams = setup
    r = create(c, teams, [('Dana', teams['TOR']), ('Marcus', teams['BOS'])])
    assert r.status_code == 302 and 'created=1' in r.headers['Location']
    html = c.get(r.headers['Location']).get_data(as_text=True)
    assert 'Your pool is live' in html and 'wa.me' in html and 'sms:' in html
    with app.app_context():
        g = Game.query.one()
        assert Player.query.filter_by(game_id=g.id).count() == 3
    # The share panel is for the organizer only.
    anon = app.test_client().get(r.headers['Location']).get_data(as_text=True)
    assert 'Your pool is live' not in anon and 'Start Your Own Pool' in anon


def test_create_rejects_missing_team_and_more_than_30(setup):
    c, teams = setup
    create(c, teams, [('Dana', '')])
    ids = [t for k, t in teams.items() if k != 'NYY']
    create(c, teams, [(f'P{i}', ids[i % len(ids)]) for i in range(30)])
    with app.app_context():
        assert Game.query.count() == 0


def test_link_preview_meta_and_image(setup):
    c, teams = setup
    r = create(c, teams, [('Dana', teams['TOR'])])
    with app.app_context():
        token = Game.query.one().token
    html = c.get(f'/game/{token}/scorecard').get_data(as_text=True)
    assert 'og:image' in html and f'/game/{token}/preview.png' in html
    img = c.get(f'/game/{token}/preview.png')
    assert img.status_code == 200 and img.data[:8] == b'\x89PNG\r\n\x1a\n'


def test_headline_names_the_leader():
    rows = [{'name': 'Dana', 'team': 'Toronto Blue Jays', 'count': 13, 'rank': 1, 'missing': [13]},
            {'name': 'Marcus', 'team': 'Boston Red Sox', 'count': 11, 'rank': 2, 'missing': [11, 12, 13]}]
    assert appmod.standings_headline(None, rows) == 'Dana (Toronto Blue Jays) leads with 13 of 14, needs 13.'


@pytest.mark.parametrize('path, text', [
    ('/13-run-pool-sheet', 'Print or Save as PDF'),
    ('/how-to-run-a-13-run-pool', 'HowTo'),
    ('/13-run-pool-standings-today', '13 run pool standings today'),
])
def test_seo_pages_render(setup, monkeypatch, path, text):
    c, _ = setup
    monkeypatch.setattr(appmod, 'ensure_league_season', lambda s: True)
    r = c.get(path)
    assert r.status_code == 200 and text in r.get_data(as_text=True)


def test_sheet_lists_all_30_teams(setup):
    c, _ = setup
    html = c.get('/13-run-pool-sheet?name=Smith+Family').get_data(as_text=True)
    assert html.count('class="team"') == 30 and 'Smith Family' in html


def test_sitemap_includes_new_pages(setup):
    c, _ = setup
    xml = c.get('/sitemap.xml').get_data(as_text=True)
    for p in ('/13-run-pool-standings-today', '/13-run-pool-sheet', '/how-to-run-a-13-run-pool'):
        assert f'https://pooldraft.co{p}<' in xml


def test_ads_off_by_default_and_ads_txt_when_configured(setup, monkeypatch):
    c, _ = setup
    assert c.get('/ads.txt').status_code == 404
    assert 'adsbygoogle' not in c.get('/13-run-pool-sheet').get_data(as_text=True)
    monkeypatch.setenv('ADSENSE_CLIENT', 'ca-pub-123')
    assert c.get('/ads.txt').get_data(as_text=True).startswith('google.com, pub-123, DIRECT')
    assert 'adsbygoogle.js?client=ca-pub-123' in c.get('/13-run-pool-sheet').get_data(as_text=True)
