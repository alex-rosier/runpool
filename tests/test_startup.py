"""Every model must be defined before startup runs create_tables(), or its table never exists in production."""
import os, subprocess, sys, tempfile


def test_fresh_database_gets_every_table_at_import():
    db = os.path.join(tempfile.mkdtemp(), 'fresh.db')
    env = dict(os.environ, DATABASE_URI=f'sqlite:///{db}', SECRET_KEY='t')
    out = subprocess.run([sys.executable, '-c', "import app\nfrom sqlalchemy import inspect\nwith app.app.app_context():\n    print(sorted(inspect(app.db.engine).get_table_names()))"],
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env,
                         capture_output=True, text=True)
    assert 'league_score' in out.stdout, out.stdout + out.stderr
