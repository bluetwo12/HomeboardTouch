# HomeboardTouch development roadmap

Goal: a privately hosted family organizer inspired by the functionality of
Skylight Calendar and ReciMe, with its own interface and no required paid service.

## Source review (base bb85582)

- `server.py` uses Python's threaded HTTP server and built-in HTTP client.
  It exposes iCal (read-only) calendar feeds, Open-Meteo weather, Fitbit via
  Google Health, Spotify controls, Gmail IMAP delivery extraction, and sleep/kiosk state.
- `static/index.html`, `app.js` and `style.css` implement the original lightweight
  four-week board. There is no frontend build step or framework.
- `config.json`, `tokens.json`, and `packages.json` originally live alongside the
  server. They contain private information and must never be committed.
- `kiosk.sh` expects the board server and Chromium to run on the same Pi. A remote
  client can show a browser blackout, but OS-level sleep and watchdog need to move
  to the display device when the backend is hosted on Unraid.
- The server assumes a single household on a trusted LAN. It has no general
  household authentication or authorization, CSRF protection, durable event
  database, multi-account Google Calendar sync or user write API. Existing OAuth
  is for Fitbit and Spotify, not Calendar. Do not expose it publicly as-is.

## Milestones and acceptance criteria

Development status: phase 1 complete in code. Phase 2 now includes original
Calendar/Agenda/Photos/Settings navigation, shared-password sign-in, protected
settings, 30-day sessions, and PWA manifest/network-only service worker. Separate
household roles and physical phone installation/TLS deployment remain unverified.
Phase 4 has an initial authenticated multi-select JPEG/PNG/WebP upload with
normalization and deduplication; albums, deletion and HEIC remain open.
Phase 3 now implements Google OAuth for two account slots, calendar selection/colors, bounded-window polling, and basic direct Google event create/edit/delete. Live authorization, recurring-series creation, participant management, persistent incremental sync remain open. Month navigation now includes touch swipes, arrows, Today, and configurable automatic return to the current month.
Phase 5 now includes private SQLite recipes, manual editing, recipe photos, search, favorites, categories, serving scaling for recognized units, checkable cooking steps, and structured webpage import. Phase 7 has optional local AI video/caption extraction via Ollama, FFmpeg and optional local speech-to-text; social link import now supports YouTube API descriptions, best-effort public Instagram/TikTok metadata, user-selected recipe links, caption paste and a PWA share target. Recipe photo scanning (screenshots, cookbook pages and handwritten ingredient lists), partial AI drafts, progress stages, transcript review/retry and adaptive video frame counts are implemented. Facebook share previews and recipe link prioritization are implemented. Live provider/model and device testing and automatic third-party caption/video retrieval remain open.
Phase 6 now includes weekly multi-slot recipe/custom meal planning, local calendar and agenda overlays, saved recipe snapshots, serving-aware grocery aggregation, manual items and shared persisted purchased/pantry states. Direct ingredient import, grocery list photo scanning and Walmart bulk cart handoff with remembered product matches and optional SearXNG product suggestions are implemented. Physical touchscreen, Walmart cart and phone testing remain open; Google Calendar writes for meals and persistent pantry inventory are not implemented.
The stable branch is unchanged.

The household expansion adds shared family profiles, chore/to-do/reminder CRUD,
announcements, countdowns, exact cross-calendar display deduplication, quick add,
sidebar widget configuration, a device-local kitchen timer, draft-first
push-to-talk commands via Speaches, and configurable weather backgrounds and
screensavers. Physical Pi 5/browser/microphone validation and local wake-word
detection remain open.

| Phase | Scope | Acceptance |
|---|---|---|
| 1 (this branch) | Docker packaging, persistent data path, touch event details, keyword emoji rules, local photo frame/clock, narrow-screen layout | Run existing app with existing config or with a separate data directory; existing endpoint contracts preserved with additive calendar fields. |
| 2 | Household authentication, access roles, HTTPS, settings, original accessible navigation and installable mobile PWA | Both family members securely access the same data; kiosk can stay signed in; mobile install works via HTTPS. Never cache private API replies in a service worker. |
| 3 | Google Calendar OAuth and two-way sync | Connect two separate Google accounts; choose calendars and individual colors; view/create/edit/delete authorized events, handle all-day events/timezones/recurrences, refresh tokens and incremental sync; retain iCal fallback and avoid duplicate events. |
| 4 | Photo uploads and albums | Multi-select photos from phone, authenticated size/type-validated upload, thumbnails and orientation correction, duplicates, HEIC conversion where supported, albums and slideshow selection. Refresh local photos during slideshow; keep photos offline and private. |
| 5 | Recipe library | Store recipes, ingredients, instructions, categories, favorites, photos, servings, search, notes and cooking mode. Import structured Recipe JSON-LD from permitted website URLs with SSRF protection and source attribution; allow manual entry. |
| 6 | Meals and groceries | Weekly meal plans linked to calendar, shared grocery checklist, quantity aggregation when compatible, manual pantry exclusions, mobile sync. |
| 7 | Advanced importing | User-supplied screenshots and cookbook photos via optional local OCR, supported social media URL/text import where permitted; no required paid AI API. |
| 8 | Chores | Shared/assigned tasks, repeat schedules, completion history and optional rewards. |
| 9 | Release hardening | Automated regression tests, backups/restore, migration checks, device testing, packaging and documented upgrade/rollback. |

## Design decisions

Keep the existing Python and vanilla JavaScript until the needs justify a framework.
Separate feature modules from network integrations, and use SQLite (persistent data
directory, schema migrations and transactional writes) for new household data.
Preserve legacy calendar, weather, Fitbit, Spotify, packages and Pi sleep.
Use feature flags for disruptive alterations. Never expose secret feeds, token files,
calendar contents or family photos to unauthenticated internet clients.
Use a proxy with TLS and a household access boundary before write-enabled features;
prefer private network access (e.g. Tailscale) if outside-home access is needed.

## Credentials and setup

- GitHub repository write authorization has been configured for the development branch.
  Do not paste personal access tokens in chat or put credentials in the repository.
- For the future Google Calendar API: create a Google Cloud project, enable Calendar
  API, configure OAuth consent, create a web OAuth client with exact redirect URI,
  and have each account owner complete sign-in. Keep OAuth client secret and
  refresh tokens on the server, never in frontend code. Consent/testing limitations
  and current scopes must be verified when implementing.
- No credentials are needed for the local photo frame or emoji rules.
- Existing optional Fitbit, Spotify and Gmail integrations retain their existing
  setup; Open-Meteo requires no key for the existing usage.
- Unraid access and an actual touchscreen are needed to confirm real deployment
  and device sleep/wake.

## Git workflow

Keep `main` stable. Work on `development` (or feature branches based on it),
commit small reviewed changes, and use pull requests to merge into main only
after the owner approves a tested release. Track the friend's upstream separately
and periodically merge upstream changes into a review branch. Never force-push
main or overwrite upstream. No configured user secrets belong in commits.
