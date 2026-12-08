"""1.1.1 HTTP checks (staging only): every new call, with permissions.
Users: mirza@titan.test (manager + admin), lead@titan.test (sales manager), sales@titan.test (sales user).
Run tests/e2e/http_test.py first (it seeds the demo data)."""
import json
import sys
import time
from datetime import datetime, timedelta

import requests

from email_fixture import use_outbox

use_outbox()  # dummy outgoing email account for this run only (D7)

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
SD = 'titan_desk.dispatch.send_document'
check('3 a document must be a file of this lead', not post(m, SD, lead=lead, doc_type='MTC', file_url='/files/nope.pdf').ok)
check('3 documents go by email only: the old channel argument is refused', not post(m, SD, lead=lead, doc_type='MTC', file_url='/files/nope.pdf', channel='WhatsApp').ok)
# as the desk does: uploaded unattached and private (owned by the person), attached to the lead by send_document
up = m.post(B + '/api/method/upload_file', files={'file': ('mtc.txt', b'MTC 3.1 for PO 12', 'text/plain')},
	data={'is_private': 1, 'folder': 'Home/Attachments'})
furl = up.json()['message']['file_url']
check('3 the upload is private', furl.startswith('/private/'))
post(m, D + 'simulate_incoming', lead=lead, text='Please send the MTC')  # inside the 24-hour window
r = post(m, SD, lead=lead, doc_type='MTC', file_url=furl, caption=f'MTC for PO 12 ({RUN})')
c = r.json().get('message') or {}
mtc = next((d for d in (c.get('documents') or {}).get('items', []) if d['doc'] == 'MTC'), {})
check('3 Send MTC from the chat emails it and marks it sent', r.ok and mtc.get('sent_on'))
email = (c.get('lead') or {}).get('email')
msgs = c.get('messages') or []
check('3 the email is in the chat', any(x['channel'] == 'Email' and x['out'] and f'MTC for PO 12 ({RUN})' in (x['text'] or '') for x in msgs))
ack = [x for x in msgs if x['channel'] == 'WhatsApp' and x['out'] and x['text'] == f"We've emailed you the Test certificate (MTC) at {email}. Please confirm you received it."]
check('3 the WhatsApp acknowledgement went right away, not as a person\'s reply', ack and ack[-1]['by_person'] is False and mtc.get('ack_sent'))
check('3 no document goes on WhatsApp', not any(x['channel'] == 'WhatsApp' and x['out'] and x.get('content_type') == 'document' and furl in (x.get('attach') or '') for x in msgs))
check('3 reminders: 0 of 3, next one scheduled', mtc.get('reminders') == 0 and mtc.get('max_reminders') == 3 and mtc.get('next_reminder_on') and not mtc.get('receipt_not_confirmed'))
time.sleep(2.5)  # its own row in the activity list (events within 2 s of one user are one action)
r = post(m, 'titan_desk.dispatch.mark_received', lead=lead, doc_type='MTC')
c = r.json().get('message') or {}
mtc = next((d for d in (c.get('documents') or {}).get('items', []) if d['doc'] == 'MTC'), {})
check('3 Customer confirmed receipt stops the reminders', r.ok and mtc.get('received_on') and not mtc.get('next_reminder_on'))
check('3 receipt logged', any(e['event'] == 'Document received' for e in c.get('events') or []))
# owner D5b: the document email asks for a read receipt; opening it (Frappe's tracking image, anonymous) marks it received
up3 = m.post(B + '/api/method/upload_file', files={'file': ('lr.txt', b'LR 5512 for PO 12', 'text/plain')},
	data={'is_private': 1, 'folder': 'Home/Attachments'})
c = post(m, SD, lead=lead, doc_type='LR', file_url=up3.json()['message']['file_url']).json().get('message') or {}
comm = (c.get('lead') or {}).get('titan_lr_email')
check('D5b the LR email is tracked on the lead', bool(comm))
anon = requests.get(B + '/api/method/frappe.core.doctype.communication.email.mark_email_as_seen', params={'name': comm}, headers=H)
check('D5b the tracking image answers a guest with an image', anon.ok and anon.content[:4] == b'\x89PNG')
check('D5b an unknown email name is harmless for a guest', requests.get(B + '/api/method/frappe.core.doctype.communication.email.mark_email_as_seen',
	params={'name': f'nope-{RUN}'}, headers=H).ok)
time.sleep(1.5)  # Frappe records the open after the response
c = get(m, D + 'get_conversation', lead=lead).json()['message']
lr = next(d for d in c['documents']['items'] if d['doc'] == 'LR')
check('D5b opening the email shows "Email opened" on the LR; not received, reminders continue (owner E1)',
	lr.get('email_opened_on') and not lr.get('received_on') and lr.get('next_reminder_on'))
