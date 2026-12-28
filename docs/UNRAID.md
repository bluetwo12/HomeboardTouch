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

## 3. Photos and emojis

Add JPEG, PNG or WebP photos (up to 25 MiB each) directly to data/photos.
Set display.screensaver.enabled to true and customize idle_seconds and
photo_seconds. Restart the server after editing settings. Touch Photo frame
to preview it or wait for the kiosk idle timeout. The clock uses the device
timezone and selected 12/24-hour setting. Touch again to return to the dashboard.
If there are no photos, the configured board background is shown.
The folder is re-read each time the frame starts. Subfolders, album management,
HEIC and authenticated phone uploads are later milestones.

Edit calendar.emoji_rules to customize the ordered, case-insensitive,
whole-word keyword rules. The first match wins and the original calendar title
on Google is never modified. Existing config files without rules remain
unchanged. Calendar events can be opened by tapping them, but are not editable yet.

## 4. Security

This build assumes a trusted home LAN. It does not have household authentication.
Anyone who can reach the service can see board data and enabled photos.
Do not expose the port to the internet or through an unauthenticated reverse
proxy. No mobile-upload or write-enabled Calendar API is exposed in this phase.

## 5. Tests and rollback

    python -m pip install -r requirements.txt
    python -m unittest discover -s tests -v
    node --check static/app.js

For a rollback, stop the container and rebuild from main in a separate checkout;
keep a private backup of the data directory. Original main expects the config
and token files next to server.py (not /data) unless deployment is adapted.

The first development commit passed five Python tests and JavaScript syntax
validation. Browser smoke testing was attempted, but the available environment
did not contain a working Chromium binary. Touch gestures, real rendering,
Docker deployment, and optional live integrations still need device testing.
