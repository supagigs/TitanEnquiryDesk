# Changelog

## 1.1.2 — not released (PR #12 awaiting owner review)
Direct chats, auto-send and superseded drafts, and the chat screen as the prototype; plan in [docs/releases/1.1.2__direct-chats-auto-send/](docs/releases/1.1.2__direct-chats-auto-send/).
- Direct chats: WhatsApp from numbers with no lead in CRM show in the Inbox's own "Direct" tab (with a count, newest first). FlowForge decides first; a salesperson can Create lead, Link to existing lead or Mark as spam. Settings › Spam numbers lists spam numbers, with Restore. A customer of an archived lead who writes again shows in the Direct tab.
- Auto-send: FlowForge's `auto_send` replies go out at once as sent by AI, unless they mention a price, the lead is escalated, the 24-hour window is closed, auto-send is off or limited to test leads, or supervised mode is on; then they wait in Approvals with the reason. Settings: "Auto-send AI replies" and "Test leads only" (Titan Desk Admins).
- Superseded drafts: with `supersedes_pending`, the lead's older pending AI drafts get the new status Superseded ("Replaced by a newer reply"); Approvals › Superseded lists them.
- Inbox chat screen aligned with the approved prototype.

## 1.1.1 — merged to main 8 Dec 2026 (PR #11); deployment not confirmed
Titan Desk additions for the AI sales assistant workflow; plan in [docs/releases/1.1.1__titan-desk-additions/](docs/releases/1.1.1__titan-desk-additions/).
- Escalate a lead from automation (or by hand) exactly like a keyword rule; Titan Desk notifies the escalation managers when nobody replies within the response target.
- Quote sent tracking ("This is a quote" on send, or marked by hand), "quote sent, no reply" on Today and the Pipeline.
- Dispatch and documents: dispatch date, MTC / LR / invoice sent from the chat, due dates by the ERPNext Holiday List, overdue lists.
- Repeat buyer mark (automatic on new leads, by hand, one-time patch for open leads).
- Send at a set time: scheduled approved replies, brought forward before the 24-hour window closes, with a warning note; send now or cancel.
- Documents (owner D2): a WhatsApp acknowledgement or reminder that is due but can't go is shown as "Reminder waiting" with the reason on Today (Documents owed), in the Pipeline's Documents overdue filter and as a chat tag, until it goes or the document is received or sent again.
- Documents (owner D5b): document emails ask for a read receipt and carry Frappe's email-open tracking; the document panel shows "Email opened HH:MM" (shown only: reminders continue until receipt is confirmed, owner E1). Needs "Track Email Status" on the outgoing Email Account (see the admin guide).

## 1.1.0 — merged to main 8 Dec 2026 (PR #10)
Developer report fixes and improvements; plan and status in [docs/releases/1.1.0__developer-report-fixes/](docs/releases/1.1.0__developer-report-fixes/).
- Defects: requirement % saved on every save and the same on every screen (A1); rejecting a draft keeps the escalation reason (B1); Mark handled hands the lead back to the AI, one way to end an escalation, one state-based header button (B2, B3); no silent template switch outside the 24-hour window (C1); simulated mode behaves like live (E1); deleting a lead in CRM is never blocked (E3); catalogue empty states and list scrolling (F1, F3); supervised mode enforced at send (G10).
- Approvals with options, edit and price warning, in the Approvals page and the Inbox; templates by purpose with placeholder mapping and preview; bulk reject; "AI keeps handling this lead" on manual replies (B4, C2–C5, G12).
- English and original text; activity list with old/new values and Person/Automation; photos and files in the chat; ignored messages; summary and reason on top; conversation history for FlowForge (D1, G1, G3–G5, G11).
- Test leads for admins only, archive and restore, admin tools for test leads, richer Pipeline, sidebar sections (E2, E4, E5, G2, G15).
- Catalogue fields on ERPNext Item, knowledge fields, listing and review reminders, timing shared with FlowForge, escalations card on Today, FlowForge page (workflows), escalation managers (F2, G6–G9, G13, G14, G16).

## 1.0.1 — released (live on titansteelengineers.frappe.cloud, confirmed 7 Dec 2026)
- Inbox updates live: a WhatsApp message received (or a status change) shows in the open chat and the list without refreshing the page, through the site's realtime server; the sidebar counts update too. If the realtime connection is down, the Inbox checks every 20 seconds and when the tab becomes visible again.

## 1.0.0 — released (merged 3 Dec 2026, PR #3; live with 1.0.1)
- FlowForge settings layer: Automation engine setting (FlowForge stops the desk's follow-ups and Zoho pull; keyword escalation stays), automation sources, default escalation user, supervised end date, Zoho owner map + fallback, `titan_desk.api.get_automation_settings`, `titan_desk.desk.create_approval`.
- Fixes: no follow-up at lead insert (B1); Hot lead rule fires from Lead temperature (B2); escalation assignee fallback (B3); Enquiry message and Source reference ID fields (B4).
- Phone numbers stored with the country code on leads and contacts, taken from the lead's Country, its organization's address, the contact's address or the Default country setting; patches for existing records; WhatsApp sends never go to a number without a country code.
- Hot/Warm/Cold filters (Inbox, Pipeline), 7-day actuals on Today.
- Knowledge page: ERPNext catalogue (chosen Item Groups) with specs, internal prices and stock, plus FAQs, product notes, documents and policies (Titan Knowledge Entry, managers edit); `titan_desk.knowledge.get_for_automation` for FlowForge.
- Side panel: Apps submenu from installed apps; footer Open in CRM · Settings · Get started · Collapse.
- Approvals that fail to send are marked Failed with the reason.
- After independent review: unclear phone values left unchanged and flagged; settings and approval APIs limited to managers and the FlowForge user; day-by-day chart and weekly goals share one definition; mobile footer; see the release test report.

## 1.0.0rc1
- First build (sections 1–10) and WhatsApp fix (PR #2).
