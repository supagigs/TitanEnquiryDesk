# Titan Desk — Issues, Probable Causes and Recommendations

**Site:** titansteelengineers.frappe.cloud
**App:** Titan Enquiry Desk
**Prepared:** 07-Dec-2026
**Scope:** Titan Desk application code only. The report lists only issues that need a change in Titan Desk's code. Data entry, configuration and workflow set-up are left out. Other apps (FlowForge, WhatsApp, Frappe CRM) are mentioned only where they affect Titan Desk.

**How these issues were found:** while setting up and testing the full flow end to end. That flow covers a new lead from Zoho, the welcome message, customer replies on WhatsApp, AI qualification, reply approvals, follow-ups, and the Inbox and Pipeline views.

**Caveat:** we did not have access to Titan Desk's source code. Probable causes are worked out from behaviour and stored data, so the development team should confirm them.

---

## 1. Requirement captured % shows 0% in Pipeline but the right value in Inbox

**Issue**
- The Inbox requirement sheet shows a sensible percentage, for example "43% captured".
- The Pipeline shows 0% for every lead, including leads with most details filled in.
- The saved "Requirement captured" value on every lead is 0.

**Probable cause**
- The two screens get the number in different ways. The Inbox appears to calculate it live from the captured details and the product's spec template. The Pipeline appears to show the saved value instead.
- The saved value is never updated when a lead changes outside Titan Desk's own screens, such as through automations, the Zoho sync, imports or API updates. So it stays at 0.

**Recommendation**
- Calculate the percentage in one place and update it automatically every time a lead is saved, whatever made the change.
- Have the Pipeline, Inbox and reports all show that same saved value, so the screens always agree.
- Correct the existing leads once.
- Recalculate the affected leads when a spec template's required fields change.

---

## 2. Other issues found

### 2.1 Simulated mode does not behave like live mode
- **Issue:** In Simulated WhatsApp mode, simulated incoming and outgoing messages do not start the automations that real messages start. So the full flow cannot be tested without sending real WhatsApp messages.
- **Probable cause:** Simulated messages appear to be saved in a way that skips the normal save events that automations listen to.
- **Recommendation:** Simulated messages should go through the same save path as real ones and skip only the actual send to Meta. This makes Simulated mode a true end-to-end test.

### 2.2 Rejecting a draft overwrites the escalation reason
- **Issue:** When sales rejects a draft reply, the lead's escalation reason is replaced with "Reply rejected: …". The real reason the lead was escalated (for example "Complaint", "Photo + query - needs human" or "PI requested") is lost.
- **Probable cause:** The reject reason is written into the same lead field that holds the escalation reason.
- **Recommendation:** Keep the reject reason on the approval record or in the lead's timeline. Never overwrite the escalation reason.

### 2.3 Leads stay on hold for sales ("Paused (escalated)")
- **Issue:** When a lead is escalated or marked Hot, Titan Desk puts the AI on hold for that lead. After that, every customer message is treated as a hand-over, even a simple one such as the customer sending a missing quantity. The only way back is a manual AI on/off toggle; there is no rule to resume automatically.
- **Probable cause:** The code puts a lead on hold automatically but never resumes it automatically. It is also unclear whether "Resolve escalation" sets the AI back to active.
- **Recommendation:** Add a clear "Resume AI" action next to "Resolve escalation" in the Inbox and Pipeline. Optionally resume automatically once sales has replied and nothing is still waiting on sales. Record every hold/resume change in the lead timeline.

### 2.4 Escalation reasons stay on the lead
- **Issue:** The escalation reason stays on the lead after the situation is over, unless someone resolves the escalation by hand. Sales then sees outdated reasons, such as a "photo" flag on a lead that is now a normal enquiry.
- **Probable cause:** The reason is cleared only through the manual resolve action. A normal customer reply, a lead being handed back to the AI, or a change of stage does not clear it.
- **Recommendation:** Clear the reason whenever the escalation ends by any route, and keep the history in the timeline.

