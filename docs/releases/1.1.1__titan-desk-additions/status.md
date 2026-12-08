# 1.1.1 build status

## 8 Dec 2026

- 14:45 Requirements received ("Titan Desk additions: requirements"). Owner asked to add, review and test quickly, asking instead of assuming.
- 14:50–16:22 Sixteen clarifying questions answered by the owner, plus one addition (a 24-hour-window warning note on scheduled messages); all recorded in plan.md. Release 1.1.1 (owner).
- 16:40 Branch `release/1.1.1` from main (1.1.0). Data model added (lead fields for repeat buyer, quote and dispatch; approval fields for quote and send-after; new event names; patch for existing repeat buyers). Server and screens built in parallel.
- 16:31 Plan approved by the owner.
- 16:45 Screens built. Two questions from the build answered by the owner: a quote marked by hand takes a date and time; held WhatsApp Notifications can't be scheduled.
- 17:05 Server built. Four more questions answered by the owner: repeat buyer counts only real orders ("Qualified" doesn't); private files go on WhatsApp as a public copy; a scheduled reply that misses the window returns to Pending with a note; a held document counts as sent when released. The other build notes follow the plan and 1.1.0 rules (recorded in the code and tests).
- 17:25 Independent review: 13 findings. Two owner answers (archived leads aren't escalated; manager notifications only for escalations after go-live) built by the lead; the rest being fixed.
- 17:45 Verification of the review fixes: 1 high (a held message's release could make a private file public), 1 medium (an archived lead could still be escalated by the Hot rule), 3 low. Owner then decided documents are sensitive: email only, private, with WhatsApp acknowledgement reminders (5 answers recorded in plan.md). The public-copy path is removed with it.

## Owner answers after the PR (8 Dec 2026, 18:41–19:25)

- D1. Reminders keep to the business hours in Titan Desk Settings, on business days. **Built.**
- D2. A reminder that is due but can't go shows on Today's "Documents owed" card as "Reminder waiting", with the reason. **Built** (also on Pipeline and in the chat).
- D3. The "Ask for email" message counts as a person's reply. Kept as built.
- D4. Two documents emailed together keep separate acknowledgements and reminders. Kept as built.
- D5. Sending a document again restarts its tracking. An archived lead gets the email only, with no WhatsApp acknowledgement or reminders. Kept as built.
- D5b. Document emails ask for a read receipt and carry email-open tracking. **Built.**
- E1. An opened email is shown only ("Email opened HH:MM"). It doesn't mark the document received, because some mail apps open emails on their own, and the reminders continue until receipt is confirmed. **Built** (this replaces D5b's auto-receive).
- E2. Returned read receipts aren't read by the desk (Frappe doesn't process them). That is enough for now.
- E3. Frappe's unsigned email-open tracking link is accepted: an open is display only.
- D6. Old held WhatsApp document messages are refused at approval. Kept as built.
- D7. The e2e scripts add the dummy outgoing email account when they start and remove it when they finish. **Built.**

## Open questions for the owner

None.
