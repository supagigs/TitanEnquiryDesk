# Titan Desk 1.1.0 plan: fixes and improvements from the 7 Dec 2026 developer report

Status: **plan for owner approval. No code changes yet.**
Audience: Renocrew only (internal). A client-facing summary can be made from it later.
Source: *Titan Desk — Issues, Probable Causes and Recommendations* (07-Dec-2026, titansteelengineers.frappe.cloud, live version 1.0.1).
Companion documents: [contract.md](contract.md) (FlowForge requirements: what the automations must achieve), the source [developer report](research/developer-report/report.md), and the UI prototype in the repo's [prototype/](../../../prototype/) folder (also published as the Titan Enquiry Desk artifact).

## 1. How to read this plan

- Every item in the report has a row: the report's number, what we found in the code, the owner's decision, the design, and an estimate.
- **Type:**
  - **Defect** means the delivered system does not do what it was built to do. It is fixed under the maintenance already billed.
  - **CR** (change request) means new or changed behaviour. Titan approves the hours before work starts. Hours only; Renocrew sets the price.
- Some items are split into a defect part and a CR part.
- **Hours** cover development, unit and browser tests, and the related docs. Release-wide work (QA, staging, deploy) is costed once in section 5.
- Sections 10–13 give the new business rules, the technical specification, the work breakdown and the wall-clock estimate.
- **FF** means work that FlowForge must also do. It is described in the FlowForge requirements ([contract.md](contract.md)) and not estimated here.

## 2. Owner decisions (asked one by one, 7 Dec 2026)

| # | Question | Decision |
|---|---|---|
| Q1 | Scope of this round | Plan and estimate first; no code yet |
| Q2 | Billing | Split each item into defect (maintenance) and change request |
| Q3 | Cost column | Hours only; Renocrew prices it |
| Q4 | Plan audience | Internal plan in the repo |
| Q5 | Live version | 1.0.1 |
| Q6 | Resume AI | A "Resume AI" button (Inbox and Pipeline); "Mark handled" also resumes; resume automatically after sales replies |
| Q7 | Manual reply | Choice "AI keeps handling this lead": ON by default, OFF for escalated leads |
| Q8 | Template placeholders | Mapping per template: {{1}}, {{2}}… mapped to lead fields. Set on the WhatsApp page next to the template list (owner, 7 Dec) |
| Q9 | Approval options | Approver picks one of up to three drafts and may edit it before sending. Approvals page redesigned; approvals can also be handled in the Inbox. Prototype to be updated before implementation |
| Q10 | English display | FlowForge translates; the desk stores and shows English plus the original |
| Q11 | Deleting leads | Real leads are **archived** instead of deleted (hidden, AI stopped, records kept, can be restored). Deleting from Frappe CRM is no longer blocked: records are unlinked and the lead name kept. **Test leads** are deleted with their records, only from the desk, only by an admin |
| Q12 | Test leads | A list of test phone numbers in Settings flags leads automatically; an admin can also tick "Test lead". Only admins see and work on test leads; no other users (owner, 7 Dec) |
| Q13 | Supervised mode | Enforced at send: automated outgoing messages become approvals during the supervised period; manual replies still go out; a banner shows while it is on |
| Q14 | Stage vs temperature | Show both on the Pipeline; no automatic stage moves |
| Q15 | Photos and files | Stored on the site and shown in the chat; captions go to FlowForge |
| Q16 | Knowledge search by meaning | FlowForge does it; the desk keeps simple search and exposes the data |
| Q17 | Catalogue fields | Custom fields on ERPNext Item |
| Q18 | Follow-up timing | One place: Titan Desk Settings and each salesperson's preference. FlowForge reads them |
| Q19 | Ignored messages | FlowForge classifies; the desk stores the flag, greys the message and leaves it out of counts; sales can un-ignore |
| Q20 | Knowledge review reminders | Desk notification (bell) to the owner, plus a "Review due" tag and filter |
| Q21 | Escalation dashboard | New "Escalations" card on Today |
| Q22 | Version and files | 1.1.0. This plan and the FlowForge guide in the repo; kept per the docs-keeper rules in `docs/releases/1.1.0__developer-report-fixes/` (owner, 7 Dec) |

## 3. Findings from the code (1.0.1)

