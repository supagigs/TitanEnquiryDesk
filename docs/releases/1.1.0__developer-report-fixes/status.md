# 1.1.0 build status

Running log of the implementation. The plan is [plan.md](plan.md); open questions for the owner are at the end.

## 7 Dec 2026

- 20:29 Owner approved the plan and prototype and asked for the full scope (35 items) without cutting scope, with questions logged rather than assumed.
- 20:35 Phase 0 on branch `release/1.1.0`: data model from plan 11.1 (lead, WhatsApp Message and ERPNext Item custom fields; Titan Reply Option, Titan Template Purpose and Titan Escalation Manager child tables; new fields on approvals, settings, events, Zoho sync log and knowledge entries), two patches (A1 requirement %, D1 originals), shared helpers (test/archived lead filters, audited lead writes, `end_escalation`), API wrappers. Staging backed up, migrated; the existing 50 unit tests pass.
- 20:37 Parallel build started: two server streams (approvals and send path; leads, audit, knowledge, settings, reports) and two screen streams (Approvals and Inbox; Pipeline, Knowledge, WhatsApp, Settings, Today, FlowForge page and sidebar).
- 21:05 All four streams finished. Integration: `draft` made optional on approvals (options and template proposals have none), held messages no longer logged as sent, the 1.0 test for an out-of-window approval updated to the C1 rule (blocked, nothing sent).
- 21:10 Staging: 87 unit tests pass; HTTP checks 15/15 (1.0) and 47/47 (1.1.0, `tests/e2e/http_v110_test.py`); browser checks 27/27 (1.0) and 35/35 (1.1.0, `tests/e2e/ui_v110_test.py`, desktop, mobile, dark); prototype check 31/31.
- 21:12 Independent review started.
- 21:37 Review found 16 defects (supervised-mode bypass through a client-set field; test-lead and other leads' messages and approvals readable through the standard record API; archived leads' AI could be switched back on; CRM deletion blocked by a booked call; a double-send race on approval; and smaller ones). All 16 are being fixed in two parallel streams.
- 22:02 All 16 fixed, each with a unit test. Staging: 108 unit tests pass; HTTP 15/15 and 47/47; browser 27/27 and 35/35; live updates 4/4; prototype 31/31. A second independent pass checks each fix.
- 22:20 Second pass: 13 of 16 fully fixed, 3 partly, and 6 new defects (a client-set message ID could still bypass supervised mode; held messages not linked to a lead were stuck; a chosen template ignored if the window reopened; a retry race; retention left option rows; small display and count issues). All fixed with tests.
- 22:50 Staging: 117 unit tests pass; HTTP 15/15 and 47/47; browser 27/27 and 35/35; live updates 4/4; prototype 31/31. A narrow independent security re-check runs before the PR.
- 23:00 Security re-check: supervised mode could still be bypassed through records forged by the standard record API, frappe_whatsapp's bulk retry and its scheduled notifications, and the unsigned webhook could flip a held message; managers could reset decided approvals through the record API; customer media was stored as public files. All fixed: client-set send state ignored, every path to Meta refuses an unreleased send during supervised mode, notifications held as approvals, Titan roles read only on WhatsApp Message and approvals, decided approvals locked, incoming media private (with a patch).
- 23:35 Staging: 126 unit tests pass; HTTP 15/15 and 47/47; browser 27/27 and 35/35; live 4/4; prototype 31/31. Final narrow re-check running.

- 23:05 Owner answered question 1 (FlowForge page): built as decided.
- 23:10 Last re-check findings fixed: decided approvals can't be edited at all outside the desk, a held approval's text and channel are locked, admins can't share approvals, WhatsApp Notifications don't call Meta in Simulated mode. Owner answered question 2 (Follow-up template carried over on upgrade). Staging: 133 unit tests, HTTP 15/15 and 47/47, browser 27/27 and 35/35, live 4/4.

## Open questions for the owner

Logged during the build instead of assuming. Nothing that depends on them was guessed.

