# Titan Enquiry Desk — admin guide

## Install / update
- Fresh install: `scripts/init.sh <bench> <site> [ref]` (backs up first).
- Update: `scripts/update.sh <bench> <site> <tag>` (refuses to run over local changes; backs up; migrates; prints rollback).
- Frappe Cloud: add `https://github.com/supagigs/TitanEnquiryDesk` to the bench, deploy, then install the app on a **staging** site first.
- Requires frappe 16 and crm. WhatsApp features use `frappe_whatsapp`; the knowledge base catalogue uses ERPNext 16 on the same site (optional).

## Upgrading to 1.1.3 (Unattended alerts)
- Run `bench --site <site> migrate` (after a backup). The patches set the defaults on the existing settings (drafts 30 min, unanswered messages 30 min, managers off, check every 5 min) and add a database index on WhatsApp Message (lead, time).
- **Titan Desk Settings › Unattended alerts** (also on the desk Settings page; managers and admins can change them): *Alert on reply drafts pending after (minutes)*, *Alert on unanswered customer messages after (minutes)*, *Alert managers after (minutes)* (0 = off; uses *Managers to notify*), *Check every (minutes)*. 0 turns an alert off.
- Alerts go only in business hours on working days, never on a weekly off or public holiday (Settings › Holidays, below). Recipient: the lead owner, else the *Default escalation user*; test leads: the default escalation user only, never managers. Set a default escalation user, or alerts on leads with no owner are skipped (an Error Log "Titan Desk: unattended alert not sent" is written once per item).
- **Automation:** once 1.1.3 is live, switch off the automation's email reminder for waiting drafts (**TD-10**) in FlowForge, or keep it only as a backup; otherwise people get both an email and a bell alert.
- The alerts never change a lead (no escalation reason, AI status, assignment, ToDo or stage). Each alert is recorded as an "Unattended alert" event in the lead's activity.
- **Working days and holidays** are now set in the desk, **Settings › Holidays, <year>** (Titan Desk Admins change them; everyone else sees them). Weekly offs are the Mon–Sun chips (dark = off); **+ Add holiday** adds a public holiday; the bin removes one. They are saved in ERPNext's **Holiday List** "<Company> <year>" (1 Jan to 31 Dec, the default company), the single source of truth: Titan Desk makes the year's list on the first change, and for the current year makes it the company's default Holiday List and copies the working days into Titan Desk Settings › Working Days. Don't edit those lists in /desk/holiday-list; use the desk.
- Follow-ups, document reminders and alerts skip weekly offs and public holidays. For each date Titan Desk uses the list for that date's year by name; with none, the company's default Holiday List; with neither, Titan Desk Settings › Working Days. Next year's list can be prepared now (year switcher); it is used from 1 Jan even before it becomes the company default.

## Roles (Users & Permissions)
| Role | Access |
|---|---|
| Titan Sales User | Desk; own and unassigned leads; reply, take over, book calls, approve on own leads |
| Titan Sales Manager | All leads; assign to others; all approvals; simulate test messages |
| Titan Desk Admin | Settings, Zoho import, spec templates, demo data |
The app adds Custom DocPerms on CRM Lead, CRM Lead Status/Source, WhatsApp Message, WhatsApp Templates and (read only) ERPNext Item and Item Group for these roles. Adjust them in Role Permission Manager.

