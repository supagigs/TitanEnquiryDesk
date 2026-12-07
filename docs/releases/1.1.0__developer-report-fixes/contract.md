# FlowForge builder's guide for Titan Desk 1.1.0

Status: **for owner approval, together with [plan.md](plan.md).** Internal (Renocrew).
The standing desk–FlowForge contract up to 1.0.1 is [../1.0.0__flowforge-settings-layer/contract.md](../1.0.0__flowforge-settings-layer/contract.md); this file adds what 1.1.0 changes.

**What this is.** A guide for the person building Titan's workflows, agents and skills in FlowForge. It says what each one must do, what it reads and writes, and how to know it works.

**What this is not.**
- It asks for **no changes to FlowForge's own code**. Everything here is built from what the platform already offers: triggers, document actions, HTTP calls, code steps, AI agents with skills, loops, switches, waits and error paths. If a step has a different name in the builder, use the equivalent.
- It also doesn't cover Titan Desk's code; that's in the plan.
- Calls marked **(1.1.0)** exist only once Titan Desk 1.1.0 is deployed. Calls marked **(now)** work on the live 1.0.1.

---

## 1. Ground rules for every workflow

1. **Titan Desk is the single source of rules and data.** Read business hours, follow-up timing, templates, supervised mode and test numbers from Titan Desk on every run. Don't keep a copy in FlowForge.
2. **Act only on leads that are handed to the AI.** Before any customer-facing step, the lead must have `titan_ai_status = "Active"`, must not be archived (`titan_archived = 0`, 1.1.0), and must not be Won or Lost. Otherwise end the run quietly. A person is in charge.
3. **Never contact a customer directly with AI text that needs a person.** Replies go to Titan Desk as approvals (`create_approval`), not through FlowForge's own Approval step. Sales then decides in one place: the Approvals page or the Inbox. During supervised mode, Titan Desk holds any automated WhatsApp message as an approval anyway (1.1.0); design for that and don't send twice.
4. **Never quote prices, discounts, stock, production or delivery dates, and never confirm orders or quotations.** Prices from the knowledge base are internal. A reply that mentions a price must go to approvals and be marked so.
5. **One run, one ID.** Pass the FlowForge run ID as `flowforge_run_id` wherever the desk accepts it. A retried run must not create a second approval or message.
6. **English for sales, original for the record.** Whatever you write to the lead (enquiry, captured details, summary), write the English version **and** the original wording (1.1.0).
7. **Use the FlowForge API user.** All calls to Titan Desk use the dedicated FlowForge user with the **Titan Desk Admin** role. Titan Desk marks its changes as "Automation" in the lead's activity trail.
8. **Fail loudly, not silently.** Every workflow has an error path. Log the run, leave the lead unchanged, and notify the admin. Never send a half-built message.
9. **Test leads are real runs.** Leads from the test numbers (`titan_is_test = 1`, 1.1.0) go through the same workflows. Don't special-case them, except that Zoho sync skips them, and notifications for them go only to Titan Desk Admins (sales users never see test leads).
10. **Name and tag workflows so the desk can list them.** Name each Titan workflow with its ID and purpose (for example "WF-T02 Customer replied on WhatsApp") and tag it **Titan**. Do the same for the agents. Titan Desk's FlowForge page (plan G14) shows workflows with that tag: name, trigger, last run, success rate and failures.

---

## 2. What Titan Desk offers FlowForge

| Need | Call or document | When |
|---|---|---|
| Rules: business hours, follow-up intervals and maximum, each salesperson's own timing, supervised mode and end date, automation sources, templates by purpose with placeholder mapping, test numbers, company website and email | `GET titan_desk.api.get_automation_settings` | now; timing, templates, test numbers and company details from 1.1.0 |
| Is the lead inside WhatsApp's 24-hour window? | `titan_desk.desk.in_session_window(lead)` | now |
| Recent conversation, both directions, with attachment type, caption, English/original and the ignored flag | `titan_desk.desk.get_history(lead, limit=20)` | 1.1.0 |
| Save captured requirement details (the desk recalculates the %) | Update CRM Lead `titan_product_line`, `titan_spec_json` (English) and `titan_spec_original_json` | Fields now; the original field and automatic % from 1.1.0 |
| Enquiry and summary | CRM Lead `titan_enquiry_message` (English), `titan_enquiry_original`, `titan_ai_summary` (English), `titan_summary_original`, `titan_source_ref`, `titan_country` | English fields now; original fields 1.1.0 |
| Temperature and escalation | CRM Lead `lead_temperature` (Hot/Warm/Cold); `titan_escalation_reason` (one of the reasons in section 6) | now |
| Propose a reply with up to three options | `POST titan_desk.desk.create_approval(lead, options=[{label, text}], channel, flowforge_run_id, purpose, contains_price)` | 1.1.0. The single-`draft` form works now and stays supported |
| Mark a message as ignorable | `POST titan_desk.desk.mark_ignored(message, reason)` | 1.1.0 |
| Knowledge for answers: entries, keywords, audience, linked ERPNext items with the Titan catalogue fields, specs, stock and internal prices | `GET titan_desk.knowledge.get_for_automation(item_code, query, product_line)` | now; keywords, audience and catalogue fields 1.1.0 |
| Everything in the knowledge base changed since a time (for your own index) | `GET titan_desk.knowledge.list_knowledge(modified_since)` | 1.1.0 |
| Create or update leads from Zoho | `titan_desk.zoho.upsert_lead_from_zoho(z)` (idempotent on `zoho_id`) | now |
| React to desk activity | DocType events on **Titan Desk Event** (`event` = Message in, Escalated, Escalation ended, AI resumed, Approval decided, Archived …) | now; new event names 1.1.0 |

