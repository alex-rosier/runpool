"""Site tests: canonical redirects, SEO files, analytics tag, admin stats access."""
import os

os.environ['DATABASE_URI'] = os.environ.get('TEST_DATABASE_URI', 'sqlite://')
os.environ.setdefault('SECRET_KEY', 'test')

import pytest
import app as appmod
from app import app, db, User


@pytest.fixture()
def client():
    app.config['SESSION_COOKIE_SECURE'] = False
    with app.app_context():
        db.drop_all()
        db.create_all()
        appmod.create_tables()
    return app.test_client()


@pytest.mark.parametrize('host', ['pools.calculatorwise.com', 'www.pooldraft.co'])
def test_legacy_hosts_redirect_to_pooldraft(client, host):
    r = client.get('/home?x=1', headers={'Host': host})
    assert r.status_code == 301
    assert r.headers['Location'] == 'https://pooldraft.co/?x=1'


def test_canonical_host_is_served(client):
    assert client.get('/', headers={'Host': 'pooldraft.co'}).status_code == 200


def test_robots_and_sitemap(client):
    robots = client.get('/robots.txt').get_data(as_text=True)
    assert 'Sitemap: https://pooldraft.co/sitemap.xml' in robots and 'Disallow: /game/' in robots
    sitemap = client.get('/sitemap.xml').get_data(as_text=True)
    assert '<loc>https://pooldraft.co/</loc>' in sitemap


def test_analytics_tag_and_meta_on_pages(client):
    html = client.get('/').get_data(as_text=True)
    assert 'G-01QFJ80D84' in html
    assert '<link rel="canonical" href="https://pooldraft.co/">' in html
    assert 'favicon-48.png' in html


def test_admin_stats_requires_admin(client, monkeypatch):
    assert client.get('/admin/stats').status_code in (302, 401)  # not logged in
    with app.app_context():
        db.session.add(User(name='Admin', email='admin@example.test', password='x'))
        db.session.add(User(name='Other', email='other@example.test', password='x'))
        db.session.commit()
        admin_id = User.query.filter_by(email='admin@example.test').first().id
        other_id = User.query.filter_by(email='other@example.test').first().id
    monkeypatch.setenv('ADMIN_EMAILS', 'admin@example.test')
    with client.session_transaction() as s:
        s['_user_id'] = str(other_id)
    assert client.get('/admin/stats').status_code == 404
    with client.session_transaction() as s:
        s['_user_id'] = str(admin_id)
    r = client.get('/admin/stats')
    assert r.status_code == 200 and 'Accounts' in r.get_data(as_text=True)


def test_history_page_renders_and_is_in_sitemap(client):
    r = client.get('/13-run-pool-history')
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert '13 Run Pool History' in html and 'Retrosheet' in html
    assert html.count('<tr><td>') >= 30 + 14  # all 30 teams and every run total
    assert 'noindex' not in html
    assert '/13-run-pool-history' in client.get('/sitemap.xml').get_data(as_text=True)


def test_rules_page(client):
    r = client.get('/13-run-pool-rules')
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'FAQPage' in html and 'Tiebreakers' in html


def test_every_team_page_renders(client):
    for name, slug in appmod.app.jinja_env.globals.get('team_links', []) or [(None, appmod.team_slug(t)) for t in appmod.TEAM_NAMES]:
        r = client.get(f'/13-run-pool/{slug}')
        assert r.status_code == 200, slug
        assert 'Retrosheet' in r.get_data(as_text=True)
    assert client.get('/13-run-pool/not-a-team').status_code == 404


def test_sitemap_lists_team_and_rules_pages(client):
    xml = client.get('/sitemap.xml').get_data(as_text=True)
    assert '/13-run-pool-rules' in xml and '/13-run-pool/new-york-yankees' in xml and '/13-run-pool/st-louis-cardinals' in xml


