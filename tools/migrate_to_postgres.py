"""Copy every PoolDraft table from the SQLite file into an empty Postgres database.

Run it on Render (web service > Shell), where the SQLite file lives:

    python tools/migrate_to_postgres.py --source sqlite:////var/data/run_pool.db --target "$POSTGRES_URL"

What it does, in one transaction on the target (any error leaves Postgres untouched):
  1. Creates the app's tables in Postgres (the same models app.py uses).
  2. Refuses to run if the target already has pool data, unless --force (then it wipes the target first).
  3. Copies rows table by table, keeping every id, so links like /game/<token> and logins keep working.
     SQLite never enforced foreign keys, so rows pointing at something that no longer exists are fixed:
     a nullable link is cleared, a required one drops the row. Each fix is reported.
  4. Widens any text column whose SQLite data is longer than the model allows (SQLite ignores lengths).
  5. Resets every id counter so new rows continue after the copied ones.
  6. Checks row counts match, table by table, and prints a summary.

The SQLite file is only read, never changed. Use --dry-run to do everything and then roll back.
"""
import argparse
import os
import sys
from datetime import date, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def load_models():
    # Import the app against a throwaway in-memory database: we only need its table definitions.
    os.environ['DATABASE_URI'] = 'sqlite://'
    os.environ.setdefault('SECRET_KEY', 'migration')
    import app as appmod
    return appmod.db.metadata


def normalise(uri):
    return 'postgresql://' + uri[len('postgres://'):] if uri.startswith('postgres://') else uri


def parse_date(value, want_datetime):
    if value is None or isinstance(value, (date, datetime)):
        return value
    s = str(value).strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            d = datetime.strptime(s, fmt)
            return d if want_datetime else d.date()
        except ValueError:
            pass
    raise ValueError(f'unreadable date {value!r}')


