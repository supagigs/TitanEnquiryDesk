# Changelog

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
