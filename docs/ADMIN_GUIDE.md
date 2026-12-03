# Titan Enquiry Desk — admin guide

## Install / update
- Fresh install: `scripts/init.sh <bench> <site> [ref]` (backs up first).
- Update: `scripts/update.sh <bench> <site> <tag>` (refuses to run over local changes; backs up; migrates; prints rollback).
- Frappe Cloud: add `https://github.com/supagigs/TitanEnquiryDesk` to the bench, deploy, then install the app on a **staging** site first.
- Requires frappe 16 and crm. WhatsApp features use `frappe_whatsapp`.

## Roles (Users & Permissions)
| Role | Access |
|---|---|
| Titan Sales User | Desk; own and unassigned leads; reply, take over, book calls, approve on own leads |
| Titan Sales Manager | All leads; assign to others; all approvals; simulate test messages |
| Titan Desk Admin | Settings, Zoho import, spec templates, demo data |
The app adds Custom DocPerms on CRM Lead, CRM Lead Status/Source, WhatsApp Message and WhatsApp Templates for these roles. Adjust them in Role Permission Manager.

## Titan Desk Settings (/app/titan-desk-settings)
- **Automation engine** (new in 1.0.0, default **FlowForge**): when FlowForge, this app's own follow-up scheduler, simulated Zoho auto-pull and insert-time scheduling are off; FlowForge runs automation and reads settings through `titan_desk.api.get_automation_settings` (managers and the FlowForge API user only). Keyword escalation stays on as a safety net. Choose **Desk** only if FlowForge is not running.
- **Automation sources** (new): CRM Lead Sources whose new leads start with AI status Active (IndiaMART is added once, on first install or upgrade). Leads from other sources start Paused. Empty the list to start every new lead Paused; migrate will not refill it.
- **Default escalation user** (new): gets escalations when the rule has no assignee and the lead has no owner. If empty, the escalation is logged in Error Log.
- **Zoho owner map** and **Zoho fallback user** (new): Zoho owner → site user, for FlowForge to apply when it syncs. Each Zoho owner may appear once.
- Business hours and working days (follow-ups only go out inside them).
- **Supervised mode** + start date + weeks (default 5): follow-ups wait in Approvals; turns off automatically after the period. The **end date** is calculated and shown read-only.
- Follow-up intervals, max follow-ups, follow-up message (`{first_name}`, `{missing}`), follow-up template for messages outside 24 h.
- **Zoho mode**: Simulated (until FlowForge provides live sync) or Off.
- **WhatsApp mode**: Simulated (stores messages, does not call Meta) or Live (uses the WhatsApp Account; needs a verified Meta business).
- Retention days (default 90) for desk events, sync logs and decided approvals.
- Weekly goals shown on Today.

## Zoho import (simulated)
Create a **Titan Zoho Import** with a date range, or call `titan_desk.api.start_zoho_import`. Re-running a range never creates duplicates (matched on Zoho ID). Sync results are in **Titan Zoho Sync Log**.

## Product knowledge (new in 1.0.0)
**Titan Product Knowledge** holds approved question-and-answer pairs per product line. Managers maintain it from the desk's Settings page; FlowForge reads it with `titan_desk.desk.get_product_knowledge`.

## Approvals from FlowForge (new in 1.0.0)
FlowForge adds drafts with `titan_desk.desk.create_approval` (managers and the FlowForge API user only; give that user the Titan Desk Admin role) (one per FlowForge run ID, so retries never duplicate). On approve the desk sends by WhatsApp or email per the approval's channel; a failed send is marked Failed with the reason and logged.

## Phone numbers (new in 1.0.0)
WhatsApp needs the country code. Lead numbers and Contact numbers (main mobile and phone, and every row in the contact's phone list) are stored as `+<country code><number>` when saved: `0XXXXXXXXXX` and 10-digit numbers become `+91…`; numbers that already have a country code keep it. Values that are not clearly one number (two numbers in one field, an extension, too short or too long) are left as they are. Before a WhatsApp message is sent, the lead's number gets the country code if it is missing; if it still has none (an unclear value), the send stops with "WhatsApp needs the country code". Existing leads and contacts are converted once on migrate: each change is a Titan Desk Event **Phone normalised** with the old and new value, and each value left alone is a **Phone not normalised** event to fix by hand. These events are kept for the retention period (90 days by default).

## Escalation rules and spec templates
Edit **Titan Escalation Rule** (keyword, lead temperature, attachment, no-reply) and **Titan Spec Template** (fields per product line). Defaults are drafts for Titan to review.

## Scheduled jobs
- Every 15 min: simulated Zoho pull and follow-up scheduler. Both do nothing while Automation engine is FlowForge.
- Daily: retention purge.

## Upgrading to 1.0.0
Run `bench --site <site> migrate`. Three one-time data fixes run: simulated WhatsApp messages are relabelled "Simulated", next follow-up is cleared on leads with no outbound message, and lead phone numbers are normalised. Test on a staging copy of production first. Afterwards check Automation engine, Automation sources, Default escalation user and the Zoho owner map.

## Known limitations (1.0)
- Zoho live sync and AI-written replies are not in this app; FlowForge will provide them (see FLOWFORGE_CONTRACT.md).
- `whatsapp_chat` / `frappe_whatsapp_chatbot` may also auto-reply on the same number; tick “Another app may auto-reply” and check before going live.
- WhatsApp Flows and media download depend on `frappe_whatsapp`.