From 1.1.0:
- **WhatsApp Message** is read only for the Titan roles and for Frappe CRM's own Sales User and Sales Manager roles (the desk and Frappe CRM's WhatsApp panel send server-side, so sending still works). A message is visible when Frappe CRM lets the user open its lead or the desk's rule allows it (sales: own and unassigned leads; managers: all); messages of test leads only to Titan Desk Admins. Media customers send is stored as private files.
- **Titan Reply Approval**: Sales Users and Sales Managers read only; decisions are made in the desk. Nobody (System Manager included) can edit a decided approval's status, message or decision fields outside the desk.
- **Test leads** are hidden from everyone except Titan Desk Admins and System Managers, in the desk and in Frappe CRM.
- While supervised mode is on, any outgoing WhatsApp message that was not sent by a person in the desk or released by an approval is held, whatever sent it (FlowForge, WhatsApp Notifications, bulk messages, other apps).
- A held **WhatsApp Notification** message (from the WhatsApp app's own notification rules) is sent on approval exactly as the notification built it (its template, values, header and buttons) to the number on the card, inside or outside the 24-hour window; its "set property after alert" is applied after sending. It can't be edited. If the notification has been switched off since the hold, it isn't sent: dismiss it. In Simulated mode notifications never call Meta.

## Titan Desk Settings (/app/titan-desk-settings)
- **Automation engine** (new in 1.0.0, default **FlowForge**): when FlowForge, this app's own follow-up scheduler, simulated Zoho auto-pull and insert-time scheduling are off; FlowForge runs automation and reads settings through `titan_desk.api.get_automation_settings` (managers and the FlowForge API user only). Keyword escalation stays on as a safety net. Choose **Desk** only if FlowForge is not running.
- **Automation sources** (new): CRM Lead Sources whose new leads start with AI status Active (IndiaMART is added once, on first install or upgrade). Leads from other sources start Paused. Empty the list to start every new lead Paused; migrate will not refill it.
- **Default escalation user** (new): gets escalations when the rule has no assignee and the lead has no owner. If empty, the escalation is logged in Error Log.
- **Zoho owner map** and **Zoho fallback user** (new): Zoho owner → site user, for FlowForge to apply when it syncs. Each Zoho owner may appear once.
- Business hours and working days (follow-ups only go out inside them). From 1.1.3 the working days follow the weekly offs set in the desk (Settings › Holidays); don't change them here.
- **Supervised mode** + start date + weeks (default 5): follow-ups wait in Approvals; turns off automatically after the period. The **end date** is calculated and shown read-only.
- Follow-up intervals, max follow-ups, follow-up message (`{first_name}`, `{missing}`), follow-up template for messages outside 24 h.
- **Zoho mode**: Simulated (until FlowForge provides live sync) or Off.
- **WhatsApp mode**: Simulated (stores messages, does not call Meta) or Live (uses the WhatsApp Account; needs a verified Meta business).
- Retention days (default 90) for desk events, sync logs and decided approvals.
- Weekly goals shown on Today.

### New in 1.1.0
- **FlowForge API user:** changes made by this user are logged as *Automation* in the lead's activity; everyone else as *Person*. Give the user the Titan Desk Admin role.
- **Company website / Company email:** available to template placeholders and FlowForge.
- **Escalations → Managers to notify:** only users with the Titan Sales Manager role (checked on save). Empty means every Titan Sales Manager. FlowForge notifies them when the salesperson hasn't replied within the response target.
- **Meta app secret** (encrypted): from the Meta app (App settings → Basic). Once set, the WhatsApp webhook refuses any post without Meta's valid signature (fake customer messages or delivery statuses). Until it is set, posts come in as before and the WhatsApp page and Get started show a warning. Enter it right after deploying. If a stored secret can't be read (for example after restoring the site with another encryption key), posts are refused until it is entered again; refused posts are written to the app log, not the Error Log.
- **WhatsApp Account for simulated messages:** used for simulated incoming messages.
- **Templates by purpose:** set from the desk's WhatsApp page (one template per purpose, placeholder mapping).
- **Test phone numbers** (one per line, with country code): leads from these numbers become test leads, visible only to Titan Desk Admins (also in Frappe CRM's own lists).
- **Review knowledge entries every (days)**, default 90.
- Automation engine, simulated WhatsApp account, test numbers and FlowForge API user can only be changed by a Titan Desk Admin; the rest of the desk Settings page by managers.

## Zoho import (simulated)
Create a **Titan Zoho Import** with a date range, or call `titan_desk.api.start_zoho_import`. Re-running a range never creates duplicates (matched on Zoho ID). Sync results are in **Titan Zoho Sync Log**.

## Knowledge base (new in 1.0.0)
The **Knowledge** page in the desk holds Titan's own reference material for sales staff and FlowForge. ERPNext on the same site is the master for products; the desk only reads it.
- **Catalogue (ERPNext):** choose the Item Groups in Titan Desk Settings → Knowledge base. Enabled sales Items in those groups and their sub-groups appear with their attributes (specs), variants, current selling prices (Item Price, enabled selling price lists, not customer-specific) and stock per warehouse (available = in stock − reserved). With no groups chosen the catalogue is empty.
- **Entries (Titan Knowledge Entry):** FAQ (question + approved answer), Product note, Document (an uploaded file, kept private) and Policy. Each can be linked to ERPNext Items, an Item Group and a product line. "May be shared with customers" off marks an internal note.
- **Who edits:** Titan Sales Managers and Titan Desk Admins create, edit and delete; changes are live on save. Sales users read. The Titan roles get read access to ERPNext Item and Item Group so links open in the desk forms.
- **Prices are internal:** sales staff see them; FlowForge may use them to draft a reply, but a reply with a price must wait in Approvals.
- If ERPNext is not installed, the catalogue shows a notice; entries still work without item links.

## Approvals from FlowForge (new in 1.0.0, extended in 1.1.0)
FlowForge adds drafts with `titan_desk.desk.create_approval` (managers and the FlowForge API user only; give that user the Titan Desk Admin role) (one per FlowForge run ID, so retries never duplicate). On approve the desk sends by WhatsApp or email per the approval's channel; a failed send is marked Failed with the reason and logged.

1.1.0 calls for FlowForge (the 1.0 calls keep working):
- `create_approval(lead, options=[{label, text}], channel, flowforge_run_id, purpose, contains_price)`: up to three options (Short / Standard / Detailed); a `purpose` with no text proposes that purpose's template. The single `draft` form still works.
- 1.1.2: `create_approval(..., auto_send=1, mentions_price=0|1, supersedes_pending=0|1)` (or the same fields on a REST insert of Titan Reply Approval). The answer is the approval: `status` "Sent" (with `sent_message`) when it was auto-sent, else "Pending" with `auto_send_hold` saying why. Status and `auto_send_hold` / `superseded_by` can't be set from outside.
- `mark_ignored(message, reason)` and `unignore(message)` (G4); `get_history(lead, limit)` for conversation context, WhatsApp and email in time order (G11).
- `titan_desk.knowledge.list_knowledge(modified_since)` for FlowForge's own search index (G7); `get_for_automation` adds keywords, owner, review date, source and the item catalogue fields.
- `titan_desk.api.get_automation_settings` adds each salesperson's timing, templates by purpose, test numbers, company details, escalation managers (resolved to users) and the knowledge review interval.
- Supervised mode: while it is active, any outgoing WhatsApp message not sent by a person in the desk is held (status *Held*) as an approval and sent only when approved.
- Simulated mode: messages go through the normal save path (every event and FlowForge trigger fires); only the call to Meta is skipped.

## Archive, test leads and deleting leads (new in 1.1.0)
- Managers archive real leads from the desk (Pipeline or the chat's ⋯ menu): the AI stops, any escalation ends, the lead leaves every list and count, and nothing is deleted. Restore brings it back.
- Deleting a lead in Frappe CRM is never blocked: Titan records (events, approvals, Zoho sync logs), its WhatsApp messages and CRM's own notifications are unlinked and kept (with the lead's name where there's a field for it), and the lead is taken out of its calendar events.
- Test leads (see Settings) can be reset or deleted from the desk by a Titan Desk Admin only.

## Phone numbers (new in 1.0.0)
WhatsApp needs the country code. Lead numbers and Contact numbers (main mobile and phone, and every row in the contact's phone list) are stored as `+<country code><number>` when saved. The country comes from the lead's **Country** field, else the country on the lead's Organization address, else **Default country** in Titan Desk Settings (India); contacts use their address country, else the default. A national number such as `0501234567` for a UAE lead becomes `+971501234567`, and `09588625216` for an Indian lead `+919588625216`; numbers that already have a country code keep it. Values that are not clearly one number (two numbers in one field, an extension, too short or too long) are left as they are. Before a WhatsApp message is sent, the lead's number gets the country code if it is missing; if it still has none (an unclear value), the send stops with "WhatsApp needs the country code". Existing leads and contacts are converted once on migrate: each change is a Titan Desk Event **Phone normalised** with the old and new value, and each value left alone is a **Phone not normalised** event to fix by hand. These events are kept for the retention period (90 days by default).

## Escalation rules and spec templates
Edit **Titan Escalation Rule** (keyword, lead temperature, attachment, no-reply) and **Titan Spec Template** (fields per product line). Defaults are drafts for Titan to review.

## Scheduled jobs
- Every 15 min: simulated Zoho pull and follow-up scheduler. Both do nothing while Automation engine is FlowForge.
- Daily: retention purge; knowledge review reminders (1.1.0).

## Upgrading to 1.0.0
Run `bench --site <site> migrate`. Three one-time data fixes run: simulated WhatsApp messages are relabelled "Simulated", next follow-up is cleared on leads with no outbound message, and lead phone numbers are normalised. Test on a staging copy of production first. Afterwards check Automation engine, Automation sources, Default escalation user and the Zoho owner map.

## Upgrading to 1.1.2
Run `bench --site <site> migrate` on a staging copy first.
- **Direct chats:**
  - The upgrade adds the CRM Lead Source "WhatsApp" and the lead field "Other WhatsApp numbers".
  - FlowForge can mark a number as spam with `titan_desk.direct.mark_spam(number, reason)`. When FlowForge creates a lead for the number, the earlier chats move onto it by themselves.
  - Restoring a spam number is for Titan Sales Managers and Titan Desk Admins.
  - Test numbers' Direct chats are shown to admins only.
- **Auto-send AI replies (Settings › Auto-send AI replies, Titan Desk Admins only):** off after the upgrade, and "Test leads only" on (a one-time fix sets both). Set the **FlowForge API user** first: auto-sent replies are recorded as decided by it. When on, a reply FlowForge creates with `auto_send = 1` goes out at once through the normal send path, recorded as Sent by AI (never a person's reply) and shown in the chat as "AI assistant · auto-sent". It stays in Approvals with "Not auto-sent: <reason>" when supervised mode is on (supervised mode wins), auto-send is off or limited to test leads, the lead is escalated, archived or its AI is paused, it is outside the 24-hour window, it mentions a price (`mentions_price` or `contains_price`), it is an email, a template or has a send time, or the send fails.
- **Superseded drafts:** a reply FlowForge creates with `supersedes_pending = 1` retires the lead's older Pending AI drafts as **Superseded** ("Replaced by a newer reply", linked to the newer approval). They are never sent, can't be approved, and are listed under Approvals › Superseded (not counted as pending or rejected). Supervised-mode holds and follow-up drafts are left alone.

## Upgrading to 1.1.1
Run `bench --site <site> migrate` on a staging copy first. Two one-time fixes run: existing open leads are marked as repeat buyers by the rule below, and the go-live time for manager notifications is recorded.
- **Switch off FlowForge's escalation notifier at the same time:** from 1.1.1 Titan Desk itself notifies the escalation managers (Settings › Managers to notify) when nobody replies to an escalation within the response target, once per escalation. Only escalations raised after go-live are notified.
- **Escalate from automation:** FlowForge calls `titan_desk.desk.escalate_lead(lead, reason, note)` with one of the escalation reasons (`get_escalation_reasons`). It works exactly like a keyword rule. Archived leads can't be escalated.
- **Quotes:** `create_approval(..., is_quote, quote_reference)` and the "This is a quote" tick record a quote sent on the lead.
- **Send at a set time:** `create_approval(..., send_after=<datetime with or without time zone> or send_delay_minutes=<n>)`; the time is kept after approval, brought forward to 10 minutes before the WhatsApp 24-hour window closes for free text. A job runs every minute.
- **Dispatch and documents:** business days come from the ERPNext Holiday List (from 1.1.3: the year's "<Company> <year>" list, else the company's default list; Titan Desk Settings › Working Days when there is none).
- **"Email opened" on documents (turn on email-open tracking):** each MTC, LR and invoice email asks for a read receipt and carries Frappe's email-open tracking (a tiny image in the email footer). When the customer's mail app loads that image, Frappe marks the email as read and the document panel shows "Email opened HH:MM". It does **not** mark the document received, and the WhatsApp reminders keep going until the customer or a salesperson confirms receipt (owner, 8 Dec 2026), because some mail apps open emails on their own. Only the latest email of that document counts; sending it again tracks the new email. To turn it on:
  1. Open the **Email Account** that sends email for CRM Lead (the default outgoing account) and tick **Track Email Status** (on by default for new accounts). Without it, document emails carry no tracking image and only a person can mark them received.
  2. The image is loaded from the site's own address, so the site must be reachable from the internet at its public domain (it is on Frappe Cloud).
  - **Not fully reliable:** many mail apps block images until the reader allows them, so an open may never be reported; some (e.g. Apple Mail Privacy Protection, company mail scanners) load images on their own, so "Email opened" can show before the customer reads it. Customers can also decline the read receipt, and returned read receipts are not read by the desk (Frappe doesn't process them). Salespeople press **Customer confirmed receipt** when the customer confirms. The hourly reminder job also picks up any document email marked read that wasn't caught at once.
- **Reminder waiting:** when a document's WhatsApp acknowledgement or reminder is due but can't go (outside the 24-hour window with no approved template for "Document sent", no mobile number, or a failed send), the document shows **Reminder waiting** with the reason on Today (Documents owed), in the Pipeline's Documents overdue filter and in the chat. Fix the cause (e.g. set the "Document sent" template on the WhatsApp page); the hourly job sends it and the tag goes.
- **Repeat buyer:** a new lead is marked when the same mobile number or company name had an earlier lead converted to a deal or moved to "Converted" ("Qualified" doesn't count). A mark set or cleared by hand is never changed.

## Upgrading to 1.1.0
Run `bench --site <site> migrate` on a staging copy of production first. One-time data fixes run: the requirement % is recalculated for every lead from its saved details and product-line template, and the current enquiry, requirement details and AI summary are copied into the new original-language fields (nothing is deleted). A third fix carries the 1.0 **Follow-up template** setting over to the Follow-up purpose. Afterwards, on the desk's **WhatsApp** page, map its placeholders ({{1}} …) and assign approved templates to the other purposes: a template with unmapped placeholders, or a purpose with none, blocks approvals outside the 24-hour window rather than sending something half-filled. Enter the **Meta app secret** and set the **FlowForge API user** first. Without the FlowForge user, the desk cannot tell FlowForge's sends from a person's, so they are not held in supervised mode and FlowForge's changes are logged as Person. Then set company details, escalation managers and test phone numbers.

## Known limitations (1.0)
- Zoho live sync and AI-written replies are not in this app; FlowForge will provide them (see the FlowForge contract: [releases/1.0.0__flowforge-settings-layer/contract.md](releases/1.0.0__flowforge-settings-layer/contract.md); planned additions in [releases/1.1.0__developer-report-fixes/contract.md](releases/1.1.0__developer-report-fixes/contract.md)).
- `whatsapp_chat` / `frappe_whatsapp_chatbot` may also auto-reply on the same number; tick “Another app may auto-reply” and check before going live.
- WhatsApp Flows and media download depend on `frappe_whatsapp`.
