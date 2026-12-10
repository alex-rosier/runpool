"""G1 Opening Day reminder list: double opt-in, honeypot, stop link, campaign sends once, organizers included."""
import os
from datetime import date, datetime

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, User, Game, ReminderSignup


@pytest.fixture()
def env(monkeypatch):
    app.config['SESSION_COOKIE_SECURE'] = False
    app.config['MAIL_USERNAME'] = 'resend'; app.config['MAIL_PASSWORD'] = 'x'
    outbox = []
    monkeypatch.setattr(appmod.mail, 'send', lambda msg: outbox.append(msg))
    monkeypatch.setattr(appmod, 'reminder_window', lambda today=None: True)
    with app.app_context():
        db.drop_all(); db.create_all(); appmod.create_tables()
    yield app.test_client(), outbox
    app.config['MAIL_USERNAME'] = None; app.config['MAIL_PASSWORD'] = None


PAGES = ['/', '/13-run-pool-rules', '/13-run-pool-sheet', '/13-run-pool/new-york-yankees',
         '/13-run-pool-history', '/how-to-run-a-13-run-pool']


def test_form_on_content_pages_in_window(env):
    c, _ = env
    for path in PAGES:
        html = c.get(path).get_data(as_text=True)
        assert 'action="/remind-me"' in html and f'name="next" value="{path}"' in html, path


def test_form_hidden_outside_window(env, monkeypatch):
    c, _ = env
    monkeypatch.setattr(appmod, 'reminder_window', lambda today=None: False)
    assert 'action="/remind-me"' not in c.get('/13-run-pool-rules').get_data(as_text=True)


def test_window_dates():
    od = appmod.OPENING_DAY
    assert appmod.reminder_window(date(od.year - 1, 12, 9))
    assert not appmod.reminder_window(od)
    assert not appmod.reminder_window(date(od.year - 1, 7, 1))


def test_signup_confirm_and_stop(env):
    c, outbox = env
    r = c.post('/remind-me', data={'email': 'Fan@Example.test', 'next': '/13-run-pool-rules'})
    assert r.status_code == 302 and r.headers['Location'].endswith('/13-run-pool-rules?remind=sent#remind')
    assert len(outbox) == 1 and 'Confirm here' in outbox[0].body
    with app.app_context():
        row = ReminderSignup.query.one()
        assert row.email == 'fan@example.test' and not row.confirmed and row.source == '/13-run-pool-rules'
        token = row.token
    assert 'Check your inbox' in c.get('/13-run-pool-rules?remind=sent').get_data(as_text=True)
    assert "You're on the list" in c.get(f'/remind-me/confirm/{token}').get_data(as_text=True)
    # signing up again once confirmed sends nothing new
    r = c.post('/remind-me', data={'email': 'fan@example.test', 'next': '/'})
    assert 'remind=exists' in r.headers['Location'] and len(outbox) == 1
    assert 'Stop Opening Day reminders?' in c.get(f'/remind-me/stop/{token}').get_data(as_text=True)
    c.post(f'/remind-me/stop/{token}')
    with app.app_context():
        assert ReminderSignup.query.one().active is False


def test_bad_input_honeypot_and_open_redirect(env):
    c, outbox = env
    assert 'remind=invalid' in c.post('/remind-me', data={'email': 'nope', 'next': '/'}).headers['Location']
    c.post('/remind-me', data={'email': 'bot@example.test', 'website': 'spam', 'next': '/'})
    r = c.post('/remind-me', data={'email': 'x@example.test', 'next': '//evil.example/'})
    assert r.headers['Location'].startswith('/?remind=')
    with app.app_context():
        assert ReminderSignup.query.filter_by(email='bot@example.test').first() is None


def test_campaign_sends_once_and_includes_organizers(env):
    c, outbox = env
    with app.app_context():
        owner = User(name='Org', email='Org@Example.test', password='x' * 60)
        db.session.add(owner); db.session.commit()
        db.session.add(Game(pool_name='Office', start_date=datetime(2026, 4, 1), owner_id=owner.id))
        db.session.add(ReminderSignup(email='fan@example.test', token='t1', confirmed=True))
        db.session.add(ReminderSignup(email='pending@example.test', token='t2', confirmed=False))
        db.session.add(ReminderSignup(email='stopped@example.test', token='t3', confirmed=True, active=False))
        db.session.commit()
        assert appmod.send_reminder_campaign('feb20', delay=0) == (2, 0)
        sent_to = sorted(m.recipients[0] for m in outbox)
        assert sent_to == ['fan@example.test', 'org@example.test']
        assert all('List-Unsubscribe' in m.extra_headers and '/remind-me/stop/' in m.body for m in outbox)
        assert 'utm_campaign=feb20' in outbox[0].body
        assert appmod.send_reminder_campaign('feb20', delay=0) == (0, 0)  # nobody gets it twice
        assert appmod.send_reminder_campaign('mar18', delay=0) == (2, 0)


def test_admin_reminders_page_is_admin_only(env, monkeypatch):
    c, _ = env
    monkeypatch.setenv('ADMIN_EMAILS', 'boss@example.test')
    from flask_bcrypt import generate_password_hash
    with app.app_context():
        for e in ('boss@example.test', 'nobody@example.test'):
            db.session.add(User(name=e, email=e, password=generate_password_hash('pw123456').decode()))
        db.session.commit()
    c.post('/login', data={'email': 'nobody@example.test', 'password': 'pw123456'})
    assert c.get('/admin/reminders').status_code == 404
    c.get('/logout')
    c.post('/login', data={'email': 'boss@example.test', 'password': 'pw123456'})
    html = c.get('/admin/reminders').get_data(as_text=True)
    assert 'Opening Day reminders' in html and 'Type SEND' in html
    assert 'type SEND' in c.post('/admin/reminders', data={'campaign': 'feb20', 'confirm': 'no'}).get_data(as_text=True)
