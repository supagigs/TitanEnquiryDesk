"""1.1.0 HTTP checks (staging only): every new or changed call, with permissions.
Users: mirza@titan.test (manager + admin), sales@titan.test (sales user), lead@titan.test (sales manager, not admin).
Run tests/e2e/http_test.py first (it seeds the demo data)."""
import json
import sys
import time

import requests

B = 'http://127.0.0.1:8000'
H = {'Host': 'titan-staging.localhost'}
res = []


def login(u, p='Titan@12345'):
	s = requests.Session()
	s.headers.update(H)
	r = s.post(B + '/api/method/login', data={'usr': u, 'pwd': p})
	assert r.ok, r.text
	tok = s.get(B + '/titan-desk').text.split("window.csrf_token = '")[1].split("'")[0]
	s.headers.update({'X-Frappe-CSRF-Token': tok})
	return s


def check(name, cond):
	res.append((name, bool(cond)))
	print(('PASS' if cond else 'FAIL'), name)


def get(s, m, **a):
	return s.get(B + '/api/method/' + m, params={k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in a.items()})


def post(s, m, **a):
	return s.post(B + '/api/method/' + m, json=a)


D = 'titan_desk.desk.'
RUN = f'http-v110-{int(time.time())}'  # unique per run: create_approval is idempotent on the run id
m, s, mg = login('mirza@titan.test'), login('sales@titan.test'), login('lead@titan.test')

inbox = get(m, D + 'get_inbox', view='All').json()['message']
lead = next(l['name'] for l in inbox if l['organization'] == 'Vardhan Valves')
other = next(l['name'] for l in inbox if l['organization'] == 'Gearline Industries')

# A1: the saved % is what every screen shows
conv = get(m, D + 'get_conversation', lead=lead).json()['message']
pipe = get(m, D + 'get_pipeline').json()['message']
card = next(l for l in pipe['leads'] if l['name'] == lead)
check('A1 inbox and pipeline show the same requirement %', conv['completeness'] == card['spec_pct'] == conv['lead']['titan_spec_completeness'])

# B2/B3: one state-based header action; Mark handled resumes the AI and is logged
post(m, D + 'simulate_incoming', lead=lead, text='What is the price for 40 flanges?')
conv = get(m, D + 'get_conversation', lead=lead).json()['message']
check('B2 escalated lead shows Mark handled', conv['state']['primary'] == 'Mark handled' and conv['state']['keep_ai_default'] is False)
conv = post(m, D + 'resolve_escalation', lead=lead).json()['message']
check('B2 Mark handled clears the reason and resumes the AI', not conv['lead']['titan_escalation_reason'] and conv['lead']['titan_ai_status'] == 'Active')
check('B3/G1 escalation end is in the activity list', any(e['event'] == 'Escalation ended' for e in conv['events']))
conv = post(m, D + 'pause_ai', lead=lead).json()['message']
check('B2 Pause AI puts the lead on hold, header then offers Resume AI', conv['state']['primary'] == 'Resume AI')
conv = post(m, D + 'resume_ai', lead=lead).json()['message']
check('B2 Resume AI', conv['lead']['titan_ai_status'] == 'Active' and conv['state']['primary'] == 'Pause AI')

# B4: manual reply keeps or pauses the AI
conv = post(m, D + 'send_reply', lead=lead, text='Which pressure class?', keep_ai=1).json()['message']
check('B4 reply with AI kept stays Active', conv['lead']['titan_ai_status'] == 'Active')
conv = post(m, D + 'send_reply', lead=lead, text='I will call you.', keep_ai=0).json()['message']
check('B4 reply without AI pauses it', conv['lead']['titan_ai_status'] == 'Paused (human)')
check('E1 simulated outgoing marked Simulated', conv['messages'][-1]['status'] == 'Simulated')

# C2/B1/C5: approvals with options; reject keeps the reason
post(m, D + 'simulate_incoming', lead=lead, text='Send me a quotation please')
reason = get(m, D + 'get_conversation', lead=lead).json()['message']['lead']['titan_escalation_reason']
opts = [{'label': 'Short', 'text': 'Thanks, quote today.'}, {'label': 'Standard', 'text': 'Thanks — we will send the quote today.'},
	{'label': 'Detailed', 'text': 'Thanks — we will send the quote today with the test certificate.'}]
