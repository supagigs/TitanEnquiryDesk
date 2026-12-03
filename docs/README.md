# Titan Enquiry Desk docs

Rules: the docs-keeper skill is the single source. Summary: one folder per release under `releases/<version>__<topic>/`, planned work under `upcoming/`, fixed file names, no other top-level folders.

## Releases

| Version | Topic | Status | Where |
|---|---|---|---|
| 1.0.1 | Inbox live updates (no refresh needed for new WhatsApp messages) | not released (owner review, PR #4) | [releases/1.0.1__inbox-live-updates/](releases/1.0.1__inbox-live-updates/) |
| 1.0.0 | Code fixes, FlowForge settings layer, side panel | merged 3 Dec 2026 (PR #3), not deployed | [releases/1.0.0__flowforge-settings-layer/](releases/1.0.0__flowforge-settings-layer/) |
| 1.0.0rc1 | First build (sections 1–10) + WhatsApp fix (PR #2) | merged to `main`; not released | Files still at `docs/` top level (see below) |

## Upcoming

| Version | Topic | File |
|---|---|---|
| — | — | — |

## Guides (stay at these paths)
[USER_GUIDE.md](USER_GUIDE.md) · [ADMIN_GUIDE.md](ADMIN_GUIDE.md)

## Not yet in the standard layout
`PLAN.md`, `AUDIT.md`, `SECTION_01_02_REPORT.md`, `TEST_REPORT.md`, `RELEASE_NOTES.md`, `FLOWFORGE_CONTRACT.md` and `screenshots/` belong in a 1.0.0rc1 release folder. Moving them waits for owner approval.