Titan Desk itself handles these, so don't build them in FlowForge:
- Sending approved replies, and switching to the chosen template outside the window.
- Pausing and resuming the AI.
- Clearing escalation reasons.
- The requirement %.
- The audit trail.
- Test-lead flags.
- Archiving.
- The escalation response-time dashboard.

---

## 3. Agents

Each agent has a prompt, a model (Gemini on Titan's key), its skills, and a **fixed JSON output** that the workflow checks before using it. Any output that fails the check goes to the error path.

### A1 Enquiry Qualifier

- **Reads:** the conversation history (S4), the lead's product line and its spec template, and knowledge (S3).
- **Does:**
  - picks the product line;
  - fills the template's fields from what the customer said, in English, keeping the customer's wording as the original;
  - sets Hot, Warm or Cold;
  - decides whether a person is needed and why;
  - writes a two-line summary.
- **Output:**
```json
{
  "product_line": "Flange",
  "spec": {"material_grade": {"en": "ASTM A105", "orig": "A105"}, "quantity": {"en": "40 pieces", "orig": "40 nos"}},
  "temperature": "Hot",
  "escalate": true,
  "escalation_reason": "Asked for price",
  "summary": {"en": "...", "orig": "..."},
  "missing_fields": ["pressure_class", "required_by"]
}
```
- **Rules:**
  - Field keys are the spec template's field names. Never invent fields.
  - Only fill a value the customer actually gave; never guess.
  - Hot means a clear buying signal: a quantity plus a timeline, a PI/PO request or an urgent order. Cold means no buying intent (student, job seeker, vendor pitch).
  - `escalation_reason` must be one of the reasons in section 6.

### A2 Reply Writer

- **Reads:** the history, A1's output, knowledge (S3) and the company details.
- **Does:** writes the next message as **three options**: Short (one line), Standard (two or three lines) and Detailed (full context). Each asks for at most two of the `missing_fields`, in the customer's language register, with English as the default.
- **Output:** `{"options":[{"label":"Short","text":"..."},{"label":"Standard","text":"..."},{"label":"Detailed","text":"..."}],"contains_price":false}`
- **Guardrails:** these are checked in the workflow, not just in the prompt.
  - No prices, discounts, stock, delivery or production dates, and no order or quotation confirmations.
  - If the customer asked for any of these, the reply says the sales team will respond, and A1 must already have escalated.
  - Answers from the knowledge base use only entries with `customer_facing = 1`.

### A3 Message Classifier

- **Reads:** one incoming message, its attachment type and caption.
- **Does:** decides whether the message is a normal customer message, or should be **ignored** (promotion, broadcast, WhatsApp system notice, automated auto-reply, spam). It also flags "photo + question" and "document received".
- **Output:** `{"ignore":false,"ignore_reason":null,"media_note":"Photo of worn CFA auger teeth","needs_human_media":true}`
- **Rule:** when unsure, don't ignore. Sales can always un-ignore, but a missed customer message is worse.

### A4 Translator (skill-only agent)

- Turns Hinglish, Hindi or Marathi into plain English for sales.
- Keeps numbers, units, grades and standards exactly as written; for example "40 nos" becomes "40 pieces", but "A105" stays "A105".
- Returns `{"en":"...","orig":"..."}`. If the text is already English, `en` equals `orig`.

### A5 Contact Deduper (existing, custom, no AI)

Unchanged. It matches on the phone number (now stored with its country code), email and company, so copies of the same enquiry from IndiaMART, Ads and the website become one lead.

---

## 4. Skills

| Skill | What it does | Built with |
|---|---|---|
| S1 Translate | Calls A4 for a piece of text; used for the enquiry, spec values and summary | Agent call |
| S2 Read automation settings | Fetches `get_automation_settings` once per run and passes it on; never cached between runs | HTTP to Titan Desk |
| S3 Search knowledge by meaning | Searches FlowForge's own embedding index of the knowledge base (built by W6). Returns the top entries with `customer_facing` and links, and the matching ERPNext items with the Titan catalogue fields. Prices are returned only flagged internal | Embedding store in FlowForge + `get_for_automation` for item details |
| S4 Get conversation | `get_history(lead, 20)`; ignored messages are left out of what goes to the agents | HTTP to Titan Desk |
| S5 Save qualification | Writes A1's output to the lead in one update: product line, `titan_spec_json` (en), `titan_spec_original_json` (orig), temperature, summary (en/orig), escalation reason if escalating | Doc action: update CRM Lead |
| S6 Propose reply | `create_approval(lead, options, channel, flowforge_run_id, purpose, contains_price)` | HTTP to Titan Desk |
| S7 Check eligibility | Lead is Active, not archived, not Won/Lost; message not ignored. Returns go or no-go with the reason | Doc action: get CRM Lead + code step |

---

## 5. Workflows

The IDs follow the existing FlowForge workflows; **changed** and **new** say what this release needs.

### W1 New enquiry: intake and welcome (WF-T01, changed)

- **Trigger:** DocType event, CRM Lead, after insert.
- **Steps:**
  1. Run S7. If the lead isn't Active (its source isn't an automation source), stop.
  2. Run S1 on `titan_enquiry_message`. Write `titan_enquiry_message` (en) and `titan_enquiry_original`.
  3. Run A1 on the enquiry, then S5.
  4. The welcome message:
     - Inside the 24-hour window, or for email: A2 → S6 with `purpose = "Welcome"`.
     - Outside the window, which is normal for portal leads: S6 with `purpose = "Welcome"` and no options. Titan Desk proposes the template set as "Welcome" on its WhatsApp page, with its placeholders filled.
