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

## Open questions for the owner

None yet.