### 2.5 A manual reply always puts the AI on hold
- **Issue:** When sales sends a one-off manual message from Titan Desk, the lead is always switched to "Paused (human)". AI follow-ups stop even when sales only wanted to add a quick note.
- **Probable cause:** A manual send always puts the AI on hold, with no option to keep it running.
- **Recommendation:** When sending manually, let sales choose whether the AI should keep handling the lead.

### 2.6 Approving a message outside WhatsApp's 24-hour window
- **Issue:** WhatsApp only allows a free-text message within 24 hours of the customer's last message. Outside that window:
  - approvals fail unless a single follow-up template is set in Settings;
  - with the template set, every out-of-window approval is sent as that one template, replacing the text sales picked;
  - the template's placeholders (such as the customer's name) are not filled;
  - the approver is not warned beforehand.
- **Probable cause:** There is only one fallback template setting, used for every purpose, with no placeholder filling and no preview.
- **Recommendation:**
  - Allow a separate approved template for each purpose: welcome, follow-up, quote reminder.
  - Fill placeholders from the lead's details.
  - Warn the approver before approving that the message will go out as a template, and show a preview.

### 2.7 Approvals hold only one draft
- **Issue:** The business rule is that sales picks one of three drafts (Short / Standard / Detailed). Each approval holds only one draft, so three separate approvals are created per message. If more than one is approved, the customer gets more than one message.
- **Probable cause:** The approval record was designed for a single draft.
- **Recommendation:** Support one approval with up to three options, where approving one automatically rejects the others (see feature F1).

### 2.8 Deleting a lead is blocked by linked Titan Desk records
- **Issue:** A lead cannot be deleted until related Titan Desk records are deleted by hand in a set order. These include events, Zoho sync logs and notifications.
- **Probable cause:** Those related records are not cleaned up when a lead is deleted.
- **Recommendation:** When a lead is deleted, remove or detach its Titan Desk records automatically.

### 2.9 Enquiry tab is not in English
- **Issue:** The Inbox Enquiry tab shows the customer's original text in Hinglish, Hindi or Marathi. Sales wants English.
- **Probable cause:** Titan Desk shows the enquiry exactly as received and has no translated version.
- **Recommendation:** Store and show the enquiry in English by default, with a "view original" option.

### 2.10 Requirement sheet values are in the customer's language
- **Issue:** Captured details are stored as the customer wrote them, for example a quantity in Hindi. The requirement sheet therefore mixes languages.
- **Probable cause:** There is no step that turns captured values into standard English.
- **Recommendation:** Store standard English values, keep the original wording for reference, and show English on the requirement sheet.

### 2.11 The Approvals badge overstates the work
- **Issue:** The Approvals badge counts every draft separately (three per message) and includes test drafts, so the number looks higher than the real workload.
- **Probable cause:** The badge counts every approval separately; there is no grouping or way to separate test drafts.
- **Recommendation:** Count each message once, whatever the number of draft options. Provide a bulk reject or clear option.

### 2.12 Catalogue is empty with no guidance
- **Issue:** The Knowledge → Catalogue tab showed nothing. The catalogue lists only ERPNext Items from the item groups chosen in Titan Desk Settings. While no groups are chosen, it is empty and gives no hint why.
- **Probable cause:** The catalogue shows nothing when no item groups are chosen, and no empty-state message explains this. Item specifications appear to come only from the free-text description, with no fields for grade, size range or testing.
- **Recommendation:** Show an empty-state message pointing to the item group setting. Add structured fields to catalogue items (grade and equivalents, size range, supply condition, testing and documents, product line), so the AI can match an enquiry to an item.

---

## 3. Improvements recommended

