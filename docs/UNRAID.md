# HomeboardTouch — initial Unraid deployment

This release preserves the normal `python server.py` launch method.
On Unraid the backend runs in a single container and the display runs its browser
on a Pi or tablet. Docker deployment and kiosk exit have been tested in the project home installation.

## 1. Prepare persistent data

Get the main branch onto the Unraid host or another Docker build machine.
From its repository directory:

    mkdir -p data/photos
    cp -n config.example.json data/config.json

Edit data/config.json. The example includes placeholder iCal URLs; replace them
with your own feeds or set calendar.feeds to [] until ready. Set weather location
and use port 8080 for the default Compose mapping. If migrating, copy the existing
config.json, tokens.json and packages.json into data/ instead; do not overwrite
your originals. Set sleep.enabled to false for a remote display unless you want
a browser blackout and have removed the server-side display shell commands.

The example image uses a non-root UID/GID 1000:1000. Ensure it can read config,
read photos and write data. On Unraid you may set Compose's `user: "99:100"`
if that is the owner of your appdata directory, or use another suitable
non-root UID/GID. Do not expose this directory via public shares. Back it up
securely, including tokens and personal photos.

## 2. Run

    docker compose up -d --build
    docker compose logs -f homeboard

For persistent Unraid appdata, replace `./data:/data` in compose.yaml with
`/mnt/user/appdata/homeboardtouch/data:/data` and prepare that directory as above.
The host port can be changed on the left side of the mapping if 8080 is taken.
Set TZ to your local time zone (default America/New_York).

Browse to http://UNRAID-IP:8080/ from a phone and
http://UNRAID-IP:8080/?kiosk=1 from the touchscreen browser.
The legacy local-board behavior is preserved; `?kiosk=0` opts out when
testing at localhost. The remote kiosk honors the app's browser blackout
schedule when it is enabled, but the original Pi watchdog and true monitor
power commands need a client-side setup and are not configured by Docker.

### Unraid Docker tab integration

The included [template](../unraid/HomeBoardTouch.xml) uses the locally built
`homeboardtouch:main` image, bridge networking, host port 8098, container port
8080, UID/GID 1000:1000 and persistent appdata under
`/mnt/user/appdata/homeboardtouch/data`. Do not replace an existing custom
template or change the mount without first checking your actual configuration.

From the repository directory on Unraid, build the image and copy the template
if you do not already have one:

```bash
docker build -t homeboardtouch:main .
mkdir -p /boot/config/plugins/dockerMan/templates-user
cp -n unraid/HomeBoardTouch.xml /boot/config/plugins/dockerMan/templates-user/my-homeboardtouch.xml
```

For a fresh container, select that user template from Docker → Add Container
and review its paths, port and image. In Advanced View, set WebUI to your
trusted HTTPS address if secure cookies are enabled. A local image still needs
to be rebuilt from Git; the registry-based Unraid update checker is not a
replacement for that build.

For an existing CLI-created container, include these labels when recreating
it with the **same** data mount and environment:

```bash
--label net.unraid.docker.managed=dockerman
--label 'net.unraid.docker.webui=http://[IP]:[PORT:8080]/'
--label 'net.unraid.docker.icon=https://raw.githubusercontent.com/bluetwo12/HomeboardTouch/main/static/icons/homeboard-192.png'
```

Replace the WebUI value with your trusted HTTPS URL when using TLS and secure
cookies. The labels provide the Docker tab WebUI/icon and managed indicator;
the matching saved user template is needed for actual DockerMan editing.
Do not publicly expose the raw HTTP port.

## 3. Enable household sign-in

For a new setup or existing board, create the password interactively on the
server (after preparing the config directory):

    docker compose build
    docker compose run --rm homeboard python household_auth.py set-password
    docker compose up -d --force-recreate homeboard

For a native installation, use `python household_auth.py set-password` and restart
`server.py`. The command stores a salted password hash, enables household auth,
and invalidates previous sessions. Never paste the password into a command line
or commit the generated private files. The two of you can use a shared strong
household password; this version has no individual profiles or role separation.

For a new secured deployment, use a private HTTPS URL with a trusted certificate
(e.g. a private VPN HTTPS endpoint or a TLS reverse proxy restricted to your
household network). The default `auth.secure_cookie: true` requires HTTPS
except on browser-supported loopback addresses. For desktop development,
`http://localhost:8080/?kiosk=0` works in modern Chromium; the real Unraid phone
address should use HTTPS. Do not forward the port publicly. If you explicitly
set secure_cookie false for a temporary private LAN test, credentials and
cookies are transmitted without TLS; do not use that over untrusted networks
or as a production setup.

Sign in once on each family device. Sessions last up to 30 days and persist
across server restarts. On a Pi running the legacy local watchdog, optionally set
`HOMEBOARD_KIOSK_PROFILE` to a private persistent browser-profile directory
before starting kiosk.sh to retain the login when Chromium restarts. The original
incognito behavior remains the default; remote watchdog and OS-level sleep
still require a separate device setup.

