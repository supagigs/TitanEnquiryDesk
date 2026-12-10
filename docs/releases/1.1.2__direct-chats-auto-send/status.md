# 1.1.2 status

## 10 Dec 2026
- 15:53: the owner approved the prototype (Direct chats; auto-send and superseded drafts) and asked for the build, with review and testing, within one hour, plus aligning the chat screen with the prototype.
- 15:56: three parts built in parallel on `release/1.1.2`: Direct chats; auto-send and superseded drafts; chat screen alignment.

- 16:10: the three parts were done. Full run: 277 unit tests OK; all 9 e2e scripts passed.
- 16:15: independent review: 2 high, 5 medium and 7 low findings. Fixed:
  - **High:** the 24-hour window is only set by messages from the lead's own number, the number replies go to.
  - **High:** only the FlowForge user can auto-send or supersede drafts.
  - **Medium:** a double send if a step after a successful auto-send failed.
  - **Medium:** cross-country numbers matching on their last 10 digits.
  - **Medium:** messages saved while a lead was being created are moved to that lead.
  - **Low:** test numbers stay admin-only (realtime, events, REST read); Direct chats are selected by key; linking to an archived lead is refused; no misleading "decided Failed" event for a failed auto-send.
  - **Backlog** (see below): sending after commit, faster list queries, live Direct chat updates.
- Owner answers: waiting auto-send replies are not sent later; a person approves them. Direct chats get their own "Direct" tab with a count, newest first, and leave All. Archived leads stay under Pipeline › Archived (no Inbox change).

- 16:45–17:05: second, independent review of the fixes and the Direct tab: nothing critical; 2 medium and 8 low findings. Fixed:
  - **Medium:** on the Direct tab, an opened lead chat was replaced on the next reload (a lead link now switches to All; the Direct tab never replaces an open lead chat).
  - **Medium:** the Direct tab's count called the full list on every reload. It now uses a light count call, at most every 30 s, and number lookups pre-filter cheaply.
  - **Low:**
    - two desks moving the same chat at once (conditional update, events logged once, as Automation);
    - "00" and trunk-0 number formats;
    - repeated "Follow-up answered";
    - the "auto-sent" label only on replies auto-send actually sent;
    - stale Direct responses after a tab switch;
    - the hidden temperature filter after Create lead;
    - test clean-up.
  - New browser check for the Direct tab (`ui_v112_test.py`).
- Owner answer (17:00): a customer of an **archived** lead who writes again shows in the **Direct** tab (archived leads are skipped when matching numbers). Restoring the lead takes the chat back onto it.

- 17:12–17:24: third, independent review of the second-review fixes and the archived-lead change found 4 medium and 5 low problems. Fixed:
  - **Medium:** a photo or file from an archived lead's customer was linked back to the archived lead by CRM on its second save. Only messages that were unlinked before the save are checked, so a lead's history never moves.
  - **Medium:** an archived **test** lead keeps its new messages (BR9: as a Direct chat they would show to every sales user).
  - **Medium:** a lead created by FlowForge or CRM takes its earlier chats at once again, not only after a background job or a Direct tab visit.
  - **Medium:** restoring a lead brings back the chats received while it was archived.
  - **Low:**
    - the sweep never moves chats onto an archived lead;
    - the Direct count refreshes right after Create lead or spam;
    - the Direct tab click clears the lead address;
    - the test clean-up deletes only the numbers the tests made.
  - Not fixed (MariaDB is used; noted for a Postgres site): number keys in SQL drop only the first non-digit on Postgres.

## Built as described; the owner can change any of these
Details are in the build questions (P1, P2), summarised:
- Numbers match on all digits when both have a country code, otherwise on the last 10.
- Only messages with no link at all are Direct chats; a message CRM linked to a Contact or Deal is not one.
- "City" in Create lead goes into the enquiry text, because CRM Lead has no city field.
- Only managers can create a lead for another owner; the product line is optional.
- A lead created later with a spam number doesn't lift the spam mark.
- Auto-send also waits when the lead is archived, the AI isn't Active, it's an email or template proposal, or a send time is set. A quote (`is_quote`) counts as a price.
- Superseding leaves supervised-mode holds and follow-up scheduler drafts alone.

## Backlog (from the review)
- Auto-send inside FlowForge's insert: move the send to an after-commit job.
- Direct chats list: indexed number keys and batched profile names, for speed.
- Live updates for new Direct chats and for an open Direct chat (today they show on the next list load).
- Leads created or renumbered outside the desk get their earlier chats moved by a background sweep, or when the Direct list next loads.

## Open questions for the owner

None.
