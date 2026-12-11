# 1.1.3 status

## 11 Dec 2026
- 13:18: the owner asked for an urgent release of bell alerts for unattended work.
- 13:25: owner answers Q1 (what counts as answered) and Q2 (messages marked as needing no reply). Branch `release/1.1.3` was cut from main (1.1.2, PR #12); the build started.

- 13:35: the alerts were built (16 tests). Owner: **D1**, start fresh at go-live (items already waiting never alert); **D2**, skip holidays in the Holiday List.
- 13:45: independent review of the alerts: 1 high and 6 medium findings. Fixed:
  - **High:** every check cleared the site cache; the last-run time is now kept in Redis.
  - a held reply released later now counts as an answer;
  - a pending draft only stops the "customer waiting" alert when the draft alert itself can fire;
  - only real emails count, not automated ones;
  - WhatsApp reactions are ignored;
  - an index on Titan Desk Event (lead, event);
  - an alert with nobody to send to isn't recorded, so it fires once a default escalation user is set;
  - closed stages come from `leads.closed_stages()`;
  - test isolation.
- 13:43: the owner asked for **working days and holidays** in Settings, synced with ERPNext, and sent a design (a "Holidays, 2026–27" card).
  - ERPNext's Holiday List is the single source, per **calendar** year, with no import. Admins manage it from Titan Desk.
  - **H1:** the company's list per year, "<Company> <year>", set as the company default for the current year.
  - **H2:** switch the company default on 1 January (daily job).
  - **H3:** everyone sees the card; admins edit.
- 14:00: independent review of the holidays work and the alert fixes. No permission holes. Fixed:
  - **Medium-high:** weekly offs were all-or-nothing, which broke lists with e.g. 2nd and 4th Saturdays off. Existing rows are now kept, and a weekday that is only sometimes off shows as "partly off".
  - **Medium:** the holiday cache is cleared after commit and expires after an hour.
  - **Medium:** an existing list that doesn't cover the whole calendar year is widened to 1 Jan–31 Dec instead of failing.
  - the 1 January switch only acts when the current default doesn't cover today;
  - a cheaper "Message out" check;
  - follow-ups read the holidays once per run;
  - the alerts lock is per site;
  - card state after a year switch;
  - concurrent first edits;
  - Settings working days kept in sync;
  - the card restyled to the owner's design;
  - no error when the site has no default company.
- 14:45: third independent review of the parts not yet reviewed (holidays in full, the 1 January switch, the no-company state, the alert query, the card and the prototype): nothing critical. Fixed:
  - **Medium:** widening an existing list to the calendar year now adds its weekly offs for the newly covered dates. Before, Sundays in January–March became working days.
  - **Medium:** a year's first list also copies the holidays of a financial-year list Titan Desk replaced as company default, so 2027's January–March holidays aren't lost.
  - **Medium-low:** removing a holiday on a year with no list yet works.
  - two admins creating the same list at once get a clear "reload" message;
  - removing a holiday on a "partly off" day puts that day's weekly off back;
  - a reaction sent to the customer isn't a reply;
  - a prototype field.
- The owner asked whether the prototype has everything. It didn't: the 1.1.1 features and the bell were missing. Both were added and the prototype was republished.

## Built as described; the owner can change any of these
- **Settings and alert rules:**
  - Managers and admins can change the alert settings, like the response target.
  - Test leads never alert managers.
  - An interval of 0 also stops the manager alert for that case.
  - Junk and Lost-type leads are skipped, like Won and Lost.
  - Only drafts and messages from the last 7 days, and after go-live, are looked at.
- **What counts as a reply:**
  - A WhatsApp message counts unless it is Held, Rejected, Failed or Queued.
  - An email counts if it is a real email (not automated) and wasn't refused or bounced.
- **Recipients:** a disabled lead owner falls back to the default escalation user.
- **Holidays card:**
  - All seven weekly offs at once is refused.
  - A public holiday on a weekly off replaces that weekly-off row ("(weekly off anyway)"), and removing it puts the weekly off back.
  - Clicking a weekday chip makes every one of those days off, including a "partly off" day.
  - Half-day holidays count as whole days off.
- **Not changed:** managers are alerted at the same moment as the owner when both intervals have passed overnight. Counting only business minutes is not built.

## Open questions for the owner

None.
