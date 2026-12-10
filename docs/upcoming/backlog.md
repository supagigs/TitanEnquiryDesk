# Backlog

Items not assigned to a release. Each needs an owner decision and an estimate before it moves into a version file.

| Item | What | Origin | Notes |
|---|---|---|---|
| Enquiries (CRM) | A sidebar entry for enquiries in Frappe CRM, under Sell | Concept prototype sidebar; owner moved it to the backlog on 7 Dec 2026 | Not in the current application. Today the sidebar's "Open in CRM" link (bottom) opens Frappe CRM. Decide whether this becomes its own desk page (a list of CRM enquiries with desk filters) or stays a link |
| Private outgoing media | Files Titan sends to customers on WhatsApp are stored privately and uploaded to Meta's media API instead of being fetched from a public link | 1.1.0 security re-check; owner kept them public for now on 8 Dec 2026 (status.md question 28) | Needs a change to how the WhatsApp app sends media; incoming media is already private from 1.1.0 |
| Attach from the Inbox | A paperclip in the Titan Desk Inbox composer to send a photo or file: WhatsApp (image or document with a caption, within the 24-hour window, following supervised mode) and email attachments | Owner asked on 8 Dec 2026; put in the backlog | About 5 h effort. Until then, files are sent from Frappe CRM's own WhatsApp panel. Received photos and files already show in the desk chat (1.1.0, G3) |
| Auto-send after commit | Run FlowForge's auto-send in a job queued after the approval's insert commits (re-checking it is still Pending), instead of inside FlowForge's insert | 1.1.2 review (10 Dec 2026) | Today a send that succeeds is never undone, but the Meta call holds the insert open and a later failure in the same request could lead FlowForge to retry |
| Faster Direct chats list | Store an indexed number key on CRM Lead and WhatsApp Message, filter spam and on-lead numbers in SQL, and batch the WhatsApp profile names | 1.1.2 review | Matters once there are many unlinked messages; the tab count already uses a light call |
| Live Direct chats | Push new Direct chats and new messages in an open Direct chat to the Inbox as they arrive | 1.1.2 review | Today they show on the next list load (CRM only sends realtime events for messages on a lead) |
| Postgres number keys | Use the global flag in the SQL that strips non-digits from numbers | 1.1.2 review | Only for a Postgres site; Titan's sites use MariaDB |
