"""Replay every MLB season as 13-run pools. Usage: python sim.py <seasons_dir> <out.json>"""
import csv, glob, json, os, sys, statistics as st
from collections import defaultdict, Counter
from datetime import date, timedelta

FRANCHISE = {'ANA':'LAA','ARI':'ARI','ATL':'ATL','BAL':'BAL','BOS':'BOS','CHA':'CWS','CHN':'CHC','CIN':'CIN',
 'CLE':'CLE','COL':'COL','DET':'DET','FLO':'MIA','MIA':'MIA','HOU':'HOU','KCA':'KC','LAN':'LAD','MIL':'MIL',
 'MIN':'MIN','MON':'WAS','WAS':'WAS','NYA':'NYY','NYN':'NYM','OAK':'ATH','ATH':'ATH','PHI':'PHI','PIT':'PIT',
 'SDN':'SD','SEA':'SEA','SFN':'SF','SLN':'STL','TBA':'TB','TEX':'TEX','TOR':'TOR'}
NUMS = set(range(14))

def load(path):
    games = []
    for r in csv.reader(open(path, encoding='latin-1')):
        d = date(int(r[0][:4]), int(r[0][4:6]), int(r[0][6:8]))
        games.append((d, FRANCHISE[r[3]], int(r[9])))
        games.append((d, FRANCHISE[r[6]], int(r[10])))
    games.sort()
    return games

def run_pool(games, start):
    """Return (finish_date, [winning teams], games_played_by_winner, last_number_needed, missing_at_finish)."""
    hits = defaultdict(set); played = Counter(); last_needed = {}
    by_day = defaultdict(list)
    for d, t, r in games:
        if d >= start: by_day[d].append((t, r))
    for d in sorted(by_day):
        done_today = []
        for t, r in by_day[d]:
            played[t] += 1
            if r <= 13 and r not in hits[t]:
                hits[t].add(r)
                if hits[t] == NUMS:
                    last_needed[t] = r; done_today.append(t)
        if done_today:
            missing = Counter()
            for t, s in hits.items():
                if t not in done_today:
                    for n in NUMS - s: missing[n] += 1
            return d, sorted(set(done_today)), {t: played[t] for t in done_today}, {t: last_needed[t] for t in done_today}, missing
    return None

def main(seasons_dir, out):
    files = sorted(glob.glob(os.path.join(seasons_dir, '*', 'GL20*.TXT')))
    runs_dist = Counter(); per_team_runs = defaultdict(Counter)
    opening = []; rolling = []; wins_by_team = Counter(); starts_by_team = Counter()
    last_number = Counter(); missing_at_finish = Counter()
    for f in files:
        year = int(os.path.basename(f)[2:6])
        games = load(f)
        for _, t, r in games:
            runs_dist[min(r, 14)] += 1; per_team_runs[t][min(r, 14)] += 1
        first = games[0][0]; last = games[-1][0]
        res = run_pool(games, first)
        if res:
            d, winners, gp, ln, miss = res
            opening.append({'year': year, 'start': first.isoformat(), 'finish': d.isoformat(), 'days': (d - first).days + 1,
                            'winners': winners, 'games_played': gp, 'last_number': ln})
        # rolling pools: a new pool starting every day from opening day until 10 weeks before season end
        s = first
        while s <= last - timedelta(days=70):
            res = run_pool(games, s)
            if res:
                d, winners, gp, ln, miss = res
                rolling.append({'year': year, 'start': s.isoformat(), 'days': (d - s).days + 1, 'winners': winners,
                                'games': list(gp.values())})
                for t in winners: wins_by_team[t] += 1 / len(winners)
                for n in ln.values(): last_number[n] += 1
                missing_at_finish.update(miss)
            s += timedelta(days=1)
    days = [p['days'] for p in rolling]; games_ = [g for p in rolling for g in p['games']]
    total_games = sum(runs_dist.values())
    result = {
        'seasons': sorted({p['year'] for p in rolling}),
        'pools_simulated': len(rolling),
        'days_to_winner': {'mean': round(st.mean(days), 1), 'median': st.median(days),
                           'p10': sorted(days)[len(days)//10], 'p90': sorted(days)[len(days)*9//10],
                           'min': min(days), 'max': max(days)},
        'winner_games_played': {'mean': round(st.mean(games_), 1), 'median': st.median(games_)},
        'tie_rate': round(sum(len(p['winners']) > 1 for p in rolling) / len(rolling), 4),
        'run_total_pct': {str(k if k < 14 else '14+'): round(100 * v / total_games, 2) for k, v in sorted(runs_dist.items())},
        'last_number_needed_pct': {str(k): round(100 * v / sum(last_number.values()), 1) for k, v in sorted(last_number.items())},
        'most_missing_at_finish': {str(k): v for k, v in missing_at_finish.most_common()},
        'team_win_share_pct': {t: round(100 * v / len(rolling), 2) for t, v in wins_by_team.most_common()},
        'team_13_rate_pct': {t: round(100 * c[13] / sum(c.values()), 2) for t, c in sorted(per_team_runs.items())},
        'opening_day_pools': opening,
    }
    json.dump(result, open(out, 'w'), indent=1)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
