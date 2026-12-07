# PoolDraft — operating rules

PoolDraft (pooldraft.co) is a free 13-run baseball pool app: an organizer creates a pool, up to 30 players each get an MLB team, and the first team to score every final run total from 0 through 13 wins.

## Goal
Most money for the least of Alex's time. The model is free to use and earns from ads on standings pages.
2027 targets by May 15, 2027: 50+ pools created by strangers, top 3 on Google for "13 run pool standings today", top 5 for "13 run baseball pool", $500+ season ad pace.
Full plan: https://claude.ai/artifact/B9hv9qWe2kaVYxD1iKTf6R

## Hard rules
- Never handle money: no entry fees, payouts or payment collection. The site is entertainment-only.
- No paid ads, fake reviews, fake pools or fake testimonials.
- Every change ships as a pull request against `v4` (Render deploys from `v4`; ignore `first-render-try` and older branches). Alex merges.
- Run `pytest` before opening a PR. Scoring changes need a test.
- No debug or test routes in production. Admin pages require login plus an admin check.

## How scoring works
- `run_score_update_pipeline()` backfills from the last scored day through today for every active pool.
- `get_final_scores()` stores one row per team per MLB game, only for games whose status is final.
- Only run totals 0–13 count. `evaluate_game_winner()` decides winners and tiebreaks.
- A GitHub Actions workflow (`.github/workflows/update-scores.yml`) POSTs `/cron/update-scores` every 20 minutes during game hours (1pm–3am ET), March–October, with `Authorization: Bearer <CRON_SECRET>`. `CRON_SECRET` must be set in Render env vars and GitHub Actions secrets.
- MLB's API calls the A's "Athletics" (since 2025). The team row is still `OAK`.

## Stack
Flask + SQLAlchemy 1.4 in one file (`app.py`), Jinja templates, MLB-StatsAPI, Render (Starter, ~$7/month), gunicorn.

## Log
- 2026-12-06: Removed debug routes, moved DB setup to startup, rewrote score fetching to final games only, fixed Athletics name, capped hits at 0–13, added cron endpoint + workflow, added tests.
- 2026-12-06: Repo made private; cron cut to every 20 min in game hours to stay under 2,000 free Actions minutes.
- 2026-12-06: Found Render deploys from `v4`, not `first-render-try`. Re-applied all fixes on `v4`; tests now committed (.gitignore had excluded test_*.py).
- 2026-12-06: Added GA4 (G-01QFJ80D84), 301s from pools.calculatorwise.com / www to pooldraft.co, robots.txt, sitemap.xml, favicon, page titles, created_at on user/game (auto-added at startup), /admin/stats (ADMIN_EMAILS env var in Render).
- 2026-12-06: Added /13-run-pool-history (Retrosheet 2000–2025, 2,749 simulated pools; tools/history_sim.py regenerates static/data/history.json). Retrosheet attribution notice is required on any page using this data.
- 2026-12-06: Added /13-run-pool-rules (FAQ schema) and 30 team pages at /13-run-pool/<team-slug> (static/data/teams.json from tools/history_teams.py). Nav brand is now PoolDraft; shared styles in static/content.css.
- 2026-12-07: Pools now have owner_id (older pools: first registered player is the owner). Only the owner can view/edit/delete via /game/<id>. Session cookies SameSite=Lax. Email signup no longer asks for Team ID; password reset works when MAIL_USERNAME/MAIL_PASSWORD env vars are set (else says so). Removed fake '3,500+ fans' claim. add_player never links accounts by name.
- 2026-12-07: New standings page (templates/scorecard.html + static/standings.css, Archivo font): sorted by numbers then fewest games, tie ranks (T-2), numbers first collected on the latest scored day highlighted, winner banner, organizer-only Edit, ad slots above/below (shown only if ADS_ENABLED env var), no print. Old page kept at ?classic=1 (templates/scorecard_classic.html). build_standings() builds the rows.
- 2026-12-07: New homepage (templates/home.html + static/site.css, Archivo, same palette as standings). Old homepage kept at /home?classic=1 (home_classic.html). Team-odds teaser reads static/data/teams.json. Copy only promises existing features.