# owner D2: a due acknowledgement that can't go (window closed, no "Document sent" template) shows as "Reminder waiting"
tpl_rows = {p['purpose']: p for p in get(m, 'titan_desk.wa_templates.get_template_purposes').json()['message']['purposes']}
wl = m.post(B + '/api/resource/CRM Lead', json={'first_name': f'E2E Waiting {RUN}', 'organization': f'E2E Waiting {RUN} Co',
	'mobile_no': f'+9197{RUN % 100000000:08d}', 'email': f'e2e.waiting.{RUN}@example.com'})
if wl.ok and not (tpl_rows.get('Document sent') or {}).get('template'):
	wlead = wl.json()['data']['name']
	up4 = m.post(B + '/api/method/upload_file', files={'file': ('inv.txt', b'Invoice 9', 'text/plain')}, data={'is_private': 1, 'folder': 'Home/Attachments'})
	c = post(m, SD, lead=wlead, doc_type='Invoice', file_url=up4.json()['message']['file_url']).json().get('message') or {}
	inv = next((d for d in (c.get('documents') or {}).get('items', []) if d['doc'] == 'Invoice'), {})
	check('D2 the chat shows the invoice reminder waiting, with why', inv.get('reminder_waiting') and inv.get('waiting_reason'))
	row = {x['name']: x for x in get(m, D + 'get_today').json()['message']['documents_owed']['leads']}.get(wlead) or {}
	check('D2 Today lists it as reminder waiting with the reason', row.get('reminder_waiting') == ['Invoice'] and row.get('waiting_reasons')
		and row['waiting_reasons'][0].get('reason'))
	prow = {x['name']: x for x in get(m, D + 'get_pipeline', documents_overdue=1).json()['message']['leads']}.get(wlead) or {}
	check('D2 the Pipeline documents filter lists it', prow.get('reminder_waiting') == ['Invoice'])
	c = post(m, 'titan_desk.dispatch.mark_received', lead=wlead, doc_type='Invoice').json().get('message') or {}
	check('D2 received: no longer waiting or listed', not next(d for d in c['documents']['items'] if d['doc'] == 'Invoice')['reminder_waiting']
		and wlead not in {x['name'] for x in get(m, D + 'get_today').json()['message']['documents_owed']['leads']})
else:
	print(f'SKIP D2 reminder waiting (lead HTTP {wl.status_code}; a "Document sent" template is set on staging)')
up2 =s.post(B + '/api/method/upload_file', files={'file': ('lr.txt', b'LR 4471', 'text/plain')}, data={'is_private': 1, 'folder': 'Home/Attachments'})
check('3 someone else\'s file is refused', not post(m, SD, lead=lead, doc_type='LR', file_url=up2.json()['message']['file_url']).ok)
check('3 sales user cannot send a document on another salesperson\'s lead', post(s, SD, lead=other, doc_type='LR', file_url=up2.json()['message']['file_url']).status_code in (403, 417))
check('3 sales user cannot mark receipt on another salesperson\'s lead', post(s, 'titan_desk.dispatch.mark_received', lead=other, doc_type='MTC').status_code in (403, 417))
# a lead with no email: the customer is asked for it on WhatsApp; nothing is sent
nl = m.post(B + '/api/resource/CRM Lead', json={'first_name': f'E2E NoMail {RUN}', 'organization': f'E2E NoMail {RUN} Co',
	'mobile_no': f'+9198{RUN % 100000000:08d}'})
if nl.ok:
	nolead = nl.json()['data']['name']
	post(m, D + 'simulate_incoming', lead=nolead, text='Send the invoice')
	r = post(m, SD, lead=nolead, doc_type='Invoice')
	c = r.json().get('message') or {}
	inv = next((d for d in (c.get('documents') or {}).get('items', []) if d['doc'] == 'Invoice'), {})
	check('3 no email: the customer is asked for it on WhatsApp', r.ok and any(x['out'] and x['text'] == 'Please share your email address so we can send you the Invoice.' for x in c.get('messages') or []))
	check('3 no email: nothing sent, and the chat says why', not inv.get('sent_on') and 'no email address' in (c.get('note') or ''))
	check('3 an unsent document can\'t be marked received', not post(m, 'titan_desk.dispatch.mark_received', lead=nolead, doc_type='Invoice').ok)
else:
	check(f'3 create a lead with no email for the check (HTTP {nl.status_code})', False)
tp = get(m, 'titan_desk.wa_templates.get_template_purposes').json()['message']
check('3 "Document sent" and "Ask for email" template purposes', {'Document sent', 'Ask for email'} <= {p['purpose'] for p in tp['purposes']}
	and any(f['value'] == 'document_title' for f in tp['fields']))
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
