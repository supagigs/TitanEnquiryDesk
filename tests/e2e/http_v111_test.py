"""1.1.1 HTTP checks (staging only): every new call, with permissions.
Users: mirza@titan.test (manager + admin), lead@titan.test (sales manager), sales@titan.test (sales user).
Run tests/e2e/http_test.py first (it seeds the demo data)."""
import json
import sys
import time
from datetime import datetime, timedelta

import requests

B = 'http://127.0.0.1:8000'
H = {'Host': 'titan-staging.localhost'}
D = 'titan_desk.desk.'
res = []


def login(u, p='Titan@12345'):
	s = requests.Session()
	s.headers.update(H)
	assert s.post(B + '/api/method/login', data={'usr': u, 'pwd': p}).ok
	s.headers['X-Frappe-CSRF-Token'] = s.get(B + '/titan-desk').text.split("window.csrf_token = '")[1].split("'")[0]
	return s


def check(name, cond):
	res.append(bool(cond))
	print(('PASS' if cond else 'FAIL'), name)


def get(s, m, **a):
	return s.get(B + '/api/method/' + m, params={k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in a.items()})


def post(s, m, **a):
	return s.post(B + '/api/method/' + m, json=a)


m, s, mg = login('mirza@titan.test'), login('sales@titan.test'), login('lead@titan.test')
inbox = get(m, D + 'get_inbox', view='All').json()['message']
lead = next(l['name'] for l in inbox if l['organization'] == 'Vardhan Valves')  # owned by sales@
other = next(l['name'] for l in inbox if l['organization'] == 'Shreeji Foundations')
post(mg, 'titan_desk.api.take_over', lead=other)  # now owned by lead@: sales@ has no access
RUN = int(time.time())

# 1. Escalate from automation / by hand
reasons = get(m, D + 'get_escalation_reasons').json()['message']
check('1 escalation reasons are plain strings', reasons and all(isinstance(r, str) for r in reasons))
post(m, D + 'resolve_escalation', lead=lead)
r = post(m, D + 'escalate_lead', lead=lead, reason=reasons[0], note='Asked for a rate on 40 flanges')
c = r.json().get('message') or {}
check('1 escalate_lead sets the reason and pauses the AI', r.ok and c['lead']['titan_escalation_reason'] == reasons[0]
	and c['lead']['titan_ai_status'] == 'Paused (escalated)')
check('1 escalation logged with the note', any(e['event'] == 'Escalated' for e in c['events']))
check('1 an unknown reason is refused', not post(m, D + 'escalate_lead', lead=lead, reason='Not a reason').ok)
check('1 Mark handled ends it and hands back to the AI', post(m, D + 'resolve_escalation', lead=lead).json()['message']['lead']['titan_ai_status'] == 'Active')

# 2. Quote tracking
post(m, D + 'simulate_incoming', lead=lead, text='Please send your best price')
post(m, D + 'resolve_escalation', lead=lead)
before = get(m, D + 'get_conversation', lead=lead).json()['message']['quote']
c = post(m, D + 'send_reply', lead=lead, text='Quote attached: Rs 410/kg', keep_ai=1, is_quote=1, quote_reference=f'Q-{RUN}').json()['message']
check('2 "This is a quote" on a reply records it', c['quote']['reference'] == f'Q-{RUN}' and (c['quote']['count'] or 0) == (before.get('count') or 0) + 1)
check('2 quote sent, no reply right after sending', c['quote']['no_reply'] is True)
p = get(m, D + 'get_pipeline', quote_no_reply=1).json()['message']
check('2 Pipeline filter "quote sent, no reply"', lead in [x['name'] for x in p['leads']])
post(m, D + 'simulate_incoming', lead=lead, text='Thanks, checking with my team')
c = get(m, D + 'get_conversation', lead=lead).json()['message']
check('2 a customer message clears "no reply"', c['quote']['no_reply'] is False)
future = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d %H:%M:00')
check('2 a quote date in the future is refused', not post(m, D + 'mark_quote_sent', lead=lead, sent_on=future, reference='X').ok)
earlier = (datetime.now() - timedelta(hours=2)).strftime('%Y-%m-%d %H:%M:00')
r = post(m, D + 'mark_quote_sent', lead=lead, sent_on=earlier, reference=f'Q-{RUN}-email')
check('2 mark quote sent by hand (date and time)', r.ok and r.json()['message']['quote']['reference'] == f'Q-{RUN}-email')