| # | Area | Issue today | Recommendation |
|---|---|---|---|
| I1 | Data consistency | Calculated values (completeness, counts, flags) can differ between screens | Save these values once, when a lead changes, and have every screen show the saved value |
| I2 | Audit trail | AI-driven changes to status, temperature, escalation reason and product line are hard to trace | Record each change in the lead timeline, showing whether a person or an automation made it |
| I3 | Stage vs temperature | The CRM stage stays "New" while the AI moves the lead between Hot, Warm and Cold | Define how stage and temperature relate (for example, a Hot lead asking for a PI moves to the quotation stage), or show both clearly in the Pipeline |
| I4 | Inbox – media | Photos and documents sent by customers are not easy to see alongside the conversation | Show photos and files inside the chat, with a badge on leads that need a human because of a photo plus a question |
| I5 | Inbox – ignored messages | Promotions, broadcasts and WhatsApp system notices count as normal messages | Mark such messages as ignored so they don't count as unread or as needing a person |
| I6 | Inbox – context | The AI summary and the escalation reason are not shown prominently | Show both at the top of the requirement sheet, and clear the reason when resolved |
| I7 | Knowledge base structure | Keywords, owner, last-reviewed date, source and audience all sit inside the text | Add proper fields for these so they can be filtered, searched and maintained |
| I8 | Knowledge base search | Search only matches exact words, so different wording or Hinglish misses relevant entries | Search by meaning, not just exact words |
| I9 | Knowledge base upkeep | There is no reminder to review entries that may be out of date | Remind the owner when an entry hasn't been reviewed for a set period, e.g. 90 days |
| I10 | Settings overlap | Follow-up timing in Titan Desk Settings is not used when FlowForge runs the follow-ups, but the screen does not say so | When FlowForge is the automation engine, either share the timing with FlowForge or disable those fields with a note |
| I11 | Supervised mode | Supervised mode and its start/end dates do not appear to enforce anything | Make supervised mode force approval of every outbound message during the supervised period, and show a banner while it is on |

---

## 4. Feature requests / add-on support

| # | Feature | Why it is needed |
|---|---|---|
| F1 | **Approvals with options**: one approval holding up to three drafts (Short / Standard / Detailed); approving one rejects the others | Matches the "sales picks one of three" rule and prevents double messages to customers |
| F2 | **Template-aware approvals**: when outside WhatsApp's 24-hour window, let the approver pick an approved template and preview it with the customer's details filled in | Welcome messages, follow-ups and late replies need approved templates; today the switch happens silently |
| F3 | **"Resume AI"**, both as a button and as automatic rules | Leads currently stay stuck on hold for sales |
| F4 | **Conversation history service**: the last messages of a lead in both directions, including the type of any attachment, available to automations | The AI needs the recent conversation for accurate replies and Hot/Warm/Cold judgement; today it is assembled inside the workflows |
| F5 | **Media handling**: save customer photos and files, link them to the message, show them in the Inbox, and pass their captions to the AI | Customers often send a photo first and the question or complaint right after |
| F6 | **Multilingual fields**: English and original versions of the enquiry, captured details and summary | Sales works in English; customers write in Hinglish, Hindi or Marathi |
| F7 | **Richer Pipeline**: show completeness %, Hot/Warm/Cold, escalation reason, last customer message, next follow-up and AI status, with filters | The Pipeline should show the same picture as the Inbox |
| F8 | **Company website and email in Settings**, for use in greetings and templates | Greeting templates refer to them, and the website is still pending |
| F9 | **Bulk tools**: bulk reject approvals, delete test leads together with their linked records, reset a test lead | Testing and clean-up currently need many manual steps |
| F10 | **Escalation dashboard**: escalations by reason (price, complaint, photo, PI/PO, dispatch) and time to first human reply | Measures performance against the 5-minute response target in Settings |

---

## 5. Suggested priority

1. **Section 1 and I1.** The Pipeline percentage is wrong, and sales sees it every day.
2. **Escalation status: 2.2, 2.3, 2.4.** Escalation information is lost or leads stay stuck.
3. **Approvals: 2.6, 2.7 with F1, F2.** Fixes the pick-one-of-three flow and makes sending outside the 24-hour window safe.
4. **English display: 2.9, 2.10, F6.**
5. **Testing and clean-up: 2.1, 2.8, F9.**
6. **Catalogue: 2.12.**
7. **The remaining improvements and features.**
