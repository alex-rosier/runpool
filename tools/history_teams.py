"""Per-team 13-run pool stats from Retrosheet game logs. Usage: python teams.py <seasons_dir> <history.json> <out.json>"""
import glob, json, os, sys, statistics as st
from collections import defaultdict, Counter
from datetime import timedelta
sys.path.insert(0, os.path.dirname(__file__))
from history_sim import load, NUMS

def completion_days(games, start):
    """Days from start until each team completes 0-13 (None if it never does)."""
    hits = defaultdict(set); done = {}
    for d, t, r in games:
        if d < start or t in done: continue
        if r <= 13:
            hits[t].add(r)
            if hits[t] == NUMS: done[t] = (d - start).days + 1
    return done, hits

def main(seasons_dir, history_path, out):
    hist = json.load(open(history_path))
    runs = defaultdict(Counter); recent_runs = defaultdict(Counter)
    days = defaultdict(list); last_missing = defaultdict(Counter)
    for f in sorted(glob.glob(os.path.join(seasons_dir, '*', 'GL20*.TXT'))):
        year = int(os.path.basename(f)[2:6])
        games = load(f)
        for _, t, r in games:
            runs[t][min(r, 14)] += 1
            if year >= 2015: recent_runs[t][min(r, 14)] += 1
        if year < 2015 or year == 2020: continue
        first, last = games[0][0], games[-1][0]
        s = first
        while s <= last - timedelta(days=70):
            done, hits = completion_days(games, s)
            for t in {g[1] for g in games}:
                if t in done: days[t].append(done[t])
                missing = NUMS - hits[t]
                if len(missing) == 1: last_missing[t][next(iter(missing))] += 1
            # the number a team still needs when it is one away is captured at season end only for teams that never finish
            s += timedelta(days=7)
    league = Counter()
    for c in recent_runs.values(): league.update(c)
    lt = sum(league.values())
    teams = {}
    for t in sorted(runs):
        c = recent_runs[t]; n = sum(c.values())
        pct = {str(k): round(100 * c[k] / n, 2) for k in range(14)}
        rel = {str(k): round((c[k] / n) / (league[k] / lt), 2) for k in range(9, 14)}
        hardest = min(range(14), key=lambda k: c[k] / n)
        recent_rank = sorted(hist['recent']['team_win_share_pct'], key=lambda x: -hist['recent']['team_win_share_pct'][x])
        opening_wins = [p['year'] for p in hist['opening_day_pools'] if t in p['winners']]
        teams[t] = {
            'win_share_recent': hist['recent']['team_win_share_pct'].get(t, 0.0),
            'win_share_all_time': hist['team_win_share_pct'].get(t, 0.0),
            'rank_recent': (recent_rank.index(t) + 1) if t in recent_rank else None,
            'median_days_to_complete': st.median(days[t]) if days[t] else None,
            'complete_rate': round(100 * len(days[t]) / max(1, len(days['NYY'])), 1) if days['NYY'] else None,
            'run_pct_since_2015': pct,
            'high_numbers_vs_league': rel,
            'hardest_number': hardest,
            'opening_day_wins': opening_wins,
            'avg_runs_since_2015': round(sum(k * v for k, v in c.items()) / n, 2),
        }
    json.dump({'league_run_pct_since_2015': {str(k): round(100 * league[k] / lt, 2) for k in range(14)}, 'teams': teams},
              open(out, 'w'), indent=1)

if __name__ == '__main__':
    main(*sys.argv[1:4])
