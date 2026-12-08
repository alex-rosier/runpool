# PoolDraft — founder brief and roadmap

Read this with CLAUDE.md at the start of every session. CLAUDE.md = how the code works and what changed.
This file = what the business is, what we decided, what's next, and how to work when Alex isn't watching.
Last full rewrite: 2026-12-08. Keep it current: when a priority, decision or status changes, edit this file
in the same commit.

## 1. The business in one paragraph

PoolDraft (pooldraft.co) is a free web app for 13 run baseball pools: an organizer makes a pool, up to 30 people
each get an MLB team, scores update automatically, first team to hit every run total 0–13 wins. Alex Rosier owns
it and works on it on the side (he has a full-time job), so his time is the scarcest resource. Claude acts as the
growth founder: builds, tests, ships, measures, and proposes what's next. Goal: the most money for the least of
Alex's time.

## 2. Model and money

- Free to use. Revenue = display ads (Google AdSense) on standings and content pages. Ads are wired but OFF until
  AdSense approves the site (env vars ADSENSE_CLIENT, ADSENSE_SLOT, ADS_ENABLED).
- Possible later: an optional paid upgrade for organizers (a competitor, 13RUN, charges $20/season). Not now.
- HARD RULE: never handle money. No entry fees, payouts, prize collection, or features that move money.
  Organizers handle their own prizes offline. Every pool type we add follows this.
- No paid ads, fake reviews, fake pools, fake numbers, fake testimonials. The one testimonial (Nate G.) is real and
  used with permission; don't edit its wording without Alex.

## 3. Targets (by May 15, 2027)

