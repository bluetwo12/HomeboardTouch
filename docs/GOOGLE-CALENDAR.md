# Google Calendar setup (development branch)

HomeboardTouch connects directly to Google Calendar using OAuth, with one web
client and separate consent/token storage for each family account. The original
read-only iCal feeds still work. Google stays the source of truth; the board
polls the current calendar window and sends authorized changes to Google
immediately. A full persistent/incremental-sync cache, offline edits and
navigation outside the configured window are future milestones.

## Create the OAuth client

1. In the [Google Cloud console](https://console.cloud.google.com/), create or
   select a project and enable the Google Calendar API.
2. Configure Google Auth Platform consent/audience and create a **Web application**
   OAuth client. For a personal app in Testing status, add both household Google
   accounts as test users. Google currently expires external Testing refresh tokens
   after seven days when Calendar scopes are requested; publishing/verification
   requirements depend on your app and audience.
3. Register this exact authorized redirect URI for local development:
   `http://127.0.0.1:8080/auth/google/calendar/callback`.
   For an Unraid deployment, an SSH local port-forward through your private LAN
   can expose the app temporarily to the browser at 127.0.0.1:8080. Alternatively
   register the exact private HTTPS URL plus
   `/auth/google/calendar/callback`, as allowed by Google's redirect rules.
   Start consent from that same origin so the household session cookie is present
   at the callback. Never forward the Homeboard port to the public internet.
4. In the private server config.json set google_calendar.client_id,
   google_calendar.client_secret and google_calendar.redirect_uri. The two
   default slots are Me and Partner; edit their names and colors as desired.
   Restart Homeboard. Enable household authentication before proceeding
   (see UNRAID.md). Do not paste real client secrets into chat, frontend files
   or GitHub.

The requested scopes are `calendar.events` and
`calendar.calendarlist.readonly`; no Gmail or Drive access is requested.

## Connect both accounts

Open Settings, then Google Calendar accounts. Click Connect Google for the first
slot and complete consent with the intended Google account. Repeat for the
other slot with the other account. A duplicate Google account in two slots is
rejected. Select the calendars you wish to display and change their colors,
then save each account's selection. Shared calendars selected in both accounts
are shown once (first configured account takes precedence). Remove any
corresponding old iCal feed manually in config.json to avoid duplicate events
between the legacy feed and the Google API.

The server stores credentials and selections in `google-calendar.json` in its
persistent data directory, which is ignored by Git. Back it up privately.
Disconnect removes the local connection, not the Google account or events;
revoke the app's access in Google account security settings if desired.

## Event changes

Tap + Event on Calendar or Agenda to create an event on a selected writable
calendar. Tap an existing event for details; supported Google events have Edit
and Delete buttons. Changes use Google directly, not a copied local calendar.
All-day event end dates are displayed as inclusive in the editor and converted
to Google's exclusive date on save. Timed edits use the touchscreen/phone
local timezone and are sent as offset-bearing timestamps.

Google's returned role and current event metadata are checked before changes,
and ETags are used to prevent overwriting a newer event. Read-only calendars,
events with guests, locked/special events and full recurrence series are not
editable here. A permitted expanded recurrence instance is edited or deleted
as a single occurrence only. Creating repeating events, attendee/notification
management, manual emoji overrides and moving events between calendars are
future features. Existing event fields other than title/start/end are preserved
by patch operations.

## Tests and limitations

Unit tests simulate Google OAuth, two-account selection, refresh, pagination,
event creation/patch/deletion, permission checks and conflict handling. Chromium
smoke tests at desktop and phone sizes also exercised the calendar selection and
create/edit/delete UI against a temporary mock Google server. No real
Google account has been connected or changed during development. Successful
live OAuth and changes must be checked against a disposable test event after
deployment. This is a development build, not a production security audit.

Official references:
- https://developers.google.com/identity/protocols/oauth2/web-server
- https://developers.google.com/identity/protocols/oauth2
- https://developers.google.com/workspace/calendar/api/auth
- https://developers.google.com/workspace/calendar/api/v3/reference/events/list
- https://developers.google.com/workspace/calendar/api/v3/reference/events/patch
- https://developers.google.com/workspace/calendar/api/v3/reference/calendarList/list