| Report item | What the code does today |
|---|---|
| 1 | Only `desk.update_spec` saves `titan_spec_completeness`. FlowForge writes `titan_spec_json` directly, so the saved % stays 0. The Inbox recalculates live (`get_conversation`); the Pipeline reads the saved value. **Confirmed.** |
| 2.1 | Simulated sends and incoming messages use `db_insert`, which skips `before_insert`, `after_insert` and doc events. FlowForge's triggers never fire. **Confirmed.** |
| 2.2 | `decide_approval` (Rejected) writes "Reply rejected: …" into `titan_escalation_reason`. **Confirmed.** |
| 2.3 | The Inbox button "Resume follow-ups" calls `toggle_ai`, which does set any paused status back to Active. Its label is misleading, and the Pipeline has no such button. Nothing resumes the AI automatically. **Partly there.** |
| 2.4 | `resolve_escalation` ("Mark handled") clears the reason but leaves `titan_ai_status` = "Paused (escalated)", even though it logs "AI resumed". **Bug.** |
| 2.5 | `send_reply` always sets "Paused (human)". **Confirmed.** |
| 2.6 | Outside the 24-hour window, `decide_approval` sends `followup_template` in place of the draft, with no parameters and no warning. **Confirmed.** frappe_whatsapp accepts `body_param` JSON for placeholders. |
| 2.7 | Titan Reply Approval has one `draft` field. **Confirmed.** |
| 2.8 | No `on_trash` handling. Titan Desk Event, Zoho Sync Log and Reply Approval link to CRM Lead and block deletion. **Confirmed.** |
| 2.9, 2.10 | Only `titan_enquiry_message` and `titan_spec_json` exist; there's no English/original pair. **Confirmed.** |
| 2.11 | The badge counts every pending approval. There's no test flag. **Confirmed.** |
| 2.12 | The "No Item Groups chosen yet" hint exists since 1.0.0. With groups chosen but no enabled sales Items in them, the list only says "No items match" and the detail pane is blank. This is the likely cause on the live site (1.0.1); check the live settings and Items. Specs come only from Item attributes and the description. |
| I4/F5 | frappe_whatsapp's webhook already downloads incoming media and attaches it to the WhatsApp Message (`attach` field). The desk doesn't show it. |
| I10 | Follow-up timing fields are unused when the engine is FlowForge; the standard Settings form doesn't say so. **Confirmed.** |
| I11 | Supervised mode only affects the desk's own follow-up scheduler, which is off when the engine is FlowForge. **Confirmed: enforces nothing today.** |

## 4. Items, design and estimates

### Group A: data consistency (report priority 1)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| A1 | **1 + I1** Requirement % | Defect | One function computes completeness from `titan_spec_json` and the product line's template. It runs in CRM Lead `validate`, so every save (FlowForge, API, import, Zoho sync, desk) stores it. The Inbox, Pipeline, Today and reports all read the saved value. A patch recalculates all leads once. Saving a Spec Template recalculates the leads on that product line (background job). | 5 |

### Group B: escalation status (priority 2)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| B1 | **2.2** Reject keeps the escalation reason | Defect | The reject reason stays on the approval (`reject_reason`) and in a "Reply rejected" timeline event. The lead's escalation reason is never touched. | 2 |
| B2 | **2.3/2.4** "Mark handled" resumes; a "Resume AI" button | Defect | `resolve_escalation` clears the reason **and** sets the AI to Active. The chat header shows **one** main button that depends on the lead's state: **Mark handled** if escalated, **Resume AI** if on hold, **Pause AI** if the AI is active. Take over and Archive move into a "⋯" menu (owner, 7 Dec: header too crowded). Resume AI is also on Pipeline cards. Every hold and resume is logged with who did it. | 3 |
| B3 | **2.4** Clear the reason by every route | Defect | One function, `end_escalation(lead, how)`, used by Resume AI, Mark handled, auto-resume (B4) and archive (F2). It clears the reason and logs "Escalation ended (how)". | 2 |
| B4 | **2.3/2.5** "AI keeps handling this lead" on manual send, and auto-resume | CR | `send_reply(..., keep_ai)`. The checkbox defaults to ON, or OFF if the lead is escalated. ON: the status stays (or becomes) Active and, for an escalated lead, the escalation ends (B3). OFF: "Paused (human)" as today. | 4 |

### Group C: approvals (priority 3)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| C1 | **2.6** No silent switch outside the 24-hour window | Defect | Before approving outside the window, the desk tells the approver that the message will go as a template and which one. If no suitable template is set, approval is blocked with a clear message; nothing is sent half-filled. | 2 |
| C2 | **2.7/F1** Approvals with options | CR | New child table **Titan Reply Option** (label Short / Standard / Detailed, text). New `create_approval(lead, options=[…], channel, flowforge_run_id, purpose, contains_price)`; the single-`draft` call stays for compatibility. `contains_price` shows a "Contains a price" warning on the card. On approve, the approver picks an option, may edit it, and the sent text and option are recorded. One approval = one message, so the others can't also be sent. | 8 |
| C3 | **Q9** Approvals UI | CR | The Approvals page is redesigned: one card per message, with the conversation snippet, the options as tabs, an edit box, the window/template notice, and approve/reject. The same card appears in the Inbox above the composer for the open lead. See the prototype. | 8 |
| C4 | **2.6/F2** Templates by purpose, with preview | CR | On the desk's **WhatsApp page**, next to the existing template list and Meta status (owner, 7 Dec), each template gets "Used for" (Welcome / Follow-up / Quote reminder / Late reply; one template per purpose) and a placeholder mapping ({{1}} → lead field) with a live preview. Stored in the Titan Desk Settings child table **Titan Template Purpose**. Templates not yet approved by Meta can be assigned but can't be sent; a warning shows. Outside the window, the approver picks a template (the purpose default is preselected) and sees a preview filled from the lead. It's sent with `body_param`. FlowForge uses the same table for welcomes and follow-ups: an approval created with a `purpose` and no options proposes that purpose's template. | 10 |
| C5 | **2.11** Badge counts messages; bulk reject | CR | The badge counts pending approvals (one per message after C2) and leaves out test leads (E2). Bulk select and reject on the Approvals page (managers). | 3 |

