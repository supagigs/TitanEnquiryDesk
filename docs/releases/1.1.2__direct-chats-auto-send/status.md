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

## Open questions for the owner

None.
