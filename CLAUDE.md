# PoolDraft — operating rules

PoolDraft (pooldraft.co) is a free 13-run baseball pool app: an organizer creates a pool, up to 30 players each get an MLB team, and the first team to score every final run total from 0 through 13 wins.

## Goal
Most money for the least of Alex's time. The model is free to use and earns from ads on standings pages.
2027 targets by May 15, 2027: 50+ pools created by strangers, top 3 on Google for "13 run pool standings today", top 5 for "13 run baseball pool", $500+ season ad pace.
Full plan: https://claude.ai/artifact/B9hv9qWe2kaVYxD1iKTf6R

## Hard rules
- Never handle money: no entry fees, payouts or payment collection. The site is entertainment-only.
- No paid ads, fake reviews, fake pools or fake testimonials.
- Push changes straight to `v4` (Alex's call, 2026-12-07): no pull requests or previews. Render auto-deploys `v4` to pooldraft.co, so run `pytest` and check pages locally before every push. Ignore `first-render-try` and older branches.
- Scoring changes need a test.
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
- 2026-12-07 (branch feat/growth-v5, includes #8 + #9): Scoring now counts regular-season games only (game_type R) and uses MLB's official game_date for the start-date cutoff. New public pages: /13-run-pool-standings-today (LeagueScore table; whole league replayed as back-to-back pools from Opening Day; cron also calls update_league_scores(); first visit with no data backfills the season in a background thread with one API call), /13-run-pool-sheet (printable), /how-to-run-a-13-run-pool (HowTo schema). static/brand.css re-themes all base.html pages (Archivo, navy/green); _footer.html adds site-wide internal links. Create wizard: paste a list of names, optional "Randomly assign open teams", 30-player cap (also enforced server-side). After create, standings open with a share panel (?created=1, organizer only). Pool link previews: /game/<token>/preview.png (Pillow + vendored Inter fonts, OFL). AdSense: set ADSENSE_CLIENT (ca-pub-...) and optionally ADSENSE_SLOT in Render; /ads.txt serves automatically. GA events: share, pool_created.
- 2026-12-07: PR #10 merged into v4 (includes #8 standings + #9 homepage; both closed). From now on, commits go directly to v4.
- 2026-12-07: Tracker crashed a 512 MB instance: statsapi.schedule() for a whole season hydrates pitchers/linescores. Now update_league_scores() calls the bare /schedule endpoint with `fields=` (scores only), one week per request, committing each week. Page shows "loading" until the backfill thread finishes. OPENING_DAY constant (update each winter) sets the wizard's default start date. All legacy CSS recoloured to the brand palette; wizard has no footer.
- 2026-12-07: Homepage v3: Opening Day countdown chip (from OPENING_DAY), hero card styled as a ballpark scoreboard ("Last night · Final") with the newly marked number animating in (no lime), section 2 = "Make this MLB season the best one yet" with three points, then a league-wide pool band from LeagueScore (league_snapshot(); hidden when no data, never triggers a backfill), then How it works.
- 2026-12-07: Alex attached persistent storage for the database on Render. Deploy test: tracker data must survive a redeploy.
- 2026-12-07: Homepage: league band removed; 'What is a 13 run pool?'; hero shows Dana hitting 13 then a 'Dana won the pool!' trophy toast (CSS only, reduced-motion safe). Create-pool loading screen: bat swing + ball runs the 0-13 cells, 2.7 s minimum. MAIL_SERVER / MAIL_PORT env vars (default Gmail; works with Resend SMTP).
- 2026-12-07: /privacy page (accounts, pools, GA, AdSense cookies + opt-outs, Render/Google/Resend, no money, deletion by email to hello@pooldraft.co). Footer links Privacy + Contact; in sitemap. Email via Resend (Alex set env vars); DNS records go in Namecheap.
- 2026-12-07: Reset + forgot password pages rebuilt as centered cards (.pd-auth in brand.css); reset needs a matching confirm field (checked in browser and on the server).
- 2026-12-07: Pool edit page (game.html) rebuilt: compact player rows with full team names, inline add row, Copy link / View standings, small delete section, native <dialog> confirms. Loading animation runs once (bat ends in follow-through, ball exits) instead of looping.
- 2026-12-07: Primary buttons in Title Case. Homepage: Nate G. testimonial under the hero button (real quote, used with his permission), scrolling band of all 30 team names (text only: no MLB logos, which are trademarks). Standings legend 'Still needed' key has an outline.
- 2026-12-07: Shared nav partial templates/_nav_links.html (home, live tracker, pool standings match base.html links). Brand never changes color on hover. Homepage copy per Alex (H1 'Set up a 13 run pool for free.'), Mike wins in the hero card, team odds is its own dark section ('Which team should you pick? The data says…'), tracker has a big CTA section.
- 2026-12-07: Homepage now at / (route home()); /home 301s to / keeping the query string; canonical, og:url and sitemap use https://pooldraft.co/.
- 2026-12-07: SEO/journey audit fixes: shorter titles (team pages, history, tracker, home), descriptions <=160 chars, WebSite schema on home (site name), noindex on login/forgot, new brand favicon (favicon.ico, favicon-48.png, apple-touch-icon.png). /register and /register_email GET now redirect to /start; register rejects an existing email (case-insensitive) and sends errors back to /start; login is case-insensitive, honors a safe ?next=, and can't 500 on a non-bcrypt password. Dashboard says pools, not games. Removed unused templates (create_game, register, register_new, register_email, request_password_reset).
- 2026-12-07: Create first, sign up last. /create_game is open to everyone; a signed-out visitor's pool is stored as a PendingPool (token in session) and they land on /save-pool (Google or email). register/login/Google callback call finalize_pending_pool() and go straight to the new pool's share panel. /start now redirects into the wizard (or /save-pool if a draft is waiting). Unsaved drafts show a yellow reminder bar on every page. GA event pool_drafted on /save-pool (pool_created after save). Pool creation logic lives in parse_pool_form() + create_pool(). Homepage section-2 copy trimmed per Alex.
- 2026-12-07: Classic standings view removed (scorecard_classic.html deleted; ?classic=1 just shows the new page). Dashboard pool cards are fully clickable (stretched link to standings). Edit page Copy Link says "Copied!". Homepage: H1 'Set up your 13 run pool in seconds, for free', new lede, Nate G. quote moved to its own white band under the hero, nav CTA hidden on mobile homepage (hero button is right below), more room under the nav and around the final CTA. Removing a pool's last player leaves the pool in place (only Delete Pool deletes it).
