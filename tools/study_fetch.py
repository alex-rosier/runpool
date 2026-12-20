"""Save every MLB regular-season final score, one CSV per season, for tools/data_study.py.

Usage: python tools/study_fetch.py <out_dir> [first_year] [last_year]
Uses MLB's schedule API (the app's own score source). CSV rows: date,game_pk,away,home,away_runs,home_runs.
Teams are matched by MLB team id, which stays the same when a franchise moves or is renamed.
"""
import csv, os, sys
from concurrent.futures import ThreadPoolExecutor
import requests

TEAM_IDS = {108: 'LAA', 109: 'ARI', 110: 'BAL', 111: 'BOS', 112: 'CHC', 113: 'CIN', 114: 'CLE', 115: 'COL', 116: 'DET',
            117: 'HOU', 118: 'KC', 119: 'LAD', 120: 'WAS', 121: 'NYM', 133: 'ATH', 134: 'PIT', 135: 'SD', 136: 'SEA',
            137: 'SF', 138: 'STL', 139: 'TB', 140: 'TEX', 141: 'TOR', 142: 'MIN', 143: 'PHI', 144: 'ATL', 145: 'CWS',
            146: 'MIA', 147: 'NYY', 158: 'MIL'}
FIELDS = 'dates,date,games,gamePk,gameType,officialDate,status,detailedState,codedGameState,teams,away,home,team,id,score'


def fetch(year):
    games = {}
    for a, b in (('03-01', '04-30'), ('05-01', '05-31'), ('06-01', '06-30'), ('07-01', '07-31'), ('08-01', '08-31'), ('09-01', '11-05')):
        r = requests.get('https://statsapi.mlb.com/api/v1/schedule', timeout=40, params={
            'sportId': 1, 'gameTypes': 'R', 'startDate': f'{year}-{a}', 'endDate': f'{year}-{b}', 'fields': FIELDS})
        r.raise_for_status()
        for d in r.json().get('dates', []):
            for g in d['games']:
                away, home = g['teams']['away'], g['teams']['home']
                # codedGameState F = final. Postponed games have no score and come back under their new date.
                if g.get('gameType') != 'R' or g['status'].get('codedGameState') != 'F' or 'score' not in away or 'score' not in home:
                    continue
                games[g['gamePk']] = (g['officialDate'], g['gamePk'], TEAM_IDS[away['team']['id']], TEAM_IDS[home['team']['id']],
                                      away['score'], home['score'])
    return year, sorted(games.values())


def main(out, first=2000, last=2026):
    os.makedirs(out, exist_ok=True)
    with ThreadPoolExecutor(5) as pool:
        for year, rows in pool.map(fetch, range(int(first), int(last) + 1)):
            with open(os.path.join(out, f'{year}.csv'), 'w', newline='') as f:
                csv.writer(f).writerows(rows)
            print(year, len(rows), flush=True)


if __name__ == '__main__':
    main(*sys.argv[1:4])
