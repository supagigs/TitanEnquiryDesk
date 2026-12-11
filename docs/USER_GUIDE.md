# Titan Enquiry Desk — user guide

Open **/titan-desk** on the site. A short tour runs on your first visit; restart it from **Get started** at the bottom of the sidebar.

## New in 1.1.3
- **Bell alerts for unattended work.** If a reply draft waits in Approvals for 30 minutes (set by your manager), the lead's owner gets a bell alert "Reply waiting for approval: <lead> (<purpose>)"; click it to open the draft. If a customer's WhatsApp message has had no reply (WhatsApp or email) for 30 minutes, you get "Customer waiting for a reply: <lead>, <minutes> min". Messages marked as needing no reply don't count. Each draft or message alerts once; a new message from the customer starts a new one. If it is still waiting later, the managers may get an alert too. Alerts come only in business hours; anything that waited overnight alerts at the start of the next working day. They never change the lead.
- **Holidays.** Settings › Holidays shows the weekly offs and public holidays for the year; no follow-ups, reminders or alerts go out on those days. Titan Desk Admins change them there.

## Sidebar
- Top menu (company name): **Apps ›** lists the other apps on the site you can open, then Toggle theme and Log out.
- Sections (1.1.0): **Today**, **Calendar** · **Sell:** Inbox, Pipeline, Approvals · **Automate:** FlowForge (managers), WhatsApp, Knowledge · **Run:** Settings.
- Bottom: **Open in CRM**, **Get started** (setup steps and the tour) and **Collapse** (icons only; hover for names).
- While supervised mode is on, a yellow banner on every page says until when automated WhatsApp messages wait in Approvals.

## Today
- **Needs a person**: enquiries the desk escalated (price, delivery date, drawing, complaint, hot lead). Open the chat to answer.
- **Being followed up**: leads still on automatic follow-up, how much of the requirement is captured and what is missing.
- Goals, sources and product lines for the week, and a 7-day chart of hot leads called, requirements fully captured and follow-ups answered each day.
- When FlowForge runs the automation, a note at the top says so.
- **Escalations this week** (1.1.0): escalations by reason, the median and worst time to the first reply by a person, and the share answered within the response target (Settings). Managers see the team; salespeople see their own leads.

## Inbox
- Filter chats: *Needs human*, *Following up*, *All*, and by **Hot / Warm / Cold**. Search by name, company or number.
- The requirement panel shows the original **enquiry message** and **source reference** (for example the IndiaMART ID) when FlowForge provides them.
- In simulated mode, messages you send are marked **Simulated, not sent**.
- Photos and files the customer sends show in the chat (photos as thumbnails: click to open). Messages FlowForge marked as needing no reply are greyed with the reason; **Un-ignore** brings them back.
- The enquiry, requirement details and AI summary show in **English**; **View original** shows the customer's own words. If no English is stored yet, the original shows with a note.
- The AI summary and the escalation reason are at the top of the requirement sheet, and the **Activity** list shows every change of AI status, temperature, escalation reason, product line and stage, with who did it (a person or the automation) and the old and new value.
- WhatsApp needs the country code. When it is missing the desk adds the code of the lead's country (the lead's Country field, its organization's address, or the site default, India). If the number is unclear or does not fit that country, the desk asks you to fix the number or the Country first.
- Reply on **WhatsApp** or **Email**. **AI keeps handling this lead** under the message box decides what happens after your reply: ticked, the AI carries on (and an escalation ends); unticked, the AI goes on hold. It is ticked by default, and unticked when the lead is escalated.
- WhatsApp rule: within 24 hours of the customer's last message you can write freely; after that choose an approved template.
- The chat header has one main button that follows the lead's state: **Mark handled** (escalated: ends the escalation and hands the lead back to the AI), **Resume AI** (on hold) or **Pause AI** (AI active). The **⋯** menu has **Take over** and, for managers, **Archive** / **Restore**. An archived lead's chat can still be opened: you can reply, take over or book a call, but the AI stays off until a manager restores it.
- A reply waiting for approval shows above the message box, as on the Approvals page.
- **Requirement sheet**: choose the product line and fill the details as you learn them; the percentage updates automatically.

