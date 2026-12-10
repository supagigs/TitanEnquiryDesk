"""1.1.2 HTTP checks (staging only): every new call, with permissions.
Users: mirza@titan.test (manager + admin), lead@titan.test (sales manager), sales@titan.test (sales user).
Run tests/e2e/http_test.py first (it seeds the demo data). Unlinked WhatsApp messages are recorded through the
staging-only fixture titan_desk.tests.e2e_fixtures.direct_incoming (refuses non-*.localhost sites)."""
import json
import random
import subprocess
import sys

import requests

from email_fixture import BENCH, SITE

B = 'http://127.0.0.1:8000'
H = {'Host': SITE}
D = 'titan_desk.desk.'
DIR = 'titan_desk.direct.'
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


def fixture(fn, *args):
	out = subprocess.run(['bench', '--site', SITE, 'execute', f'titan_desk.tests.e2e_fixtures.{fn}', '--args', json.dumps(list(args))],
		cwd=BENCH, capture_output=True, text=True, check=True).stdout.strip().splitlines()
	return out[-1].strip('"') if out else ''


m, s, mg = login('mirza@titan.test'), login('sales@titan.test'), login('lead@titan.test')

# ---------------------------------------------------------------- Part 1: Direct chats
n1, n2, n3, n4 = (f'9195{random.randint(10000000, 99999999)}' for _ in range(4))
try:
	fixture('direct_incoming', n1, 'Hi', 'E2E Ramesh')
	fixture('direct_incoming', n1, 'Rate for 800 mm auger?')
	fixture('direct_incoming', n2, 'This is my other number')
	fixture('direct_incoming', n3, 'Buy cheap followers')
	fixture('direct_incoming', n4, 'Hello')

	keys = lambda sess, **a: {c['key']: c for c in (get(sess, DIR + 'get_direct_chats', **a).json().get('message') or [])}
	k1 = n1[-10:]
	c = keys(s).get(k1)
	check('D1 a sales user sees the Direct chat (name, count, last message)', c and c['profile_name'] == 'E2E Ramesh'
		and c['count'] == 2 and c['last']['message'] == 'Rate for 800 mm auger?')
	check('D1 search by name and by number', k1 in keys(s, search='e2e ramesh') and k1 in keys(s, search=n1[-6:]))
	chat = get(s, DIR + 'get_direct_chat', number=n1).json().get('message') or {}
	check('D1 chat view lists the messages, no lead', [x['message'] for x in chat.get('messages', [])] == ['Hi', 'Rate for 800 mm auger?']
		and not chat.get('lead'))
	g = requests.Session(); g.headers.update(H)
	check('D1 guest refused', get(g, DIR + 'get_direct_chats').status_code == 403)

	# Create lead (sales user, for themself, AI off)
	r = post(s, DIR + 'create_direct_lead', number=n1, first_name='E2E Ramesh', organization='E2E Patil Augers', ai_active=0)
	new = (r.json().get('message') or {}).get('lead')
	conv = get(s, D + 'get_conversation', lead=new).json().get('message') or {} if new else {}
	check('D2 create lead moves the chat onto it', r.ok and r.json()['message']['moved'] == 2 and len(conv.get('messages') or []) >= 2)
	check('D2 owner is the creator, AI paused (human)', conv.get('lead', {}).get('lead_owner') == 'sales@titan.test'
		and conv.get('lead', {}).get('titan_ai_status') == 'Paused (human)')
	check('D2 the Direct chat is gone from the list', k1 not in keys(s))
	check('D2 a sales user cannot create a lead for someone else',
		not post(s, DIR + 'create_direct_lead', number=n4, first_name='X', owner='lead@titan.test').ok)

	# Link to an existing lead; a later message follows
	theirs = next((l['name'] for l in get(mg, D + 'get_inbox', view='All').json()['message']
		if l.get('lead_owner') and l['lead_owner'] != 'sales@titan.test'), None)
	check('D3 a sales user cannot link to a lead they cannot act on',
		theirs and post(s, DIR + 'link_direct_chat', number=n2, lead=theirs).status_code == 403)
	r = post(s, DIR + 'link_direct_chat', number=n2, lead=new)
	check('D3 link moves the chat', r.ok and r.json()['message']['moved'] == 1)
	fixture('direct_incoming', n2, 'Please send the drawing here')
	conv = get(s, D + 'get_conversation', lead=new).json()['message']
	check('D3 a later message from the linked number goes to the lead',
		any(x.get('text') == 'Please send the drawing here' for x in conv.get('messages') or []))

	# Spam
	r = post(s, DIR + 'mark_spam', number=n3, reason='E2E advertising')
	check('D4 a sales user marks a number as spam', r.ok)
	fixture('direct_incoming', n3, 'Another ad')
	check('D4 spam stays out of the Inbox, later messages too', n3[-10:] not in keys(mg))
	sp = get(s, DIR + 'list_spam_numbers').json().get('message') or {}
	check('D4 Settings › Spam numbers lists it; sales user cannot restore', any(x['number'].endswith(n3[-10:]) for x in sp.get('numbers', []))
		and sp.get('can_restore') is False and post(s, DIR + 'restore_spam', number=n3).status_code == 403)
	check('D4 a manager restores it', post(mg, DIR + 'restore_spam', number=n3).ok and n3[-10:] in keys(mg))
finally:
	fixture('direct_cleanup', n1, n2, n3, n4)

print(f'{sum(res)}/{len(res)} passed')
sys.exit(0 if all(res) else 1)
