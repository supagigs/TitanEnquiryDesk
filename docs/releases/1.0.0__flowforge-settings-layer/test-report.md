# Test report — 1.0.0 (3 Dec 2026)

Environment: local staging bench `titan-staging.localhost` (frappe 16.61.0, crm 16.4.0, frappe_whatsapp 1.0.12), synthetic data, Zoho and WhatsApp Simulated. Production not touched. Backup taken before migrate.

| Suite | Result |
|---|---|
| `bench --site titan-staging.localhost run-tests --app titan_desk` | **35/35 OK** (9 new for this release) |
| `tests/e2e/http_test.py` | **12/12** |
| `tests/e2e/ui_test.py` | **20/20**, no console errors |
| Side panel browser check (Apps flyout, footer order, keyboard, collapsed) | passed; screenshots 90–92 |
| `ruff check titan_desk --select E9,F` | clean |
| `yarn build` | OK |

New tests cover: B1 (sources setting, no follow-up at insert), B2 (Hot temperature escalates), B3 (rule → owner → default user), B4 (enquiry fields in API), I1 (FlowForge engine stops desk follow-ups, escalation still runs), I2 (create_approval idempotent; failed send recorded as Failed with reason; send on approve), I3/I4 (settings API, end date, duplicate owner map rejected), I5 (phone normalisation), I6 (temperature filter), I7 (knowledge permissions), I10 (daily actuals).

Not tested here: live WhatsApp (Meta), FlowForge calling the new APIs, patches on live data (run on a staging copy of production first).