### Group D: English display (priority 4)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| D1 | **2.9/2.10/F6** English and original | CR | New lead fields `titan_enquiry_original`, `titan_spec_original_json` and `titan_summary_original`. The existing fields hold English (written by FlowForge). The Enquiry tab and requirement sheet show English with a "View original" toggle. When no English is stored yet, the original is shown with a note. A patch copies current values into the original fields. | 6 |

### Group E: testing and clean-up (priority 5)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| E1 | **2.1** Simulated mode behaves like live | Defect | Simulated messages are saved with a normal `insert` (all events fire, FlowForge triggers run). Only the call to Meta is skipped, in the WhatsApp Message override when the mode is Simulated. Simulated incoming messages use a placeholder WhatsApp Account set in Settings. | 5 |
| E2 | **Q12** Test leads | CR | Lead check field `titan_is_test`. Settings gets a "Test phone numbers" list; matching leads are flagged on save, and an admin can tick it by hand. **Only Titan Desk Admins see and work on test leads** (owner, 7 Dec): for everyone else they're hidden from Inbox, Pipeline, Approvals, Today and Calendar, and the desk APIs refuse them (server-side check). They show a "Test" chip, are left out of every count and the badge, and are skipped by Zoho push. | 4 |
| E3 | **2.8** Deleting from CRM no longer blocked | Defect | CRM Lead `on_trash`: Titan records are unlinked (link cleared, lead name kept in a text field), so the delete goes through. | 3 |
| E4 | **Q11** Archive and restore | CR | "Archive" (desk, managers) sets `titan_archived`, stops the AI, ends any escalation (B3), and hides the lead from Inbox, Pipeline, counts and FlowForge's settings. "Restore" undoes it. Both are logged. | 5 |
| E5 | **F9** Admin tools for test leads | CR | Desk-only, Titan Desk Admin only: delete a test lead with all its records; reset a test lead (clear messages, spec, status); bulk reject approvals. Real leads can't use these. | 5 |

### Group F: catalogue (priority 6)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| F1 | **2.12** Clear empty states | Defect | Separate messages for: ERPNext missing; no groups chosen; groups chosen but no enabled sales items in them (with the group names and a link to the Item list); no search match. | 1 |
| F3 | **Owner, 7 Dec (screenshot)** Catalogue list scrolls inside its panel | Defect | With a long item list, the whole page grows and the item details scroll out of view. The list panel gets a fixed height (viewport minus header) with its own scroll, the search and group filter stay pinned at the top, and the detail panel scrolls on its own and stays beside the list. On narrow screens the list keeps a max height and the detail opens below it. The same applies to the FAQ, notes, documents and policies lists. | 1 |
| F2 | **2.12** Structured item fields | CR | Custom fields on ERPNext **Item** in a "Titan catalogue" section: grade and equivalents, size range, supply condition, testing and documents, product line (Link to Spec Template). Shown on the catalogue item and returned by `get_for_automation`. Removed on uninstall. | 5 |

### Group G: other improvements and features (priority 7)

