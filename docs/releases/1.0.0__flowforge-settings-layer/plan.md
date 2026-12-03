# Titan Desk 1.0.0: code fixes, FlowForge settings layer and side panel

Status: **built in PR (release/1.0.0)** · Base: `main` at bfb1953 (1.0.0rc1 + PR #2 WhatsApp fix)
Source: "Titan Desk app: bugs, fixes and improvements" (@Yash, 3 Dec 2026, updated version) + side panel request (3 Dec)
Also known as: "Titan Desk app bugs, fixes and improvements", "Titan side panel".
Who builds: Claude, through pull requests to `supagigs/TitanEnquiryDesk`; Renocrew reviews, merges and deploys.

## 1. Scope

FlowForge runs lead automation. The Titan Desk app becomes the **settings and data layer**: fields, spec templates, product knowledge, approvals and settings that FlowForge reads and writes. This release covers **app code only**. Setup on the site (WhatsApp account, Email Account, settings values) is not included.

Out of scope, by decision:
- **B5** Live Zoho import: the 6-month backfill is left to FlowForge (F7). (D4)
- **I8** Spec template review: Titan edits the templates on the site; no code work.
- **I9** Zoho write-back: FlowForge does it.

## 2. Decisions (answered 3 Dec)

| # | Question | Answer |
|---|---|---|
| D1 | Where HOT/WARM/COLD is stored | Reuse CRM **Lead temperature** |
| D2 | Keyword escalation rules | **Keep as a safety net**, active even when FlowForge runs automation |
| D3 | Who changes the code | Claude, via PRs |
| D4 | 6-month Zoho backfill | **Wait for FlowForge (F7)** |
| Q5 | Sources that start with AI status Active (B1) | A **setting** (multi-select of lead sources), with **IndiaMART** selected by default |
| Q6 | Escalation fallback (B3) | Rule assignee → lead owner → **default user set in Titan Desk Settings** |
| Q7 | Enquiry message and source reference (B4) | App adds the **fields, shows them and exposes them in the API**; FlowForge fills them at intake |
| Q8 | Zoho write-back (I9) | Dropped; FlowForge does it |
| Q9 | Zoho owner mapping (I4) | **App stores the table** (with fallback user) and exposes it; **FlowForge applies** it |
| Q10 | Spec template review (I8) | Titan edits on the site; no code |
| Q11 | Apps submenu | **Apps installed on the site**, with their logos, only those the user can open |
| Q12 | Sidebar footer | **Timely style**: Open in CRM · Settings · Get started x/y · Collapse; the tour moves inside Get started; Settings and "Leads in CRM" leave the main list |
| Q13 | Other side panel fixes | None; layout change only |
| Q14 | Version | **1.0.0** |
| Q15 | Estimate unit | Hours |
| Q16 | Supervised mode end (I3) | Start date + weeks; **end date calculated, shown read-only** |
| Q17 | Channels on approve (I2) | **WhatsApp and email**, per the approval's channel |
| Q18 | Daily actuals (I10) | **Today page**, 7-day per-day chart under the weekly goals |

## 3. Work breakdown and estimates

Hours include unit tests for each item. One developer.

### 3.1 Bugs

| WBS | ID | Task | Hours |
|---|---|---|---|
| 1.1 | B1 | Remove "next follow-up = now" on CRM Lead insert; schedule the first follow-up only after the first outbound message, at the first interval. New setting **Automation sources** (multi-select of CRM Lead Source, IndiaMART by default): AI status Active only for those sources, Paused for others. Patch: clear next follow-up on existing leads with no outbound message | 5 |
| 1.2 | B2 | No app write needed (D1): FlowForge writes Lead temperature; the existing on-update hook fires the Hot lead rule. Add a test that a change to Hot escalates; document the field in the FlowForge contract | 1 |
| 1.3 | B3 | New setting **Default escalation user**. Assign action uses rule assignee → lead owner → default user; skip with a log entry if none. Tests | 3 |
| 1.4 | B4 | New CRM Lead fields **Enquiry message** (Small Text) and **Source reference ID** (Data). Show them in the Inbox requirement panel; add to the contract and to the lead read API. Tests | 4 |
| | | **Subtotal** | **13** |

### 3.2 Improvements

| WBS | ID | Task | Priority | Hours |
|---|---|---|---|---|
| 2.1 | I1 | Setting **Automation engine** (FlowForge / Desk). When FlowForge: app follow-up scheduler, Zoho auto-pull and insert-time scheduling are off; keyword escalation stays on (D2). Notice on Today and Settings. Tests | Must | 6 |
| 2.2 | I2 | Approval queue for FlowForge: whitelisted `create_approval` (idempotent on a new **FlowForge run ID** field); on approve send by WhatsApp or email per channel; failures recorded with the PR #2 error logging. Tests | Must | 5 |
| 2.3 | I3 | Settings as single source: read-only **Supervised end date** (start + weeks); cadence defaults 4, 24, 72, 168 h, max 4; whitelisted read-only `get_automation_settings` returning business hours, cadence, supervised mode and end date, sources, default user, owner map. Tests | Must | 3 |
| 2.4 | I4 | Child table **Zoho owner → Frappe user** plus **fallback user** in Titan Desk Settings; included in `get_automation_settings`. Tests | Must | 3 |
| 2.5 | I5 | Phone normalisation on CRM Lead save: digits only, `0XXXXXXXXXX` and 10-digit numbers become `+91XXXXXXXXXX`, numbers with a country code keep it; patch existing leads (old value logged). Tests for `09588625216`, `9764692533`, `+91 98…` | Must | 4 |
| 2.6 | I6 | With Lead temperature reused: Hot / Warm / Cold filter in the Inbox and Pipeline, and as a standard filter on CRM Lead | Should | 2 |
| 2.7 | I7 | DocType **Titan Product Knowledge** (question, approved answer, product line, active); list in the desk Settings area for sales to maintain; read API for FlowForge. Tests. *Superseded by the knowledge base in section 7* | Should | 6 |
| 2.8 | I10 | Today page: 7-day per-day actuals for hot leads called, specs fully captured, follow-ups answered, under the weekly goals. Tests | Could | 5 |
| | | **Subtotal** | | **34** |

### 3.3 Side panel (Timely style, sections unchanged)

| WBS | Task | Hours |
|---|---|---|
| 3.1 | Top menu: **Apps ›** opens a submenu of the apps installed on the site (name, logo, route; only apps the user can open; current app highlighted); then Toggle theme and Log out. Hover, click and keyboard | 4 |
| 3.2 | Footer: **Open in CRM**, **Settings**, **Get started x/y**, **Collapse**. "Take the tour" moves into the Get started panel; Settings and "Leads in CRM" removed from the main list. Collapsed mode shows icons with tooltips | 2 |
| 3.3 | Browser tests and screenshots (desktop, mobile, collapsed, dark) | 2 |
| | **Subtotal** | **8** |

### 3.4 Release

| WBS | Task | Hours |
|---|---|---|
| 4.1 | Full regression (unit, HTTP, browser) on the local staging bench; update FlowForge contract, admin guide and user guide; version 1.0.0; CHANGELOG; release folder; PR | 6 |

## 4. Total

| Part | Hours |
|---|---|
| Bugs | 13 |
| Improvements | 34 |
| Side panel | 8 |
| Release | 6 |
| **Total** | **61** |
| With 15% contingency | **70** |

By priority: Must (bugs, I1–I5, side panel, release) 48 h · Should (I6, I7) 8 h · Could (I10) 5 h.

## 5. Order and pull requests

| PR | Contents | Hours |
|---|---|---|
| 1 | I1 automation engine + B1 + B3 (stops double automation first) | 14 |
| 2 | B2, B4, I3, I4, I5 (data and settings for FlowForge) | 15 |
| 3 | I2 approval queue | 5 |
| 4 | Side panel | 8 |
| 5 | I6, I7, I10 | 13 |
| 6 | Release 1.0.0 | 6 |

## 6. Testing and limits

- All tests run on the local staging bench in Claude's workspace with synthetic data; the live site is never changed.
- This workspace cannot reach Meta or Zoho, so live WhatsApp sending and FlowForge's use of the new APIs must be retested by Renocrew after each deploy.
- Each PR lists the tests run and their observed results.

## 7. Added on 3 Dec 2026 (owner requests, same PR)

Decisions (asked one by one): lead country from a new Country field → Organization address → Default country setting (India), contacts from their address; ERPNext on the same site; knowledge base links Items, attributes, prices and stock; prices internal (drafts only, sent through Approvals); entry types FAQ, Product note, Document, Policy; only chosen Item Groups; managers only, live on save; delivered in 1.0.0.

| WBS | Task | Hours |
|---|---|---|
| 5.1 | Country-aware phone numbers (Lead Country field, Default country setting, contact address, phonenumbers library), patches and send guard. Tests | 4 |
| 5.2 | Titan Knowledge Entry (replaces Titan Product Knowledge, never released), Item Group setting, ERPNext catalogue, specs, prices, stock APIs, FlowForge API, permissions. Tests | 8 |
| 5.3 | Knowledge page (catalogue, item detail, entry lists, editor with item picker and upload), tour step. Browser tests and screenshots | 6 |
| 5.4 | ERPNext 16 on the staging bench, review, docs | 3 |
| | **Subtotal** | **21** |