| # | Item | Question | Built meanwhile (changeable) |
|---|---|---|---|
| 1 | G14 | ~~FlowForge's record names.~~ **Answered 7 Dec, 23:03:** app `flowforge` (repo supagigs/flowforge): workflows FF Workflow, runs FF Execution. List every workflow on the site; **workflows only, no agents or skills.** | Built: the page reads FF Workflow and FF Execution (trigger from the workflow graph, on/off from its status, 7-day runs and success rate, failures linking to FlowForge's Executions page). |
| 2 | E3 | ~~Deleting a lead in CRM was also blocked by its WhatsApp messages. Unlink them (they stay, with the number), delete them with the lead, or let CRM keep blocking?~~ **Answered 7 Dec, 23:32: keep them, unlinked (as built).** | Unlinked; they keep the lead's name. |
| 3 | E4 | Restore puts back the AI status from before archiving. If that was "Paused (escalated)", the escalation itself was ended by Archive. Keep it literal, or restore as "Paused"? | Literal. If the Archived event was purged by retention, "Paused". |
| 4 | G16, E2 | Desk Settings: may managers change the automation engine and the simulated WhatsApp account, or only admins? | Admins only (also test numbers and the FlowForge API user). |
| 5 | E5 | Reset test lead clears messages, approvals, events, requirement, escalation, AI status, stage, summary and follow-ups. Should it also clear product line and temperature? | Kept. |
| 6 | F3 | FAQ / notes / documents / policies: full entries in one scrolling panel (as in the prototype), or a title list with a detail panel like the catalogue? | As in the prototype. |
| 7 | G8 | Review reminders for entries with no owner: every Titan Sales Manager, or the escalation "Managers to notify"? | Every Titan Sales Manager; one reminder per review period. |
| 8 | C4 | The "salesperson's name" placeholder: the lead's owner or the person approving? | Lead owner, else the person sending. |
| 9 | C4 | Which lead fields may be mapped to template placeholders? | First and last name, lead name, organization, email, mobile, product line, missing details (up to 3), company website and email, salesperson's name. |
| 10 | C1, C4 | ~~Seed the Follow-up purpose on upgrade?~~ **Answered 7 Dec, 23:10: copy it.** | Built: patch `seed_followup_template_purpose` puts the 1.0 Follow-up template under the Follow-up purpose (once; an existing row wins). Its placeholders stay unmapped until a manager maps them on the WhatsApp page, so nothing goes out half-filled. |
| 11 | G10 | A held (supervised-mode) message whose approval is rejected: status "Rejected", "Not sent", or deleted? | "Rejected"; it stays visible in the chat. |
| 12 | G10 | ~~A person sending from the CRM's own WhatsApp panel (not the desk) is held in supervised mode. Keep, or treat any Titan desk user as a person?~~ **Answered 7 Dec, 23:25: hold them (as built).** | Held (the plan's wording: any send not made in the desk or by an approval). |
| 13 | G11 | Conversation history: include emails? Per-message English/original needs translation fields FlowForge would fill. | WhatsApp only; `original` empty. |
| 14 | G4 | When an ignored message ended the escalation it caused, what AI status? | Active only if the escalation had paused it. |
| 15 | E1 | With no WhatsApp account at all, simulated messages are stored without one (as in 1.0). Require a simulated account, created on install? | As in 1.0. |
| 16 | E3 | ~~A desk-booked call makes Frappe CRM add its own notification linked to the lead; a direct delete (not CRM's delete dialog) is blocked by it. Should the desk unlink or delete CRM's notifications on delete?~~ **Answered 7 Dec, 23:33: unlink them. Built: CRM Lead on_trash unlinks CRM Notifications too, so no delete route is blocked.** | Left to CRM's delete dialog, which unlinks them. Desk-booked calls themselves no longer block. |
| 17 | B4, BR10 | A manual reply with "AI keeps handling" unticked on a lead whose AI is Stopped (Lost, Converted): stay Stopped, or "Paused (human)"? | Stays Stopped. Ticked on a Stopped (not archived) lead switches the AI on. |
| 18 | E4, BR10 | Take over and Pause AI on an archived lead: allow, or refuse until restored? | Refused ("Restore the lead first."). |
| 19 | G10, BR13 | May the FlowForge API user approve replies while supervised mode is on (it would release its own held messages)? | Refused: a person must approve. |
| 20 | C3 | A Failed approval (WhatsApp did not send): retry only, or retry or reject? | Retry only ("Try again" under Approvals › Failed). |
| 21 | G10, BR13 | ~~During supervised mode, should sends not linked to a lead (from a CRM Deal or Contact page) be held too?~~ **Answered 7 Dec, 23:25: hold them (as built).** | Held, as an approval with no lead that only managers see ("No lead · to <number>"). |
| 22 | BR9 | WhatsApp messages in Frappe CRM are visible when CRM lets the user open the lead, or when the desk's rule does (so a Titan Sales Manager without CRM's own manager role still sees photos in the desk). Keep both, or CRM's rule only? | Both; test leads stay admins only either way. |
| 23 | G1 | Activity "actor" for a background job a person started (e.g. the recalculation after saving a spec template): Person or Automation? | Scheduled jobs are Automation; jobs a person started are Person. |
| 24 | Security | ~~WhatsApp Message "create" removed from all Titan roles, Titan Desk Admin (the FlowForge API user's role) included. The 1.0.0 FlowForge contract allowed inserting messages directly; 1.1.0 says FlowForge proposes through approvals. Keep removed, or give admins create back (still held in supervised mode)?~~ **Answered 7 Dec, 23:36: keep removed (as built).** | Removed for all. The desk and CRM's WhatsApp panel are unaffected. |
| 25 | Security | ~~Frappe CRM's own Sales User / Sales Manager roles still have create, write and delete on WhatsApp Message (CRM's setup). They could create forged incoming customer messages. Leave CRM's permissions, have Titan remove them, or not give Titan users CRM's roles?~~ **Answered 7 Dec, 23:37: remove create/edit/delete. Built: migrate makes WhatsApp Message read only for Frappe CRM's Sales User and Sales Manager roles; CRM's WhatsApp panel still sends (tested).** | Left as CRM sets them; none of Titan's users has CRM's roles on staging. |
| 26 | Security (upstream) | The WhatsApp app's webhook doesn't verify Meta's signature, so anyone can post fake delivery statuses or customer messages. Raise with its maintainers, or have Titan override the webhook to check the signature (needs the Meta app secret)? | Titan protects held, rejected and simulated messages' status. Nothing else changed. |
| 27 | G10 | A WhatsApp Notification held in supervised mode is sent on approval by the desk's rules (text inside 24 h, the purpose's template outside), not by the notification's own template values; its "set property after alert" isn't applied. Keep, or always send the notification's own template? | Desk rules. |
| 28 | Security | Files on outgoing WhatsApp messages stay public because Meta fetches them by link. Keep, or change how media is sent (upload to Meta)? | Kept public; incoming media is private. |
| 29 | Security | Approvals: Sales User and Sales Manager read only; Titan Desk Admin read, write and create but not delete; decision fields locked for everyone outside the desk. Keep, or also remove admin write/create, or give admins delete back? | As built. |