- 50+ pools created by strangers (not Alex's network).
- Top 3 on Google for "13 run pool standings today"; top 5 for "13 run baseball pool".
- $500+ season ad pace.
- Scenario math (keyword map doc): 13 run alone ≈ $1K–5K/yr; a multi-event hub ≈ $25K–80K/yr.
  Most ad views come from players revisiting their pool's standings, not from Google visitors.

## 4. Decisions already made (don't relitigate without new evidence)

| Date | Decision | Why |
|---|---|---|
| 2026-12-07 | Stay free + ads; no paid tier yet | Growth and SEO first; paid can come later |
| 2026-12-07 | Push straight to `v4` (Render auto-deploys); no PRs/previews | Alex's call; speed |
| 2026-12-07 | Create first, sign up last; players never need an account | Conversion; organizer email is what matters |
| 2026-12-07 | Random team draw is the default assignment | Both competitors default to it; it's the norm |
| 2026-12-07 | No MLB logos or team marks (text names only) | Trademarks |
| 2026-12-07 | Database = Neon Postgres (free tier), not Render Postgres ($6/mo) | Cheapest; can move to Render later with tools/migrate_to_postgres.py |
| 2026-12-07 | Win 13 run first; Super Bowl squares is product #2, aimed at Feb 2028 | Biggest winnable cluster; pages need a season to rank |
| 2026-12-07 | Don't build NFL survivor/pick'em or March Madness brackets as products | ESPN/Yahoo/CBS/Splash own them |
| 2026-12-07 | Long-tail pools run on one "random draw" engine (Derby, Indy 500, Grand National, Oscars, Olympics 2028) with organizer-marked winners | Breadth without a data feed per event |

## 5. Current state (Dec 2026)

Live on pooldraft.co: homepage, setup flow (3 steps: Pool, Players, Save), save-pool sign-up (Google or email+password), standings
pages with share panel, team email alerts, "start your own pool" card, pool edit page, dashboard, live league
tracker (/13-run-pool-standings-today), rules, how-to, history (Retrosheet 2000–2025), 30 team odds pages,
printable sheet, privacy page, password reset (Resend email), GA4 events, sitemap/robots/ads.txt.
Infra: Render Starter web service + Neon Postgres + GitHub Actions cron (20 min, game hours, Mar–Oct).
Off-season now; MLB Opening Day 2027 = March 25 (OPENING_DAY constant in app.py; confirm when MLB publishes).

## 6. Priorities (do in order; tick off here when done)

Before Opening Day (Mar 25, 2027):
1. [x] Shorter setup flow — "Option B": 3 steps with a step bar (1 Pool: name + start date defaulting to Opening
   Day · 2 Players: paste names, teams drawn at random instantly, tap to swap, "Draw Again" · 3 Save: Google or
   email). Shipped 2026-12-08. Signed-in organizers see 2 steps (no Save). Note: the canvas mockup labelled
   "Option B" is a 2-step, one-screen version; what shipped is the 3-step flow described here, in that mockup's style.
2. [ ] Email-only sign-in link (magic link) as the email option on Save, instead of a password.
3. [ ] House rules text box on the pool edit page, shown on standings.
4. [ ] Tool/SEO pages: random MLB team picker, 13 run pool name ideas, "13 run pool app" honest comparison,
   2026 season results by team. Real data and working tools only — no thin or mass-generated pages.
5. [ ] Link-earning piece from the history data ("Which MLB team wins 13 run pools most often") + an outreach
   list for Alex to send (blogs, newsletters, podcasts, relevant subreddits). Alex sends; Claude drafts.
6. [ ] Small cleanup: remove "Favorite Team" from profile, replace ~74 debug print() calls with logging,
   update the stale render.yaml.
7. [ ] Before Feb 2027: turn on the in-season daily health-check scheduled task (see §9).

During the season (Mar–Jun 2027):
8. [ ] Measure weekly (§8). Fix whatever blocks pools from being created or shared.
9. [ ] Kentucky Derby pool on the new random-draw engine, live by late April for May 1, 2027.
10. [ ] MLB survivor pool and baseball squares (reuse the MLB score feed) for organizers whose pool ended.

Summer–fall 2027:
11. [ ] Squares product: Super Bowl + weekly football squares, generator, printable grid, rules + odds page from
    real score data. Live by September so pages age before Feb 13, 2028-ish Super Bowl.
12. [ ] Baby pool page (year-round), Indy 500 / Grand National / Oscars pages on the draw engine.
13. [ ] Golf major pools for the 2028 Masters. 2028 LA Olympics country-draw pool (July 2028).

Optional, Alex's call: a lean squares v1 for Super Bowl LXI (Feb 14, 2027) for his own groups, to start aging pages.

## 7. Things only Alex can do (open)

- [ ] Delete the old Render disk (web service → Disks) once confident in Neon → enables zero-downtime deploys.
- [ ] Google Search Console: submit sitemap, request indexing for home, tracker, rules, history, a few team pages.
- [ ] Apply for AdSense; when approved set ADSENSE_CLIENT (+ ADSENSE_SLOT, ADS_ENABLED) in Render.
- [ ] Namecheap email forwarding for hello@pooldraft.co.
- [ ] Confirm Nate G. is fine with the current quote wording.
- [ ] Optional: connect Semrush or Ahrefs to Claude to replace the estimated keyword volumes with real data.
Anything touching accounts, billing, DNS, credentials, or outreach in Alex's name is his. Claude prepares exact
steps; never asks for passwords and never pastes secrets into chat or files.

## 8. Metrics (check weekly; first numbers matter more than charts)

1. Pools created by strangers (exclude Alex's test pools: "Test", "Bob's Test", "Bobby") — /admin/stats.
2. Standings views per pool (GA4) — the ad engine. If well under 300/season, rethink before expanding.
3. GA4 funnel: pool_drafted → pool_created (save-step drop-off); share; start_pool_click; alert_signup.
4. Search Console clicks/impressions per cluster (13 run core, tools, later squares).
5. Ad revenue per 1,000 views (once ads are on).

## 9. How to work (especially when unattended)

- Start every session: read CLAUDE.md and this file; `git pull`; run `pytest` before and after changes.
- Ship small. Run tests (SQLite; also Postgres via TEST_DATABASE_URI when touching models or queries), check
  changed pages locally (Playwright screenshots desktop + 390px phone), then push to `v4`. Log every change in
  CLAUDE.md and update this file's checkboxes.
- Unattended (scheduled) runs: may fix clearly broken things (failing tests, a page erroring, scores not
  updating) and push the fix with a test. Do NOT start new features, change copy/pricing/positioning, delete data,
  or touch accounts/DNS/env vars unattended — write the proposal into the report instead.
- Always report back: what you checked, what you changed (with commit hashes), what you'd do next, and anything
  that needs Alex (with exact click-by-click steps). Keep reports short; Alex reads them on his phone.
- Copy rules Alex has set: Title Case on primary buttons; homepage H1 "Set up your 13 run pool in seconds, for
  free"; don't promise features that don't exist; plain, friendly language.
- Design: brand palette navy #0B1B2B / green #0B7D3E, Archivo font, no lime, brand never changes color on hover.
- Don't spend money or sign up for paid services without Alex's yes. Free tiers are fine to propose.
- When unsure whether something is Alex's call: it is. Ask in the report, don't guess.

## 10. Competitors (Dec 2026)

- RunYourPool (paid host, many sports, has 13-run and MLB survivor), OfficeFootballPool (old, paid).
- 13RUN (13run.app): $20/season after a 14-day trial; admin-portal UI; house rules, RUNS/SO side awards, Excel
  upload, player email alerts.
- free13runpool.com: free, dated; "Custom" features behind Google login.
- Splash Sports: real-money contests; has an entertainment-only 13-run contest (threshold 6–13, player-pick option)
  but it's buried. Biggest threat if they invest in it.
- Squares: Super Bowl Pool Site (200k+ free contests since 2018). Golf: Easy Office Pools ($20/pool over 4 people).

## 11. Links (artifacts are private to Alex; open with the artifact tools)

- Keyword & product opportunity map: https://claude.ai/artifact/AjGsdiSMoqy2X6qM5Q4Kq1
- Growth plan: https://claude.ai/artifact/B9hv9qWe2kaVYxD1iKTf6R (also 9gpZmtEeEQ9eVpVDXnmP6m)
- Revenue model (Sheets): https://claude.ai/artifact/HLKs9MfTTTq2J4WYwzwR4y
- Design canvas (homepage, standings, onboarding options): https://claude.ai/artifact/EEu5LVTZHHq7VAfN21gCbj
- Repo: github.com/alex-rosier/runpool (branch v4 = production)

## 12. Environment variables (names only; values live in Render / GitHub secrets)

DATABASE_URI (Neon), SECRET_KEY, CRON_SECRET (also a GitHub Actions secret), MAIL_SERVER, MAIL_PORT, MAIL_USERNAME,
MAIL_PASSWORD, MAIL_DEFAULT_SENDER (Resend), GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI,
GA_MEASUREMENT_ID, ADMIN_EMAILS, ADSENSE_CLIENT, ADSENSE_SLOT, ADS_ENABLED.
