"""Scoring tests: run with `pytest` from the repo root. Uses an in-memory SQLite database."""
import os
from datetime import datetime

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, Game, Team, GameScore, Player, NonRegisteredPlayer, TeamGameRunTotal


def mlb(game_id, away, away_runs, home, home_runs, status='Final', when='2027-04-01T23:05:00Z'):
    return {'game_id': game_id, 'status': status, 'game_datetime': when,
            'away_name': away, 'away_score': away_runs, 'home_name': home, 'home_score': home_runs}


@pytest.fixture()
def pool():
    with app.app_context():
        db.drop_all()
        db.create_all()
        appmod.create_tables()
        g = Game(pool_name='Test', start_date=datetime(2027, 3, 31))
        db.session.add(g)
        db.session.commit()
        yield g.id
        db.session.remove()


def team_id(abbrev):
    return Team.query.filter_by(name=abbrev).first().id


def test_only_final_games_are_scored(pool):
    with app.app_context():
        sched = [mlb(1, 'Boston Red Sox', 3, 'New York Yankees', 2, status='In Progress'),
                 mlb(2, 'Chicago Cubs', 5, 'St. Louis Cardinals', 4, status='Final')]
        appmod.get_final_scores('04/01/2027', pool, mlb_schedule=sched)
        assert GameScore.query.count() == 2
        assert {s.score for s in GameScore.query.all()} == {5, 4}


def test_in_progress_then_final_stores_only_final(pool):
    with app.app_context():
        appmod.get_final_scores('04/01/2027', pool, mlb_schedule=[mlb(1, 'Boston Red Sox', 2, 'New York Yankees', 1, status='In Progress')])
        appmod.get_final_scores('04/01/2027', pool, mlb_schedule=[mlb(1, 'Boston Red Sox', 6, 'New York Yankees', 1)])
        bos = GameScore.query.filter_by(team_id=team_id('BOS')).all()
        assert [s.score for s in bos] == [6]


def test_athletics_are_scored(pool):
    with app.app_context():
        appmod.get_final_scores('04/01/2027', pool, mlb_schedule=[mlb(3, 'Athletics', 7, 'Seattle Mariners', 0)])
        assert GameScore.query.filter_by(team_id=team_id('OAK')).first().score == 7


def test_rerunning_does_not_duplicate(pool):
    with app.app_context():
        sched = [mlb(1, 'Boston Red Sox', 3, 'New York Yankees', 2)]
        for _ in range(3):
            appmod.get_final_scores('04/01/2027', pool, mlb_schedule=sched)
        assert GameScore.query.count() == 2


def test_games_before_pool_start_are_ignored(pool):
    with app.app_context():
        appmod.get_final_scores('03/30/2027', pool, mlb_schedule=[mlb(1, 'Boston Red Sox', 3, 'New York Yankees', 2, when='2027-03-30T23:05:00Z')])
        assert GameScore.query.count() == 0


def test_scores_over_13_never_count(pool):
    with app.app_context():
        nyy = team_id('NYY')
        p = NonRegisteredPlayer(name='Pat', team_id=nyy)
        db.session.add(p)
        db.session.commit()
        db.session.add(Player(non_registered_player_id=p.id, team_id=nyy, game_id=pool))
        db.session.commit()

        sched = [mlb(10, 'Boston Red Sox', 1, 'New York Yankees', 15), mlb(11, 'Boston Red Sox', 2, 'New York Yankees', 13, when='2027-04-02T23:05:00Z')]
        appmod.get_final_scores('04/01/2027', pool, mlb_schedule=sched)
        appmod.update_scorecard()
        appmod.update_player_scores()
        totals = {r.run_total for r in TeamGameRunTotal.query.filter_by(team_id=nyy)}
        assert totals == {13}
        assert NonRegisteredPlayer.query.get(p.id).score == 1


def add_player(pool, abbrev, name='Sam'):
    p = NonRegisteredPlayer(name=name, team_id=team_id(abbrev))
    db.session.add(p)
    db.session.commit()
    db.session.add(Player(non_registered_player_id=p.id, team_id=team_id(abbrev), game_id=pool))
    db.session.commit()


