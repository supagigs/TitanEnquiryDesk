# End-to-end checks (staging only)

Run against an isolated staging site served at http://127.0.0.1:8000 (`bench use <staging-site>` then `bench serve --port 8000`).
Create the synthetic users first (`mirza@titan.test` manager+admin, `sales@titan.test` sales user, and for 1.1.0 `lead@titan.test` Titan Sales Manager only; password `Titan@12345`), with Zoho and WhatsApp in Simulated mode.

```bash
python3 tests/e2e/http_test.py   # API, permissions, CSRF, guest access (seeds demo data)
python3 tests/e2e/http_v110_test.py   # 1.1.0 calls and permissions
python3 tests/e2e/ui_test.py     # browser journeys + screenshots (needs playwright + chromium)
```
Never point these at production.

The 1.1.1 scripts (`http_v111_test.py`, `ui_v111_test.py`) add a dummy outgoing email account, "Titan E2E Outbox" (SMTP host `smtp.invalid`, so nothing leaves the machine), when they start and remove it, with the emails queued through it, when they finish. They run `bench --site $SITE execute titan_desk.tests.e2e_fixtures.add_outbox` / `remove_outbox` in `$BENCH` (defaults `/home/claude/staging-bench`, `titan-staging.localhost`); the helpers refuse any site that isn't `*.localhost`. An account that was already there is left in place.
