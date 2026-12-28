"""Data study: pool replay rules (tools/data_study.py) and the /13-run-pool-study page."""
import json
import os
import re
import sys
from datetime import date, timedelta

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import pytest
import data_study
from app import app, db, TEAM_NAMES

D0 = date(2026, 4, 1)


def card(team, offset=0, order=range(14)):
    return [(D0 + timedelta(days=offset + i), team, r) for i, r in enumerate(order)]


def test_replay_first_to_14_wins_and_records_what_losers_lacked():
    rows = sorted(card('TOR') + [(D0, 'BOS', 15), (D0, 'BOS', 3)], key=lambda r: r[0])
    p = data_study.replay(rows, D0)
    assert (p['winners'], p['days'], p['games'], p['last']) == (['TOR'], 14, 14, [13])
    assert p['missing'] == {'BOS': [n for n in range(14) if n != 3]}  # 15 never counts
    assert data_study.replay(rows, D0 + timedelta(days=1)) is None


def test_replay_same_day_goes_to_fewer_games_then_splits():
    rows = card('TOR') + card('BOS')
    key = lambda r: r[0]
    assert data_study.replay(sorted(rows, key=key), D0)['winners'] == ['BOS', 'TOR']
    assert data_study.replay(sorted(rows + [(D0, 'BOS', 5)], key=key), D0)['winners'] == ['TOR']


def test_study_data_is_consistent_and_agrees_with_history():
    s = json.load(open(os.path.join(ROOT, 'static/data/study.json')))
    h = json.load(open(os.path.join(ROOT, 'static/data/history.json')))
    assert abs(sum(s['team_share'].values()) - 100) < 1 and len(s['team_share']) == 30
    assert abs(sum(o['share'] for o in s['offense']) - 100) < 1
    assert s['pools_won'] <= s['pools_started'] and s['days']['median'] == h['days_to_winner']['median']
    for t, v in h['team_win_share_pct'].items():  # two more seasons shouldn't move a team much
        assert abs(s['team_share'][t] - v) < 3, t


def test_study_page(client):
    r = client.get('/13-run-pool-study', headers={'Host': 'pooldraft.co'})
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'noindex' not in html
    assert '1,171 regular-season games' in html and '2015 NLDS' in html and 'not affiliated with Major League Baseball' in html
    files = set(re.findall(r'/static/(study/[\w.-]+)', html))
    assert len(files) == 5 and all(os.path.exists(os.path.join(ROOT, 'static', f)) for f in files)
    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
    assert [x['@type'] for x in ld['@graph']] == ['Article', 'Dataset']
    assert 'og:image" content="https://pooldraft.co/static/study/longest-13-run-droughts.png' in html
    assert len(re.search(r'name="description" content="([^"]*)"', html).group(1)) <= 160
    assert html.count('/13-run-pool/') >= 30


def test_study_is_linked_and_in_sitemap(client):
    for path in ('/', '/13-run-pool-history', '/13-run-pool-rules'):
        assert 'href="/13-run-pool-study"' in client.get(path).get_data(as_text=True), path
    assert '/13-run-pool-study<' in client.get('/sitemap.xml').get_data(as_text=True)
    assert 'og/pooldraft.png' in client.get('/13-run-pool-rules').get_data(as_text=True)


@pytest.fixture()
def client():
    with app.app_context():
        db.drop_all()
        db.create_all()
    return app.test_client()
