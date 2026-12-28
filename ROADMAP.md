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
tracker (/13-run-pool-standings-today), standings by start date (/13-run-pool-results), data study (/13-run-pool-study), rules, how-to, history (Retrosheet 2000–2025), 30 team odds pages,
printable sheet, privacy page, password reset (Resend email), GA4 events, sitemap/robots/ads.txt.
Infra: Render Starter web service + Neon Postgres + GitHub Actions cron (20 min, game hours, Mar–Oct).
Off-season now; MLB Opening Day 2027 = March 24 (one game; confirmed from MLB's schedule release; OPENING_DAY in app.py).
MLB owners locked out the players on Dec 2, 2026 (CBA expired Dec 1); talks resume in January. A long lockout
could delay Opening Day (2022: pushed a week). Watch it in the Monday check-ins; changing dates or copy for it is Alex's call.

## 6. Priorities (do in order; tick off here when done)

The full growth plan is section 13. Build items G1–G7 come from it. Order matters: off-season capture first,
because December–February visitors are being lost right now.

Before Opening Day (Mar 24, 2027):
1. [x] G1 Off-season reminder list ("Remind me before Opening Day"), live by Dec 20, 2026. Shipped 2026-12-09.
   Alex: approve campaign wording in REMINDER_CAMPAIGNS (app.py) before Feb 20; send from /admin/reminders.
2. [x] Shorter setup flow — "Option B": 3 steps with a step bar (1 Pool: name + start date defaulting to Opening
   Day · 2 Players: paste names, teams drawn at random instantly, tap to swap, "Draw Again" · 3 Save: Google or
   email). Shipped 2026-12-08. Signed-in organizers see 2 steps (no Save). Note: the canvas mockup labelled
   "Option B" is a 2-step, one-screen version; what shipped is the 3-step flow described here, in that mockup's style.
   [x] Standings by start date: /13-run-pool-results + /13-run-pool-standings/<date>. Shipped 2026-12-19. Why: Semrush
   estimates free13runpool.com gets roughly 70% of its search traffic from its start-date standings and results pages.
3. [ ] G2 "Run it back": start the next pool with the same group in one tap when a pool ends.
4. [ ] G3 Shareable standings image for the group chat.
5. [ ] G4 Printable sheet with QR code. G5 Players claim their spot from the pool link.
6. [ ] Email-only sign-in link (magic link) as the email option on Save, instead of a password.
7. [ ] G6 Data study (link bait) + outreach list. Alex sends; Claude drafts (docs/growth/outreach.md).
   [x] Study live at /13-run-pool-study, 2026-12-19. [ ] List of about 30 outreach targets with names and URLs.
8. [ ] House rules text box on the pool edit page, shown on standings.
9. [ ] G7 Tool/SEO pages: random MLB team picker, 13 run pool name ideas, honest "13 run pool app" comparison,
   2026 season results by team. Real data and working tools only; no thin or mass-generated pages.
10. [ ] Small cleanup: remove "Favorite Team" from profile, replace ~74 debug print() calls with logging, update
    the stale render.yaml.
11. [ ] Before Feb 2027: turn on the in-season daily health-check scheduled task (see §9).

During the season (Mar–Jun 2027):
12. [ ] Run the launch calendar (§13.4). Measure weekly (§8). Fix whatever blocks pools from being created or shared.
13. [ ] Kentucky Derby pool on the new random-draw engine, live by late April for May 1, 2027.
14. [ ] MLB survivor pool and baseball squares (reuse the MLB score feed) for organizers whose pool ended.

Summer–fall 2027:
15. [ ] Squares product: Super Bowl + weekly football squares, generator, printable grid, rules + odds page from
    real score data. Live by September so pages age before the Feb 2028 Super Bowl.
16. [ ] Baby pool page (year-round), Indy 500 / Grand National / Oscars pages on the draw engine.
17. [ ] Golf major pools for the 2028 Masters. 2028 LA Olympics country-draw pool (July 2028).

Optional, Alex's call: a lean squares v1 for Super Bowl LXI (Feb 14, 2027) for his own groups, to start aging pages.

## 7. Things only Alex can do (open)

- [x] Delete the old Render disk (web service → Disks) once confident in Neon → enables zero-downtime deploys.
- [ ] Google Search Console: submit sitemap, request indexing for home, tracker, rules, history, a few team pages.
  Search Console is set up (domain property). Dec 9 email flagged 'Page with redirect' and 'Duplicate, Google chose
  different canonical'; fixed in code 2026-12-09 (see CLAUDE.md log). Alex: open each report and click Validate Fix;
  URL Inspection -> Request Indexing for 3-4 team pages. Redirect entries for http://, www., /home and
  pools.calculatorwise.com are intentional and stay.
  First look (2026-12-09): Google knew 5 URLs (2 indexed); sitemap read Dec 7 with 37 pages. The 'duplicate' was
  the old /home URL (now a 301). 28-day queries: '13 run baseball pool' avg position 6.4, '13 run pool tracker' 7.8,
  46 impressions, 0 clicks. Alex is signed in to Search Console in Claude's browser pane, so Claude can read it.
- [x] Google Change of Address: pools.calculatorwise.com -> pooldraft.co, filed 2026-12-28 with Alex's OK. Google still ranked the
  old address (Dec 10-26: '13 run pool tracker' 11.7 there vs 55.7 here) because it last crawled it Dec 2, before the Dec 6 redirect.
  Until the move settles (Google says a few weeks): no changes to the homepage's title, H1, copy or URL.
  Monday check-in: compare positions for both addresses in Search Console. The old one is its own property
  (https://pools.calculatorwise.com/). Settled = inspecting the old homepage says 'Page with redirect' and pooldraft.co holds its positions.
  Next, once settled: target '13 run pool tracker' (541 of the old address's 982 impressions in Aug-Sep 2026).
- [ ] Apply for AdSense; when approved set ADSENSE_CLIENT (+ ADSENSE_SLOT, ADS_ENABLED) in Render.
- [x] Namecheap email forwarding for hello@pooldraft.co.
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
- The Monday check-in also reports §13 KPIs and any launch-calendar items (§13.4) due in the next 14 days.
- Always report back: what you checked, what you changed (with commit hashes), what you'd do next, and anything
  that needs Alex (with exact click-by-click steps). Keep reports short; Alex reads them on his phone.
- Copy rules Alex has set: Title Case on primary buttons; homepage H1 "Set up your 13 run pool in seconds, for
  free"; don't promise features that don't exist; plain, friendly language.
- Design: brand palette navy #0B1B2B / green #0B7D3E, Archivo font, no lime, brand never changes color on hover.
- Don't spend money or sign up for paid services without Alex's yes. Free tiers are fine to propose.
- When unsure whether something is Alex's call: it is. Ask in the report, don't guess.

## 10. Competitors (Dec 2026)

- Splash Sports + RunYourPool + OfficeFootballPool are now one brand. RunYourPool is a paid host with 13-run and
  MLB survivor; Splash has real-money contests plus a buried entertainment-only 13-run contest (threshold 6–13,
  player-pick option). Biggest threat if they invest in free 13 run.
- 13RUN (13run.app): $20/season after a 14-day trial; admin-portal UI; house rules, RUNS/SO side awards, Excel
  upload, player email alerts.
- free13runpool.com: free, dated; "Custom" features behind Google login.
- printyourbrackets.com: printables site that also offers a free 13 run pool with live scoring updates.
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

## 13. Growth plan: 2027 season

The bet: Google is slow for a young site, so season one is won by getting real pools running, not by rankings.
Every pool puts 10–30 people on PoolDraft several times a week. Players become next season's organizers, and
every organizer email is a free re-launch next February. SEO pays off in 2028 and later; distribution and
product loops win 2027.

### 13.1 Targets and decision rules

| By | Target |
|---|---|
| Jan 31, 2027 | Reminder list live; 25+ signups. G2–G4 shipped. Data study published. |
| Mar 1, 2027 | 75+ reminder signups. 15 warm organizers lined up (Alex's network). 3+ real links earned. |
| Apr 15, 2027 | 40+ pools running, 15+ by strangers. |
| May 15, 2027 | 50+ pools by strangers (CLAUDE.md goal). 20%+ of finished pools "run it back". |

Decision rules (check in the Monday report from April on):
- Standings views per pool under ~150 by week 4 → improve sharing and alerts before building squares.
- pool_drafted → pool_created under 50% → fix the save step first.
- Run-it-back rate under 20% → improve the end-of-pool screen and email.
- A channel that produced zero pools after a fair try → drop it and say so in the report.

### 13.2 Product loops (Claude builds; highest conviction)

- **G1 Off-season reminder list.** "Remind me before Opening Day" email capture on the homepage, rules, sheet and
  team pages (only from Oct 1 to Mar 31). Confirmation email, unsubscribe link, double opt-in like team alerts.
  An admin-only command sends the campaign. Emails go Feb 20 ("Opening Day is 5 weeks out: set up your pool"),
  Mar 18 ("One week left") and Apr 8 ("It's not too late: pools can start any day"). Also send each one to
  every organizer who has saved a pool. No other marketing email, ever, without Alex's yes.
- **G2 Run it back.** A 13 run pool usually lasts 6–10 weeks, so a group can play 2–4 times a season. When a pool
  ends: a winner screen with "Start the next pool with the same group" (copies players and redraws teams in one
  tap), plus the same link in the final alert email and an email to the organizer. Possibly the biggest
  multiplier on pools per organizer.
- **G3 Standings image for the group chat.** A "Share today's standings" button that makes a clean image
  (reuse the Pillow preview.png code), with pooldraft.co on it. Native share sheet on phones, copy and download
  on desktop. Group chats run on screenshots; make ours the best-looking one.
- **G4 QR code on the printable sheet.** Lots of pools still run on paper in offices and bars. Add "Skip the
  spreadsheet: track this pool automatically" + a QR code to /13-run-pool-sheet and to the PDF/print view.
- **G5 Claim your spot.** Players open the pool link, tap their name, and can turn on alerts in one step.
  Gets every player onto the page, and gets emails for alerts (and nothing else).
- GA4 events for each: reminder_signup, run_it_back, standings_image_share, sheet_qr_visit (utm), claim_spot.

### 13.3 Earned attention (Claude drafts and builds; Alex sends anything under his name)

- **G6 Data study (link bait).** One page with real findings from the Retrosheet history and 2026 data, for example:
  which teams win most often, how long pools last, why 13 (and 0) is the hardest number, the luckiest and
  unluckiest seasons. Charts saved as images others can embed with credit. Keep the Retrosheet attribution.
  Then a list of about 30 outreach targets with names and URLs:
  - authors of existing 13 run pool articles (Bookie Brawler, ExpertBeacon, Bleacher Report)
  - baseball data newsletters and blogs
  - SB Nation and team blogs
  - office-pool and commissioner sites
  - baseball podcasts
  Drafts for each go in docs/growth/outreach.md; Alex sends.
- **Reddit, done honestly.** One original-data post on r/baseball (about 3.2M members), in early March, from
  Alex's own account, saying plainly that he built the tool. Data first, link second. Read each subreddit's rules
  before posting: r/fantasybaseball bans league recruitment posts, and most team subreddits restrict self-promotion.
  Never use more than one account, never post fake questions or answers.
- **Alex's own channels.** One LinkedIn or X post in launch week ("I built a free tool for my office 13 run pool").

### 13.4 Launch calendar

| When | What | Who |
|---|---|---|
| Dec 14–20 | G1 reminder list live; Search Console set up | Claude / Alex |
| Dec 21–Jan 31 | Ship G2, G3, G4, G5; publish G6 data study; build the outreach list | Claude |
| Feb 1–15 | Send link outreach (about 30 emails, 2 follow-ups); warm list of 20 people drafted | Alex sends, Claude drafts |
| Feb 20 | Reminder email #1 to the list and past organizers | Claude (via the app) |
| Mar 1–7 | Launch week: warm-network texts, Reddit data post, LinkedIn/X post, printable sheet shared with bar and office pool runners | Alex, from drafts |
| Mar 18 | Reminder email #2 | Claude |
| Mar 24 | Opening Day. Watch errors and score updates daily | Claude |
| Apr 8 | Reminder email #3 ("not too late") | Claude |
| May–Jun | Run-it-back wave as first pools finish; Derby pool May 1 | Claude |

### 13.5 Guardrails

- Honest everywhere: no fake accounts, reviews, pools, numbers or testimonials; say you built it.
- Follow each community's rules; when unsure, message the moderators first.
- Email only people who opted in or saved a pool, always with an unsubscribe link.
- No paid ads (CLAUDE.md). Never handle money.
- Anything sent under Alex's name, Alex sends. Claude never posts or emails as Alex.
