"""Build the /13-run-pool-study data, charts and CSV from season score files.

Usage:
  python tools/study_fetch.py <scores_dir>
  python tools/data_study.py <scores_dir>
Writes static/data/study.json (every number on the page), static/study/*.png (shareable charts) and
static/study/13-run-pool-results-2000-2026.csv (one row per replayed pool).

Method: start a pool on every day of each season from Opening Day until 70 days before the season ends (same rule
as tools/history_sim.py, and it reproduces that file's results for the seasons both cover). The first team to
collect 0-13 wins; same-day finishes go to the team with fewer games; if still tied, the win is split.
2020 (60 games) is left out of the pools but counts in the run totals and droughts.
"""
import csv, glob, json, os, sys
import statistics as st
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUMS = frozenset(range(14))


def load(path):
    """[(date, team, runs)] for one season, oldest first."""
    rows = []
    for d, _pk, away, home, ar, hr in csv.reader(open(path)):
        d = date.fromisoformat(d)
        rows += [(d, away, int(ar)), (d, home, int(hr))]
    return sorted(rows, key=lambda r: r[0])


def replay(rows, start):
    """One pool from `start`. None if nobody finishes, else dict with the winner(s) and what everyone else lacked."""
    hits, games, done, end = defaultdict(set), Counter(), {}, None
    for d, team, runs in rows:
        if d < start:
            continue
        if end and d > end:
            break
        games[team] += 1
        if runs in NUMS and runs not in hits[team]:
            hits[team].add(runs)
            if len(hits[team]) == 14:
                done[team], end = (games[team], runs), d
    if not done:
        return None
    best = min(g for g, _ in done.values())
    winners = sorted(t for t, (g, _) in done.items() if g == best)
    return {'end': end, 'days': (end - start).days + 1, 'winners': winners, 'games': best,
            'last': [done[t][1] for t in winners], 'missing': {t: sorted(NUMS - hits[t]) for t in games if t not in done}}


def season(path):
    year, rows = int(os.path.basename(path)[:4]), load(path)
    first, last, pools = rows[0][0], rows[-1][0], []
    if year != 2020:
        for i in range((last - first).days - 69):
            start = first + timedelta(days=i)
            pools.append((start, replay(rows, start)))
    return year, rows, pools


