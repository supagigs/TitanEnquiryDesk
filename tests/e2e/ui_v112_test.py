"""1.1.2 browser checks (staging only): the Inbox's Direct tab (WhatsApp from numbers with no lead).
Uses the staging-only fixtures in titan_desk.tests.e2e_fixtures (refuse non-*.localhost sites). Run after http_test.py."""
import json
import os
import random
import subprocess
import sys

from playwright.sync_api import sync_playwright

B = 'http://127.0.0.1:8000'
BENCH = os.environ.get('BENCH', '/home/claude/staging-bench')
SITE = os.environ.get('SITE', 'titan-staging.localhost')
OUT = os.environ.get('OUT', '/tmp/titan-desk-112')
os.makedirs(OUT, exist_ok=True)
errors, res = [], []


def check(n, c):
	res.append(bool(c))
	print('PASS' if c else 'FAIL', n)


def fixture(fn, *args):
	out = subprocess.run(['bench', '--site', SITE, 'execute', f'titan_desk.tests.e2e_fixtures.{fn}', '--args', json.dumps(list(args))],
		cwd=BENCH, capture_output=True, text=True, check=True).stdout.strip().splitlines()
	return out[-1].strip('"') if out else ''


RUN = random.randint(1000, 9999)
n1, n2 = (f'9196{random.randint(10000000, 99999999)}' for _ in range(2))
try:
	fixture('direct_incoming', n1, 'Hi', f'E2E UI Ramesh {RUN}')
	fixture('direct_incoming', n1, 'Rate for 800 mm auger?')
	fixture('direct_incoming', n2, 'Loan offer, click here')
	with sync_playwright() as p:
		br = p.chromium.launch(args=['--no-sandbox'])
		ctx = br.new_context(viewport={'width': 1440, 'height': 900})
		assert ctx.request.post(B + '/api/method/login', form={'usr': 'mirza@titan.test', 'pwd': 'Titan@12345'}).ok
		pg = ctx.new_page()
		pg.add_init_script("localStorage.setItem('titan.toured','1');sessionStorage.setItem('titan.gsShown','1')")
		pg.on('console', lambda m: m.type == 'error' and errors.append(m.text))
		pg.on('pageerror', lambda e: errors.append(str(e)))
		pg.goto(B + '/titan-desk/inbox'); pg.wait_for_timeout(2500)
		tabs = pg.locator('.tabs[aria-label="View"]')
		tabs.get_by_role('button', name='All', exact=True).click(); pg.wait_for_timeout(1500)
		check('All tab lists leads only (no Direct chats)', pg.locator('.wl .chip.dir').count() == 0)
		dtab = tabs.get_by_role('button', name='Direct')
		check('Direct tab shows a count', any(ch.isdigit() for ch in dtab.inner_text()))
		dtab.click(); pg.wait_for_timeout(2000)
		rows = pg.locator('.wl')
		check('Direct tab lists only Direct chats, newest first', rows.count() >= 2 and pg.locator('.wl .chip.dir').count() == rows.count()
			and n2[-6:] in rows.first.inner_text())
		check('temperature filter hidden on the Direct tab', pg.locator('.tabs[aria-label="Filter by temperature"]').count() == 0)
		pg.locator('.wl', has_text=f'E2E UI Ramesh {RUN}').click(); pg.wait_for_timeout(1800)
		body = pg.locator('.inbox').inner_text()
		check('Direct chat: no lead panel, messages, no reply box', 'No lead yet' in body and 'Rate for 800 mm auger?' in body
			and pg.locator('form.wcmp').count() == 0)
		pg.screenshot(path=f'{OUT}/01-direct-tab.png')
		pg.locator('.wl', has_text=n2[-6:]).click(); pg.wait_for_timeout(1500)
		pg.get_by_role('button', name='Mark as spam').last.click(); pg.wait_for_timeout(2000)
		check('Mark as spam removes the chat from the Direct tab', pg.locator('.wl', has_text=n2[-6:]).count() == 0)
		check('no console errors', not errors)
		if errors:
			print(errors[:3])
		br.close()
finally:
	fixture('direct_cleanup', n1, n2)
print(f'{sum(res)}/{len(res)} passed')
sys.exit(0 if all(res) else 1)
