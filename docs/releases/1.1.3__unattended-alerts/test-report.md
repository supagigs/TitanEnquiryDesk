# 1.1.3 test report

All runs are on the isolated staging site `titan-staging.localhost` (bench `/home/claude/staging-bench`), with WhatsApp in Simulated mode. Production was not touched. Staging was backed up before each migrate.

## Results (final run, 11 Dec 2026, about 15:05 IST, after the third review)

| Check | Result |
|---|---|
| Unit tests (`bench --site titan-staging.localhost run-tests --app titan_desk`) | 344 tests, all OK |
| New unit tests | `test_v113_alerts` 29, `test_v113_holidays` 21 |
| Frontend build (`yarn build`) | builds |
| HTTP e2e: `http_test` / `http_v110_test` / `http_v111_test` / `http_v112_test` / `http_v112_autosend_test` / `http_v113_test` (alert settings) | 15/15, 47/47, 47/47, 15/15, 13/13, 8/8 |
| Browser e2e: `ui_test` / `ui_v110_test` / `ui_v111_test` / `ui_v112_test` | 27/27, 36/36, 23/23, 7/7 |
| Live check: `live_test` | 4/4 |
| Prototype checks: `check_prototype.py` plus click-throughs (Direct chats, auto-send, alerts card, holidays card, 1.1.1 features and bell) | 31/31, 13/13, 10/10, 3/3, 7/7, 40/40 |

Notes:
- **What the alert tests cover:** every "Done when" item in [plan.md](plan.md), with the job run at fixed times:
  - exactly one draft alert to the default escalation user for a test lead, linked to the approval;
  - exactly one customer-waiting alert, and none when a reply goes within 30 minutes;
  - only the draft alert when a draft is pending;
  - overnight items alert once at the next working day's start;
  - one manager alert;
  - no change to the lead;
  - 0 turns an alert off.
- **Also covered:** email replies, held and failed sends, ignored messages, reactions, go-live (D1), holidays (D2), closed stages, "check every", and what happens with nobody to send to.
- **Holidays without a company:** staging has no default company, so the Holidays card shows a note there. The holiday tests use a temporary company, and the card's screenshots used sample data.
- **The one failing run:** a run before the no-company fix failed 3 browser checks (the Holidays request returned an error on the Settings page). It was fixed and the final run passed.

## Reviews
- **Alerts (13:45):** 1 high and 6 medium findings, all fixed.
- **Holidays and the alert fixes (14:00):** no permission holes. 1 medium-high, 3 medium and 5 low findings, all fixed.
- **The parts not yet reviewed (14:45):** nothing critical. 2 medium, 1 medium-low and 4 low findings, all fixed.

The fixes from the third review are tested but have not been reviewed again. Details are in [status.md](status.md).
