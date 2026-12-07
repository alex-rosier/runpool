"""Homepage tests: new page renders with real signup links and real data; classic page still works."""
import os

os.environ['DATABASE_URI'] = 'sqlite://'
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db


@pytest.fixture()
def client():
    app.config['SESSION_COOKIE_SECURE'] = False
    with app.app_context():
        db.drop_all()
        db.create_all()
        appmod.create_tables()
    return app.test_client()


def test_homepage_renders_with_signup_links(client):
    r = client.get('/home', headers={'Host': 'pooldraft.co'})
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert html.count('href="/auth/google"') >= 3
    assert 'href="/register_email"' in html
    assert 'href="/login"' in html
    assert 'Retrosheet' in html
    assert 'never handles entry fees' in html


def test_homepage_has_no_fake_social_proof(client):
    html = client.get('/home', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    for fake in ('3,500', 'reviews', 'testimonial'):
        assert fake not in html


def test_homepage_odds_come_from_team_data(client):
    data = appmod.load_team_stats()['teams']
    best = max(appmod.TEAM_NAMES, key=lambda t: data[t]['win_share_recent'])
    html = client.get('/home', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert appmod.TEAM_NAMES[best] in html
    assert '%.1f%%' % data[best]['win_share_recent'] in html


def test_classic_homepage_still_available(client):
    r = client.get('/home?classic=1', headers={'Host': 'pooldraft.co'})
    assert r.status_code == 200
    assert 'hp-hero' not in r.get_data(as_text=True)