def read_rows(src, table):
    """Read raw values (so odd SQLite date strings can't crash the read), then coerce by column type."""
    from sqlalchemy import Boolean, Date, DateTime, Integer, text
    cols = [c.name for c in table.columns]
    src_cols = {r[1] for r in src.execute(text(f'PRAGMA table_info("{table.name}")'))}
    present = [c for c in cols if c in src_cols]
    if not present:
        return []
    sel = ', '.join(f'"{c}"' for c in present)
    rows = []
    for raw in src.execute(text(f'SELECT {sel} FROM "{table.name}"')):
        row = {c: None for c in cols}
        for c, v in zip(present, raw):
            t = table.columns[c].type
            if isinstance(t, DateTime):
                v = parse_date(v, True)
            elif isinstance(t, Date):
                v = parse_date(v, False)
            elif isinstance(t, Boolean) and v is not None:
                v = bool(int(v)) if not isinstance(v, bool) else v
            elif isinstance(t, Integer) and v is not None and not isinstance(v, int):
                v = int(v)
            row[c] = v
        rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--source', required=True, help='sqlite:////var/data/run_pool.db')
    ap.add_argument('--target', required=True, help='Postgres URL (Render: the database\'s Internal Database URL)')
    ap.add_argument('--force', action='store_true', help='wipe the target first if it already has data')
    ap.add_argument('--dry-run', action='store_true', help='copy and check, then roll back')
    args = ap.parse_args()

    from sqlalchemy import String, create_engine, func, inspect, select, text

    metadata = load_models()
    if not args.source.startswith('sqlite:///'):
        sys.exit('--source must be a sqlite:/// URL')
    path = args.source[len('sqlite:///'):]
    if not os.path.exists(path):
        sys.exit(f'No SQLite file at {path}')
    target_url = normalise(args.target)
    if not target_url.startswith('postgresql://'):
        sys.exit('--target must be a postgres:// or postgresql:// URL')

    src_engine = create_engine(args.source)
    dst_engine = create_engine(target_url)
    src = src_engine.connect()
    src_tables = set(inspect(src_engine).get_table_names())
    model_tables = {t.name for t in metadata.sorted_tables}
    extra = sorted(src_tables - model_tables - {'sqlite_sequence'})
    if extra:
        print(f'Not copied (no model in app.py): {", ".join(extra)}')

    # Read everything first, then work out which rows' links still resolve.
    data = {t.name: (read_rows(src, t) if t.name in src_tables else []) for t in metadata.sorted_tables}
    ids = {name: {r['id'] for r in rows if 'id' in r} for name, rows in data.items()}
    fixes = []
    changed = True
    while changed:  # dropping a row can orphan rows that point at it, so repeat until stable
        changed = False
        for t in metadata.sorted_tables:
            keep = []
            for row in data[t.name]:
                drop = False
                for fk in t.foreign_keys:
                    col, ref_table = fk.parent.name, fk.column.table.name
                    v = row.get(col)
                    if v is None or v in ids.get(ref_table, set()):
                        continue
                    if fk.parent.nullable and not fk.parent.primary_key:
                        row[col] = None
                        fixes.append(f'{t.name} id={row.get("id")}: cleared {col}={v} (no {ref_table} {v})')
                    else:
                        drop = True
                        fixes.append(f'{t.name} id={row.get("id", "-")}: dropped, {col}={v} has no {ref_table}')
                        break
                if drop:
                    changed = True
                    if 'id' in row:
                        ids[t.name].discard(row['id'])
                else:
                    keep.append(row)
            data[t.name] = keep

    with dst_engine.connect() as dst:
        trans = dst.begin()
        try:
            metadata.create_all(dst)
            existing = {t.name: dst.execute(select(func.count()).select_from(t)).scalar() for t in metadata.sorted_tables}
            if any(existing.get(n) for n in ('user', 'game', 'player')):
                if not args.force:
                    sys.exit('Target already has users/pools. Nothing changed. Re-run with --force to replace them.')
            if any(existing.values()):
                names = ', '.join(f'"{t.name}"' for t in metadata.sorted_tables)
                dst.execute(text(f'TRUNCATE {names} RESTART IDENTITY CASCADE'))

            # SQLite ignores String(n) limits; widen any column whose real data is longer.
            for t in metadata.sorted_tables:
                for c in t.columns:
                    if isinstance(c.type, String) and getattr(c.type, 'length', None):
                        longest = max((len(r[c.name]) for r in data[t.name] if isinstance(r.get(c.name), str)), default=0)
                        if longest > c.type.length:
                            dst.execute(text(f'ALTER TABLE "{t.name}" ALTER COLUMN "{c.name}" TYPE TEXT'))
                            fixes.append(f'{t.name}.{c.name}: widened to TEXT (longest value {longest} > {c.type.length})')

            # game.winner_player_id points at player, which points back at game: insert games without it,
            # then fill it in once players exist.
            winners = {r['id']: r['winner_player_id'] for r in data.get('game', []) if r.get('winner_player_id')}
            for t in metadata.sorted_tables:
                rows = data[t.name]
                if t.name == 'game':
                    rows = [dict(r, winner_player_id=None) for r in rows]
                for i in range(0, len(rows), 1000):
                    dst.execute(t.insert(), rows[i:i + 1000])
            game = metadata.tables['game']
            for gid, pid in winners.items():
                dst.execute(game.update().where(game.c.id == gid).values(winner_player_id=pid))

            # Continue id counters after the copied rows.
            for t in metadata.sorted_tables:
                if 'id' in t.columns and t.columns['id'].primary_key:
                    seq = dst.execute(text("SELECT pg_get_serial_sequence(:t, 'id')"), {'t': f'"{t.name}"'}).scalar()
                    if seq:
                        dst.execute(text(f'SELECT setval(:s, COALESCE((SELECT MAX(id) FROM "{t.name}"), 0) + 1, false)'), {'s': seq})

            # Check every table landed whole.
            print(f'\n{"table":<24}{"sqlite":>8}{"postgres":>10}')
            ok = True
            for t in metadata.sorted_tables:
                before = src.execute(text(f'SELECT COUNT(*) FROM "{t.name}"')).scalar() if t.name in src_tables else 0
                after = dst.execute(select(func.count()).select_from(t)).scalar()
                expected = len(data[t.name])
                flag = '' if after == expected else '  <-- MISMATCH'
                ok = ok and after == expected
                print(f'{t.name:<24}{before:>8}{after:>10}{flag}')
            if fixes:
                print(f'\n{len(fixes)} fix(es) for rows SQLite let through:')
                for f in fixes[:200]:
                    print('  ' + f)
                if len(fixes) > 200:
                    print(f'  ... and {len(fixes) - 200} more')
            if not ok:
                raise RuntimeError('Row counts do not match; rolled back.')
            if args.dry_run:
                trans.rollback()
                print('\nDry run: everything checked out, and nothing was saved.')
            else:
                trans.commit()
                print('\nDone. Postgres has the data. Next: set DATABASE_URI to this URL in Render.')
        except SystemExit:
            trans.rollback()
            raise
        except Exception:
            trans.rollback()
            raise


if __name__ == '__main__':
    main()