## Pipeline
Drag a card to another stage (or use the stage menu); stages only change when sales move them. Cards show the requirement %, Hot/Warm/Cold, AI status, escalation reason, the customer's last message and the next follow-up. Filter by temperature, AI status, escalated, owner and product line. The card's **⋯** menu has **Resume AI** and, for managers, **Archive**; **Archived** lists archived leads with **Restore**. Changes go to Zoho (simulated until FlowForge provides live sync).

## Calendar
Drag a lead from **Calls to schedule** onto a time. A 30-minute call is booked, you are assigned, and follow-ups pause.

## Approvals
While supervised mode is on (5 weeks by default; the end date shows in the banner), every automated WhatsApp message and every draft from FlowForge waits here; messages you send yourself from the desk go out directly.
- One card per customer message, with the latest messages, and up to three options (**Short**, **Standard**, **Detailed**). Pick one, edit it if needed, then **Approve & send**; only that one is sent. **Reject** closes all options and asks for a reason; it never changes the lead.
- **Contains a price** marks drafts with a price: check the figures.
- A card marked **WhatsApp Notification** is a message from the WhatsApp app's notification rules: it is sent exactly as set up (no editing), or rejected.
- More than 24 hours after the customer's last message, WhatsApp only allows an approved template: the card shows which template will be sent and a preview filled from the lead. If no approved template is set for that purpose, the card says so and nothing can be sent until a manager sets one on the WhatsApp page.
- Filters: All, Outside 24 h. Managers can tick several cards and reject them together.
- A reply that failed to send is under **Failed**: **Try again**, or **Dismiss** it with a reason.

## Settings
- Set your own follow-up intervals (hours, comma separated), maximum follow-ups and quiet hours. When FlowForge runs the automation it uses these too ("Used by FlowForge").
- Managers: the **Escalations** card (response target and **Managers to notify**: only Titan Sales Managers; if none are chosen, every Titan Sales Manager is notified), company website and email (used in templates), and how often knowledge entries are reviewed.

## WhatsApp
The templates approved by Meta and what each is **used for** (Welcome, Follow-up, Quote reminder, Late reply; one template per purpose). Managers map each placeholder ({{1}}, {{2}} …) to a lead field or a company detail and see a live preview. A template Meta has not approved yet can be assigned but is not sent.

## FlowForge (managers)
A read-only list of the FlowForge workflows on the site: trigger, on/off, last run and result, runs and success rate over 7 days, and failures (each opens the run in FlowForge), with **Open FlowForge**. If FlowForge is not installed, the page says so.

## Knowledge
- **Catalogue:** search Titan's products from ERPNext; open one to see its specifications, current prices (marked Internal: never sent to customers without approval), stock available per warehouse and the notes, FAQs and documents linked to it.
- **FAQs, Product notes, Documents, Policies:** approved answers and reference material the automation may use. Entries marked Internal only are for staff.
- Sales Managers add and change entries with **Add entry** or **Add note for this item**; everyone else can read them.
- Every tab is a list with its own scroll and a detail panel beside it (below it on a phone), so the details stay in view. When the catalogue is empty, the page says why (ERPNext missing, no Item Groups chosen, no enabled sales items in the chosen groups, or no match).
- Items show their **Titan catalogue** fields (grade and equivalents, size range, supply condition, testing and documents, product line), filled on the Item in ERPNext.
- Entries have keywords, an owner, a source and a last-reviewed date. Entries not reviewed for 90 days (Settings) are marked **Review due** and their owner gets a notification; **Mark reviewed** clears it.

## Test leads (Titan Desk Admins only)
Leads from the test phone numbers in Settings, or ticked **Test** by an admin, are test leads. Only Titan Desk Admins see and work on them; they show a **Test** chip, are left out of every count and report, and are never sent to Zoho. In the chat's **⋯** menu an admin can **Reset** a test lead (clear messages, requirement and status) or **Delete** it with all its records. Real leads are archived, not deleted.

