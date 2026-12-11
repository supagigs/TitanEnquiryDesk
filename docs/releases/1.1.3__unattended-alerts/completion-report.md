# Titan Desk 1.1.3: completion report

Date: 11 Dec 2026. Branch `release/1.1.3`; PR into `main` for the owner's review. Production was not touched; every test ran on the staging site.

## Built
1. **Bell alerts for unattended work** (the request, marked urgent). Titan Desk's own scheduler sends Frappe bell alerts, the same kind as "Hot enquiry":
   - **Draft alert:** "Reply waiting for approval: <lead> (<purpose>)", linked to the approval.
   - **Customer waiting alert:** "Customer waiting for a reply: <lead>, <minutes> min", linked to the lead.
   - **Settings › Unattended alerts:** drafts 30 min, unanswered messages 30 min, managers off, check every 5 min. 0 turns an alert off. Managers and admins can change these.
   - **When they go:** business hours on working days, never on weekly offs or holidays; items that waited overnight alert at the start of the next working day. Each alert goes once per draft or per customer message.
   - **Who gets them:** the lead owner, else the default escalation user; test leads go to the default escalation user only. Managers get one more alert after the manager interval.
   - **What they never do:** change the lead. No escalation reason, no AI pause, no assignment, no status change.
   - **What counts as a reply:** any WhatsApp message or email that actually went to the customer, including a held reply released later (Q1). Messages marked as needing no reply, and reactions, never start an alert (Q2).
   - **Go-live:** only items that become unattended after go-live alert (D1). Holidays are skipped (D2).
2. **Working days and holidays** (asked for during the build). Settings › "Holidays, <year>", following the owner's design:
   - **Year:** calendar year, with a switcher.
   - **Weekly offs:** Mon–Sun chips; a day that is only sometimes off shows as "partly off".
   - **Holidays:** "+ Add holiday" and a Public holidays table with remove; a holiday on a weekly off shows "(weekly off anyway)". There is no import.
   - **Storage:** ERPNext's Holiday List is the single source: the company's list "<Company> <year>" (1 Jan–31 Dec), created when first needed. It becomes the company default for the current year (H1), and a daily job switches the default on 1 January (H2).
   - **Who:** everyone sees the card; Titan Desk Admins edit (H3).
   - **What follows it:** follow-ups, document reminders and alerts all use it.
3. **Prototype:** now contains everything the app has through 1.1.3, including the bell and the 1.1.1 features that were missing. It is republished.

## Answer to the request's question
**What does the "No reply for hours" escalation rule do when "Pause AI" and "Assign" are off?**
- Titan Desk never runs that trigger itself. Its rule engine only runs Keyword, Attachment received and Lead temperature.
- If the automation escalates a lead through `escalate_lead`, Titan Desk **does** set the escalation reason. It also always pauses the AI and assigns the lead, whatever the rule's ticks say.

See [plan.md](plan.md).

## Reviews and tests
- **Reviews:** three independent reviews; every finding is fixed (see [status.md](status.md)). The fixes from the third review are tested but have not been reviewed again.
- **Tests:** 344 unit tests OK. All 11 end-to-end scripts pass. Prototype checks pass. Details are in [test-report.md](test-report.md).

## Before deploying
- **Migrate:** run `bench --site <site> migrate` on a staging copy first. The patches set the alert defaults and go-live time and add indexes.
- **Settings to check:**
  - set the **default escalation user**: test leads, and leads with no owner, alert that user;
  - check "Managers to notify";
  - check the business hours.
- **Holidays:** check that a default company is set in ERPNext, then open Settings › Holidays to review the weekly offs and add the year's holidays.
- **Automation:** switch off the automation's email reminder TD-10, or keep it as a backup. See "Upgrading to 1.1.3" in [../../ADMIN_GUIDE.md](../../ADMIN_GUIDE.md).

## Open items
- **Manager timing:** managers are alerted together with the owner when both intervals passed overnight; counting only business minutes is not built.
- **Partly-off chip:** clicking a "partly off" weekday makes every one of those days off.
- **Backlog:** the items from 1.1.2 are unchanged.
