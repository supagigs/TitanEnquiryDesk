"""1.1.2 (2) HTTP checks (staging only): auto-send and superseded drafts, with permissions.
Users: mirza@titan.test (manager + admin), lead@titan.test (sales manager), sales@titan.test (sales user).
Run tests/e2e/http_test.py first (it seeds the demo data). The auto-send settings are put back as they were.
Only the FlowForge API user may auto-send (review 10 Dec 2026): mirza is made the FlowForge user (Settings) for the run
and the earlier value is put back."""
import json
import sys
import time

import requests

B = 'http://127.0.0.1:8000'
H = {'Host': 'titan-staging.localhost'}
D = 'titan_desk.desk.'
A = 'titan_desk.api.'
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
RUN = int(time.time())
before = get(m, A + 'get_desk_settings').json()['message']
orig = {'auto_send_replies': before.get('auto_send_replies', 0), 'auto_send_test_only': before.get('auto_send_test_only', 1),
	'flowforge_user': before.get('flowforge_user')}
check('0 settings show auto-send to everyone', 'auto_send_replies' in get(s, A + 'get_desk_settings').json()['message'])
check('0 a sales manager (not admin) can not change auto-send',
	post(mg, A + 'save_desk_settings', values={'auto_send_replies': 1}).status_code == 403)
check('0 a sales user can not change auto-send', not post(s, A + 'save_desk_settings', values={'auto_send_test_only': 0}).ok)
try:
	r = post(m, A + 'save_desk_settings', values={'auto_send_replies': 1, 'auto_send_test_only': 0,
		'flowforge_user': 'mirza@titan.test'})
	check('0 an admin switches auto-send on', r.ok and r.json()['message']['auto_send_replies'] == 1)
	supervised = r.json()['message'].get('supervised_active')

	inbox = get(m, D + 'get_inbox', view='All').json()['message']
	lead = next(l['name'] for l in inbox if not l.get('titan_archived'))
	post(m, D + 'resolve_escalation', lead=lead)  # active, not escalated
	post(m, D + 'simulate_incoming', lead=lead, text=f'v112 auto {RUN}')  # inside the 24-hour window

	# 1. auto_send: a person (sales manager, not the FlowForge user) can not auto-send
	r = post(mg, D + 'create_approval', lead=lead, draft=f'From a person {RUN}', auto_send=1, flowforge_run_id=f'v112a-{RUN}-0')
	a = r.json().get('message') or {}
	check('1 a person\'s auto_send stays Pending: FlowForge replies only', r.ok and a.get('status') == 'Pending'
		and a.get('auto_send_hold') == 'auto-send is for FlowForge replies only')
	post(m, D + 'decide_approval', name=a.get('name'), decision='Rejected', reason='v112 e2e')
	r = post(m, D + 'create_approval', lead=lead, draft=f'Could you share the drawing? {RUN}', auto_send=1,
		flowforge_run_id=f'v112a-{RUN}-1')
	a = r.json().get('message') or {}
	if supervised:
		check('1 supervised mode wins: stays Pending with the reason', a.get('status') == 'Pending'
			and (a.get('auto_send_hold') or '').startswith('supervised mode is on'))
	else:
		check('1 auto_send sends at once (Sent)', r.ok and a.get('status') == 'Sent' and not a.get('auto_send_hold'))
		conv = get(m, D + 'get_conversation', lead=lead).json()['message']
		msg = next((x for x in conv['messages'] if x['name'] == a.get('sent_message')), {})
		check('1 the chat shows it as auto-sent, not a person\'s', msg.get('auto_sent') and not msg.get('by_person'))
	r = post(m, D + 'create_approval', lead=lead, draft=f'The rate is 1200 per unit {RUN}', auto_send=1, mentions_price=1,
		flowforge_run_id=f'v112a-{RUN}-2')
	a = r.json().get('message') or {}
	check('1 a price waits with its reason', a.get('status') == 'Pending'
		and (a.get('auto_send_hold') or '').startswith('supervised mode is on' if supervised else 'it mentions a price'))
	price = a.get('name')

	# 2. supersede
	r = post(m, D + 'create_approval', lead=lead, draft=f'Newer reply {RUN}', supersedes_pending=1, flowforge_run_id=f'v112a-{RUN}-3')
	new = (r.json().get('message') or {}).get('name')
	sup = get(m, D + 'get_approvals', status='Superseded').json()['message']
	row = next((x for x in sup if x['name'] == price), {})
	check('2 the older Pending draft is Superseded, linked to the newer one', row.get('superseded_by') == new)
	check('2 a superseded draft can not be approved', not post(m, D + 'decide_approval', name=price, decision='Approved').ok)
	pend = [x['name'] for x in get(m, D + 'get_approvals', status='Pending').json()['message']]
	check('2 it is not counted as pending', price not in pend and new in pend)

	# 3. the insert guard (REST)
	r = m.post(B + '/api/resource/Titan Reply Approval', json={'lead': lead, 'draft': 'x', 'status': 'Sent'})
	check('3 REST insert can not set the status', r.status_code == 403)
	r = m.post(B + '/api/resource/Titan Reply Approval', json={'lead': lead, 'draft': 'x', 'superseded_by': new})
	check('3 REST insert can not set superseded_by', r.status_code == 403)
	post(m, D + 'decide_approval', name=new, decision='Rejected', reason='v112 e2e')
finally:
	post(m, A + 'save_desk_settings', values=orig)
	after = get(m, A + 'get_desk_settings').json()['message']
	check('9 auto-send settings put back', {k: after.get(k) for k in orig} == orig)

print(f'{sum(res)}/{len(res)} passed')
sys.exit(0 if all(res) else 1)
