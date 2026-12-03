# Changelog

## 1.0.0 — unreleased
- FlowForge settings layer: Automation engine setting (FlowForge stops the desk's follow-ups and Zoho pull; keyword escalation stays), automation sources, default escalation user, supervised end date, Zoho owner map + fallback, `titan_desk.api.get_automation_settings`, `titan_desk.desk.create_approval`.
- Fixes: no follow-up at lead insert (B1); Hot lead rule fires from Lead temperature (B2); escalation assignee fallback (B3); Enquiry message and Source reference ID fields (B4).
- Phone numbers stored with the country code (+91… when missing) on leads and contacts, with patches for existing records; WhatsApp sends never go to a number without a country code.
- Hot/Warm/Cold filters (Inbox, Pipeline), Titan Product Knowledge, 7-day actuals on Today.
- Side panel: Apps submenu from installed apps; footer Open in CRM · Settings · Get started · Collapse.
- Approvals that fail to send are marked Failed with the reason.
- After independent review: unclear phone values left unchanged and flagged; settings and approval APIs limited to managers and the FlowForge user; day-by-day chart and weekly goals share one definition; mobile footer; see the release test report.

## 1.0.0rc1
- First build (sections 1–10) and WhatsApp fix (PR #2).