- **Must not:** send the welcome itself, or set a follow-up date (the desk schedules the first follow-up after the first outbound message).
- **Done when:** a new IndiaMART lead shows English and original enquiry text, a requirement %, Hot/Warm/Cold, and one welcome approval in Titan Desk. A lead from another source gets none of this.

### W2 Customer replied on WhatsApp (WF-T02, changed: core workflow)

- **Trigger:** DocType event, WhatsApp Message, after insert, `type = Incoming`. This fires for Simulated messages too from 1.1.0.
- **Steps:**
  1. A3 on the message. If `ignore`, call `mark_ignored(message, reason)` and stop.
  2. S7. If the lead isn't Active, stop: a person is handling it. The desk has already shown the message in the Inbox.
  3. Wait 60 seconds and collect any further messages from the same customer. People often send a photo first and the question right after.
  4. S4, then S1 on the new messages.
  5. A1, then S5. If `escalate`, S5 writes the reason. Titan Desk then puts the AI on hold, assigns the lead and logs it, so stop here.
  6. Otherwise, A2, then S6 with `purpose = "Reply"` and `contains_price` from A2.
- **Media:** frappe_whatsapp stores the photo or document on the message (`attach`). Pass A3's `media_note` and the caption to A1. A photo plus a question escalates as "Photo + query".
- **Done when:** a Hinglish reply with a missing quantity updates the requirement sheet in English and creates one approval with three options. A "rate kya hai?" message escalates as "Asked for price" with no approval. A broadcast promotion is greyed out as ignored and does nothing else.

### W3 Follow-up scheduler (WF-T03, changed)

