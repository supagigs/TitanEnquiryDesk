# Titan Desk 1.0.1: Inbox live updates

Status: released, live on titansteelengineers.frappe.cloud (confirmed 7 Dec 2026; merged in PR #4)

Also known as: "inbox not reloading when a WhatsApp message arrives".

| File | What |
|---|---|
| README.md | This page: problem, change, tests |

## Problem
On /titan-desk/inbox a WhatsApp message received for a lead did not appear until the page was refreshed. The server already sent a realtime event for each incoming message (`titan_desk_update`), but the Inbox page did not listen for it.

## Change
- The desk connects to the site's realtime (socket.io) server the same way Frappe's own desk does: same origin on Frappe Cloud, the socketio port under `bench start`. Boot data now carries `sitename`, `socketio_port` and `dev_server`.
- The Inbox reloads the open chat and the list on `titan_desk_update` (desk events, e.g. message in) and on CRM's `whatsapp_message` (message added or status changed, e.g. delivered/read). Sidebar counts refresh on the same events.
- Safety net: if the realtime connection is down, the Inbox checks every 20 seconds, and always when the browser tab becomes visible again.
- New frontend dependency: `socket.io-client` 4.8 (matches Frappe 16's socket.io 4.8 server).

## Tests (staging site titan-staging.localhost, ERPNext 16.62.0, bench start with realtime server; production not touched)
| Check | Result |
|---|---|
| `tests/e2e/live_test.py` (new): Inbox open in the browser, message arrives from another session | 4/4; message shown after 0.6 s without refresh |
| `bench run-tests --app titan_desk` | 50/50 OK |
| `tests/e2e/http_test.py` | 15/15 |
| `tests/e2e/ui_test.py` | 27/27, no console errors |

Not tested: a real Meta webhook message (needs the live WhatsApp account). That path inserts the WhatsApp Message the same way, so the same events fire.

## After deploy
Frappe Cloud runs the realtime server already (Frappe's desk uses it). After `bench migrate` and a build, open the Inbox, send a WhatsApp message to the business number from a phone, and check it appears without refreshing.
