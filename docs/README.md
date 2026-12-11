# Titan Enquiry Desk docs

Rules: the docs-keeper skill is the single source. Summary: one folder per release under `releases/<version>__<topic>/` with a README (status line and file table) and fixed file names (`plan.md`, `contract.md`, `test-report.md`, `research/<topic>/report.md`…); planned work under `upcoming/`; no other top-level folders; tracked guides stay where they are. The UI prototype lives in the repo's `prototype/` folder.

## Releases

| Version | Topic | Status | Where |
|---|---|---|---|
| 1.1.3 | Bell alerts for unattended work: reply drafts waiting in Approvals, customers waiting for a reply (aka "bell alert for replies waiting in Approvals"); working days and holidays from ERPNext | not released (PR awaiting owner review) | [releases/1.1.3__unattended-alerts/](releases/1.1.3__unattended-alerts/) |
| 1.1.2 | Direct chats (WhatsApp from numbers with no lead), auto-send and superseded drafts (FlowForge request), chat screen as the prototype | merged to main 10 Dec 2026 (PR #12); deployment not confirmed | [releases/1.1.2__direct-chats-auto-send/](releases/1.1.2__direct-chats-auto-send/) |
| 1.1.1 | Titan Desk additions for the AI sales assistant workflow (aka "Titan Desk additions: requirements"): escalate from automation, quote sent tracking, dispatch and documents, repeat buyer, send at a set time | merged to main 8 Dec 2026 (PR #11); deployment not confirmed | [releases/1.1.1__titan-desk-additions/](releases/1.1.1__titan-desk-additions/) |
| 1.1.0 | Developer report fixes and improvements (aka "Titan Desk developer report"); FlowForge requirements | merged to main 8 Dec 2026 (PR #10); not yet deployed | [releases/1.1.0__developer-report-fixes/](releases/1.1.0__developer-report-fixes/) |
| 1.0.1 | Inbox live updates (no refresh needed for new WhatsApp messages) | released, live (PR #4) | [releases/1.0.1__inbox-live-updates/](releases/1.0.1__inbox-live-updates/) |
| 1.0.0 | Code fixes, FlowForge settings layer, side panel, knowledge base; FlowForge contract; screenshots | released, live (PR #3) | [releases/1.0.0__flowforge-settings-layer/](releases/1.0.0__flowforge-settings-layer/) |
| 1.0.0rc1 | First build (sections 1–10) + WhatsApp fix (PRs #1, #2) | merged; superseded by 1.0.0 | [releases/1.0.0rc1__first-build/](releases/1.0.0rc1__first-build/) |

## Upcoming
[upcoming/README.md](upcoming/README.md) · backlog: [upcoming/backlog.md](upcoming/backlog.md)

## Guides (stay at these paths)
[USER_GUIDE.md](USER_GUIDE.md) · [ADMIN_GUIDE.md](ADMIN_GUIDE.md) · [../CHANGELOG.md](../CHANGELOG.md) · [../README.md](../README.md)

## Where things moved (7 Dec 2026)
| Old path | New path |
|---|---|
| `docs/PLAN.md` | `releases/1.0.0rc1__first-build/plan.md` |
| `docs/AUDIT.md` | `releases/1.0.0rc1__first-build/research/discovery-audit/report.md` |
| `docs/SECTION_01_02_REPORT.md` | `releases/1.0.0rc1__first-build/completion-report-sections-01-02.md` |
| `docs/TEST_REPORT.md` | `releases/1.0.0rc1__first-build/test-report.md` |
| `docs/RELEASE_NOTES.md` | `releases/1.0.0rc1__first-build/release-report.md` |
| `docs/FLOWFORGE_CONTRACT.md` | `releases/1.0.0__flowforge-settings-layer/contract.md` |
| `docs/screenshots/` | `releases/1.0.0__flowforge-settings-layer/screenshots/` |
| `docs/upcoming/1.1.0.md` | `releases/1.1.0__developer-report-fixes/plan.md` |
| `docs/upcoming/1.1.0-flowforge-spec.md` | `releases/1.1.0__developer-report-fixes/contract.md` |