## New in 1.1.2
- **Direct chats:** WhatsApp messages from a number that isn't on any lead appear in the Inbox's **Direct** tab, which shows a count and lists the newest first. FlowForge decides first whether the number becomes a lead or spam. If it hasn't, you can:
  - **Create lead:** prefilled with the number and WhatsApp name; the chat moves onto the new lead.
  - **Link to existing lead:** for a customer writing from another number. Later messages from that number go to the lead too. Replies still go to the lead's own mobile number.
  - **Mark as spam:** that number's messages stay out of the Inbox. Managers can restore it in **Settings › Spam numbers**.

  You can't reply to a Direct chat until it is on a lead. A customer of an archived lead who writes again also shows here: restore the lead (Pipeline › Archived) to put the chat back on it.
- **Auto-sent replies:** when an admin switches on auto-send, simple AI replies from FlowForge (asking for details, acknowledgements, holding replies) go out without approval. They show in the chat as "AI assistant · auto-sent". A reply that couldn't go automatically waits in Approvals with "Not auto-sent: …" and the reason, and you approve it as usual. Supervised mode always wins.
- **Superseded drafts:** when FlowForge writes a newer reply for a lead, its older waiting drafts move to **Approvals › Superseded**. They were never sent and need nothing from you.
- **Chat screen:** it now matches the approved design: day separators, grouped bubbles, sent ticks, and the requirement sheet in the prototype's order.

## New in 1.1.1
- **Escalate:** the chat's ⋯ menu › Escalate… with a reason and a short note. Works like an escalation from a keyword rule (the AI goes on hold, the salesperson is assigned and notified). FlowForge can escalate the same way. If nobody replies within the response target, the escalation managers get a notification.
- **Quotes:** tick **This is a quote** (and type a reference if you like) when you send a reply or approve one; or ⋯ › **Mark quote sent…** with the date and time for a quote sent elsewhere. The chat shows "Quote sent", and "no reply" until the customer writes again. Today lists **Quotes waiting for a reply**; the Pipeline has a "Quote sent, no reply" filter.
- **Dispatch and documents:** set the dispatch date in the requirement sheet. **Email MTC / Email LR / Email invoice** in the chat emails the file to the customer as a private attachment (documents go by email only, and only a person sends them) and marks it sent. If the lead has no email, **Ask for email on WhatsApp** asks the customer for it. When the email goes, a WhatsApp message tells the customer, and reminders follow after 1, 2 and 4 business days, within business hours, until someone presses **Customer confirmed receipt**. MTC and invoice are due on the dispatch date, LR one business day later; overdue documents are highlighted and listed on Today (**Documents owed**) and in the Pipeline filter.
- **Email opened:** when the customer opens the email with the MTC, LR or invoice, the Documents list in the requirement sheet shows "Email opened HH:MM". This doesn't confirm receipt: some mail apps open emails on their own, and many block the image that reports the open. The WhatsApp reminders keep going until the customer confirms, so press **Customer confirmed receipt** when they do.
- **Reminder waiting:** if a document's WhatsApp reminder is due but can't be sent (for example more than 24 hours since the customer's last message and no approved "Document sent" template, or the send failed), the document shows **Reminder waiting** with the reason on Today (**Documents owed**), in the Pipeline (**Documents overdue** filter) and as a tag in the chat. Once the cause is fixed the reminder goes at the next hourly check and the tag disappears; it also goes when the document is marked received or sent again.
- **Repeat buyer:** a tag in the chat header when the same number or company has bought before. Set or clear it from the ⋯ menu.
- **Send later:** on an approval, **Approve & send later** with a time or a delay. The reply waits as **Scheduled** (Approvals › Scheduled, and in the chat) with **Send now** and **Cancel** (back to Pending). A free-text WhatsApp reply can't wait past the 24-hour window: it is brought forward to 10 minutes before the window closes, and a warning says so.