| ID | Item | Type | Design | Hours |
|---|---|---|---|---|
| G1 | **I2** Audit trail | CR | Changes to AI status, temperature, escalation reason, product line and stage are logged as Titan Desk Events with old and new values. Each event is marked **Person** or **Automation** (the FlowForge API user, set in Settings). Shown on the lead's timeline in the Inbox. | 5 |
| G2 | **I3/F7** Richer Pipeline | CR | Cards show requirement %, Hot/Warm/Cold, escalation reason, last customer message (time and snippet), next follow-up, AI status and a test chip. Filters for temperature, AI status, escalated, owner and product line. Resume AI and Archive in the card menu. Stage columns are unchanged; there are no automatic moves. | 8 |
| G3 | **I4/F5** Photos and files in the chat | CR | Show `attach` from WhatsApp Message: image thumbnails with click-to-open, and documents as file chips. The caption is shown. A badge appears on leads escalated as "photo + query". Files stay private (frappe_whatsapp attaches them to the message). | 5 |
| G4 | **I5** Ignored messages | CR | WhatsApp Message custom fields `titan_ignored` and `titan_ignore_reason`, set by FlowForge through `mark_ignored(message, reason)`. Ignored messages show greyed in the chat with the reason, don't count as unread, don't raise "needs a person", and don't count as a reply in metrics. Sales can un-ignore. | 5 |
| G5 | **I6** Context at the top | CR | The AI summary (English) and the escalation reason are shown at the top of the requirement sheet, with Mark handled / Resume AI next to them. | 2 |
| G6 | **I7** Knowledge base fields | CR | Titan Knowledge Entry gets keywords, owner (User), last reviewed on, source and audience (Customer / Internal). Filters on the Knowledge page. Returned in the FlowForge API. | 4 |
| G7 | **I8** Data for meaning-based search | CR | `get_for_automation` and a new `list_knowledge(modified_since)` return every active entry with keywords and audience, so FlowForge can build and refresh its own embedding index. The desk keeps simple search. | 2 |
| G8 | **I9** Review reminders | CR | A daily job: entries not reviewed in N days (setting, default 90) send a bell notification to the owner (or the managers if there's no owner), get a "Review due" tag and filter, and have a "Mark reviewed" button. | 4 |
| G9 | **I10** One place for follow-up timing | CR | `get_automation_settings` returns business hours, default cadence, maximum follow-ups and each salesperson's preference (by user). Settings and the desk show "Used by FlowForge" when FlowForge is the engine. | 3 |
| G10 | **I11** Supervised mode enforced | Defect | In the WhatsApp Message override: while supervised mode is active, an **automated** outgoing message (any send not made by a person in the desk or by an approval) is turned into a Titan Reply Approval and not sent. A banner shows on every page with the end date. | 6 |
| G11 | **F4** Conversation history | CR | `get_history(lead, limit=20)` for FlowForge: messages in both directions with time, direction, text (English and original if any), attachment type and caption, ignored flag. | 3 |
| G12 | **F8** Company website and email | CR | Settings fields `company_website` and `company_email`, available to the template placeholder mapping (C4) and to FlowForge. | 1 |
| G14 | **Owner, 7 Dec** FlowForge page in the desk | CR | New read-only sidebar page **FlowForge** under "Automate". It lists Titan's workflows (ID, name, trigger, on/off, last run and result, runs and success rate over 7 days, failures with a link to the run) and agents (name, model, skills), with an "Open FlowForge" button. It reads FlowForge's own workflow and run records on the same site; if FlowForge isn't installed, it shows a notice. Proposed: visible to Titan Sales Managers and Admins. **Dependency:** confirm FlowForge's DocType and field names for workflows, runs and agents. Owner decision 7 Dec: the concept prototype's placeholders (Search, Notifications, Follow-ups, Quotations, Integrations, AI usage) are dropped; the sidebar keeps the prototype's sections (G15). | 6 |
| G15 | **Owner, 7 Dec** Sidebar sections as in the prototype | CR | The real app's sidebar takes the prototype's sections: Today, Calendar · **Sell:** Inbox, Pipeline, Approvals · **Automate:** FlowForge (G14), WhatsApp, Knowledge · **Run:** Settings · bottom: Open in CRM (as today), Get started (with the tour), Collapse. No placeholder items. "Enquiries (CRM)" moved to the [backlog](../../upcoming/backlog.md). | 1 |
| G16 | **Owner, 7 Dec** Escalation managers in Settings | CR | Titan Desk Settings gets **Managers to notify**, a **multi-select** (Table MultiSelect linking User) beside the existing response target, in a new "Escalations" card. **Only users with the Titan Sales Manager role can be chosen** (the picker is filtered to the role, and saving validates it). When the assigned salesperson hasn't responded to an escalation within the response target, the chosen managers are notified (FlowForge, FR4); **if none are chosen, every Titan Sales Manager is notified** (owner, 7 Dec). The list (or the role fallback, resolved to users) and the target are returned by the settings call; the Escalations card on Today (G13) uses the same target. | 2 |
| G13 | **F10** Escalations on Today | CR | Escalation events record the time; the first human reply after an escalation records the response time. The card shows the week's escalations by reason, median and worst time to first reply, and the share within the target (5 minutes, from Settings). Managers see the team; sales see their own. | 6 |

## 5. Totals

| | Defect hours | CR hours |
|---|---|---|
| A Data consistency | 5 | 0 |
| B Escalation status | 7 | 4 |
| C Approvals | 2 | 29 |
| D English display | 0 | 6 |
| E Testing and clean-up | 8 | 14 |
| F Catalogue | 2 | 5 |
| G Other improvements | 6 | 57 |
| **Subtotal (35 items)** | **30** | **115** |
| Release work (shared, 16 h): regression and browser tests, staging run on a copy of production with the patches, docs and guides, deploy support | 4 | 12 |
| **Total** | **34** | **127** |

Release work is split by proportion. If Titan approves only part of the change requests, release work scales down; the defect share stays.

## 6. Order of work

Defects first: A1, B1–B3, C1, E1, E3, F1, F3 and G10. They can ship as **1.0.2** on their own, before Titan approves the change requests.

The approved change requests then follow in four phases, each one PR (details in sections 12 and 13):
1. **Approvals and templates:** B4, C2–C5, G12. FlowForge switches to options and templates at the same time (FR1–FR3).
2. **Conversation and context:** D1, G1, G3–G5, G11. FlowForge provides English and original text (GR6, FR1, FR2).
3. **Leads and pipeline:** E2, E4, E5, G2, G15.
4. **Knowledge, settings and reporting:** F2, G6–G9, G13, G14 and G16. G14 needs FlowForge's record names.

A final release phase covers the regression run, the staging run with the patches, docs and deploy.

## 7. Dependencies on FlowForge

| Desk item | FlowForge requirement ([contract.md](contract.md)) | Technical note for the desk side |
|---|---|---|
| A1 | FR1, FR2 (requirement details captured per product line) | Details written to the lead's spec field with the template's field keys; the desk recalculates the % on save |
| B2, B4 | GR2, FR4 (act only while the AI is in charge; resume when handed back) | Desk changes AI status and ends escalations; FlowForge reacts |
| C1, C2, C4 | GR3, FR1–FR3 (three options; templates by purpose outside the window) | `create_approval` with options and purpose |
| D1 | GR6 (English and original) | New original-text fields on the lead |
| E1 | Acceptance criteria (Simulated mode behaves like live) | Simulated messages fire the same events |
| G4 | FR2.1 (ignored messages) | `mark_ignored` call |
| G7, G11 | FR6 (knowledge by meaning, kept current), FR2 (conversation context) | Knowledge listing and conversation history calls |
| G9 | GR1 (one source of rules) | Timing returned by the settings call |
| G10 | FR9 (supervised mode) | Desk holds automated sends as approvals |
| G16 | FR4 (managers notified after the response target) | Managers list and response target returned by the settings call |
| G14 | GR10 (identifiable automations) | Desk's FlowForge page lists Titan automations |

## 8. Risks

- **One release for desk and FlowForge.** C2, C4 and D1 change what FlowForge sends. Release the desk first with backward-compatible APIs (the single-draft `create_approval` still works); FlowForge switches after.
- **Patches on live data.** A1 recalculates every lead and D1 copies fields. Run both on a staging copy of production first.
- **The supervised-mode hold (G10)** could hold messages that were meant to go out. It applies only while the period is active, the banner makes it visible, and held messages wait in Approvals.
- **Template approval at Meta** is outside our control. C4 needs at least one approved template per purpose.

## 9. Acceptance (summary)

- The Pipeline and Inbox show the same % for every lead after any kind of save.
- Rejecting a draft never changes the escalation reason. Mark handled, Resume AI and a manual reply with "AI keeps handling" ON all end the escalation and set the AI to Active, and each is logged.
- One approval per message; only the chosen (possibly edited) option is sent. Outside the window, the approver sees the template and filled preview before sending.
- Simulated mode triggers the same FlowForge workflows as live, and nothing reaches Meta.
- Deleting a lead in CRM is never blocked. Real leads are archived from the desk; test leads can be removed only by an admin.
- During supervised mode, no automated message reaches a customer without approval.

## 10. Business rules new in 1.1.0

| ID | Rule | Items |
|---|---|---|
| BR1 | **Requirement %** = filled fields ÷ the product line's template fields. It's recalculated on every save of a lead, whatever made the change, and for all leads of a product line when its template changes. Every screen shows the saved value. | A1 |
| BR2 | The **escalation reason** is set only by escalation rules or FlowForge. Rejecting a draft never changes it. | B1 |
| BR3 | An **escalation ends** by Mark handled, Resume AI, a manual reply with "AI keeps handling this lead" ticked, or Archive. Ending clears the reason, sets the AI to Active (Archive sets it to Stopped), and is logged with who did it. | B2, B3, B4, E4 |
| BR4 | On a **manual reply**, "AI keeps handling this lead" is ticked by default, and unticked when the lead is escalated. Unticked puts the AI on hold. | B4 |
| BR5 | **One approval per customer message**, with up to three options (Short, Standard, Detailed). Exactly one can be sent. The approver may edit it; the sent text, the option and whether it was edited are recorded. Rejecting closes all options and records the reason on the approval. | C2, C3 |
| BR6 | **Outside the 24-hour window** only an approved WhatsApp template can be sent. The approver sees which template and a preview filled from the lead before approving. If the purpose has no approved template, approval is blocked with a message. | C1, C4 |
| BR7 | **One template per purpose** (Welcome, Follow-up, Quote reminder, Late reply), with placeholders mapped to lead fields. A template not yet approved by Meta can be assigned but not sent. | C4 |
| BR8 | The **Approvals badge** counts pending approvals (one per message) and leaves out test leads for people who can't see them. | C5 |
| BR9 | **Test leads** are leads from the test phone numbers, or ticked "Test" by an admin. Only Titan Desk Admins see and work on them; they're left out of every count and report and never pushed to Zoho. Only an admin can delete or reset them, from the desk. | E2, E5 |
| BR10 | **Real leads are archived, not deleted,** from the desk (managers). Archive hides the lead, stops the AI, ends any escalation and keeps all records; Restore undoes it. | E4 |
| BR11 | **Deleting a lead in Frappe CRM is never blocked.** Titan records are unlinked and keep the lead's name. | E3 |
| BR12 | **Simulated mode behaves exactly like live,** except that nothing is sent to Meta. | E1 |
| BR13 | **Supervised mode:** while it's active, every automated outgoing WhatsApp message is held as an approval. Messages sent by a person in the desk go out directly. A banner shows on every page. | G10 |
| BR14 | **Ignored messages** (marked by FlowForge) stay visible but greyed. They don't count as unread, don't raise "needs a person" and don't count as a reply in metrics. Sales can un-ignore them. | G4 |
| BR15 | **English is shown by default** for the enquiry, requirement details and summary; the original is one click away. | D1 |
| BR16 | **Stage is set by sales; Hot/Warm/Cold by the AI.** There are no automatic stage moves. | G2 |
| BR17 | Every change to AI status, temperature, escalation reason, product line or stage is **logged with old and new value**, marked Person or Automation. | G1 |
| BR18 | **Knowledge entries are reviewed every N days** (default 90). The owner (or, with no owner, the managers) is notified. Internal entries are never sent or quoted to customers. | G6, G8 |
| BR19 | **The catalogue** shows only enabled sales Items in the chosen Item Groups. Structured catalogue fields live on the ERPNext Item. | F1, F2 |
| BR20 | **Follow-up timing has one home:** Titan Desk Settings and each salesperson's preference. FlowForge follows it. | G9 |
| BR21 | **Escalation response:** the time to first human reply runs from the escalation. If it passes the response target, the managers chosen in Settings are notified; only Titan Sales Managers can be chosen, and if none are chosen, every Titan Sales Manager is notified. | G13, G16 |
| BR22 | The **FlowForge page** is read-only and, as proposed, visible to Titan Sales Managers and Admins. | G14 |

## 11. Technical specification

### 11.1 Data model

| Where | Change | Items |
|---|---|---|
| CRM Lead (custom fields) | `titan_enquiry_original` (Text), `titan_spec_original_json` (JSON), `titan_summary_original` (Text), `titan_is_test` (Check, admin-only edit), `titan_archived` (Check), `titan_archived_on` (Datetime) | D1, E2, E4 |
| WhatsApp Message (custom fields) | `titan_ignored` (Check), `titan_ignore_reason` (Data) | G4 |
| ERPNext Item (custom fields, only if ERPNext is installed; removed on uninstall) | Section "Titan catalogue": `titan_grade_equivalents` (Small Text), `titan_size_range` (Data), `titan_supply_condition` (Small Text), `titan_testing_documents` (Small Text), `titan_product_line` (Link Titan Spec Template) | F2 |
| Titan Reply Approval (fields) | `purpose` (Select: Welcome / Reply / Follow-up / Quote reminder / Late reply), `options` (Table: **Titan Reply Option**), `chosen_option` (Data), `edited` (Check), `sent_text` (Text), `template` (Link WhatsApp Templates), `contains_price` (Check), `is_test` (fetched from lead). `draft` stays for single-draft calls | C1, C2, C4, C5 |
| New child DocType **Titan Reply Option** | `label` (Select: Short / Standard / Detailed), `text` (Text) | C2 |
| Titan Desk Settings (fields) | `template_purposes` (Table: **Titan Template Purpose**: `purpose`, `template` Link WhatsApp Templates, `placeholder_map` JSON); `test_phone_numbers` (Small Text, one per line); `company_website`, `company_email` (Data); `knowledge_review_days` (Int, 90); `escalation_managers` (Table MultiSelect: **Titan Escalation Manager**: `user` Link User, filtered to the Titan Sales Manager role); `flowforge_user` (Link User, to mark changes as Automation); `simulated_whatsapp_account` (Link WhatsApp Account) | C4, E1, E2, G1, G8, G12, G16 |
| Titan Knowledge Entry (fields) | `keywords` (Small Text), `entry_owner` (Link User), `last_reviewed_on` (Date), `source` (Data). Audience stays `customer_facing` | G6, G8 |
| Titan Desk Event, Titan Zoho Sync Log (fields) | `lead_label` (Data) so records keep the lead's name when unlinked; `actor` (Select Person / Automation), `old_value`, `new_value` (Data) on events | E3, G1 |
| Titan Desk Event (event names) | Escalation ended, AI resumed, Archived, Restored, Reply rejected, Message ignored, Field changed, Review due | B3, E4, G1, G4, G8 |

### 11.2 Server

| Area | Change | Items |
|---|---|---|
| CRM Lead `validate` | Compute and store the requirement %; flag test leads by number | A1, E2 |
| Titan Spec Template `on_update` | Background job: recalculate leads of that product line | A1 |
| CRM Lead `on_update` | Log changes of AI status, temperature, escalation reason, product line and stage with actor and old/new values | G1 |
| CRM Lead `on_trash` | Unlink Titan records (keep `lead_label`) so deletion is never blocked | E3 |
| CRM Lead permissions | `permission_query_conditions` and `has_permission` hide test leads from non-admins; desk APIs check the same | E2 |
| WhatsApp Message override (`before_insert`) | Simulated mode: skip the Meta call, keep all events. Supervised mode: automated sends are saved as "Held", not sent, and an approval is created; person sends (flagged by the desk) go out | E1, G10 |
| `desk.decide_approval(name, decision, option, text, template, reason)` | Pick option, edit, template outside the window; reject never touches the lead; blocked if no approved template | B1, C1, C2, C4 |
| `desk.create_approval(lead, options \| draft, channel, flowforge_run_id, purpose, contains_price)` | Options or single draft; purpose without options → template proposal; idempotent on run ID | C2, C4 |
| `desk.end_escalation(lead, how)` | Used by Mark handled, Resume AI, keep-AI replies and archive; `resolve_escalation` calls it | B2, B3 |
| `desk.send_reply(..., keep_ai)` | Keep or pause the AI after a manual reply | B4 |
| `desk.bulk_reject(names, reason)` | Managers | C5 |
| `desk.archive_lead`, `desk.restore_lead` | Managers | E4 |
| `desk.delete_test_lead`, `desk.reset_test_lead` | Titan Desk Admin only; refuse real leads | E5 |
| `desk.mark_ignored(message, reason)`, `desk.unignore(message)` | FlowForge user / desk users | G4 |
| `desk.get_history(lead, limit)` | For FlowForge: both directions, attachment type, caption, English/original, ignored flag | G11 |
| `desk.get_inbox`, `get_pipeline`, `get_approvals`, `get_today`, `get_calendar` | Exclude archived and (for non-admins) test leads; Pipeline filters and card fields; approvals grouped; Today escalation metrics | E2, E4, G2, G13 |
| `desk.get_flowforge_overview()` | Reads FlowForge's workflow, run and agent records (names to confirm) for workflows tagged Titan; notice if FlowForge isn't installed | G14 |
| `api.get_automation_settings` | Adds per-user timing, templates by purpose with mapping, test numbers, company details, escalation managers (resolved to users, falling back to all Titan Sales Managers), response target | G9, G12, G16 |
| `knowledge.list_knowledge(modified_since)`, `get_for_automation` | Adds keywords, owner, review date, source and the catalogue fields | F2, G6, G7 |
| Scheduler (daily) | Knowledge review reminders | G8 |
| Patches (one-off on migrate) | Recalculate all requirement %; copy current enquiry, spec and summary into the original fields | A1, D1 |

### 11.3 Desk UI (Vue)

| Component or page | Change | Items |
|---|---|---|
| `ApprovalCard` (new, shared) | Options as tabs, edit box, 24-hour notice, template picker with filled preview, price warning, approve and reject with reason | C1–C4 |
| Approvals page | One card per message; filters All / Outside 24h / Test leads (admins); bulk select and reject | C3, C5, E2 |
| Inbox | Chat header with one state-based button and a "⋯" menu; approval card above the composer; "AI keeps handling" tick box; photos and files in the chat; ignored messages greyed with Un-ignore; English / View original; summary and reason at the top; activity list | B2, B4, C3, D1, G1, G3–G5 |
| Pipeline | Filters (temperature, AI status, escalated, archived); cards with %, AI status, reason, last customer message, next follow-up; Resume AI; Archive / Restore | E4, G2 |
| Knowledge | List panel with its own scroll; empty states; keywords, owner, review date, Review due filter, Mark reviewed; catalogue fields on items | F1–F3, G6, G8 |
| WhatsApp page | Templates table with "Used for", placeholder mapping and preview | C4 |
| Settings | Escalations card (response target, managers multi-select); test numbers (admins); company details; "Used by FlowForge" note on timing | E2, G9, G12, G16 |
| Today | Escalations card; supervised-mode banner on every page | G10, G13 |
| FlowForge page (new) | Read-only list of workflows and agents | G14 |
| Sidebar | Sections: Today, Calendar · Sell · Automate · Run; Open in CRM, Get started, Collapse at the bottom | G15 |

### 11.4 Compatibility, migration and tests

- **Backward compatible for FlowForge:** single-draft `create_approval` and today's lead fields keep working, so FlowForge can switch over after the desk is deployed.
- **Migration:** two patches (A1, D1). Run them on a staging copy of production first. No data is deleted.
- **Tests:**
  - unit tests per item, including permission tests for test leads, archive and admin tools;
  - HTTP checks for every new or changed call;
  - browser checks for each page above, desktop, mobile and dark;
  - `prototype/check_prototype.py` stays as the design reference.

## 12. Work breakdown structure

One PR per phase. The hours are effort, as in section 4. Phases run in this order because they touch the same screens.

| WBS | Phase / work package | Items | Effort (h) | Depends on |
|---|---|---|---|---|
| **1** | **Phase 1 – Defects (ship as 1.0.2)** | | **34** | — |
| 1.1 | Requirement % on save, recalculation, patch | A1 | 5 | — |
| 1.2 | Escalation status: reject keeps reason, Mark handled resumes, end-escalation, header button | B1, B2, B3 | 7 | — |
| 1.3 | 24-hour window warning and block | C1 | 2 | — |
| 1.4 | Simulated mode through the normal save path | E1 | 5 | — |
| 1.5 | Lead deletion unblocked | E3 | 3 | — |
| 1.6 | Catalogue empty states and list scrolling | F1, F3 | 2 | — |
| 1.7 | Supervised mode enforced at send, banner | G10 | 6 | 1.4 |
| 1.8 | Release work: regression, staging copy, docs, deploy support | — | 4 | 1.1–1.7 |
| **2** | **Phase 2 – Approvals and templates** | | **34** | Titan approval; 1 |
| 2.1 | Manual reply with "AI keeps handling" | B4 | 4 | 1.2 |
| 2.2 | Approvals with options (model, calls) | C2 | 8 | — |
| 2.3 | Approval card in Approvals and Inbox | C3 | 8 | 2.2 |
| 2.4 | Templates by purpose, mapping, preview | C4 | 10 | 2.2 |
| 2.5 | Badge and bulk reject | C5 | 3 | 2.2 |
| 2.6 | Company website and email | G12 | 1 | — |
| **3** | **Phase 3 – Conversation and context** | | **26** | 2 |
| 3.1 | English and original | D1 | 6 | — |
| 3.2 | Audit trail | G1 | 5 | — |
| 3.3 | Photos and files in the chat | G3 | 5 | — |
| 3.4 | Ignored messages | G4 | 5 | — |
| 3.5 | Summary and reason at the top | G5 | 2 | — |
| 3.6 | Conversation history for FlowForge | G11 | 3 | — |
| **4** | **Phase 4 – Leads and pipeline** | | **23** | 3 |
| 4.1 | Test leads (admins only) | E2 | 4 | — |
| 4.2 | Archive and restore | E4 | 5 | 1.2 |
| 4.3 | Admin tools for test leads | E5 | 5 | 4.1 |
| 4.4 | Richer Pipeline | G2 | 8 | 4.1, 4.2 |
| 4.5 | Sidebar sections | G15 | 1 | — |
| **5** | **Phase 5 – Knowledge, settings and reporting** | | **32** | 4 |
| 5.1 | Catalogue fields on ERPNext Item | F2 | 5 | — |
| 5.2 | Knowledge fields | G6 | 4 | — |
| 5.3 | Knowledge listing for FlowForge | G7 | 2 | 5.2 |
| 5.4 | Review reminders | G8 | 4 | 5.2 |
| 5.5 | Timing shared with FlowForge | G9 | 3 | — |
| 5.6 | Escalations card on Today | G13 | 6 | 1.2 |
| 5.7 | FlowForge page | G14 | 6 | FlowForge record names |
| 5.8 | Escalation managers | G16 | 2 | — |
| **6** | **Phase 6 – Release 1.1.0** | | **12** | 2–5 |
| 6.1 | Full regression (unit, HTTP, browser), staging run on a copy of production with the patches, guides and release notes, deploy support | — | 12 | 2–5 |
| | **Total** | **35 items** | **161** | |

## 13. Wall-clock estimate (Claude with parallel agents)

**How it's built:** as for 1.0.0. Each phase is one PR built by Claude with parallel agents (backend, frontend, tests), then an independent review, fixes, and full test runs on the staging site. Calibration: 1.0.0 was 61 h of planned effort, built and tested in about one hour of wall-clock time, with about one more hour for an independent review and fixes. 1.1.0 has more frontend work, so the estimate assumes about 15 h of effort per hour of build, plus about an hour per phase for review, fixes and test runs.

| Phase | Effort (h) | Build (h) | Review, fixes, tests (h) | **Wall clock (h)** | Can start |
|---|---|---|---|---|---|
| 1 Defects (1.0.2) | 34 | 2.5 | 1 | **3.5** | Now (covered by maintenance) |
| 2 Approvals and templates | 34 | 2.5 | 1 | **3.5** | After Titan approves the change requests |
| 3 Conversation and context | 26 | 2 | 1 | **3** | After phase 2 is merged |
| 4 Leads and pipeline | 23 | 1.5 | 1 | **2.5** | After phase 3 is merged |
| 5 Knowledge, settings and reporting | 32 | 2.5 | 1 | **3.5** | After phase 4 is merged; G14 needs FlowForge's record names |
| 6 Release 1.1.0 | 12 | 1 | 1 | **2** | After phase 5 is merged |
| **Total** | **161** | **12** | **6** | **18** | |

**What decides the calendar date (outside the build):**

| Gate | Who | Typical time | Blocks |
|---|---|---|---|
| Review and merge of each PR | Renocrew owner | 30–60 min per PR, 6 PRs | The next phase |
| Approval of the change requests and price | Titan | Unknown | Phases 2–6 |
| Staging run on a copy of production before each deploy | Renocrew owner | About 1 h per deploy (1.0.2 and 1.1.0) | Deploys |
| Meta approval of templates by purpose | Meta | Usually 1–2 business days | Sending templates on live only; the build doesn't wait |
| FlowForge's record names | Renocrew / FlowForge builder | — | G14 only |
| FlowForge switch-over and one week live under supervised mode | FlowForge builder, then Titan | About 1 week after 1.1.0 is deployed | Sign-off of the FlowForge acceptance criteria |

**Calendar summary:**
- **1.0.2 (defects):** about half a working day from go-ahead to a PR ready to merge, then deploy after the staging run.
- **1.1.0 (everything in scope):** about 14–15 hours of wall-clock build after Titan's approval. With same-day reviews and merges, that's **about 3 working days**, then the release staging run and deploy.
- **Fully signed off,** including FlowForge's week under supervised mode: about **2 weeks after Titan's approval**, assuming the gates above move at their typical speed.
