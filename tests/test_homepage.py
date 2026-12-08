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
    assert html.count('href="/start"') >= 3
    assert 'Start a Pool for Free' in html and 'Sign up with email' not in html
    assert '<details open><summary>' in html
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


def test_start_page_offers_google_and_email(client):
    html = client.get('/start', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert 'href="/auth/google"' in html and 'action="/register"' in html


def test_homepage_countdown_and_league_band(client):
    from datetime import date
    html = client.get('/home', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert 'Opening Day is' not in html and 'hp-board' not in html and '/14</small>' not in html.split('hp-league')[0]
    assert 'Make this MLB season the best one yet' in html
    assert 'is-new' not in html  # no lime highlight in the hero
    assert 'league-wide pool' not in html  # no data yet: band hidden
    with appmod.app.app_context():
        appmod.store_league_schedule([{'game_id': 1, 'status': 'Final', 'game_type': 'R', 'game_date': '2026-09-27',
                                       'away_name': 'Boston Red Sox', 'away_score': 3, 'home_name': 'New York Yankees', 'home_score': 2}])
    html = client.get('/home', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert 'league-wide pool' not in html  # band removed from the homepage by request
    assert 'Dana won the pool!' in html and 'What is a 13 run pool?' in html
