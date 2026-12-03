# Test report — 1.0.0 (3 Dec 2026)

Environment: local staging bench `titan-staging.localhost` (frappe 16.61.0, crm 16.4.0, frappe_whatsapp 1.0.12), synthetic data, Zoho and WhatsApp Simulated. Production not touched. Backup taken before migrate.

| Suite | Result |
|---|---|
| `bench --site titan-staging.localhost run-tests --app titan_desk` | **39/39 OK** (13 new for this release) |
| `tests/e2e/http_test.py` | **12/12** |
| `tests/e2e/ui_test.py` | **20/20**, no console errors |
| Side panel browser check (Apps flyout, footer order, keyboard, collapsed, mobile, dark) | passed; screenshots 10, 80–81, 90–92 |
| Phone patch dry run on messy sample leads (rolled back) | only clear single numbers changed; others left and flagged; second run changes nothing |
| `ruff check titan_desk --select E9,F` | clean |
| `yarn build` | OK |

New tests cover: B1 (sources setting, no follow-up at insert), B2 (Hot temperature escalates), B3 (rule → owner → default user), B4 (enquiry fields in API), I1 (FlowForge engine stops desk follow-ups, escalation still runs), I2 (create_approval idempotent; failed send recorded as Failed with reason; send on approve), I3/I4 (settings API, end date, duplicate owner map rejected), I5 (phone normalisation), I6 (temperature filter), I7 (knowledge permissions), I10 (daily actuals).

Not tested here: live WhatsApp (Meta), FlowForge calling the new APIs, patches on live data (run on a staging copy of production first).

## Independent review (3 Dec 2026)

A separate reviewer read the whole diff. Findings and what was done:

| Finding | Severity | Fix |
|---|---|---|
| Redis dump `titan_desk/dump.rdb` committed (local test site cache only: example.com users, no tokens, no production data) | blocker | Removed; `*.rdb` ignored; Redis now runs outside the app folder. Use **Squash and merge** so it never reaches main |
| Phone normalisation turned unclear values into wrong numbers (two numbers in one field, extensions, short numbers) | blocker | Only clearly single numbers are rewritten; others left as they are. Patch logs a Titan Desk Event per lead (Phone normalised / Phone not normalised) instead of one Error Log |
| `create_approval` open to any desk user; `get_automation_settings` exposed the owner map to sales users | should-fix | Both need Titan Sales Manager / Titan Desk Admin; FlowForge gets its own API user with Titan Desk Admin |
| Email approval for a lead with no email showed as Sent | should-fix | Fails with "This lead has no email address" |
| A failed send could leave partial writes | should-fix | Savepoint before sending, rolled back on failure |
| IndiaMART re-added to Automation sources on every migrate | should-fix | Seeded once only |
| Day-by-day chart did not measure what its labels say, and did not add up to the weekly goals | should-fix | One definition each, used for both: calls with Hot leads that have taken place; leads whose requirement became fully captured that day; leads that replied to a message we sent |
| FlowForge notice missing on Settings | should-fix | Added |
| Esc in the Apps submenu closed the whole menu | should-fix | Esc goes back one level |
| Settings, Get started and Open in CRM hidden on mobile (found in our own mobile check) | should-fix | Footer shown on mobile; Collapse hidden there |
| Same run ID sent twice at once could error; AI status set after insert | nit | Duplicate returns the existing approval; status set before insert |
| Temperature filter styles leaked between pages | nit | Scoped styles |

Added after review (owner request, 3 Dec): Contact numbers get the country code on save (main fields and phone rows) and through a one-time patch; a WhatsApp send adds the code to the lead's number if missing and stops if the number is unclear. Tests: contact save and patch, send without country code.

Left as is: no arrow up/down in menus; ruff's wider 0.16 default rules report the same style notes as on main plus two `dict()` notes on the new lead fields.
