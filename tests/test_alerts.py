"""Team alerts: confirm first, one email per new number, a final email, and stop."""
import os
from datetime import date, datetime

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, User, Game, Player, NonRegisteredPlayer, Team, GameScore, TeamAlert, send_team_alerts


@pytest.fixture()
def pool(monkeypatch):
    app.config['SESSION_COOKIE_SECURE'] = False
    app.config['MAIL_USERNAME'] = 'resend'; app.config['MAIL_PASSWORD'] = 'x'
    outbox = []
    monkeypatch.setattr(appmod.mail, 'send', lambda msg: outbox.append(msg))
    with app.app_context():
        db.drop_all(); db.create_all(); appmod.create_tables()
        owner = User(name='Owner', email='owner@example.test', password='x' * 60)
        db.session.add(owner); db.session.commit()
        g = Game(pool_name='Office', start_date=datetime(2026, 4, 1), owner_id=owner.id)
        db.session.add(g); db.session.commit()
        tor = Team.query.filter_by(name='TOR').first()
        nr = NonRegisteredPlayer(name='Mike', team_id=tor.id); db.session.add(nr); db.session.commit()
        p = Player(non_registered_player_id=nr.id, team_id=tor.id, game_id=g.id); db.session.add(p); db.session.commit()
        db.session.add(GameScore(team_id=tor.id, game_id=g.id, api_game_id=1, score=3, date=date(2026, 4, 2), final=True))
        db.session.commit()
        ids = dict(game=g.id, token=g.token, player=p.id, tor=tor.id, owner=owner.id)
    yield app.test_client(), ids, outbox
    app.config['MAIL_USERNAME'] = None; app.config['MAIL_PASSWORD'] = None


def add_score(ids, score, day, pk):
    with app.app_context():
        db.session.add(GameScore(team_id=ids['tor'], game_id=ids['game'], api_game_id=pk, score=score, date=date(2026, 4, day), final=True))
        db.session.commit()


def subscribe(c, ids, email='fan@example.test'):
    return c.post(f"/game/{ids['token']}/alerts", data={'player_id': ids['player'], 'email': email})


def test_standings_show_alert_form_and_start_your_own(pool):
    c, ids, _ = pool
    html = c.get(f"/game/{ids['token']}/scorecard").get_data(as_text=True)
    assert 'Email Me Updates' in html and 'Mike · Toronto Blue Jays' in html
    assert 'Start Your Own Pool' in html and "start_pool_click" in html and '/create_game?' in html


def test_signup_needs_confirmation_then_emails_only_new_numbers(pool):
    c, ids, outbox = pool
    r = subscribe(c, ids)
    assert r.status_code == 302 and 'alert=sent' in r.location
    assert len(outbox) == 1 and 'Confirm alerts for the Toronto Blue Jays' in outbox[0].subject
    with app.app_context():
        assert send_team_alerts() == 0  # unconfirmed: nothing sent
        token = TeamAlert.query.one().token
    assert 'pooldraft.co/alerts/confirm/' in outbox[0].body
    assert "You're set" in c.get(f'/alerts/confirm/{token}').get_data(as_text=True)
    outbox.clear()
    with app.app_context():
        assert send_team_alerts() == 0  # 3 was already on the card when they confirmed
    add_score(ids, 7, 3, 2)
    add_score(ids, 15, 4, 3)  # over 13: never counts
    with app.app_context():
        assert send_team_alerts() == 1
        assert send_team_alerts() == 0  # no repeat
    assert len(outbox) == 1
    m = outbox[0]
    assert m.subject == 'Toronto Blue Jays hit 7 · 2 of 14' and 'Still needs: 0, 1, 2, 4' in m.body
    assert 'List-Unsubscribe' in dict(m.extra_headers) and '/alerts/stop/' in m.body


def test_stop_ends_alerts_and_get_only_asks(pool):
    c, ids, outbox = pool
    subscribe(c, ids)
    with app.app_context():
        token = TeamAlert.query.one().token
    c.get(f'/alerts/confirm/{token}')
    assert 'Stop these alerts?' in c.get(f'/alerts/stop/{token}').get_data(as_text=True)
    with app.app_context():
        assert TeamAlert.query.one().active  # a link scanner opening the page changes nothing
    assert 'Alerts stopped' in c.post(f'/alerts/stop/{token}').get_data(as_text=True)
    outbox.clear()
    add_score(ids, 9, 5, 4)
    with app.app_context():
        assert send_team_alerts() == 0
    assert outbox == []


def test_final_email_once_when_pool_ends(pool):
    c, ids, outbox = pool
    subscribe(c, ids)
    with app.app_context():
        token = TeamAlert.query.one().token
    c.get(f'/alerts/confirm/{token}')
    outbox.clear()
    with app.app_context():
        g = Game.query.get(ids['game'])
        other = Team.query.filter_by(name='HOU').first()
        nr = NonRegisteredPlayer(name='Dana', team_id=other.id); db.session.add(nr); db.session.commit()
        winner = Player(non_registered_player_id=nr.id, team_id=other.id, game_id=g.id); db.session.add(winner); db.session.commit()
        g.status = 'completed'; g.winner_player_id = winner.id; g.winner_team_id = other.id
        db.session.commit()
        assert send_team_alerts() == 1
        assert send_team_alerts() == 0
    assert 'Office is over' in outbox[0].subject and 'Dana won with the Houston Astros' in outbox[0].body


def test_bad_input_honeypot_and_duplicates(pool):
    c, ids, outbox = pool
    assert 'alert=invalid' in c.post(f"/game/{ids['token']}/alerts", data={'player_id': ids['player'], 'email': 'nope'}).location
    assert 'alert=invalid' in c.post(f"/game/{ids['token']}/alerts", data={'player_id': 99999, 'email': 'a@b.co'}).location
    assert 'alert=sent' in c.post(f"/game/{ids['token']}/alerts", data={'player_id': ids['player'], 'email': 'a@b.co', 'website': 'spam'}).location
    with app.app_context():
        assert TeamAlert.query.count() == 0
    subscribe(c, ids, 'Fan@Example.test')
    subscribe(c, ids, 'fan@example.test')  # unconfirmed: resend, no second row
    with app.app_context():
        assert TeamAlert.query.count() == 1
        token = TeamAlert.query.one().token
    c.get(f'/alerts/confirm/{token}')
    assert 'alert=exists' in subscribe(c, ids, 'FAN@example.test').location


def test_removing_player_or_pool_removes_alerts(pool):
    c, ids, _ = pool
    subscribe(c, ids)
    with c.session_transaction() as s:
        s['_user_id'] = str(ids['owner'])
    assert c.post(f"/game/{ids['game']}/delete_player/{ids['player']}").status_code == 302
    with app.app_context():
        assert TeamAlert.query.count() == 0 and Player.query.get(ids['player']) is None
    assert c.post(f"/game/{ids['game']}/delete").status_code == 302
    with app.app_context():
        assert Game.query.get(ids['game']) is None


def test_no_form_when_email_is_not_set_up(pool):
    c, ids, _ = pool
    app.config['MAIL_USERNAME'] = None
    assert 'Email Me Updates' not in c.get(f"/game/{ids['token']}/scorecard").get_data(as_text=True)
