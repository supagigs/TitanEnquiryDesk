# 1.1.1 test report

All runs on the isolated staging site `titan-staging.localhost` (bench `/home/claude/staging-bench`), WhatsApp and Zoho in Simulated mode, supervised mode on. Production was not touched. Staging was backed up before each migrate.

## Results

Final run, 8 Dec 2026, about 19:30 IST, after the owner's answers D1–D7 and E1–E3:

| Check | Result |
|---|---|
| Unit tests (`bench --site titan-staging.localhost run-tests --app titan_desk`) | 246 tests, all OK |
| Frontend build (`yarn build`) | builds |
| HTTP e2e: `http_test.py` / `http_v110_test.py` / `http_v111_test.py` | 15/15, 47/47, 47/47 |
| Browser e2e: `ui_test.py` / `ui_v110_test.py` / `ui_v111_test.py` | 27/27, 36/36, 23/23 |
| Live check: `live_test.py` | 4/4 |

Earlier runs had a few checks that failed once and passed on every rerun (a server reload, an empty server response, leftover data); none failed in this final run.

Staging fixture (owner D7): the 1.1.1 scripts add the dummy outgoing email account "Titan E2E Outbox" (SMTP host `smtp.invalid`, so nothing leaves the machine) when they start and remove it when they finish. It was confirmed gone after this run.

## Reviews

1. **Independent review of the build (8 Dec, 17:25):** 13 findings, all fixed with tests:
   - a time sent with a time zone crashed the calls;
   - a FlowForge-approved scheduled reply counted as a person's;
   - the Today cards and filters missed leads beyond a few hundred;
   - FlowForge's requested send time wasn't shown;
   - a held document was marked sent when only a template went out;
   - retention could delete scheduled replies;
   - business days outside the Holiday List;
   - the slow repeat-buyer upgrade and number matching;
   - public copies;
   - menu accessibility;
   - the time used by "Mark quote sent".

   Two owner answers came from it: archived leads aren't escalated; managers are notified only for escalations after go-live.
2. **Verification of those fixes (17:45):** 1 high, 1 medium and 3 low findings:
   - a held message's release could make a private file public;
   - an archived lead could be escalated by the Hot rule;
   - bad delay values crashed the call;
   - "Send now" counted emails and WhatsApp differently;
   - the repeat-buyer mark was copied with a lead.

   All fixed. The public-copy path was removed entirely when the owner decided documents go by email only.
3. **Fast review of the email-only documents change (18:20):** no blockers. Five low findings, all fixed with tests:
   - only a person marks a document received;
   - every held document message is guarded;
   - a late acknowledgement counts as reminder 0 and the timing restarts from it;
   - test leads get reminders too;
   - FlowForge can't send documents (owner).
