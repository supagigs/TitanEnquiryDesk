# Titan Desk 1.1.3: bell alerts for unattended work

Also known as: "Titan Desk: bell alert for replies waiting in Approvals (feature request)" (11 Dec 2026, @Yash). Marked urgent.

## Request
Titan Desk raises its own bell alerts (Frappe in-app notifications) for unattended work, from its own scheduler. No automation workflow is needed: the automation user can't create bell notifications for other users.
- **Draft alert:** "Reply waiting for approval: <lead> (<purpose>)", linked to the approval. It fires when a reply draft has been Pending in Approvals for the set time.
- **Customer waiting alert:** "Customer waiting for a reply: <lead>, <minutes> min", linked to the lead. It fires when the lead's latest customer WhatsApp message has had no reply for the set time.

The alerts look like the existing "Hot enquiry: …" alerts.

## Settings (Titan Desk Settings › Unattended alerts)
| Setting | Default | Meaning |
|---|---|---|
| Alert on reply drafts pending after (minutes) | 30 | 0 = off |
| Alert on unanswered customer messages after (minutes) | 30 | 0 = off |
| Alert managers after (minutes) | 0 (off) | The same two cases, still unattended this long: alert "Managers to notify" |
| Check every (minutes) | 5 | How often Titan Desk looks |

## Rules
- **Hours:** only in business hours, on working days. Items that became unattended overnight alert at the start of the next working day.
- **Who gets it:** the lead owner; the default escalation user if the lead has no owner. Test leads: the default escalation user only.
- **How often:** once per draft and once per unanswered message; a new customer message starts a new one. Managers get one more alert after the manager interval.
- **Which leads:** not archived, not Won or Lost. When an unanswered message already has a pending draft, only the draft alert goes.
- **Never changes the lead:** no escalation reason, no AI pause, no assignment, no status change.
- **Stops when:** the draft is no longer Pending, or any message is sent to the customer.

## Owner answers (11 Dec 2026)
- **Q1:** "answered" means any WhatsApp message or email sent to the customer after their message: by a person, an approved draft, an auto-sent reply or a template. Held or failed messages don't count.
- **Q2:** customer messages FlowForge marked as needing no reply don't start an alert.

## Done when
These are the request's checks; each is a unit test.
- A test-lead draft left Pending for 30 minutes in working hours gives exactly one alert to the default escalation user, linked to the approval.
- A test-lead customer message with no reply for 30 minutes gives exactly one "Customer waiting" alert. A reply within 30 minutes gives none.
- A message that already has a pending draft gives only the draft alert.
- Items that became unattended at night alert once at the start of the next working day.
- With the manager interval set, managers get one alert when the item is still unattended.
- The lead shows no new escalation reason, AI status change or assignment after any alert.
- Setting an interval to 0 stops that alert.

## Question answered
**What does the "No reply for hours" escalation rule do when "Pause AI" and "Assign" are off?**
- Titan Desk never acts on that trigger itself. Its rule engine (`titan_desk/escalation.py`) only runs the Keyword, Attachment received and Lead temperature triggers. "No reply for hours" and "Spec complete" are only options in the rule form.
- If the automation escalates a lead with that reason through `escalate_lead`, Titan Desk **does** set the lead's escalation reason. It also pauses the AI and assigns the lead every time: `escalate_lead` calls `apply_escalation(pause=True, assign=True)` and does not read the rule's "Pause AI" or "Assign" ticks.

## Added during the build: working days and holidays (owner, 11 Dec 2026)
- The design follows the owner's reference card: "Holidays, <year>", "+ Add holiday", weekly-off chips Mon–Sun, and a Public holidays table with remove and "(weekly off anyway)". It uses calendar years and has no import.
- ERPNext's Holiday List is the single source of truth, and admins manage it only from Titan Desk.
- **H1:** the company's list per year, "<Company> <year>", set as the company default for the current year.
- **H2:** a daily job switches the company default on 1 January.
- **H3:** everyone sees the card; admins edit.
- Follow-ups, document reminders and unattended alerts skip weekly offs and holidays.
