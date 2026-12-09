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
