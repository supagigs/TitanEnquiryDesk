# 1.1.2 test report

All runs are on the isolated staging site `titan-staging.localhost` (bench `/home/claude/staging-bench`), with WhatsApp in Simulated mode. Production was not touched. Staging was backed up before each migrate.

## Results (final run, 10 Dec 2026, about 17:24 IST, after the third review)

| Check | Result |
|---|---|
| Unit tests (`bench --site titan-staging.localhost run-tests --app titan_desk`) | 294 tests, all OK |
| New unit tests | `test_v112_direct` 25 (plus 1 number-format test), `test_v112_autosend` 23 |
| Frontend build (`yarn build`) | builds |
| HTTP e2e: `http_test` / `http_v110_test` / `http_v111_test` | 15/15, 47/47, 47/47 |
| HTTP e2e: `http_v112_test` (Direct chats) / `http_v112_autosend_test` | 15/15, 13/13 |
| Browser e2e: `ui_test` / `ui_v110_test` / `ui_v111_test` / `ui_v112_test` (Direct tab) | 27/27, 36/36, 23/23, 7/7 |
| Live check: `live_test` | 4/4 |
| Prototype checks: `prototype/check_prototype.py` plus the Direct-chat and auto-send click-throughs | 31/31, 13/13, 10/10 |

Notes:
- One run had end-to-end failures. They were caused by leads the Direct-chat unit tests had left on staging; one was named "Vardhan Valves", like a demo lead. The tests now use their own names and remove their leads at the end. The leftovers were removed and every script passed.
- Supervised mode is on on staging, so the HTTP run covers "supervised mode wins". The actual auto-send is covered by the unit tests.
- `ui_v112_test.py` covers the app's Direct tab in the browser: All has no Direct chats; the count; newest first; no temperature filter; no reply box; Mark as spam.

## Review
An independent review of the whole change (10 Dec, 16:15) found 2 high, 5 medium and 7 low problems. A second independent review of the fixes and the Direct tab (16:50) found nothing critical, plus 2 medium and 8 low problems. A third review of those fixes and the archived-lead change (17:15) found 4 medium and 5 low problems; all are fixed except a Postgres-only note. The fixes and the backlog items are listed in [status.md](status.md).
