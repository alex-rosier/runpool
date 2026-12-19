"""Standings by start date (/13-run-pool-standings/<date>, /13-run-pool-results)."""
import os
from datetime import date, timedelta

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, LeagueScore

OPEN = date(2026, 3, 25)
HOST = {'Host': 'pooldraft.co'}


def season_rows():
    """TOR scores 0..13 in order from Opening Day, then repeats; BOS is one day behind; NYY always scores 2."""
    rows = []
    for i in range(60):
        d = OPEN + timedelta(days=i)
        rows += [(d, 'TOR', i % 14), (d, 'NYY', 2)]
        if i:
            rows.append((d, 'BOS', (i - 1) % 14))
    return sorted(rows)


@pytest.fixture()
def client():
    with app.app_context():
        db.drop_all()
        db.create_all()
        appmod.create_tables()
        yield app.test_client()
        db.session.remove()


@pytest.fixture()
def season(client):
    for i, (d, team, runs) in enumerate(season_rows()):
        db.session.add(LeagueScore(game_pk=i, game_date=d, season=2026, team=team, runs=runs))
    db.session.commit()
    return client


def get(c, path):
    return c.get(path, headers=HOST)


def test_pool_counts_only_games_from_the_start_date():
    pool, done = appmod.pool_from(season_rows(), OPEN)
    assert done and pool['winners'] == ['TOR'] and pool['end'] == OPEN + timedelta(days=13)
    # Three days later TOR's 0, 1, 2 no longer count: it needs the next lap to get them back.
    start = OPEN + timedelta(days=3)
    pool, done = appmod.pool_from(season_rows(), start)
    assert done and pool['start'] == start and pool['end'] == start + timedelta(days=13) and pool['games'] == 14
    pool, done = appmod.pool_from(season_rows(), OPEN + timedelta(days=55))
    assert not done and pool['gp']['TOR'] == 5


def test_finish_order_ranks_every_finisher_and_stops_counting_games():
    order = appmod.finish_order(season_rows(), OPEN)
    assert [(f['team'], f['days'], f['games']) for f in order] == [('Toronto Blue Jays', 14, 14), ('Boston Red Sox', 15, 14)]


def test_same_day_finish_order_goes_to_fewer_games():
    rows = [(OPEN, 'BOS', 15)]
    for i in range(14):
        rows += [(OPEN + timedelta(days=i), 'BOS', i), (OPEN + timedelta(days=i), 'TOR', i)]
    assert [f['team'] for f in appmod.finish_order(sorted(rows), OPEN)] == ['Toronto Blue Jays', 'Boston Red Sox']


def test_indexable_dates_are_opening_day_and_month_starts():
    assert appmod.indexable_start_dates(OPEN, date(2026, 5, 23)) == [OPEN, date(2026, 4, 1), date(2026, 5, 1)]


def test_opening_day_page(season):
    r = get(season, '/13-run-pool-standings/2026-03-25')
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'Opening Day 2026 start</h1>' in html and 'noindex' not in html
    assert 'rel="canonical" href="https://pooldraft.co/13-run-pool-standings/2026-03-25"' in html
    assert 'April 7: day 14 of the pool, in 14 games' in html
    assert html.count('class="sd-row') == 31  # header + 30 teams


def test_other_dates_work_but_are_noindex(season):
    r = get(season, '/13-run-pool-standings/2026-04-09')
    assert r.status_code == 200 and 'content="noindex, follow"' in r.get_data(as_text=True)


def test_dates_outside_the_stored_season(season):
    for bad in ('nope', '2026-02-30'):
        assert get(season, f'/13-run-pool-standings/{bad}').status_code == 404
    for path, to in (('2026-03-01', '/13-run-pool-standings/2026-03-25'), ('2026-09-01', '/13-run-pool-results'),
                     ('2019-05-01', '/13-run-pool-results'), ('20260401', '/13-run-pool-standings/2026-04-01')):
        r = get(season, f'/13-run-pool-standings/{path}')
        assert r.status_code in (301, 302) and r.headers['Location'].endswith(to), path


def test_results_hub_and_picker(season):
    html = get(season, '/13-run-pool-results').get_data(as_text=True)
    assert '13 run pool results 2026</h1>' in html and 'Toronto Blue Jays' in html
    assert 'href="/13-run-pool-standings/2026-05-01"' in html
    r = get(season, '/13-run-pool-results?start=2026-04-09')
    assert r.status_code == 302 and r.headers['Location'].endswith('/13-run-pool-standings/2026-04-09')
    r = get(season, '/13-run-pool-results?start=//evil.com')
    assert r.status_code == 302 and r.headers['Location'].endswith('/13-run-pool-results')


def test_sitemap_lists_only_indexable_start_dates(season):
    xml = get(season, '/sitemap.xml').get_data(as_text=True)
    assert '/13-run-pool-results<' in xml and '/13-run-pool-standings/2026-03-25<' in xml
    assert xml.count('/13-run-pool-standings/') == 3


def test_pages_never_start_a_backfill_and_work_with_no_data(client, monkeypatch):
    monkeypatch.setattr(appmod, 'ensure_league_season', lambda *a, **k: pytest.fail('started a backfill'))
    assert get(client, '/13-run-pool-results').status_code == 200
    assert get(client, '/13-run-pool-standings/2026-04-01').status_code == 302
    assert '/13-run-pool-standings/' not in get(client, '/sitemap.xml').get_data(as_text=True)


def test_tracker_links_to_start_dates(season, monkeypatch):
    monkeypatch.setattr(appmod, 'ensure_league_season', lambda *a, **k: True)
    html = get(season, '/13-run-pool-standings-today').get_data(as_text=True)
    assert 'When did your pool start?' in html and 'href="/13-run-pool-results"' in html


def test_hub_never_calls_a_leader_the_winner(season, monkeypatch):
    path = '/13-run-pool-results'
    monkeypatch.setattr(appmod, 'season_is_over', lambda *a, **k: True)
    db.session.add(LeagueScore(game_pk=9999, game_date=date(2026, 6, 1), season=2026, team='SEA', runs=4))
    db.session.commit()
    assert 'No winner (closest: Seattle Mariners, 1 of 14)' in get(season, path).get_data(as_text=True)
    monkeypatch.setattr(appmod, 'season_is_over', lambda *a, **k: False)
    assert 'Seattle Mariners leads (1 of 14)' in get(season, path).get_data(as_text=True)
