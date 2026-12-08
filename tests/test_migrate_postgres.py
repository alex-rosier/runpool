"""SQLite -> Postgres copy (tools/migrate_to_postgres.py). Runs only when TEST_DATABASE_URI points at Postgres."""
import os, sqlite3, subprocess, sys, tempfile
import pytest

PG = os.environ.get('TEST_DATABASE_URI', '')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pytestmark = pytest.mark.skipif(not PG.startswith('postgres'), reason='needs TEST_DATABASE_URI=postgresql://...')


def run(*args):
    return subprocess.run([sys.executable, 'tools/migrate_to_postgres.py', *args], cwd=ROOT,
                          capture_output=True, text=True, env=dict(os.environ, SECRET_KEY='t'))


def make_sqlite():
    path = os.path.join(tempfile.mkdtemp(), 'old.db')
    env = dict(os.environ, DATABASE_URI=f'sqlite:///{path}', SECRET_KEY='t')
    code = (
        "import app as m\nfrom datetime import datetime\nfrom sqlalchemy import text\n"
        "with m.app.app_context():\n"
        "    u=m.User(name='A',email='a@x.co',password='p'*60); m.db.session.add(u); m.db.session.commit()\n"
        "    g=m.Game(pool_name='Office',start_date=datetime(2026,4,1),owner_id=u.id); m.db.session.add(g); m.db.session.commit()\n"
        "    p=m.Player(user_id=u.id,team_id=1,game_id=g.id); m.db.session.add(p); m.db.session.commit()\n"
        "    g.winner_player_id=p.id; m.db.session.commit()\n"
        "    with m.db.engine.begin() as c:\n"
        "        c.execute(text(\"INSERT INTO player (user_id, team_id, game_id, score) VALUES (77, 1, 999, 0)\"))\n"
    )
    subprocess.run([sys.executable, '-c', code], cwd=ROOT, env=env, check=True, capture_output=True)
    return path


def test_copy_keeps_ids_fixes_orphans_and_continues_sequences():
    src = make_sqlite()
    r = run('--source', f'sqlite:///{src}', '--target', PG, '--force')
    assert r.returncode == 0, r.stdout + r.stderr
    assert 'dropped, game_id=999 has no game' in r.stdout
    from sqlalchemy import create_engine, text
    with create_engine(PG).connect() as c:
        assert c.execute(text('SELECT winner_player_id FROM game WHERE id = 1')).scalar() == 1
        assert c.execute(text('SELECT COUNT(*) FROM player')).scalar() == 1
        assert c.execute(text("SELECT nextval(pg_get_serial_sequence('game', 'id'))")).scalar() == 2
    # A second run refuses rather than overwriting real data.
    again = run('--source', f'sqlite:///{src}', '--target', PG)
    assert again.returncode != 0 and 'Nothing changed' in (again.stdout + again.stderr)
