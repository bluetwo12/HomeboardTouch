# HomeboardTouch — initial Unraid deployment

This development build preserves the normal `python server.py` launch method.
On Unraid the backend runs in a single container and the display runs its browser
on a Pi or tablet. Docker and actual Unraid hardware have not yet been tested.

## 1. Prepare persistent data

Get this development branch onto the Unraid host or another Docker build machine.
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
`/mnt/user/appdata/homeboardtouch:/data` and prepare that directory as above.
The host port can be changed on the left side of the mapping if 8080 is taken.
Set TZ to your local time zone (default America/New_York).

Browse to http://UNRAID-IP:8080/ from a phone and
http://UNRAID-IP:8080/?kiosk=1 from the touchscreen browser.
The legacy local-board behavior is preserved; `?kiosk=0` opts out when
testing at localhost. The remote kiosk honors the app's browser blackout
schedule when it is enabled, but the original Pi watchdog and true monitor
power commands need a client-side setup and are not configured by Docker.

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

**Settings → Calendar → Calendar layout** defaults to Fixed calendar month.
All date positions stay the same throughout the month, with leading/trailing
days muted and today highlighted. The grid automatically changes at the next
month; Rolling weeks remains available. The weeks setting controls the rolling
view and upcoming agenda horizon.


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

This development version has an optional shared household password, server-side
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

For a rollback, stop the container and rebuild from main in a separate checkout;
keep a private backup of the data directory. Original main expects the config
and token files next to server.py (not /data) unless deployment is adapted.

The latest development milestone passed sixteen Python tests and JavaScript syntax checks.
Chromium browser smoke tests at 1366×768 and 390×844 verified sign-in, event
details, agenda, settings save, phone-style photo upload, slideshow and sign-out,
plus Google calendar selection and event creation/edit/deletion against a mock provider.
Docker deployment, physical device testing, and live provider integrations
still require verification.
