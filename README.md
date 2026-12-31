# HomeBoardTouch

A self-hosted, touchscreen-first family organizer for the kitchen or a shared
household space. Bring calendars, recipes, meal plans, groceries, chores, weather,
photos and an optional local voice assistant together on one display.

Run the Python backend on an existing home server (such as Unraid), and use a
Raspberry Pi with a touchscreen, a tablet, a phone or a desktop browser as the
client. The core household tools work without AI, a microphone, or a paid
subscription. Optional integrations have their own account, network and service
requirements.

> **Main release:** HomeBoardTouch's expanded family dashboard is now on
> `main`; ongoing changes are tested on `development`. Docker on Unraid,
> live Google Calendar sync, manual voice transcription, spoken responses,
> and the Raspberry Pi touchscreen/kiosk exit have been tested in the project's
> home installation. Hands-free wake-word and presence-sensor setup still
> require physical validation. This is not an independently security-audited release.
> The [original Homeboard version](https://github.com/bluetwo12/HomeboardTouch/tree/bb8558287feb9dac5bab76a1381b7c04739d2498) remains in the Git history.

## Features

| Area | What you can do |
| --- | --- |
| Calendar | Fixed calendar month or rolling weeks, agenda, swipe/arrow month navigation, automatic return to today, calendar colors, cross-calendar event deduplication, optional recurring fun holidays and keyword-based event emojis. Connect two Google account slots and create, edit or delete supported events on writable calendars; read-only iCal feeds remain supported. |
| Family organization | Family profiles and colors, shared to-do lists, recurring chores, reminders, quick add, announcements, countdowns, points and redeemable rewards. |
| Recipes | Private recipe library, favorites, categories, webpage imports, editable AI-assisted photo/video/caption drafts, serving scaling, guided cooking and step navigation. |
| Meals and groceries | Weekly meal planning with calendar overlays, ingredient aggregation, shared grocery lists, direct recipe-to-list additions, handwritten shopping-list photo scanning, pantry exclusions and purchased checkmarks. |
| Walmart shopping | Review product matches and quantities, remember item IDs, optionally find candidates with self-hosted SearXNG, and hand the matched list to Walmart's cart. Review the final cart before checkout. |
| Kitchen tools | One device-local kitchen timer with sound and visible alerts, US volume/weight conversions and temperature conversions. |
| Weather and Space | Nearby NWS observations and US forecasts, Open-Meteo fallback and extended forecasts, sunrise, current-condition animation, selectable NOAA/NWS radar and a Space view with lunar phases, seasons and estimated planet viewing opportunities. |
| Appearance | Light or dark themes, plain or photo backgrounds, live weather backgrounds, seasonal decorations that layer over the weather, configurable sidebar widgets and a 12/24-hour clock with full AM/PM labels. |
| Photo frame | Local photo uploads, slideshow with time/date, or an animated weather screensaver. |
| Cameras | Optional shortcut to an existing HTTPS Blue Iris website; view in an embedded panel when permitted or in a separate tab on non-kiosk devices. Blue Iris retains its own sign-in, live feeds and alert playback. |
| Pi device maintenance | Optional local device status (Wi-Fi, IP, CPU temperature and memory), dashboard reload, kiosk exit and Pi reboot. [Setup instructions](docs/DISPLAY.md#pi-device-maintenance). |
| Local assistant | Type or speak a request. Explicit supported commands are handled directly by HomeBoardTouch; general questions use optional local Ollama. Speaches supplies speech-to-text and spoken responses. An optional Pi wake helper supports hands-free activation. |
| Optional legacy widgets | Fitbit steps, Spotify now playing/controls and Gmail-based package deliveries. Hide and rearrange widgets without removing their configuration. |

All core household actions are available through touch or mouse. Voice is an
additional interface, not a requirement.

## Architecture

```text
Touchscreen / phone / desktop browser
                 |
          Private HTTPS
                 |
       HomeBoardTouch backend
      Python + vanilla JS + SQLite
                 |
       Persistent /data directory
                 |
       Optional local services
       Ollama | Speaches | SearXNG

Pi only: optional loopback wake-word listener
```

HomeBoardTouch is the system of record for its own household lists, recipes,
meal plans, photos and rewards. Google Calendar remains the source of truth
for connected Google events. External integrations such as weather, Google
Calendar, Walmart and search engines require network access. A local AI
installation is not the same as a completely offline application.

## Quick start: Docker / Unraid

On the server, clone this branch:

```bash
git clone --branch main https://github.com/bluetwo12/HomeboardTouch.git
cd HomeboardTouch
mkdir -p data/photos
cp -n config.example.json data/config.json
```

Edit `data/config.json` before starting. Set your weather coordinates and
units, remove or replace the example calendar feeds, and leave optional services
unconfigured until ready. For a remote touchscreen, leave the server-side
monitor control commands empty; a Docker container cannot control the Pi's
physical HDMI output.

```bash
docker compose build
docker compose run --rm homeboard python household_auth.py set-password
docker compose up -d
docker compose logs --tail 50 homeboard
```

The default Compose port is **8080**. Change the host side of the port mapping
if needed (for example, `8098:8080`). Mount a persistent directory to
`/data`, such as `/mnt/user/appdata/homeboardtouch/data` on Unraid, and
ensure the container's non-root UID/GID can read and write it.

- Desktop/phone: open your private HomeBoardTouch HTTPS URL.
- Dedicated wall screen: append `/?kiosk=1` to the URL.
- Local development: use `http://127.0.0.1:8080`.

See [Unraid deployment](docs/UNRAID.md) for configuration, private HTTPS,
household sign-in, widgets, photo uploads and optional product search. Do not
expose the raw container port directly to the public internet.

### Updating an existing Compose installation

From the existing repository, back up the private data directory. If you
were previously on development, use `git fetch origin && git switch main`
first (keep local changes or resolve them before switching). Then:

```bash
git pull --ff-only origin main
docker compose up -d --build
docker compose logs --tail 30 homeboard
```

For installations created with `docker run` or Unraid's Docker interface,
rebuild the image and recreate the container using the existing port, user,
environment and **same /data mount**. Do not initialize or overwrite an existing
configuration, database, photo library or token store. A README-only update
does not require a rebuild. To make a CLI-created container appear with a
WebUI entry in Unraid, see the [Unraid template and labels](docs/UNRAID.md#unraid-docker-tab-integration).

### Run without Docker

Python 3.12 is used by the Docker image. Native installations also need FFmpeg
for recipe video and voice processing. In a fresh checkout:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n config.example.json config.json
python household_auth.py set-password
python server.py
```

Open `http://127.0.0.1:8080`. On Windows, use PowerShell's Copy-Item in place
of cp and activate the environment with its Scripts/Activate.ps1 script.
Keep exactly one server instance per port. See the
[original Homeboard documentation](https://github.com/bluetwo12/HomeboardTouch/blob/bb8558287feb9dac5bab76a1381b7c04739d2498/README.md)
for the original local-Pi installation and legacy provider setup.

## Configure your household

1. Sign in, then open **Settings → Appearance** to choose a theme and background.
   For a light display that reflects current conditions, choose Animated weather
   with the Light (always) palette. Enable seasonal decorations to layer seasonal
   effects over the same background, and preview before saving.
2. Set your clock format, calendar layout and widget visibility in Settings.
   Weather uses the latitude/longitude in the private config file. Restart the
   server after changing coordinates. Weather radar regions can be selected
   independently.
3. Follow the [Google Calendar guide](docs/GOOGLE-CALENDAR.md) to create a Google
   OAuth web client, register the exact redirect URI, connect the two accounts
   and choose which calendars to display. Legacy iCal feeds are read-only.
4. Add family profiles and shared lists under **Family**.
5. Use **Recipes**, **Meals** and **Groceries** to build the week's plan; choose
   **Shop Walmart** to review and match grocery items for cart handoff.

Photo uploads and household changes require sign-in. Family profiles are
organizational labels, not separate logins or access-control roles. All signed-in
household users share the same workspace. Google event writes are restricted
to supported writable events; full recurrence-series/guest management and
offline editing are not implemented.

## Blue Iris cameras

In **Settings → Blue Iris cameras**, save your existing HTTPS web address
(e.g. `https://cameras.example.com/ui3.htm`). A **Cameras** tab appears.
**View here** loads the existing website in a panel while keeping Homeboard's
navigation visible; **Open Blue Iris** opens the original website in a new
tab. If the remote site or its sign-in blocks embedding, use the separate tab.
Do not weaken frame or login security to make embedding work. Leave the URL
blank to hide the tab. No Blue Iris credentials, proxy, API integration or
recording storage is required. The browser must be able to reach your site.

## Local AI and voice

AI services are optional and run separately from the HomeBoardTouch container.

| Service | Configuration |
| --- | --- |
| Ollama | `recipe_ai.ollama_url` and `recipe_ai.model` (a locally installed vision model for image/video imports); optionally override the question model using `assistant_ai.model`. |
| Speaches / Whisper | `recipe_ai.asr_url` points to the local `/v1/audio/transcriptions` endpoint. Defaults to the `whisper-1` alias, configurable via `assistant_ai.asr_model`. |
| Speaches / Kokoro | Defaults to `speaches-ai/Kokoro-82M-v1.0-ONNX` and voice `af_heart`. The speech endpoint is derived from the transcription URL, or set via `assistant_ai.tts_url`. Model and voice are configurable. |
| YouTube Data API | Optional restricted key in `recipe_import.youtube_api_key` retrieves accessible video descriptions and metadata. |
| SearXNG | Optional local JSON search endpoint in `walmart_search.searxng_url` suggests candidate Walmart products; prices and availability are not verified. |

Configure reachable server addresses in the private config file and restart
HomeBoardTouch. Do not publish AI/search service ports or API keys.

**Recipe importing:** import a public recipe webpage, scan a photo/screenshot,
paste a video link and review available metadata or linked recipe websites, paste
captions, or upload a permitted video for local extraction. Imports are editable
drafts, not auto-saved recipes. HomeBoardTouch does not automatically download
third-party social videos or their protected captions. Provider availability and
model accuracy vary. See [Recipes and local AI](docs/RECIPES.md).

**Assistant:** select the correct microphone, record, review the transcript if
needed, then press **Send**. Explicit commands use a fixed application allowlist;
the general AI model has no write tools. For example:

- Set a timer for five minutes.
- Add milk to the grocery list.
- Show weather radar.
- Next cooking step.
- How many tablespoons are in a cup?

The last example is a general question to Ollama. A running timer is not silently
replaced, and creating a chore, task or reminder opens the editor for review.
Kokoro can speak hands-free responses when enabled; use **Settings → Hands-free assistant on this
device → Test spoken response** to verify audio without a Raspberry Pi or
pairing key. The first model request may need extra time.

**Hands-free:** the optional Pi-side helper uses OpenWakeWord to detect
**Hey Jarvis** locally, followed by bounded post-wake recording and silence
detection. It does not stream ordinary room audio to the server and stops listening
when the page is hidden, disabled or its local lease expires. Pairing and
activation are opt-in per browser session. A custom-trained ONNX wake model is
needed for the exact phrase **Hey Homeboard**. See
[Hands-free assistant setup](docs/HANDS-FREE.md).

Pop-up windows have a sticky **×** close button, or double-tap/click the dimmed area outside the pop-up to dismiss it. Closing acts like Cancel, not Save; active protected operations must finish first.

## Raspberry Pi touchscreen

A Raspberry Pi 5 (4 GB) with Raspberry Pi OS 64-bit Desktop, a touchscreen
connected by HDMI and USB, and optional USB microphone/speaker is the intended
dedicated client; another modern browser can be used before the hardware arrives.
The Pi displays the web app while the server handles databases and AI inference.
Use a private HTTPS origin and a persistent kiosk browser profile for household
sign-in. See [Display setup](docs/DISPLAY.md) for hardware considerations and
Chromium kiosk instructions. Physical screen power scheduling and remote-client
watchdog behavior still need implementation/validation; the app's browser
blackout and screensavers are separate features.

## Privacy and backups

- Keep the entire persistent `/data` directory private and backed up, including
  configuration, OAuth/session data, SQLite databases and uploaded photos.
- Never commit real credentials, API keys, secret iCal links, pairing keys or
  personal data. Use household sign-in and a trusted private HTTPS network/VPN.
- HomeBoardTouch does not retain assistant voice recordings or persist AI
  conversations. The configured AI services may have their own logs.
- Local photo uploads are optimized copies, not a full-resolution photo backup.
  Albums, HEIC support and photo deletion are not yet implemented.
- Grocery cart handoff is not automatic checkout. Verify matches, quantities,
  store availability and prices on Walmart.
- This project is not independently security-audited.

## Documentation

| Guide | Purpose |
| --- | --- |
| [Unraid deployment](docs/UNRAID.md) | Docker, persistent storage, authentication, appearance and widgets |
| [Display setup](docs/DISPLAY.md) | Hardware, kiosk and touchscreen |
| [Google Calendar](docs/GOOGLE-CALENDAR.md) | OAuth credentials, calendar selection and supported writes |
| [Recipes](docs/RECIPES.md) | Recipe library, links, photos, local video/caption extraction |
| [Meals and groceries](docs/MEALS.md) | Planning, list aggregation, Walmart handoff |
| [Hands-free assistant](docs/HANDS-FREE.md) | Wake helper, pairing, audio models and microphone troubleshooting |
| [Development roadmap](docs/ROADMAP.md) | Project milestones, architecture and release workflow |

## Development status and next steps

The current focus is hardware deployment and real household use, not adding more
features before testing.

- Verify Pi 5 touchscreen, full-screen display, screensaver and animation performance.
- Configure and test hands-free wake detection, USB microphone and speaker.
- Continue live Google sync and recipe/video import validation.
- Potential later improvements: multiple named timers and timer status,
  expanded household/calendar/meal voice queries and follow-up conversations,
  a custom Hey Homeboard model, photo albums and other refinements.

The project uses Python, vanilla JavaScript and CSS; no frontend build step is
required. Run Python regression tests and the standalone JavaScript logic suites:

```bash
python -m unittest discover -s tests
for test in tests/*.cjs; do
  [ "$test" = tests/browser_smoke.cjs ] || node "$test" || exit 1
done
```

The browser smoke suite is separate and needs its browser test environment.
Changes are made on `development`; merge application changes into `main` only
after a tested release is approved.

## Credits

HomeBoardTouch builds on the original [Homeboard](https://github.com/ryanpeplin/Homeboard)
project, retaining its lightweight display architecture and optional legacy
integrations while expanding it into a touchscreen-first family organizer.