def test_winner_needs_all_14_numbers(pool):
    with app.app_context():
        add_player(pool, 'TEX')
        add_player(pool, 'HOU', 'Lee')
        # 13 of 14 numbers: no winner yet
        partial = [mlb(100 + r, 'Texas Rangers', r, 'Houston Astros', 0, when=f'2027-04-{r + 1:02d}T23:05:00Z') for r in range(13)]
        appmod.get_final_scores('04/13/2027', pool, mlb_schedule=partial)
        appmod.update_scorecard()
        assert appmod.evaluate_game_winner(pool) is None
        appmod.get_final_scores('04/14/2027', pool, mlb_schedule=[mlb(113, 'Texas Rangers', 13, 'Houston Astros', 0, when='2027-04-14T23:05:00Z')])
        appmod.update_scorecard()
        result = appmod.evaluate_game_winner(pool)
        assert result and result['winner_team_id'] == team_id('TEX')


def test_cron_endpoint_requires_secret(pool, monkeypatch):
    monkeypatch.setenv('CRON_SECRET', 'abc')
    monkeypatch.setattr(appmod, 'run_score_update_pipeline', lambda: {'games_processed': 0})
    c = app.test_client()
    assert c.post('/cron/update-scores').status_code == 401
    assert c.post('/cron/update-scores', headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert c.post('/cron/update-scores', headers={'Authorization': 'Bearer abc'}).status_code == 200


def test_pipeline_scores_today_and_rechecks_last_day(pool, monkeypatch):
    from datetime import timedelta
    today = datetime.now()
    with app.app_context():
        g = Game.query.get(pool)
        g.start_date = today - timedelta(days=1, hours=12)
        db.session.commit()
        add_player(pool, 'BOS')
        when = (today - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
        calls = []

        def fake_schedule(date, sportId):
            calls.append(date)
            if date == today.strftime('%m/%d/%Y'):
                return [mlb(500, 'Boston Red Sox', 4, 'New York Yankees', 2, when=when)]
            return []

        monkeypatch.setattr(appmod.statsapi, 'schedule', fake_schedule)
        appmod.run_score_update_pipeline()
        assert today.strftime('%m/%d/%Y') in calls
        assert GameScore.query.filter_by(team_id=team_id('BOS')).first().score == 4
        calls.clear()
        appmod.run_score_update_pipeline()
        assert today.strftime('%m/%d/%Y') in calls  # last scored day is rechecked
        assert GameScore.query.count() == 2


@pytest.mark.parametrize('path', ['/all_gamescores', '/test_gamescore', '/manual_update_all_scorecards', '/test_mlb_api'])
def test_debug_routes_are_gone(pool, path):
    assert app.test_client().get(path).status_code == 404


def test_spring_training_and_postseason_do_not_count(pool):
    with app.app_context():
        sched = [dict(mlb(10, 'Boston Red Sox', 4, 'New York Yankees', 1), game_type='S'),
                 dict(mlb(11, 'Chicago Cubs', 2, 'St. Louis Cardinals', 0), game_type='F'),
                 dict(mlb(12, 'Houston Astros', 9, 'Texas Rangers', 8), game_type='R')]
        appmod.get_final_scores('04/01/2027', pool, mlb_schedule=sched)
        assert {s.score for s in GameScore.query.all()} == {9, 8}


def test_night_game_before_start_date_does_not_count(pool):
    # Pool starts Mar 31. A Mar 30 night game starts after midnight UTC on Mar 31.
    with app.app_context():
        late = dict(mlb(20, 'Seattle Mariners', 3, 'Los Angeles Dodgers', 2, when='2027-03-31T02:10:00Z'),
                    game_type='R', game_date='2027-03-30')
        same_day = dict(mlb(21, 'Boston Red Sox', 5, 'New York Yankees', 4, when='2027-03-31T23:05:00Z'),
                        game_type='R', game_date='2027-03-31')
        appmod.get_final_scores('03/31/2027', pool, mlb_schedule=[late, same_day])
        assert {s.score for s in GameScore.query.all()} == {5, 4}
