# 1.1.1 test report

All runs on the isolated staging site `titan-staging.localhost` (bench `/home/claude/staging-bench`), WhatsApp and Zoho in Simulated mode, supervised mode on. Production was not touched. Staging was backed up before each migrate.

## Results

Final run, 8 Dec 2026, about 18:40 IST:

| Check | Result |
|---|---|
| Unit tests (`bench --site titan-staging.localhost run-tests --app titan_desk`) | 237 tests, all OK |
| Frontend build (`yarn build`) | builds |
| HTTP e2e: `http_test.py` / `http_v110_test.py` / `http_v111_test.py` | 15/15, 47/47, 39/39 |
| Browser e2e: `ui_test.py` / `ui_v110_test.py` / `ui_v111_test.py` | 27/27, 36/36, 19/19 |
| Live check: `live_test.py` | 4/4 |

Flaky on a first run, passed on every rerun:
- `http_v111_test` failed 5 checks straight after a server reload from a code edit.
- `ui_test` failed one console-error check (an empty server response).
- `ui_v110_test` failed one card check when old data was left over.

Staging fixture: an outgoing Email Account "Titan E2E Outbox" (SMTP host `smtp.invalid`, so nothing leaves the machine) was added so the document emails can be tested.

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
