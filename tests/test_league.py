"""League tracker (/13-run-pool-standings-today): storage filters and back-to-back pool replay."""
import os
from datetime import date, timedelta

os.environ['DATABASE_URI'] = 'sqlite://'
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, LeagueScore


@pytest.fixture()
def ctx():
    with app.app_context():
        db.drop_all()
        db.create_all()
        appmod.create_tables()
        yield
        db.session.remove()


def g(pk, away, ar, home, hr, day='2026-04-01', status='Final', game_type='R'):
    return {'game_id': pk, 'status': status, 'game_type': game_type, 'game_date': day,
            'away_name': away, 'away_score': ar, 'home_name': home, 'home_score': hr}


def test_store_keeps_only_final_regular_season_and_dedupes(ctx):
    sched = [g(1, 'Boston Red Sox', 3, 'New York Yankees', 2),
             g(2, 'Chicago Cubs', 5, 'Athletics', 4, status='In Progress'),
             g(3, 'Texas Rangers', 1, 'Houston Astros', 0, game_type='S')]
    assert appmod.store_league_schedule(sched) == 2
    assert appmod.store_league_schedule(sched) == 0
    assert {(r.team, r.runs) for r in LeagueScore.query.all()} == {('BOS', 3), ('NYY', 2)}


def test_pool_ends_when_a_team_collects_all_14_and_next_pool_starts():
    d0 = date(2026, 3, 26)
    rows = [(d0 + timedelta(days=i), 'TOR', i) for i in range(14)]           # TOR completes on day 14
    rows += [(d0 + timedelta(days=i), 'NYY', 2) for i in range(14)]
    rows += [(d0 + timedelta(days=14), 'TOR', 7), (d0 + timedelta(days=14), 'NYY', 0)]
    rows.sort()
    finished, current = appmod.league_pools(rows)
    assert len(finished) == 1
    assert finished[0]['winners'] == ['TOR'] and finished[0]['days'] == 14 and finished[0]['games'] == 14
    assert current['start'] == d0 + timedelta(days=14)
    assert current['hits'] == {'TOR': {7}, 'NYY': {0}}


def test_same_day_finish_goes_to_fewer_games():
    d0 = date(2026, 4, 1)
    rows = []
    for i in range(14):
        rows.append((d0 + timedelta(days=i), 'TOR', i))
        rows.append((d0 + timedelta(days=i), 'BOS', i))
    rows.append((d0, 'BOS', 15))  # doubleheader: BOS has played one more game
    finished, _ = appmod.league_pools(sorted(rows))
    assert finished[0]['winners'] == ['TOR']


def test_runs_over_13_count_as_games_not_numbers():
    finished, current = appmod.league_pools([(date(2026, 4, 1), 'LAD', 15)])
    assert not finished and current['gp']['LAD'] == 1 and 'LAD' not in current['hits']


def test_tracker_page_renders_with_data(ctx):
    appmod.store_league_schedule([g(1, 'Boston Red Sox', 3, 'New York Yankees', 2, day='2026-06-01')])
    html = app.test_client().get('/13-run-pool-standings-today', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert '13 run pool standings today' in html.lower()
    assert 'Boston Red Sox' in html
