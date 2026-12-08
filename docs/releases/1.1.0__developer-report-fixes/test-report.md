# 1.1.0 test report

All runs on the isolated staging site `titan-staging.localhost` (bench `/home/claude/staging-bench`, port 8000; Frappe 16.61, Frappe CRM 16.4.0, frappe_whatsapp 1.0.12, ERPNext 16.62.0), WhatsApp and Zoho in Simulated mode, supervised mode on. The live site was not touched. Staging was backed up before the first migrate (7 Dec 2026, 20:34).

Users: `mirza@titan.test` (Titan Sales Manager + Titan Desk Admin), `lead@titan.test` (Titan Sales Manager only, added for 1.1.0), `sales@titan.test` (Titan Sales User).

## Results (7 Dec 2026, after the review fixes)

| Suite | Command | Result |
|---|---|---|
| Unit tests (whole app) | `bench --site titan-staging.localhost run-tests --app titan_desk` | **164 / 164 pass** (50 from 1.0, 114 new in `test_v110_a.py` and `test_v110_b.py`) |
| HTTP checks, 1.0 | `python3 tests/e2e/http_test.py` | **15 / 15** |
| HTTP checks, 1.1.0 (every new or changed call, with sales / manager / admin) | `python3 tests/e2e/http_v110_test.py` | **47 / 47** |
| Browser checks, 1.0 (desktop + mobile) | `python3 tests/e2e/ui_test.py` | **27 / 27** |
| Browser checks, 1.1.0 (desktop, mobile, dark; manager+admin and sales user) | `python3 tests/e2e/ui_v110_test.py` | **36 / 36**, no console errors |
| Live Inbox updates | `python3 tests/e2e/live_test.py` | **4 / 4** |
| Prototype (design reference) | `python3 prototype/check_prototype.py` | **31 / 31** |
| Migrate with both patches | `bench --site titan-staging.localhost migrate` | OK; requirement % recalculated, originals copied |

Three 1.0 tests were updated: the setup-step count (9 with the new "Secure the WhatsApp webhook" step); the simulated Zoho import test now takes its date range from the sample records (it failed once they were older than 11 days); and the daily-goals test, after a real fix: a lead with the same event on two days of the week was counted on both days but once in the week, so the day-by-day chart could add up to more than the weekly goal; each lead is now counted on its first day. The 1.0 unit test for an approval outside the 24-hour window was also updated to the new rule (C1, BR6): approval is blocked and nothing is sent, instead of being marked Failed.

## What the 1.1.0 checks cover

- **A1** the Inbox, Pipeline and the saved lead field show the same requirement %; recalculated on save (any route) and when a template changes.
- **B1–B4** reject keeps the escalation reason; Mark handled / Resume AI / Pause AI and the one state-based header button; "AI keeps handling" on and off; every end of an escalation logged.
- **C1–C5** options, chosen and edited option recorded, price warning, idempotent on run ID, managers only; blocked outside the window without an approved template, including when the window closes after the card loaded; another approved template can be picked; bulk reject (managers); badge equals the list for each role; no double send when two people approve at once.
- **D1, G1, G3–G5, G11** originals, activity list with old/new and Person/Automation (one row per action), photo thumbnail, ignored messages (events they raised withdrawn), summary and reason on top, history.
- **E1, G10** simulated messages go through the normal save path; supervised mode holds automated sends, including ones that set the "sent by a person" field themselves and sends by the FlowForge user, and releases them on approval; failed sends can be retried.
- **E2–E5** test leads hidden from non-admins in every desk call, in Frappe CRM's lists, and in the standard record API for WhatsApp messages, approvals and desk events (and their private files); deleting a lead in CRM with events, approvals, sync logs, WhatsApp messages and a booked call; archive and restore (and no AI switched back on while archived); admin reset and delete (refused for real leads and non-admins).
- **F1–F3, G6–G8** catalogue state and fields, list scrolling in its own panel, knowledge fields, listing for FlowForge, review reminders.
- **G2, G9, G12–G16** Pipeline filters and cards, settings for FlowForge, company details, Escalations card, FlowForge page notice (managers only), sidebar order, escalation managers limited to Titan Sales Managers.

## Independent review

A separate reviewer that had not seen the build read the whole change against the plan's business rules and found 16 defects. All 16 were fixed, each with a unit test:

| # | Finding | Severity | Fix |
|---|---|---|---|
| 1 | Supervised mode could be bypassed by an automated sender setting the "sent by a person" field, or by sends from the FlowForge user | High | The field is set only by the desk itself; client values are ignored; FlowForge sends are held; messages already delivered elsewhere aren't held twice |
| 2 | Messages, approvals and events of test leads (and other salespeople's leads) were readable through the standard record API; sales users could edit approvals | High | Permission rules on WhatsApp Message, Titan Reply Approval and Titan Desk Event; sales users read-only on approvals |
| 3 | An archived lead's AI could be switched back on from the chat | Medium | Refused until the lead is restored; archived chats are read-only |
| 4 | Deleting a lead in CRM was blocked by a call booked from the desk | Medium | The lead is removed from its calendar events on delete |
| 5 | Two people approving at once could send twice | Medium | The approval is locked and re-checked |
| 6 | A template could be sent unseen if the 24-hour window closed after the card loaded | Medium | Refused with "reload to choose a template" |
| 7 | Approve stayed disabled when another approved template was chosen | Medium | Follows the chosen template's preview |
| 8 | Product-line changes from the requirement sheet weren't logged; webhook escalations were labelled Person | Low | Logged; webhook and jobs are Automation |
| 9 | Held, rejected and ignored messages counted in metrics | Low | Excluded |
| 10 | Approvals badge counted approvals a salesperson can't open | Low | Same rule as the list |
| 11 | Test-lead counts and live events reached non-admins | Low | Filtered; live events for test leads go to admins only |
| 12 | Error log lost after a failed approval send; held message stuck after a failure | Low | Log kept; failed approvals can be retried |
| 13 | Orphan option rows after deleting or resetting a test lead | Low | Removed |
| 14 | Approvals and Today made many queries per row | Low | Loaded once per request; output unchanged (tested) |
| 15 | Duplicate rows in the activity list | Low | One row per action |
| 16 | The product line couldn't be cleared | Low | Fixed |

A second independent pass checked each fix: 13 were complete, 3 partly (supervised mode, query counts, held messages after a failure), and it found 6 new defects. All were fixed with tests:

| # | Finding | Severity | Fix |
|---|---|---|---|
| 17 | A client-set message ID still got a text message past supervised mode | High | Only a template that the WhatsApp app has already sent and recorded is exempt (the app never re-sends those); any other message is held and its ID cleared |
| 18 | A held message not linked to a lead stayed stuck with no approval | Medium | It becomes an approval with no lead, for managers; the 24-hour window comes from the number's last message |
| 19 | A template chosen on the card was ignored if the window reopened before approval | Medium | The chosen template is sent |
| 20 | A retry race and failures after Meta accepted a message could cause a resend | Medium | The approval is read under the lock; only a failed send marks it Failed |
| 21 | Retention left option rows | Low | Deleted with their approvals |
| 22 | Booking a call on an archived lead changed its AI; held/rejected messages counted as sent or showed delivered ticks; CRM's own WhatsApp panel reply broke for sales users; approvals list still loaded each row separately; scheduled jobs labelled Person | Low | Fixed |

A third, narrow security re-check attacked the running staging site as each role and as an anonymous caller. It found that supervised mode could still be bypassed through records forged by the standard record API, the WhatsApp app's bulk retry and scheduled notifications, and its unsigned webhook (which could flip a held message); that managers could reset decided approvals and send them again through the record API; and that customer photos were stored as public files. All fixed with tests: client-set send state is ignored; every path to Meta refuses an unreleased send during supervised mode; notifications are held as approvals; Titan roles are read only on WhatsApp messages and approvals; decided approvals can't be edited outside the desk; incoming media is private (patch for existing files). Each attack was re-run and refused. A final check found two last gaps (a Titan Desk Admin could still edit some fields of a decided approval through the record API; WhatsApp Notifications called the account URL in Simulated mode); both fixed with tests.

A fourth independent review (8 Dec 2026) checked the changes made from the owner's answers and found 2 defects (an archived lead's AI could become Active through an ignored message after a take-over; Restore could undo a hold set while the lead was archived), 4 medium issues (the webhook check switched itself off if the secret couldn't be decrypted; the Follow-up template patch could stop a migrate on leftover settings data; email replies from the desk weren't recorded, so FlowForge's history missed them; a WhatsApp Notification couldn't be deleted once an approval named it) and 6 low ones (a dismissed failure lost its reason; refused webhook posts filled the Error Log; webhook tests missing; FlowForge counted test runs and cancelled runs as failures; a missing accessibility role; CRM roles' read-only sharing, no change needed). All fixed with tests.

A fifth review checked those fixes and found 6 more issues: Restore of a lead moved to a closed stage while archived switched its AI on; a record save (form or API) could switch an archived lead's AI on; an unreadable Meta secret leaked Frappe's "failed to decrypt" message to anonymous webhook callers and the WhatsApp page gave the wrong warning; emails sent by the FlowForge user counted as a person's reply; approvals didn't follow a renamed WhatsApp Notification; a long dismissal reason could cut off the failure reason. All fixed with tests. A sixth check of those fixes found two last gaps (one API call could clear the archived flag and switch the AI on together; leads converted by Frappe CRM, or in a stage of type Lost such as "Unqualified", weren't treated as closed on Restore). Both fixed with tests; the API attack was re-run on staging and refused.

Known and unchanged from 1.0: when a manual reply's WhatsApp send fails (outside an approval), the whole request is rolled back, so its Error Log entry is lost; the error message itself is still shown to the user.

## Not covered here

- Live WhatsApp sending to Meta (needs the verified business account; Live mode is exercised only through the 1.0 send-failure test).
- FlowForge's side (it is not installed on staging; its page shows the "not connected" notice until its record names are confirmed, open question 1).
- A staging run on a copy of production with the two patches: to do before deploy (plan, risks).
