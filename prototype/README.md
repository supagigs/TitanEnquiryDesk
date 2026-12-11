# Titan Enquiry Desk prototype (throwaway UI, not production code)

Static HTML prototype used to agree screens before building them. Open `index.html` in a browser (no server needed); `flowforge.html` is the FlowForge builder mock, `logo.png` the Titan logo.

- **Current state:** 1.1.0 proposal (7 Dec 2026), plus the **Direct chats** and **auto-send / superseded drafts** proposals (10 Dec 2026), and (11 Dec 2026) everything the app has from **1.1.1** (Escalate…, quotes, repeat buyer, dispatch and documents, Approve & send later / Scheduled) and **1.1.3** (bell with Titan Desk's alerts, holidays, unattended-alert settings); each is listed with its version under "How this maps to the build". The notes at the bottom of each page ("How this maps to the build") map every change to an item in [../docs/releases/1.1.0__developer-report-fixes/plan.md](../docs/releases/1.1.0__developer-report-fixes/plan.md).
- **Published copy:** the Titan Enquiry Desk artifact on claude.ai (version 1796978895-adb0). This folder is the source; republish from here after changes.
- **Sample data** (customers, numbers, messages) is invented.
- The page runs as a sales user; tick "view as Titan Desk Admin" in Settings → Test leads to see test leads.
- `check_prototype.py`: Playwright checks of the 1.1.0 screens (`python3 prototype/check_prototype.py`).