The original unsecured mode is retained for compatibility when auth is disabled.
In that mode settings changes and mobile uploads are disabled; do not expose it
outside a trusted network.

## 4. Appearance, photos and emojis

Open **Settings → Appearance** to choose Original, Modern charcoal, Warm
minimalist, Midnight blue, Pure black, or Match device (light/dark). Pick an
accent, a plain background or an image, and preview the selection before saving.
Existing installations retain their original background and style until changed;
new example configurations default to Modern charcoal with a plain background.
Switching to plain leaves the selected image in the configuration so you can
restore it later. Uploaded backgrounds are validated and normalized like photo
uploads and also appear in the shared photo library. The setting is shared
across household devices; Match device follows each device’s color preference.
Changes apply on save without rebuilding Docker.

**Settings → Dashboard widgets** is the single place to show, hide, resize and reorder sidebar widgets. Hiding Steps or Spotify also stops its provider polling. Credentials and playback configuration remain intact. Existing legacy Display switches are migrated into this layout, preserving previously hidden widgets.

**Settings → Display → Animate current weather** is on by default. The current
weather card shows locally rendered sun/moon, cloud, fog, rain, ice, snow and
storm illustrations based on the existing weather response. Turning the switch
off preserves a static illustration, temperature, condition and forecast. Motion
also stops during the photo frame, scheduled sleep and device reduced-motion
mode. No additional weather requests or animation assets are downloaded.

Select **Settings → Appearance → Animated weather** for a subtle full-screen
weather background. Choose intensity (subtle, moderate or immersive), speed,
day/night adaptation, dimming and background style. Settings previews the current conditions.
Light (always) is the default: a pale, neutral sky and dark text remain readable at night and during storms.
Choose Dark to restore the original weather palette. Daylight adaptation changes sky details without darkening the light style. **Settings → Screensaver → Animated weather** is a separate style
with a large clock, date and temperature and does not fetch slideshow photos.
Both scenes use CSS and a maximum of 36 particles; older installations retain
their existing background and slideshow. Reduced-motion preferences are honored.
A Raspberry Pi 5 (4 GB) is the intended wall display for this installation;
actual GPU/temperature performance still needs on-device testing.

**Settings → Calendar → Calendar layout** defaults to Fixed calendar month.
All date positions stay the same throughout the month, with leading/trailing
days muted and today highlighted. The grid automatically changes at the next
month; Rolling weeks remains available. The weeks setting controls the rolling
view and upcoming agenda horizon. Use the previous/next arrows or swipe left
or right across the grid to browse up to 24 months in either direction. Today
returns immediately to the current month, and the board also returns after
3 minutes without interaction (adjustable from 1–30 minutes in Calendar
settings). The Agenda remains anchored to today.


Add JPEG, PNG or WebP photos (up to 25 MiB each) directly to data/photos.
Use Settings → Photo frame, or set display.screensaver.enabled to true and
customize idle_seconds and photo_seconds in config.json. Changes to the JSON
file require a server restart; graphical settings apply immediately. Touch Photo frame
to preview it or wait for the kiosk idle timeout. The clock uses the device
timezone and selected 12/24-hour setting. Touch again to return to the dashboard.
If there are no photos, the configured board background is shown.
The folder is re-read each time the frame starts. Once signed in, open Photos
on your phone, select multiple JPEG, PNG or WebP files, and tap Upload selected
photos. New uploads are normalized to metadata-free JPEG, rotated according
to orientation, resized to a maximum 3840-pixel edge, and stored on the server.
Duplicate normalized images are skipped. Each upload is limited to 25 MiB and
40 megapixels. Animated files and HEIC are not supported yet; export HEIC
as JPEG for now. Keep your original photos elsewhere: the uploaded copies are
optimized slideshow versions, not full-resolution backups. Albums and deletion
are not yet implemented.

Use Settings → Automatic event emojis, or edit calendar.emoji_rules to customize the ordered, case-insensitive,
whole-word keyword rules. The first match wins and the original calendar title
on Google is never modified. Existing config files without rules remain
unchanged. Legacy iCal events remain read-only. For two-way Google events, complete [Google Calendar setup](GOOGLE-CALENDAR.md).

## 5. Security and phone installation

This version has an optional shared household password, server-side
sessions, request-token checks for protected writes, login throttling, and
size/type-validated photo uploads. It has not undergone an independent security
audit. Do not expose it directly to the public internet. Use an authenticated,
private TLS reverse proxy or VPN, and back up the data directory securely,
including private calendar credentials and photos. The session database and
password hash file must not be shared or committed.

On a supported phone browser at a trusted HTTPS URL, use the browser's
Install app/Add to Home Screen option. The new web manifest, icons and
network-only service worker support an app-like home screen launch; no
private API responses or photographs are cached offline. Installation behavior
varies by browser and has not been tested on a physical iPhone or Android device.