# 3. Dispatch and documents
today = datetime.now().strftime('%Y-%m-%d')
c = post(m, 'titan_desk.dispatch.set_dispatch_date', lead=lead, date=today).json()['message']
docs = {d['doc']: d for d in c['documents']['items']}
check('3 dispatch date sets MTC, LR and invoice due dates', set(docs) == {'MTC', 'LR', 'Invoice'} and docs['MTC']['due_on'] == today and docs['LR']['due_on'] > today)
check('3 a document must be a file of this lead', not post(m, 'titan_desk.dispatch.send_document', lead=lead, doc_type='MTC', file_url='/files/nope.pdf', channel='WhatsApp').ok)
# as the desk does: uploaded unattached (owned by the person), attached to the lead by send_document
up = m.post(B + '/api/method/upload_file', files={'file': ('mtc.txt', b'MTC 3.1 for PO 12', 'text/plain')},
	data={'is_private': 1, 'folder': 'Home/Attachments'})
furl = up.json()['message']['file_url']
r = post(m, 'titan_desk.dispatch.send_document', lead=lead, doc_type='MTC', file_url=furl, channel='WhatsApp', caption='MTC for PO 12')
c = r.json().get('message') or {}
mtc = next((d for d in (c.get('documents') or {}).get('items', []) if d['doc'] == 'MTC'), {})
check('3 Send MTC from the chat marks it sent', r.ok and mtc.get('sent_on'))
up2 = s.post(B + '/api/method/upload_file', files={'file': ('lr.txt', b'LR 4471', 'text/plain')}, data={'is_private': 1, 'folder': 'Home/Attachments'})
check('3 someone else\'s file is refused', not post(m, 'titan_desk.dispatch.send_document', lead=lead, doc_type='LR', file_url=up2.json()['message']['file_url'], channel='WhatsApp').ok)
check('3 sales user cannot send a document on another salesperson\'s lead', post(s, 'titan_desk.dispatch.send_document', lead=other, doc_type='LR', file_url=up2.json()['message']['file_url'], channel='WhatsApp').status_code in (403, 417))
t = get(m, D + 'get_today').json()['message']
check('3 Today has the documents owed card', 'documents_owed' in t and 'quotes_no_reply' in t)

# 4. Repeat buyer
c = post(m, 'titan_desk.leads.set_repeat_buyer', lead=lead, value=1).json()['message']
check('4 repeat buyer set by hand', c['lead']['titan_repeat_buyer'] == 1)
c = post(m, 'titan_desk.leads.set_repeat_buyer', lead=lead, value=0).json()['message']
check('4 repeat buyer cleared by hand', c['lead']['titan_repeat_buyer'] == 0)

# 5. Send at a set time
a = post(m, D + 'create_approval', lead=lead, options=[{'label': 'Standard', 'text': f'Following up on the quote ({RUN})'}],
	send_delay_minutes=30, flowforge_run_id=f'http-v111-{RUN}').json()['message']
r = post(m, D + 'decide_approval', name=a['name'], decision='Approved', option='Standard')
row = r.json().get('message') or {}
check('5 approval with a send time is Scheduled, not sent', r.ok and row.get('status') == 'Scheduled' and row.get('send_after'))
check('5 listed under Approvals › Scheduled', a['name'] in [x['name'] for x in get(m, D + 'get_approvals', status='Scheduled').json()['message']])
post(m, D + 'simulate_incoming', lead=other, text='Any update?')
o = post(m, D + 'create_approval', lead=other, draft=f'We will update you today ({RUN})').json()['message']
post(m, D + 'decide_approval', name=o['name'], decision='Approved', send_delay_minutes=30)
check('5 sales user cannot cancel on another salesperson\'s lead', post(s, D + 'cancel_scheduled', name=o['name']).status_code in (403, 417))
r = post(mg, D + 'cancel_scheduled', name=o['name'])
check('5 Cancel (lead owner) returns it to Pending', r.ok and r.json()['message']['status'] == 'Pending')
post(m, D + 'bulk_reject', names=[o['name']], reason='HTTP check clean-up')
r = post(m, D + 'cancel_scheduled', name=a['name'])
check('5 Cancel returns it to Pending', r.ok and r.json()['message']['status'] == 'Pending')
r = post(m, D + 'decide_approval', name=a['name'], decision='Approved', option='Standard', send_delay_minutes=60)
r = post(m, D + 'send_scheduled_now', name=a['name'])
check('5 Send now sends it', r.ok and r.json()['message']['status'] == 'Sent')
later = (datetime.now() + timedelta(hours=30)).strftime('%Y-%m-%d %H:%M:00')
b = post(m, D + 'create_approval', lead=lead, draft=f'Late check-in ({RUN})').json()['message']
row = post(m, D + 'decide_approval', name=b['name'], decision='Approved', send_after=later).json().get('message') or {}
check('5 a time after the 24-hour window is brought forward, with the warning note',
	row.get('status') in ('Scheduled', 'Sent') and (row.get('status') == 'Sent' or (row.get('send_note') and row['send_after'] < later)))
if row.get('status') == 'Scheduled':
	post(m, D + 'cancel_scheduled', name=b['name'])
	post(m, D + 'bulk_reject', names=[b['name']], reason='HTTP check clean-up')

print(f"{sum(res)}/{len(res)} passed")
sys.exit(0 if all(res) else 1)