def build(scores_dir):
    with ProcessPoolExecutor(min(6, os.cpu_count() or 2)) as ex:
        seasons = list(ex.map(season, sorted(glob.glob(os.path.join(scores_dir, '20*.csv')))))
    pools = [(y, s, p) for y, _, ps in seasons for s, p in ps]
    won = [x for x in pools if x[2]]
    n = len(won)
    days = sorted(p['days'] for _, _, p in won)
    teams = sorted({t for _, rows, _ in seasons for _, t, _ in rows})
    share, in_seasons, last, lacking, n_missing, rank_share = Counter(), defaultdict(set), Counter(), Counter(), Counter(), Counter()
    runs, thirteen_by_season, order = Counter(), {}, {}
    for y, rows, _ in seasons:
        total, played, t13 = Counter(), Counter(), Counter()
        for _, t, r in rows:
            runs[r] += 1
            total[t] += r
            played[t] += 1
            t13[t] += r == 13
        order[y] = sorted(teams, key=lambda t: -total[t] / played[t])  # best offense first
        if y != 2020:
            thirteen_by_season[y] = t13
    for y, _, p in won:
        for t, num in zip(p['winners'], p['last']):
            share[t] += 1 / len(p['winners'])
            in_seasons[t].add(y)
            last[num] += 1 / len(p['winners'])
            rank_share[order[y].index(t) + 1] += 1 / len(p['winners'])
        for miss in p['missing'].values():
            n_missing[len(miss)] += 1
            lacking.update(miss)
    losers = sum(n_missing.values())
    # Longest runs of games without scoring exactly 13, between two 13s (streaks carry across seasons).
    droughts, cur = [], {}
    for _, rows, _ in seasons:
        for d, t, r in rows:
            if r == 13:
                if t in cur:
                    droughts.append({'team': t, 'games': cur[t][1], 'from': cur[t][0].isoformat(), 'to': d.isoformat()})
                cur[t] = [d, 0]
            elif t in cur:
                cur[t][1] += 1
    droughts.sort(key=lambda x: -x['games'])
    total_runs = sum(runs.values())
    none13 = sum(t13[t] == 0 for t13 in thirteen_by_season.values() for t in teams)
    pct = lambda a, b, nd=1: round(100 * a / b, nd)
    buckets = [('Best offense', 1, 1), ('2nd to 5th', 2, 5), ('6th to 10th', 6, 10), ('11th to 15th', 11, 15),
               ('16th to 20th', 16, 20), ('21st to 30th', 21, 30)]
    decade = lambda a, b: st.median(p['days'] for y, _, p in won if a <= y <= b)
    data = {
        'first_season': seasons[0][0], 'last_season': seasons[-1][0], 'seasons_replayed': len({y for y, _, _ in pools}),
        'mlb_games': total_runs // 2, 'pools_started': len(pools), 'pools_won': n,
        'days': {'median': round(st.median(days)), 'p10': days[n // 10], 'p90': days[n * 9 // 10], 'min': days[0], 'max': days[-1]},
        'median_days_2000s': round(decade(2000, 2009)), 'median_days_2010s': round(decade(2010, 2019)), 'median_days_2020s': round(decade(2021, 2029)),
        'games_median': round(st.median(p['games'] for _, _, p in won)),
        'split_pct': pct(sum(len(p['winners']) > 1 for _, _, p in won), n),
        'team_share': {t: pct(share[t], n) for t in sorted(teams, key=lambda t: (-share[t], t))},
        'team_seasons_won': {t: len(in_seasons[t]) for t in teams},
        'last_number': {str(k): pct(last[k], n) for k in range(14)},
        'still_missing': {str(k): pct(lacking[k], losers) for k in range(14)},
        'one_away_avg': round(n_missing[1] / n, 1),
        'offense': [{'label': l, 'share': pct(sum(rank_share[i] for i in range(a, b + 1)), n),
                     'per_team': pct(sum(rank_share[i] for i in range(a, b + 1)), n * (b - a + 1))} for l, a, b in buckets],
        'run_pct': {**{str(k): pct(runs[k], total_runs, 2) for k in range(14)}, '14+': pct(sum(v for k, v in runs.items() if k > 13), total_runs, 2)},
        'games_per_13': round(total_runs / runs[13]), 'thirteens': runs[13],
        'team_seasons': len(thirteen_by_season) * 30, 'team_seasons_no_13': none13, 'no_13_pct': pct(none13, len(thirteen_by_season) * 30, 0),
        'droughts': droughts[:5],
        'fastest': min(({'days': p['days'], 'start': s.isoformat(), 'winners': p['winners']} for _, s, p in won), key=lambda x: x['days']),
        'slowest': max(({'days': p['days'], 'start': s.isoformat(), 'winners': p['winners']} for _, s, p in won), key=lambda x: x['days']),
    }
    return data, pools


# ---- charts: one measure each, so one hue; gray marks are context, green is the point of the chart ----
INK, MUTED, GREEN, GRAY, LINE = (11, 27, 43), (90, 107, 124), (11, 125, 62), (176, 189, 201), (226, 232, 239)


class Chart:
    def __init__(self, title, subtitle, h, years='MLB seasons 2000–2026, without 2020'):
        from PIL import Image, ImageDraw, ImageFont
        self.W, self.H = 1200, h
        self.img = Image.new('RGB', (self.W, h), (255, 255, 255))
        self.d = ImageDraw.Draw(self.img)
        font = lambda name: (lambda size: ImageFont.truetype(os.path.join(ROOT, 'static', 'fonts', name), size))
        self.bold, self.med = font('Inter-ExtraBold.otf'), font('Inter-Medium.otf')
        y = 44
        for line in title.split('\n'):
            self.text(60, y, line, self.bold(52)); y += 62
        for line in subtitle.split('\n'):
            self.text(60, y + 8, line, self.med(34), MUTED); y += 44
        self.top = y + 36
        self.bottom = h - 92
        self.text(60, h - 64, 'PoolDraft.co', self.bold(32), GREEN)
        self.text(self.W - 60, h - 62, years, self.med(28), MUTED, 'right')

    def text(self, x, y, s, font, fill=INK, align='left'):
        w = self.d.textlength(s, font=font)
        assert w <= self.W - 80, f'text too wide: {s}'
        self.d.text((x - (w if align == 'right' else w / 2 if align == 'center' else 0), y), s, font=font, fill=fill)

    def hbars(self, rows, label_w, size, fmt):
        """rows: (label, value, highlighted)"""
        step = (self.bottom - self.top) / len(rows)
        top = max(v for _, v, _ in rows)
        span = self.W - 60 - label_w - 60 - 170
        bar = min(44, step * .62)
        for i, (label, v, hot) in enumerate(rows):
            y = self.top + i * step + step / 2
            f, fb = self.med(size), self.bold(size)
            self.text(60 + label_w - 18, y - size * .62, label, f, INK, 'right')
            x0, w = 60 + label_w, max(3, span * v / top)
            self.d.rounded_rectangle((x0, y - bar / 2, x0 + w, y + bar / 2), radius=min(5, w / 2), fill=GREEN if hot else GRAY,
                                     corners=(False, True, True, False))
            self.text(x0 + w + 14, y - size * .62, fmt(v), fb)

    def columns(self, rows, fmt, hot):
        base, span = self.bottom - 56, self.bottom - 56 - self.top - 46
        step = (self.W - 120) / len(rows)
        top = max(v for _, v in rows)
        for i, (label, v) in enumerate(rows):
            x, w, h = 60 + i * step, step - 14, max(3, span * v / top)
            self.d.rounded_rectangle((x + 7, base - h, x + 7 + w, base), radius=min(5, h / 2), fill=GREEN if label in hot else GRAY,
                                     corners=(True, True, False, False))
            self.text(x + step / 2, base - h - 42, fmt(v), self.bold(30), INK, 'center')
            self.text(x + step / 2, base + 12, label, self.med(36), INK, 'center')
        self.d.line((60, base, self.W - 60, base), fill=LINE, width=2)

    def save(self, path):
        self.img.save(path, 'PNG', optimize=True)


def charts(data, names, out):
    os.makedirs(out, exist_ok=True)
    pc = lambda v: f'{v:.1f}%'
    dr = data['droughts']
    c = Chart(f"The {names[dr[0]['team']].split()[-1]} went {dr[0]['games']:,} regular-season\ngames without scoring exactly 13",
              'Longest regular-season streaks without a 13 since 2000', 720, 'MLB regular seasons 2000–2026')
    yr = lambda s: s[:4]
    c.hbars([(f"{names[x['team']].split()[-1] if x['team'] != 'CWS' else 'White Sox'} {yr(x['from'])}–{yr(x['to'])[2:]}", x['games'], i == 0)
             for i, x in enumerate(dr)], 400, 36, lambda v: f'{v:,}')
    c.save(os.path.join(out, 'longest-13-run-droughts.png'))

    c = Chart('13 is what beats you', 'Share of losing teams still missing each number\nwhen somebody else won the pool', 900)
    c.columns([(k, v) for k, v in data['still_missing'].items()], lambda v: f'{v:.0f}%', {'13'})
    c.save(os.path.join(out, 'numbers-losing-teams-miss.png'))

    top5 = data['offense'][0]['share'] + data['offense'][1]['share']
    c = Chart(f'Even the best offense in baseball\nwins just {data["offense"][0]["share"]:.0f}% of pools',
              "One team's average share of wins, by where its offense\nranked in runs per game that season", 900)
    c.hbars([(o['label'], o['per_team'], i == 0) for i, o in enumerate(data['offense'])], 300, 38, pc)
    c.save(os.path.join(out, 'best-offense-win-share.png'))

    c = Chart('Which teams win 13 run pools?', f"Share of {data['pools_won']:,} replayed pools won.\nGreen: more than an even split (3.3%).", 1760)
    c.hbars([(names[t], v, v >= 3.3) for t, v in data['team_share'].items()], 420, 32, pc)
    c.save(os.path.join(out, 'team-win-share.png'))
    return top5


def main(scores_dir):
    sys.path.insert(0, ROOT)
    os.environ.setdefault('SECRET_KEY', 'tool')
    os.environ['DATABASE_URI'] = 'sqlite://'
    from app import TEAM_NAMES
    data, pools = build(scores_dir)
    data['top5_offense_share'] = round(charts(data, TEAM_NAMES, os.path.join(ROOT, 'static', 'study')))
    with open(os.path.join(ROOT, 'static', 'data', 'study.json'), 'w') as f:
        json.dump(data, f, indent=1)
    with open(os.path.join(ROOT, 'static', 'study', '13-run-pool-results-2000-2026.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['season', 'pool_start', 'pool_end', 'days', 'winner', 'winner_games', 'last_number'])
        for y, s, p in pools:
            w.writerow([y, s, p['end'], p['days'], ' & '.join(TEAM_NAMES[t] for t in p['winners']), p['games'], ' & '.join(map(str, p['last']))]
                       if p else [y, s, '', '', 'No winner', '', ''])
    print(json.dumps(data, indent=1))


if __name__ == '__main__':
    main(sys.argv[1])
