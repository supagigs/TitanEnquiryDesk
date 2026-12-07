# FlowForge requirements for Titan Desk 1.1.0

Status: **for owner approval, together with [plan.md](plan.md).** Internal (Renocrew).

## 1. Purpose and scope

This document states **what** Titan's automations in FlowForge must achieve once Titan Desk 1.1.0 is in place. It is a business requirements specification for the person building those automations. It does not say how to build them, and it asks for no change to FlowForge itself.

- **In scope:**
  - handling new enquiries, customer replies on WhatsApp and email, follow-ups and escalation hand-off;
  - use of Titan's knowledge;
  - Zoho lead sync;
  - recording approval outcomes.
- **Out of scope:** changes to the FlowForge platform, and the internal design of workflows, agents and prompts (the builder's choice).

Titan Desk is where sales work, where business rules are set, and where every message to a customer is approved and sent. FlowForge runs the automation behind it.

## 2. General requirements

| ID | Requirement |
|---|---|
| GR1 | **One source of rules.** Every automated action follows the rules as currently set in Titan Desk: business hours, follow-up timing (company default and each salesperson's own), templates by purpose, supervised mode, response target, the managers to notify for late escalations, and test numbers. A change made in Titan Desk takes effect without any change in FlowForge. |
| GR2 | **Act only when the AI is in charge.** The automation acts on a lead only while the lead is handed to the AI, is not archived, and is not won or lost. It stops as soon as a person takes over, pauses the AI, or the lead is escalated. |
| GR3 | **People approve what customers receive.** The automation never sends a message to a customer by itself. Every welcome, reply and follow-up is proposed to sales in Titan Desk, and sales decide what is sent. |
| GR4 | **Commercial limits.** The automation never quotes prices or discounts, never states stock, production or delivery dates, and never confirms orders or quotations. Questions about these go to sales. Prices in the knowledge base are for internal use only; a proposed reply that mentions a price is clearly marked as such. |
| GR5 | **No duplicates.** A repeated or retried automation never produces a second proposal or message for the same customer event. |
| GR6 | **English for sales, original kept.** Everything the automation records about an enquiry (the enquiry text, captured details, summary) is available in English for sales, with the customer's original wording kept for reference. |
| GR7 | **Traceable.** Changes made by the automation are recorded as made by the automation, separately from changes made by people. |
| GR8 | **Visible failures.** If an automation fails, it changes nothing on the lead, sends nothing, and the failure is visible to admins. A failure on one lead never stops the handling of other leads. |
| GR9 | **Test leads.** Leads from Titan's test numbers are handled exactly like real leads, are visible only to Titan Desk admins (including any notifications), and are never synced to Zoho. |
| GR10 | **Identifiable.** Each Titan automation has a stable ID and a clear name, so Titan Desk can show its status, last run, success rate and failures. |

## 3. Functional requirements

### FR1 New enquiry: intake and welcome
For each new lead from a source set for automation in Titan Desk:
1. The enquiry is available in English, with the original kept.
2. The product line is identified; the requirement details the customer has given are captured against that product line's requirement sheet; the lead is rated Hot, Warm or Cold; and a short summary is written.
3. A welcome message is proposed to sales. When WhatsApp only allows a template, the proposal uses the template set for "Welcome" in Titan Desk.
4. No follow-up is scheduled at intake.

Leads from other sources are left to sales.

### FR2 Customer replies on WhatsApp
For each incoming customer message:
1. **Not a real customer message.** Promotions, broadcasts, WhatsApp system notices, automatic replies and spam are marked as ignored, with the reason, and nothing else happens. When it is unclear, the message is treated as a real customer message.
2. **Lead not with the AI.** If the lead is not handed to the AI, nothing else happens; sales see the message in Titan Desk.
3. **Grouped messages.** Messages a customer sends in quick succession, such as a photo followed by a question, are treated as one.
4. **Photos and documents** are taken into account, together with their captions.
5. **Updating the lead.** The requirement details, product line, Hot/Warm/Cold rating and summary are updated in English, with the original kept.
6. **Escalation.** The automation decides whether a person is needed, with one reason from section 4. A photo with a question or problem always needs a person. When a person is needed, no reply is proposed.
7. **Next reply.** Otherwise, the next reply is proposed to sales as **three options**: Short, Standard and Detailed. Each asks for at most two missing details.

### FR3 Follow-ups
1. Leads that are due are followed up at the times set in Titan Desk, using the lead owner's own timing where set, and only within business hours.
2. A lead receives no more follow-ups than the maximum set.
3. Each follow-up is proposed to sales:
   - as three options while free text is allowed;
   - otherwise, using the template set for "Follow-up".

### FR4 Escalation hand-off
1. When a lead is escalated, the assigned salesperson is notified with the reason and the summary.
2. If the salesperson doesn't respond within the response target set in Titan Desk, the managers chosen in Titan Desk's Settings for escalations are notified, with the same reason and summary. Only Titan Sales Managers can be chosen; if none are chosen, every Titan Sales Manager is notified.
3. The automation does not change the lead's status, owner or escalation reason; Titan Desk manages those.
4. When the escalation ends and the lead is handed back to the AI, any customer message still unanswered is handled as in FR2.

### FR5 Email enquiries
Incoming enquiry emails are handled as in FR1 and FR2, and replies are proposed for email. There is no 24-hour limit for email.

### FR6 Use of Titan's knowledge
1. Answers draw only on Titan's own knowledge in Titan Desk (FAQs, product notes, documents, policies) and the ERPNext catalogue.
2. Entries marked internal are never quoted or sent to customers.
3. Relevant knowledge is found by meaning, not only by exact words. This includes Hinglish and different wording of the same question.
4. Changes to the knowledge base or catalogue are reflected in answers within 30 minutes.

### FR7 Zoho lead sync
1. Leads are created or updated from Zoho without creating duplicates.
2. The customer's country is carried over when Zoho has it, and the enquiry text is kept as received.
3. Test leads are never sent to Zoho.

### FR8 Approval outcomes
For every proposal, the outcome is recorded so the quality of proposals can be reviewed:
- which option sales chose;
- whether they edited it;
- or that they rejected it, and the reason.

### FR9 Supervised mode
During the supervised period set in Titan Desk, every automated message waits for approval. Titan Desk enforces this. The automation must work correctly under it and must not try to send the same message another way.

## 4. Escalation reasons

Only these reasons are used. They match Titan Desk's own escalation rules and feed the escalation dashboard.

| Reason | When |
|---|---|
| Asked for price | Price, rate, cost, discount or quotation requested |
| Asked for delivery date | Delivery, dispatch, lead time or "by when" |
| Complaint | Quality problem, rejection or dissatisfaction |
| Drawing to review | A drawing or technical document received |
| Photo + query | A photo followed by a question or problem |
| PI / PO requested | A proforma invoice or purchase order mentioned |
| Custom engineering | Non-standard design, special grade or a tolerance outside the catalogue |
| Hot lead | The lead is rated Hot |

A new reason is added to Titan Desk's rules first, then to this list.

## 5. Information the automation must provide for each lead

- **Enquiry:** in English and in the original wording.
- **Product line.**
- **Requirement details:** for that product line's requirement sheet, in English and in the original wording.
- **Rating:** Hot, Warm or Cold.
- **Summary:** short, in English and in the original wording.
- **Escalation reason:** when a person is needed.
- **Proposed replies:**
  - three options, or the purpose of the template to use;
  - with a note when a reply mentions a price.
- **Ignored messages:** the reason a message was ignored.

## 6. Acceptance criteria

All of these are checked in Titan Desk's Simulated mode with test numbers, then for one week live under supervised mode.

1. A new IndiaMART lead shows the enquiry in English and the original, a requirement %, a Hot/Warm/Cold rating, and one welcome proposal. Outside the 24-hour window, that proposal shows the Welcome template preview.
2. A Hinglish reply with a quantity updates the requirement sheet in English. The % updates in both the Inbox and the Pipeline, and one proposal with three options appears.
3. "Rate kya hai?" escalates as "Asked for price" with no proposal. The salesperson is notified, and once the response target passes, the chosen managers (or, if none are chosen, every Titan Sales Manager).
4. A photo followed by "same chahiye" escalates as "Photo + query", and the photo is visible in the chat.
5. A promotional broadcast is greyed out as ignored and causes nothing else.
6. After sales reply and hand the lead back to the AI, the customer's next message is handled automatically.
7. A follow-up due outside the 24-hour window becomes a proposal using the Follow-up template.
8. During supervised mode, nothing reaches a customer without approval.
9. Repeating the same event produces no second proposal.
10. A knowledge question in Hinglish is answered from a customer-facing entry only. A reply containing a price is marked as such and waits for approval.
11. A change to a salesperson's follow-up timing in Titan Desk changes when their leads are followed up, with no change in FlowForge.
12. Test leads never appear for sales users and are never sent to Zoho.

## 7. Dependencies

- **Titan Desk 1.1.0** must be deployed first. It provides:
  - approval proposals with three options and with template purposes;
  - templates by purpose;
  - marking messages as ignored;
  - the conversation history;
  - the knowledge base contents;
  - follow-up timing per salesperson;
  - the list of managers to notify for late escalations;
  - the test-lead flag;
  - storage for English and original text.

  Until it is deployed, today's automations keep working.
- **Meta-approved WhatsApp templates** are needed for each purpose: Welcome, Follow-up, Quote reminder and Late reply.
- **Titan's company website** is still to be confirmed (used in templates and greetings).
