# Titan Desk 1.1.2: Direct chats, auto-send and superseded drafts, chat screen as the prototype

Started 10 Dec 2026. The prototype was approved by the owner on 10 Dec 2026 (`prototype/index.html`, "How this maps to the build").

## 1. Direct chats (WhatsApp from numbers with no lead in CRM)
Owner answers (10 Dec 2026):
- **Where they show:** in their own Inbox tab, **Direct**, with a count, newest first, for every sales user. They don't show in All (owner, 10 Dec 2026, replacing "only in All"). Each has a **Direct** chip.
- **FlowForge decides first** whether the number becomes a lead or spam. The buttons below are a person's fallback.
- **Create lead:** prefilled with the number and WhatsApp name; the chat moves onto the new lead.
- **Link to existing lead:** the chat and the number are added to the lead, and later messages from that number go to it.
- **Mark as spam:** that number's later messages stay out of the Inbox. Settings › Spam numbers lists them, with Restore.
- **No reply box** until the chat is on a lead.
- When a lead is created with the number, by anyone (FlowForge, CRM or the desk), the number's earlier chats move onto it.
- A customer of an archived lead who writes again shows in the Direct tab: archived leads are skipped when matching numbers (owner, 10 Dec 2026).

## 2. Auto-send and superseded drafts (FlowForge request, 10 Dec 2026)
- **`auto_send = 1` on a new reply approval:** Titan Desk sends it at once through its normal send path, inside the 24-hour window only. It is recorded as Sent by AI (FlowForge bot) and shown in the chat as "AI assistant · auto-sent".
- **When it stays Pending** (with a "Not auto-sent: …" reason on the card):
  - the draft is flagged as mentioning a price;
  - the lead is escalated;
  - it is outside the 24-hour window;
  - auto-send is off, or limited to test leads;
  - supervised mode is on: **supervised mode wins** (owner).
- **Settings:** "Auto-send AI replies" (off at first) and "Test leads only" (on at first). Titan Desk Admins only (owner).
- **`supersedes_pending = 1`:** the lead's older pending AI drafts get a new status, **Superseded** ("Replaced by a newer reply"), kept apart from Rejected (owner). Approvals › Superseded lists them.

## 3. Chat screen as the prototype
The owner noted that the app's chat screen deviates a little from the prototype. Align the Inbox chat screen with the prototype's Inbox.
