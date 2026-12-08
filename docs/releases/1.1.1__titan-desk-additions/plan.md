# Titan Desk 1.1.1: additions for the AI sales assistant workflow

Source: "Titan Desk additions: requirements" (8 Dec 2026, Yash). Owner answers to the clarifying questions are recorded below each item (8 Dec 2026). Nothing here goes beyond those requirements and answers.

## 1. Escalate a lead from automation (must have)

- New action `titan_desk.desk.escalate_lead(lead, reason, note)`: for automation (the FlowForge API user) and desk users with access to the lead, and a matching **Escalate** item in the chat's ⋯ menu.
- `reason` must be one of the existing escalation reasons (the reason labels of Titan Escalation Rules); `note` is a short free text.
- Does exactly what a keyword-rule escalation does: AI to "Paused (escalated)" (an archived or Stopped lead keeps its AI off), escalation reason set, the lead's salesperson assigned (owner answer: if the lead has no salesperson, the **default escalation user** from Settings), "Escalated" event logged with the reason and note, "Escalated: reason" shown on the lead and in the chat.
- The salesperson gets Frappe's in-app "assigned to you" notification.
- **Owner answer:** Titan Desk itself notifies the escalation managers (Settings › Managers to notify; all Titan Sales Managers if none chosen) when no person has replied within the response target: a job every minute, one in-app notification per escalation. (In 1.1.0 this was FlowForge's job; it moves to Titan Desk.)
- **Owner answers (review):** an archived lead can't be escalated ("Restore the lead first"; keyword rules skip archived leads); managers are notified only about escalations raised after 1.1.1 goes live (older open ones are not), and FlowForge's own 1.1.0 notifier is switched off at deploy.
- Mark handled ends it and hands the lead back to the AI, as today.
- Done when: an escalation from automation looks and behaves the same as one from a keyword rule.

## 2. Quote sent tracking (must have)

- Lead fields: quote sent on (datetime), quote reference (text), quote count (int).
- **Owner answer:** a **"This is a quote"** tick box in the Inbox composer and on approval cards; when ticked, an optional **quote reference** box appears (typed). Sending with the tick sets quote sent on = now, reference, count + 1.
- Marking by hand (sent by email or elsewhere): **Mark quote sent** in the chat's ⋯ menu. **Owner answer (build):** date **and time** (default now; not in the future) and reference, so "no reply" is exact.
- Visible on the lead (chat header tag "Quote sent <date>", requirement sheet) and on Pipeline cards.
- **"Quote sent, no reply"** = a quote has been sent and no customer message (WhatsApp or email, ignored messages excluded) since it. Filter on the Pipeline and a card on Today.

## 3. Dispatch and documents tracking (must have)

- **Owner answer:** on the lead, one dispatch: dispatch date; MTC, LR and invoice each with sent/not sent and sent date.
- Due: MTC and invoice on the dispatch date; LR within 1 business day of dispatch. **Owner answer:** business days from the company's default ERPNext **Holiday List** (weekly offs and holidays); Monday–Saturday if none is set.
- Overdue documents are highlighted on the lead (chat header and requirement sheet) and on Pipeline cards. **Owner answer:** a **Documents owed** card on Today (salesperson: own leads; managers: all leads, the overdue list), and a Pipeline filter "Documents overdue".
- **Owner answer (8 Dec 2026, replaces the earlier WhatsApp sending):** these files are sensitive, so they stay **private** and are sent by **email only** (attachment). **Send MTC / Send LR / Send invoice** in the chat picks the file and emails it; that marks it sent with the date. Nothing is made public; no document goes on WhatsApp.
- Right after the email, a **WhatsApp message** asks the customer to confirm they received it ("We've emailed you the MTC at <email>. Please confirm you received it."), then **reminders after 1, 2 and 4 business days** until a person marks it received. After the last reminder the lead is listed as "Receipt not confirmed".
- **Received** is marked only by a person: **Customer confirmed receipt** in the chat (per document). Customer replies don't stop the reminders by themselves.
- WhatsApp message and reminders: free text inside the 24-hour window; outside it, the approved template set for the new purpose **"Document sent"** on the WhatsApp page. With no template set, the email still goes, the reminder waits and the chat says why.
- **Owner answer:** these acknowledgement reminders go out **directly, even in supervised mode** (they are routine acknowledgements, not replies). This is a deliberate exception to BR13, limited to these reminder messages sent by Titan Desk.
- **No email on the lead:** the desk asks the customer for their email on WhatsApp instead (free text inside 24 h; outside, the template for the new purpose **"Ask for email"**; none set = the chat says to set one), and the document isn't sent until an email is added.
- **Owner answer:** documents are sent only by a person from the chat (FlowForge can't send them); the reminders that follow go out automatically. Only a person marks a document received.
- Dispatch date is set in the requirement sheet.

## 4. Repeat buyer indicator (should have)

- Lead field "Repeat buyer" (check) plus whether it was set by hand.
- **Owner answer:** set automatically when the lead is created and the same mobile number, or the same company name (ignoring case and spaces), has an earlier lead that was won: converted to a deal in Frappe CRM, or stage "Converted". **Owner answer (build):** Frappe CRM's "Qualified" (a stage of type Won) does not count; only real orders.
- New leads only; a manual set or clear always sticks. **Owner answer:** a one-time patch marks existing open leads by the same rule.
- Shown in the chat header next to the Test tag, and on Pipeline cards; set or cleared by hand from the chat's ⋯ menu.

## 5. Send at a set time (should have)

- **Owner answer:** set by FlowForge on the draft (`create_approval(..., send_after=<datetime> or send_delay_minutes=<n>)`) and by the approver (**Approve & send later** with a time or delay on the approval card).
- An approved message with a send-after time is held by Titan Desk (approval status **Scheduled**) and sent at that time by a job that runs every minute.
- **Owner answer (build):** a held WhatsApp Notification approval can't be scheduled; it is sent on approval, as in 1.1.0.
- The chat and Approvals show it as scheduled, with **Send now** and **Cancel**. **Owner answer:** Cancel returns it to **Pending** in Approvals.
- **Owner answer:** nothing is held past the 24-hour window: if the window would close first, the send time is **brought forward to 10 minutes before the window closes** (immediately if less than 10 minutes are left). Templates (outside the window) can be scheduled at any time. **Owner answer (build):** if the window has closed when a scheduled free-text reply comes due (scheduler down, failure), it goes back to Pending with the note "Window closed before it was sent".
- **Owner addition:** a **warning note** on scheduled messages about the 24-hour window: when the time was brought forward ("Brought forward to 14:50: the WhatsApp window closes at 15:00"), and on the card while choosing a time that falls after the window closes.

## Out of scope

Pricing, payment terms and quote content stay with the sales team. No change to who approves messages.

## Build, review and test

Branch `release/1.1.1` from main (1.1.0). Unit tests for every item and permission edge, HTTP and browser checks on the staging site only, an independent review, fixes, then a PR into main.