- **Trigger:** schedule, every 15 minutes, only inside business hours **as read from S2**. Don't put hours in the trigger.
- **Steps:**
  1. S2.
  2. Get the leads that are due: AI Active, not archived, `titan_next_followup` ≤ now, follow-up count < the maximum (from S2, or the owner's own preference).
  3. Loop over each lead, with its own error path so one failure doesn't stop the others:
     - S7;
     - inside the window: A2, then S6 with `purpose = "Follow-up"`;
     - outside the window: S6 with `purpose = "Follow-up"` and no options, so the desk proposes the Follow-up template.
  4. Set the lead's next follow-up from the owner's intervals.
- **Done when:** changing a salesperson's intervals in Titan Desk changes when their leads are followed up, with nothing to edit in FlowForge.

### W4 Hot lead or escalation: hand to sales (WF-T04, changed)

- **Trigger:** DocType event, Titan Desk Event, `event = Escalated`.
- **Steps:**
  1. Notify the assigned salesperson in Frappe's bell: reason, summary and a link to the Inbox chat.
  2. If nobody responds within the response target from S2 (default 5 minutes), notify the managers.
- **Must not:**
  - pause the AI, assign the lead or clear reasons (Titan Desk does that);
  - write "Reply rejected" or anything else into `titan_escalation_reason`;
  - clear the reason itself. It ends when sales marks it handled, resumes the AI, or replies with "AI keeps handling" ticked.
- **Resume:** listen for the Titan Desk Events "AI resumed" and "Escalation ended". If the customer's last message is still unanswered, run W2 from step 4 for that lead.

### W5 Email enquiries (WF-T05, changed)

Same as W2, with these differences:
- **Trigger:** Communication, received.
- **Steps:** A4 on the body, A1, S5, then A2 → S6 with `channel = "Email"`. There's no 24-hour window for email.
- **Known issue:** the "Retrying" health warning in the current workflow must be cleared. Find the failing step and add an error path.

### W6 Knowledge index refresh (new)

- **Trigger:** schedule, every 30 minutes. Optionally also a DocType event on Titan Knowledge Entry and ERPNext Item, on update.
- **Steps:**
  1. `list_knowledge(modified_since = last run)`.
  2. For each entry or item: build its text (title, content, keywords, audience; for items, the name, group and Titan catalogue fields).
  3. Create its embedding and upsert it into FlowForge's index. Remove inactive or deleted entries.
- **Done when:** S3 finds "kitne din mein delivery" under the delivery-time FAQ, and finds "EN19 shaft" under the EN19 / 4140 item.

### W7 Zoho sync (existing)

Unchanged, except:
- skip leads with `titan_is_test = 1`;
- set `titan_country` when Zoho has a country;
- write the original enquiry text as received (W1 translates it).

### W8 Approval outcome (new, small)

- **Trigger:** DocType event, Titan Desk Event, `event = Approval decided`.
- **Steps:** record the outcome for the run (approved option, edited or not, rejected with reason) for quality tracking. Nothing is sent from FlowForge; Titan Desk has already sent the approved message.

---

## 6. Escalation reasons (fixed list)

Use these labels exactly. They feed the Escalations card on Today and match Titan Desk's own keyword rules.

| Reason | When |
|---|---|
| Asked for price | Price, rate, cost, discount or quotation requested |
| Asked for delivery date | Delivery, dispatch, lead time or "by when" |
| Complaint | Quality problem, rejection or dissatisfaction |
| Drawing to review | A drawing or technical document received |
| Photo + query | A photo followed by a question or problem |
| PI / PO requested | A proforma invoice or purchase order is mentioned |
| Custom engineering | Non-standard design, special grade or a tolerance outside the catalogue |
| Hot lead | A1 sets Hot (Titan Desk's rule also fires on this) |

If a new reason is needed, add it to Titan Desk's escalation rules first, then here.

---

## 7. Testing

- **Simulated mode (Titan Desk 1.1.0):** set WhatsApp mode to Simulated. Simulated incoming and outgoing messages fire the same triggers as real ones; only the call to Meta is skipped. Use the Inbox's "Simulate incoming" (managers).
- **Test numbers:** add the team's phones to Test phone numbers. Their leads are marked Test: they're left out of counts and the Approvals badge, and an admin can delete or reset them with all their records.
- **Scenarios to pass before go-live:**
  1. New IndiaMART lead → welcome approval with the template preview (outside the window).
  2. Hinglish reply with the quantity → English requirement sheet, % updates in the Inbox **and** the Pipeline, one approval with three options.
  3. "Rate kya hai?" → escalated "Asked for price", no approval, the salesperson is notified, and the managers after 5 minutes.
  4. A photo, then "same chahiye" → escalated "Photo + query"; the photo shows in the chat.
  5. A promotion broadcast → ignored and greyed; no run beyond A3.
  6. Sales replies with "AI keeps handling" ticked → the escalation ends; the next customer message is handled by W2.
  7. Follow-up due outside the window → Follow-up template approval, filled preview.
  8. Supervised mode on → nothing reaches the customer without approval, even if a workflow sends directly by mistake.
  9. The same run retried → no second approval.
  10. A knowledge question in Hinglish → the answer uses only a customer-facing entry; any price goes to approval with `contains_price = true`.

---

## 8. Order of switch-over

1. Titan Desk 1.1.0 is deployed. The existing workflows keep working: the single-draft `create_approval` is still accepted.
2. Build W6 and S3. Index the knowledge base.
3. Change W2 and W1 (options, English/original, A3), then W3 (timing from Titan Desk, templates), then W4, W5, W7 and W8.
4. Run the scenarios in Simulated mode with test numbers, then for a week in Live mode under supervised mode.
5. Remove the temporary workarounds (the three separate "Option A/B/C" approvals, the translation stored in an extra field, clearing the reason inside the reply workflow, the hello_world fallback template).

## 9. Open items

- An approved WhatsApp template is needed at Meta for each purpose: Welcome, Follow-up, Quote reminder and Late reply.
- The company website is pending (used in templates and greetings).
- The embedding model and index store inside FlowForge are the builder's choice. Use Titan's Gemini key, and record the choice here once made.
