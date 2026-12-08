"""Standings page: order, ties, new-last-night marks, winner banner; no classic view."""
import os, json
from datetime import datetime, date

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, Game, Player, NonRegisteredPlayer, Team, GameScore


def tid(abbrev):
    return Team.query.filter_by(name=abbrev).first().id


def add(game_id, name, abbrev):
    n = NonRegisteredPlayer(name=name, team_id=tid(abbrev))
    db.session.add(n); db.session.flush()
    p = Player(non_registered_player_id=n.id, team_id=tid(abbrev), game_id=game_id)
    db.session.add(p); db.session.flush()
    return p


def score(game_id, abbrev, runs, day, api_id):
    db.session.add(GameScore(team_id=tid(abbrev), game_id=game_id, api_game_id=api_id, score=runs, date=day, final=True))


@pytest.fixture()
def pool():
    app.config['SESSION_COOKIE_SECURE'] = False
    with app.app_context():
        db.drop_all(); db.create_all(); appmod.create_tables()
        g = Game(pool_name='Office', start_date=datetime(2027, 3, 25))
        db.session.add(g); db.session.commit()
        add(g.id, 'Ann', 'NYY'); add(g.id, 'Bo', 'BOS'); add(g.id, 'Cy', 'TOR')
        api = 1
        for i, r in enumerate([1, 2, 3]):          # NYY: 3 numbers in 3 games
            score(g.id, 'NYY', r, date(2027, 3, 26 + i), api); api += 1
        for i, r in enumerate([1, 2, 3, 3, 2]):    # BOS: 3 numbers in 5 games -> ranks below NYY
            score(g.id, 'BOS', r, date(2027, 3, 26 + min(i, 3)), api); api += 1
        score(g.id, 'TOR', 5, date(2027, 3, 26), api); api += 1
        score(g.id, 'TOR', 15, date(2027, 3, 29), api); api += 1   # over 13: no hit
        score(g.id, 'NYY', 3, date(2027, 3, 29), api); api += 1    # repeat on latest day: not "new"
        db.session.commit()
        yield g.id, g.token


def test_order_ties_and_new_marks(pool):
    gid, _ = pool
    if True:  # the fixture keeps one app context (and session) open for the whole test
        rows, latest = appmod.build_standings(Game.query.get(gid))
        assert latest == date(2027, 3, 29)
        assert [r['name'] for r in rows] == ['Ann', 'Bo', 'Cy']
        ann, bo, cy = rows
        assert ann['count'] == 3 and bo['count'] == 3 and ann['rank'] == 1 and bo['rank'] == 2  # fewer games ranks higher
        assert cy['hits'] == {5}  # 15 runs never counts


def test_new_is_only_first_time_on_latest_day(pool):
    gid, _ = pool
    if True:  # the fixture keeps one app context (and session) open for the whole test
        rows, _ = appmod.build_standings(Game.query.get(gid))
        by = {r['name']: r for r in rows}
        assert by['Bo']['new'] == set() and by['Ann']['new'] == set()


def test_tie_rank_label(pool):
    gid, token = pool
    if True:  # the fixture keeps one app context (and session) open for the whole test
        add(gid, 'Di', 'LAD')
        api = 900
        for i, r in enumerate([1, 2, 3, 3]):   # 3 numbers in 4 games, same as Ann
            score(gid, 'LAD', r, date(2027, 3, 26 + i), api + i)
        db.session.commit()
        rows, _ = appmod.build_standings(Game.query.get(gid))
        top = [r for r in rows if r['rank'] == 1]
        assert len(top) == 2 and all(r['tied'] for r in top)
    html = app.test_client().get(f'/game/{token}/scorecard').get_data(as_text=True)
    assert 'T-1' in html


def test_page_renders_without_print_or_classic_link(pool):
    _, token = pool
    c = app.test_client()
    html = c.get(f'/game/{token}/scorecard').get_data(as_text=True)
    assert 'Office' in html and 'window.print' not in html and 'Classic view' not in html and 'Archivo' in html
    assert 'sd-ad' not in html  # ads hidden until ADS_ENABLED
    assert 'Classic view' not in c.get(f'/game/{token}/scorecard?classic=1').get_data(as_text=True)


def test_winner_banner(pool):
    gid, token = pool
    if True:  # the fixture keeps one app context (and session) open for the whole test
        g = Game.query.get(gid)
        p = Player.query.filter_by(game_id=gid, team_id=tid('NYY')).first()
        g.status = 'completed'; g.winner_player_id = p.id; g.winner_team_id = p.team_id
        g.end_date = datetime(2027, 5, 10); g.tiebreaker_notes = json.dumps({'games_played': 45})
        db.session.commit()
    html = app.test_client().get(f'/game/{token}/scorecard').get_data(as_text=True)
    assert 'Pool winner' in html and 'Ann' in html and 'in 45 games' in html and 'Day 47' in html
