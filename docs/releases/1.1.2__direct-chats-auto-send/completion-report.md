# Titan Desk 1.1.2: completion report

Date: 10 Dec 2026. Branch `release/1.1.2` (5 commits, 47 files). PR #12 into `main` is waiting for the owner's review. Production was not touched; every test ran on the staging site `titan-staging.localhost`.

## Scope and status

| Item | Status |
|---|---|
| 1. Direct chats: WhatsApp from numbers with no lead in CRM | Built, reviewed, tested |
| 2. Auto-send and superseded drafts (FlowForge request) | Built, reviewed, tested |
| 3. Inbox chat screen aligned with the approved prototype | Built, reviewed, tested |
| Prototype: Direct chats, auto-send, superseded drafts, Direct tab | Approved by the owner, published |

## What was built

**1. Direct chats**
- **Where they show:** chats from numbers with no lead appear in the Inbox's own **Direct** tab, with a count and newest first. They don't show in All. Every sales user sees them; test numbers are shown to admins only.
- **What a salesperson can do:** FlowForge decides first. If it hasn't, a salesperson can:
  - **Create lead:** prefilled with the number and WhatsApp name; the chat moves onto the new lead.
  - **Link to existing lead:** the number is added to the lead's "Other WhatsApp numbers".
  - **Mark as spam:** the number's later messages stay hidden.
- **No reply box** until the chat is on a lead.
- **Spam numbers:** listed in Settings › Spam numbers. Managers and admins can Restore one.
- **Leads created elsewhere:** a lead created by FlowForge, CRM or the desk takes that number's earlier chats at once. A background sweep also picks up messages that arrived while the lead was being created.
- **Archived leads:** a customer of an archived lead who writes again shows in the Direct tab. Archived test leads keep their messages. Restoring a lead brings its chats back.
- **Server code:** new module `titan_desk/direct.py`, new doctype Titan Spam Number, new lead field `titan_other_numbers`, and CRM Lead Source "WhatsApp".

**2. Auto-send and superseded drafts**
- **What FlowForge sends:** `create_approval(..., auto_send, mentions_price, supersedes_pending)`.
- **Auto-send:** the reply goes out at once through the normal send path. It is recorded as sent by AI (the FlowForge bot) and shown in the chat as "AI assistant · auto-sent".
- **When it waits:** the reply stays in Approvals with a "Not auto-sent: <reason>" line when:
  - it mentions a price;
  - the lead is escalated;
  - it is outside the 24-hour window;
  - auto-send is off, or limited to test leads;
  - supervised mode is on (supervised mode always wins).
- **Who can auto-send:** only the FlowForge user. A waiting reply is never sent later on its own; a person approves it.
- **Settings:** "Auto-send AI replies" (off at first) and "Test leads only" (on at first). Titan Desk Admins only.
- **Superseded drafts:** `supersedes_pending` gives the lead's older pending AI drafts the new status **Superseded** ("Replaced by a newer reply"). They are listed under Approvals › Superseded and can't be approved.

**3. Chat screen as the prototype**
- Chat list: the Chats subtitle, the prototype's sizes and tabs.
- Thread: day separators, grouped bubbles with tails, blue sent ticks, a one-line header.
- Composer: a rounded input.
- Requirement sheet: the prototype's order (context, language, completeness, status, activity, then actions), with plain-text values and "Missing" in red.

## Reviews
Three independent reviews ran; every finding is fixed except those listed under "Not done".
1. **Whole change (16:15):** 2 high, 5 medium and 7 low findings. The high ones:
   - the 24-hour window was wrong after linking a second number;
   - anyone, not only FlowForge, could trigger auto-send.
2. **Fixes and the Direct tab (16:50):** nothing critical; 2 medium and 8 low findings:
   - a lead chat was replaced on reload while on the Direct tab;
   - a slow full lookup for the tab count.
3. **Second-review fixes and the archived-lead change (17:15):** 4 medium and 5 low findings:
   - media messages were re-linked to archived leads;
   - archived test leads;
   - chats moved only after a background job;
   - restore didn't bring chats back.

The fixes from the third review are tested but have not been reviewed again.

## Tests (final run 17:24 IST)
| Check | Result |
|---|---|
| Unit tests (all of `titan_desk`) | 294, all OK (26 Direct chats, 23 auto-send) |
| HTTP e2e: base / 1.1.0 / 1.1.1 / Direct chats / auto-send | 15/15, 47/47, 47/47, 15/15, 13/13 |
| Browser e2e: base / 1.1.0 / 1.1.1 / Direct tab | 27/27, 36/36, 23/23, 7/7 |
| Live check | 4/4 |
| Prototype checks | 31/31, 13/13, 10/10 |

Details are in [test-report.md](test-report.md).

## Owner decisions (10 Dec 2026)
Full list in [plan.md](plan.md) and [status.md](status.md).
- **Direct chats:**
  - a tab of their own;
  - FlowForge decides first, and the buttons are a fallback;
  - every sales user sees them;
  - spam numbers stay hidden, with restore in Settings;
  - no reply before a lead exists;
  - only a "Direct" chip;
  - customers of archived leads show in Direct.
- **Auto-send:**
  - supervised mode wins;
  - the card says why a reply wasn't auto-sent;
  - the settings are for admins only;
  - Superseded is a status of its own;
  - waiting replies are not sent later.
- **Archived leads in the Inbox:** none; they stay under Pipeline › Archived.

## Not done or open
Backlog items are in [../../upcoming/backlog.md](../../upcoming/backlog.md).
- **Backlog:**
  - run auto-send after FlowForge's insert commits;
  - faster Direct list queries;
  - live updates for new Direct chats and an open Direct chat;
  - the Postgres-only number key in SQL (the sites use MariaDB).
- **Choices made where the request was unclear,** all in [status.md](status.md); the owner can change them:
  - numbers match on all digits when both have a country code, otherwise on the last 10;
  - "City" is saved in the enquiry text;
  - only managers can create a lead for another owner;
  - a lead created later for a spam number doesn't lift the spam mark;
  - messages CRM links to a Contact or Deal are not Direct chats.
- **Staging data:** e2e leftovers ("E2E …" leads and chats) remain, as in earlier releases.

## Upgrade
Run `bench --site <site> migrate` on a staging copy first. Then follow "Upgrading to 1.1.2" in [../../ADMIN_GUIDE.md](../../ADMIN_GUIDE.md): set the FlowForge API user before switching auto-send on.
