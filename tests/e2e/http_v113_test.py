"""1.1.3 HTTP checks (staging only): the Unattended alerts settings (read, who may save, validation)."""
import json
import sys

import requests

B = 'http://127.0.0.1:8000'
H = {'Host': 'titan-staging.localhost'}
KEYS = ('alert_draft_minutes', 'alert_unanswered_minutes', 'alert_manager_minutes', 'alert_check_minutes')
res = []


def login(u, p='Titan@12345'):
	s = requests.Session()
	s.headers.update(H)
	assert s.post(B + '/api/method/login', data={'usr': u, 'pwd': p}).ok
	return s


def check(name, cond):
	res.append(bool(cond))
	print('PASS' if cond else 'FAIL', name)


def get(s):
	r = s.get(B + '/api/method/titan_desk.api.get_desk_settings')
	return r.status_code, (r.json().get('message') or {}) if r.ok else {}


def save(s, values):
	return s.post(B + '/api/method/titan_desk.api.save_desk_settings', data={'values': json.dumps(values)})


mgr, sales = login('lead@titan.test'), login('sales@titan.test')
code, cur = get(mgr)
old = {k: cur.get(k) for k in KEYS}
check('settings return the four alert intervals', code == 200 and all(k in cur for k in KEYS))
try:
	r = save(mgr, {'alert_draft_minutes': 25, 'alert_unanswered_minutes': 0, 'alert_manager_minutes': 60, 'alert_check_minutes': 5})
	_, after = get(mgr)
	check('a sales manager saves them (0 = off kept)', r.ok and after.get('alert_draft_minutes') == 25
		and after.get('alert_unanswered_minutes') == 0 and after.get('alert_manager_minutes') == 60)
	check('a sales user cannot save them', save(sales, {'alert_draft_minutes': 1}).status_code in (403, 417))
	check('a negative interval is refused', not save(mgr, {'alert_draft_minutes': -5}).ok)
	check('check every below 1 is refused', not save(mgr, {'alert_check_minutes': 0}).ok)
	_, still = get(mgr)
	check('refused saves changed nothing', still.get('alert_draft_minutes') == 25 and still.get('alert_check_minutes') == 5)
	code, _ = get(requests.Session())
	check('guests are refused', code in (401, 403, 417))
finally:
	save(mgr, {k: v for k, v in old.items() if v is not None})
	_, back = get(mgr)
	check('settings put back as they were', all(back.get(k) == v for k, v in old.items() if v is not None))
print(f'{sum(res)}/{len(res)} passed')
sys.exit(0 if all(res) else 1)
