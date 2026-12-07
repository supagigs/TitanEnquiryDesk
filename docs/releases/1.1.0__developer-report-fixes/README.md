# Titan Desk 1.1.0: developer report fixes and improvements (with FlowForge workflows per contract.md)

Status: not released (owner review). Plan and prototype approved 7 Dec 2026; built on branch `release/1.1.0`, all 35 items, with 29 open questions for the owner (see status.md).
Also known as: "Titan Desk developer report", "Titan Desk — Issues, Probable Causes and Recommendations", "1.1.0 plan".

| File | What |
|---|---|
| [plan.md](plan.md) | Every report item: code findings, owner decisions, design, defect vs change request and hours (34 h defects, 127 h change requests); new business rules (BR1–BR22), technical specification, WBS in six phases, and wall-clock estimate (about 18 h of build with parallel agents) |
| [contract.md](contract.md) | FlowForge requirements: business requirements (GR1–GR10, FR1–FR9), escalation reasons, acceptance criteria and dependencies. What the automations must achieve, not how to build them |
| [status.md](status.md) | Build log and the open questions for the owner (logged instead of assumed, with what was built meanwhile) |
| [test-report.md](test-report.md) | Tests run on the staging site: unit, HTTP and browser checks, independent review findings and their fixes |
| [research/developer-report/report.md](research/developer-report/report.md) | The source report as received (07-Dec-2026, second version) |

**Review copy:** a read-only page with these three documents as tabs, published as the "Titan Desk 1.1.0 review" artifact on claude.ai. It's generated from this folder by `scripts/build_review_page.py`; rebuild and republish it after every change here. The files in this folder stay the source.

UI prototype for this release: [prototype/](../../../prototype/) in the repo root (index.html; open in a browser), also published as the Titan Enquiry Desk artifact. Unassigned ideas from the review are in [../../upcoming/backlog.md](../../upcoming/backlog.md).