a = post(m, D + 'create_approval', lead=lead, options=opts, contains_price=1, flowforge_run_id=RUN).json()['message']
a2 = post(m, D + 'create_approval', lead=lead, options=opts, flowforge_run_id=RUN).json()['message']
check('C2 create_approval with options is idempotent on run id', a['name'] == a2['name'])
r = post(s, D + 'create_approval', lead=lead, draft='x')
check('C2 sales user cannot create approvals', r.status_code == 403)
rows = get(m, D + 'get_approvals').json()['message']
row = next(x for x in rows if x['name'] == a['name'])
check('C2 approval row carries three options and the price flag', len(row['options']) == 3 and row['contains_price'])
r = post(m, D + 'decide_approval', name=a['name'], decision='Rejected', reason='Wrong tone')
after = get(m, D + 'get_conversation', lead=lead).json()['message']['lead']['titan_escalation_reason']
check('B1 reject keeps the escalation reason', r.ok and after == reason)
b = post(m, D + 'create_approval', lead=lead, options=opts).json()['message']
r = post(m, D + 'decide_approval', name=b['name'], decision='Approved', option='Detailed', text='Thanks — quote today, with the 3.1 certificate.')
d = r.json().get('message') or {}
check('C2 approve sends the chosen, edited option', r.ok and d.get('chosen_option') == 'Detailed' and d.get('edited') and d.get('status') == 'Sent')
c1 = post(m, D + 'create_approval', lead=lead, draft='one').json()['message']
c2 = post(m, D + 'create_approval', lead=lead, draft='two').json()['message']
r = post(s, D + 'bulk_reject', names=[c1['name'], c2['name']], reason='x')
check('C5 bulk reject is managers only', r.status_code == 403)
r = post(m, D + 'bulk_reject', names=[c1['name'], c2['name']], reason='Duplicate drafts')
check('C5 bulk reject', r.ok and r.json()['message']['rejected'] == 2)

# C4/G12: templates by purpose
tp = get(m, 'titan_desk.wa_templates.get_template_purposes').json()['message']
check('C4 template purposes listed with lead fields and company details', {'purposes', 'templates', 'fields'} <= set(tp) and any(f['value'] == 'company_website' for f in tp['fields']))
r = post(s, 'titan_desk.wa_templates.save_template_purpose', purpose='Follow-up', template=None, placeholder_map={})
check('C4 sales user cannot change templates by purpose', r.status_code == 403)

# G4: ignored messages
conv = get(m, D + 'get_conversation', lead=lead).json()['message']
msg = next(x for x in reversed(conv['messages']) if not x['out'] and x['channel'] == 'WhatsApp')
r = post(m, D + 'mark_ignored', message=msg['name'], reason='Thanks only')
conv = get(m, D + 'get_conversation', lead=lead).json()['message']
check('G4 message marked ignored', r.ok and next(x for x in conv['messages'] if x.get('name') == msg['name'])['ignored'])
r = post(s, D + 'unignore', message=msg['name'])
check('G4 sales user can un-ignore', r.ok)

# G11: history for FlowForge
h = get(m, D + 'get_history', lead=lead, limit=5).json()['message']
check('G11 history has direction and text', len(h) <= 5 and all({'at', 'direction', 'text'} <= set(x) for x in h))

# E2: test leads are admins only
r = post(m, 'titan_desk.leads.set_test_lead', lead=other, is_test=1)
check('E2 admin marks a test lead', r.ok)
check('E2 sales user cannot open a test lead', get(s, D + 'get_conversation', lead=other).status_code == 403)
check('E2 manager (not admin) cannot open a test lead', get(mg, D + 'get_conversation', lead=other).status_code == 403)
check('E2 test lead hidden from the sales inbox', other not in [l['name'] for l in get(s, D + 'get_inbox', view='All').json()['message']])
r = s.get(B + '/api/resource/CRM Lead', params={'filters': json.dumps([['name', '=', other]])})
check('E2 test lead hidden from the CRM list for sales', r.ok and r.json()['data'] == [])
check('E2 admin still sees it', other in [l['name'] for l in get(m, D + 'get_inbox', view='All').json()['message']])
check('E5 reset test lead (admin)', post(m, 'titan_desk.leads.reset_test_lead', lead=other).ok)
check('E5 manager cannot reset a test lead', post(mg, 'titan_desk.leads.reset_test_lead', lead=other).status_code == 403)
check('E5 delete refuses a real lead', not post(m, 'titan_desk.leads.delete_test_lead', lead=lead).ok)
post(m, 'titan_desk.leads.set_test_lead', lead=other, is_test=0)