def test_privacy_page_linked_and_in_sitemap(client):
    r = client.get('/privacy', headers={'Host': 'pooldraft.co'})
    assert r.status_code == 200 and 'adssettings.google.com' in r.get_data(as_text=True)
    assert 'href="/privacy"' in client.get('/13-run-pool-sheet', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert 'https://pooldraft.co/privacy<' in client.get('/sitemap.xml').get_data(as_text=True)


def test_old_home_url_redirects_to_root(client):
    r = client.get('/home?utm_source=x', headers={'Host': 'pooldraft.co'})
    assert r.status_code == 301 and r.headers['Location'].endswith('/?utm_source=x')


def test_one_nav_on_every_page_and_signed_in_order(client):
    """Every page uses templates/_nav.html (menu button on phones); signed-in order is My Pools, Rules, My Profile, New Pool."""
    for path in ('/', '/13-run-pool-rules', '/create_game', '/login'):
        html = client.get(path).get_data(as_text=True)
        assert html.count('class="pd-nav-toggle"') == 1 and 'nav.css' in html, path
        assert 'Log in</a>' in html and 'Start a Pool for Free</a>' in html
    with app.app_context():
        u = User(name='Sam', email='sam@example.test', password='x' * 60)
        db.session.add(u); db.session.commit(); uid = u.id
    with client.session_transaction() as s:
        s['_user_id'] = str(uid)
    for path in ('/13-run-pool-rules', '/dashboard', '/user_profile'):
        html = client.get(path).get_data(as_text=True)
        menu = html[html.index('id="pd-nav-menu"'):html.index('</nav>')]
        order = [menu.index(t) for t in ('My Pools</a>', 'Rules</a>', 'My Profile</a>', 'New Pool</a>')]
        assert order == sorted(order), path
        assert 'Live tracker' not in menu and 'Printable sheet' not in menu
    assert 'Log Out</a>' in client.get('/user_profile').get_data(as_text=True)


def test_adsense_script_on_homepage_only_when_configured(monkeypatch):
    from app import app
    c = app.test_client()
    assert 'adsbygoogle.js' not in c.get('/', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    monkeypatch.setenv('ADSENSE_CLIENT', 'ca-pub-123')
    html = c.get('/', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)
    assert 'adsbygoogle.js?client=ca-pub-123' in html


def test_adsense_accepts_bare_pub_id(monkeypatch):
    from app import app
    monkeypatch.setenv('ADSENSE_CLIENT', ' pub-987 ')
    c = app.test_client()
    assert c.get('/ads.txt', headers={'Host': 'pooldraft.co'}).get_data(as_text=True) == 'google.com, pub-987, DIRECT, f08c47fec0942fa0\n'
    assert 'client=ca-pub-987' in c.get('/', headers={'Host': 'pooldraft.co'}).get_data(as_text=True)


def test_no_internal_links_to_redirecting_start_url(client):
    """Search Console flagged 'Page with redirect': every page linked to /start (a 302). Link the wizard directly."""
    for path in ['/', '/13-run-pool-rules', '/13-run-pool-history', '/13-run-pool/new-york-yankees',
                 '/13-run-pool-sheet', '/how-to-run-a-13-run-pool', '/login']:
        html = client.get(path).get_data(as_text=True)
        assert 'href="/start' not in html, path
    assert client.get('/start').status_code == 302  # old links still work


def test_wizard_is_noindex_and_trailing_slash_redirects(client):
    assert 'content="noindex, follow"' in client.get('/create_game').get_data(as_text=True)
    r = client.get('/13-run-pool-rules/?a=1')
    assert r.status_code == 301 and r.headers['Location'].endswith('/13-run-pool-rules?a=1')
    assert client.get('/not-a-page/').status_code == 404


def test_team_pages_are_distinct(client):
    """Google picked other canonicals for near-identical team pages: each page needs its own FAQ, related
    teams and schema, and no shared 30-team link list."""
    import json, re
    a = client.get('/13-run-pool/new-york-yankees').get_data(as_text=True)
    b = client.get('/13-run-pool/colorado-rockies').get_data(as_text=True)
    for html, name in ((a, 'New York Yankees'), (b, 'Colorado Rockies')):
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
        types = {g['@type'] for g in ld['@graph']}
        assert types == {'BreadcrumbList', 'FAQPage'}
        assert f'Are the {name} a good team' in html
        assert html.count('href="/13-run-pool/') < 12  # division + closest odds, not all 30
    assert 'AL East' in a and 'NL West' in b and 'Boston Red Sox' in a


def test_team_page_shows_latest_tracked_season(client):
    from datetime import date, timedelta
    from app import LeagueScore
    with app.app_context():
        d0 = date(2026, 3, 26)
        for i, runs in enumerate(list(range(14)) + [13]):  # NYY: 0..13 in 14 games, then another 13
            db.session.add(LeagueScore(game_pk=1000 + i, game_date=d0 + timedelta(days=i), season=2026, team='NYY', runs=runs))
            db.session.add(LeagueScore(game_pk=1000 + i, game_date=d0 + timedelta(days=i), season=2026, team='OAK', runs=2))
        db.session.commit()
    a = client.get('/13-run-pool/new-york-yankees').get_data(as_text=True)
    assert 'The New York Yankees in 2026' in a and 'by <strong>April 8</strong>, in game 14' in a
    assert 'exactly 13 runs 2 times' in a and 'won 1 of them' in a
    ath = client.get('/13-run-pool/athletics').get_data(as_text=True)  # stored as OAK
    assert 'still missing' in ath and 'The Athletics in 2026' in ath


def test_llms_txt_and_home_schema(client):
    txt = client.get('/llms.txt').get_data(as_text=True)
    assert txt.startswith('# PoolDraft') and 'https://pooldraft.co/13-run-pool-rules' in txt and 'Retrosheet' in txt
    home = client.get('/').get_data(as_text=True)
    assert '"WebApplication"' in home and '"Organization"' in home


def test_every_team_page_linked_from_home_and_odds_hub(client):
    """Team pages need links from strong pages, not just the sitemap (Alex flagged this 2026-12-09)."""
    import re
    for path in ['/', '/13-run-pool-history']:
        html = client.get(path).get_data(as_text=True)
        slugs = set(re.findall(r'href="/13-run-pool/([a-z-]+)"', html))
        assert len(slugs) == 30, (path, len(slugs))


def test_indexnow_key_file_and_ping(client):
    r = client.get(f'/{appmod.INDEXNOW_KEY}.txt')
    assert r.status_code == 200 and r.get_data(as_text=True) == appmod.INDEXNOW_KEY
    calls = []

    class Resp:
        status_code = 202
    with app.test_request_context():
        urls = appmod.sitemap_urls()
        assert appmod.indexnow_ping(urls, post=lambda url, **kw: calls.append((url, kw)) or Resp()) == 202
    url, kw = calls[0]
    assert url == 'https://api.indexnow.org/indexnow' and kw['json']['host'] == 'pooldraft.co'
    assert 'https://pooldraft.co/13-run-pool/toronto-blue-jays' in kw['json']['urlList']
    assert appmod.indexnow_ping(['x'], post=lambda *a, **k: (_ for _ in ()).throw(OSError('down'))) is None


def test_ga_events_queued_on_signup_fire_on_next_page(client):
    r = client.post('/register', data={'name': 'Ana', 'email': 'ana@example.test', 'password': 'pw123456',
                                       'confirm_password': 'pw123456'}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "gtag('event', \"sign_up\", {\"method\": \"email\"})" in html
    assert 'sign_up' not in client.get('/13-run-pool-rules').get_data(as_text=True)  # fired once only
    assert "wizard_step" in client.get('/create_game').get_data(as_text=True)


def test_posthog_off_by_default_and_on_with_key(client, monkeypatch):
    assert 'posthog' not in client.get('/').get_data(as_text=True)
    monkeypatch.setenv('POSTHOG_KEY', 'phc_test123')
    for path in ['/', '/13-run-pool-rules', '/13-run-pool-standings-today', '/privacy']:
        html = client.get(path).get_data(as_text=True)
        assert 'https://us-assets.i.posthog.com/static/array.full.js' in html and '"phc_test123"' in html, path
    assert 'PostHog (product analytics' in client.get('/privacy').get_data(as_text=True)