## 6. Tests and rollback

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    node --check static/app.js
    node --check static/household.js
    node --check static/login.js
    node --check static/sw.js

Optional UI smoke test (requires Node.js and Playwright; do not install
these development tools in the production container). In the repository:

    npm install --no-save --no-package-lock playwright
    npx playwright install chromium
    python tests/browser_fixture.py

Then, from another terminal:

    node tests/browser_smoke.cjs

The fixture uses temporary data and mock provider responses; stop it after testing.

For rollback, stop the container and rebuild a previously tested commit in a
separate checkout. Keep a private backup of the data directory before updating;
older versions may not understand newer data. The original legacy version
(before HomeBoardTouch) is preserved at commit `bb8558287feb9dac5bab76a1381b7c04739d2498`
and expects config files next to server.py unless adapted. Do not use the
legacy version against live household data as a routine rollback.

Run the current test suite before each release. Physical device behavior and
live provider integrations should be verified locally after updating.

## Family tools, timers and voice

- **Family** manages profiles (avatar, color, selected Google calendars), chores
  with daily/weekly/monthly completion periods, shared named to-do lists,
  date-based reminders, announcements, and countdowns. Profiles are organization
  labels, not individually secured accounts. All entries are shared with signed-in
  household devices. Chores repeat by calendar period; reminders are visible
  tasks with dates, not phone push notifications.
- Calendar settings can merge exact matching titles and start/end times from
  different calendars. A writable Google event is preferred when a duplicate is
  found. Source events are never deleted or modified by deduplication. Disable
  this option if two truly separate events intentionally have the same details.
- Settings → Dashboard widgets controls visibility, sidebar order, and
  compact/normal/large sizing. Steps and Spotify visibility also controls their
  provider requests.
- The global **+ Add** menu opens the appropriate quick-entry form, including
  Google calendar events and current-week groceries.
- The **Timer** button starts a kitchen countdown with an on-screen and short
  audible completion alert. Timer deadlines are stored in that browser only
  (not synchronized to other devices). Keep the browser open and enable sound;
  browser autoplay restrictions after reload may prevent audio. The visible
  alert does not require sound.
- The **Voice** button records up to ten seconds with explicit microphone
  permission. Use localhost on the Pi or the HTTPS Homeboard address. Configure
  recipe_ai.asr_url to the existing Speaches transcription endpoint, for example
  http://UNRAID-LAN-IP:8000/v1/audio/transcriptions if that is its LAN address.
  The server sends audio to the configured local service and returns the
  transcript; Homeboard does not store voice clips. Review the text, then
  confirm the timer or grocery/task entry. A hands-free wake word is not yet
  implemented. For a kitchen kiosk use a USB microphone or a microphone-equipped
  USB speakerphone; wake-word detection can later run locally on the Pi.

## Optional Walmart product search

Run a local SearXNG service with JSON enabled (`search.formats` contains `html`
and `json`). Set `walmart_search.searxng_url` in the private `/data/config.json`
to the reachable base URL, e.g. `http://UNRAID-LAN-IP:9119`, and restart HomeBoard.
Do not expose SearXNG publicly. Open Groceries → Shop Walmart → Find matches to
look up selected, unmatched groceries sequentially. Select from five initial validated Walmart product URLs, use Show more for up
to 20 returned matches, or Edit search to refine brand, size and product terms; remembered products are skipped unless you
choose Find alternatives. Search sends grocery names to SearXNG and its configured
search engines. Search results do not verify prices, package counts, availability
or fulfillment location. Check these on Walmart before checkout. Manual product
links and numeric IDs still work without SearXNG. No Walmart affiliate API or
direct Walmart scraping is used by this lookup.

### Weather data source

**Settings → Weather → Weather provider** defaults to Automatic: nearby NWS station
observations (up to 90 minutes old) and available NWS day/night forecasts for US
locations. Open-Meteo supplies fallback conditions, extended forecasts and solar
times. The weather card lists its source, station ID and observation/model time;
calendar weather tooltips identify the forecast source (NWS lows are overnight lows).
Select Open-Meteo only for the original behavior. Existing latitude, longitude and
temperature units are preserved. Weather is refreshed every five minutes; stations
may report less frequently. No API key is required.

### Fun holidays

**Settings → Calendar → Show fun holidays** is enabled by default. HomeBoardTouch
includes 25 optional national and unofficial observances per year, e.g. Pizza Day, Pi Day,
Doughnut Day and Leif Erikson Day. They use local date rules, appear in gold with emojis, are read-only
and are never added to Google Calendar. Regular events take priority in the month
grid. The same cross-calendar deduplication option applies. Fixed-date and
weekday-based observances repeat every year without any network requests.

Under Calendar settings, upload a JPEG, PNG or WebP as the Leif Erikson Day
picture; it saves immediately in the private /data/holiday-art directory, separate
from slideshow pictures. Tap the October 9 calendar event to view it. Remove or
replace it in the same settings. No artwork is included in the repository.