# E4: archive and restore
check('E4 sales user cannot archive', post(s, 'titan_desk.leads.archive_lead', lead=lead).status_code == 403)
r = post(mg, 'titan_desk.leads.archive_lead', lead=lead)
check('E4 manager archives', r.ok and lead not in [l['name'] for l in get(m, D + 'get_inbox', view='All').json()['message']])
check('E4 archived view lists it', lead in [l['name'] for l in get(m, D + 'get_pipeline', archived=1).json()['message']['leads']])
check('E4 restore', post(mg, 'titan_desk.leads.restore_lead', lead=lead).ok and lead in [l['name'] for l in get(m, D + 'get_inbox', view='All').json()['message']])

# G2: pipeline filters
p = get(m, D + 'get_pipeline', temperature='Hot').json()['message']
check('G2 pipeline filter by temperature', all(l['lead_temperature'] == 'Hot' for l in p['leads']) and 'owners' in p)

# G9/G12/G16: settings
ds = get(m, 'titan_desk.api.get_desk_settings').json()['message']
check('G16 manager candidates are Titan Sales Managers', 'lead@titan.test' in [u['name'] for u in ds['manager_candidates']] and 'sales@titan.test' not in [u['name'] for u in ds['manager_candidates']])
r = post(m, 'titan_desk.api.save_desk_settings', values={'escalation_managers': ['sales@titan.test']})
check('G16 a non-manager cannot be chosen', not r.ok)
check('G12 company details saved', post(m, 'titan_desk.api.save_desk_settings', values={'company_website': 'https://titansteel.in', 'company_email': 'info@titansteel.in'}).ok)
check('E2 test numbers hidden from a manager who is not admin', get(mg, 'titan_desk.api.get_desk_settings').json()['message']['test_phone_numbers'] is None)
check('Settings: sales user cannot save', post(s, 'titan_desk.api.save_desk_settings', values={'company_email': 'x@y.z'}).status_code == 403)
au = get(m, 'titan_desk.api.get_automation_settings').json()['message']
check('G9/G16 automation settings carry timing, managers and company details',
	{'escalation_managers', 'response_target_minutes', 'company_website', 'template_purposes'} <= set(au) and au['escalation_managers'])

# G13: Today escalations card
t = get(m, D + 'get_today').json()['message']
check('G13 Today has the escalations card', {'count', 'by_reason', 'median_minutes', 'within_target_pct', 'target_minutes'} <= set(t['escalations']))

# F1/F2/G6/G7/G8: knowledge
k = get(m, 'titan_desk.knowledge.get_catalogue_state').json()['message']
check('F1 catalogue state', {'erpnext', 'groups', 'items_in_groups'} <= set(k))
lk = get(m, 'titan_desk.knowledge.list_knowledge', modified_since='2020-01-01')
check('G7 knowledge listing for FlowForge (managers)', lk.ok and get(s, 'titan_desk.knowledge.list_knowledge').status_code == 403)

# G14: FlowForge page
f = get(m, 'titan_desk.flowforge.get_flowforge_overview')
check('G14 FlowForge overview answers with a notice when not configured', f.ok and f.json()['message']['notice'])
check('G14 sales user cannot open it', get(s, 'titan_desk.flowforge.get_flowforge_overview').status_code == 403)
check('boot carries is_admin and flowforge_page', {'is_admin', 'flowforge_page'} <= set(get(m, 'titan_desk.api.get_boot').json()['message']))

print(f"{sum(c for _, c in res)}/{len(res)} passed")
sys.exit(0 if all(c for _, c in res) else 1)
