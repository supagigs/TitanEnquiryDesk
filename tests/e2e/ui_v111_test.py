"""1.1.1 browser checks (staging only). Run after http_test.py and http_v111_test.py.
Screenshots go to /tmp/titan-desk-111 by default."""
import json
import os
import sys
import time

from playwright.sync_api import sync_playwright

B = 'http://127.0.0.1:8000'
OUT = os.environ.get('OUT', '/tmp/titan-desk-111')
os.makedirs(OUT, exist_ok=True)
errors, res = [], []


def check(n, c):
	res.append(bool(c))
	print('PASS' if c else 'FAIL', n)


def session(br, user, vp=(1440, 900)):
	ctx = br.new_context(viewport={'width': vp[0], 'height': vp[1]})
	assert ctx.request.post(B + '/api/method/login', form={'usr': user, 'pwd': 'Titan@12345'}).ok
	ctx._tok = ctx.request.get(B + '/titan-desk').text().split("window.csrf_token = '")[1].split("'")[0]
	pg = ctx.new_page()
	pg.add_init_script("localStorage.setItem('titan.toured','1');sessionStorage.setItem('titan.gsShown','1')")
	pg.on('console', lambda m: m.type == 'error' and errors.append(m.text))
	pg.on('pageerror', lambda e: errors.append(str(e)))
	return ctx, pg


def api(ctx, method, data=None, get=False):
	if get:
		return ctx.request.get(f'{B}/api/method/{method}', params=data or {}).json().get('message')
	return ctx.request.post(f'{B}/api/method/{method}', data=json.dumps(data or {}),
		headers={'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': ctx._tok}).json().get('message')


with sync_playwright() as p:
	br = p.chromium.launch(args=['--no-sandbox'])
	ctx, pg = session(br, 'mirza@titan.test')
	lead = next(l['name'] for l in api(ctx, 'titan_desk.desk.get_inbox', {'view': 'All'}, get=True) if l['organization'] == 'Vardhan Valves')
	stale = [x['name'] for x in api(ctx, 'titan_desk.desk.get_approvals', get=True) if x['lead'] == lead]
	if stale:
		api(ctx, 'titan_desk.desk.bulk_reject', {'names': stale, 'reason': 'Earlier test run'})
	api(ctx, 'titan_desk.desk.simulate_incoming', {'lead': lead, 'text': 'Please send the MTC and your rate'})
	api(ctx, 'titan_desk.leads.set_repeat_buyer', {'lead': lead, 'value': 1})

	# Inbox: tags, menu, composer, document panel, requirement sheet
	pg.goto(f'{B}/titan-desk/inbox/{lead}'); pg.wait_for_timeout(2000)
	head = pg.locator('.wch').inner_text()
	check('4 "Repeat buyer" tag in the chat header', 'Repeat buyer' in head)
	check('2 "Quote sent" tag in the chat header (from the HTTP checks)', 'Quote sent' in head)
	pg.click('.imore-btn'); pg.wait_for_timeout(300)
	menu = pg.locator('.imore-menu').inner_text()
	check('1/2/4 ⋯ menu: Escalate, Mark quote sent, repeat buyer', 'Escalate' in menu and 'Mark quote sent' in menu and 'repeat buyer' in menu.lower())
	pg.locator('.imore-menu').get_by_text('Mark quote sent').first.click(); pg.wait_for_timeout(300)
	check('2 Mark quote sent asks for date and time', pg.locator('.imore-menu input[type=datetime-local]').count() == 1)
	pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
	check('2 "This is a quote" tick in the composer', pg.get_by_text('This is a quote').count() >= 1)
	check('3 Send MTC / LR / invoice in the chat', pg.get_by_text('Send MTC').count() >= 1)
	check('3 Dispatch & documents in the requirement sheet', pg.get_by_text('Dispatch & documents').count() >= 1)
	pg.screenshot(path=f'{OUT}/10-inbox.png', full_page=True)

	# 3. Documents by email only (owner, 8 Dec 2026): no channel choice; emailed, then confirmed on WhatsApp
	pg.locator('.idocb button', has_text='Send LR').first.click(); pg.wait_for_timeout(400)
	panel = pg.locator('form.idoc')
	check('3 document panel: email only, no channel choice', panel.count() == 1 and panel.locator('select').count() == 0
		and 'Email LR' in panel.inner_text())
	panel.locator('input[type=file]').set_input_files({'name': 'lr.txt', 'mimeType': 'text/plain', 'buffer': f'LR {int(time.time())}'.encode()})
	panel.get_by_role('button', name='Email LR').click(); pg.wait_for_timeout(2500)
	sheet = pg.locator('.idisp')
	check('3 sent LR shows the WhatsApp confirmation state and "Customer confirmed receipt"',
		'Customer confirmed receipt' in sheet.inner_text() and ('Asked to confirm receipt' in sheet.inner_text() or 'Reminder' in sheet.inner_text()))
	pg.screenshot(path=f'{OUT}/11-documents.png', full_page=True)
	sheet.get_by_role('button', name='Customer confirmed receipt').first.click(); pg.wait_for_timeout(1500)
	check('3 Customer confirmed receipt marks it received', 'Received' in pg.locator('.idisp').inner_text())
	nomail = next((l['name'] for l in api(ctx, 'titan_desk.desk.get_inbox', {'view': 'All'}, get=True)
		if (l.get('organization') or '').startswith('E2E NoMail') and not l.get('email')), None)
	if nomail:
		pg.goto(f'{B}/titan-desk/inbox/{nomail}'); pg.wait_for_timeout(2000)
		pg.locator('.idocb button', has_text='Send MTC').first.click(); pg.wait_for_timeout(400)
		check('3 a lead with no email: "Ask for email on WhatsApp" with the note',
			pg.get_by_role('button', name='Ask for email on WhatsApp').count() == 1 and 'no email address' in pg.locator('form.idoc').inner_text())
		pg.keyboard.press('Escape')
	else:
		check('3 a lead with no email from http_v111_test.py', False)

	# Approval card: send later + 24-hour window warning
	a = api(ctx, 'titan_desk.desk.create_approval', {'lead': lead, 'draft': f'Sharing the MTC shortly ({int(time.time())})'})
	pg.goto(B + '/titan-desk/approvals'); pg.wait_for_timeout(1800)
	card = pg.locator('.apc').first
	card.get_by_text('Approve & send later').click(); pg.wait_for_timeout(300)
	far = time.strftime('%Y-%m-%dT%H:%M', time.localtime(time.time() + 30 * 3600))
	card.locator('input[type=datetime-local]').fill(far); pg.wait_for_timeout(300)
	check('5 warning note when the chosen time is after the 24-hour window', 'window closes at' in card.inner_text())
	pg.screenshot(path=f'{OUT}/20-approval-later-warning.png', full_page=True)
	card.locator('input[type=datetime-local]').fill(time.strftime('%Y-%m-%dT%H:%M', time.localtime(time.time() + 3600)))
	card.get_by_role('button', name='Approve & schedule').click(); pg.wait_for_timeout(1500)
	rows = api(ctx, 'titan_desk.desk.get_approvals', {'status': 'Scheduled'}, get=True)
	check('5 Approve & send later schedules it', any(r['name'] == a['name'] for r in rows))
	pg.goto(f'{B}/titan-desk/inbox/{lead}'); pg.wait_for_timeout(1800)
	check('5 the chat shows the scheduled reply with Send now and Cancel', pg.get_by_text('Send now').count() >= 1 and pg.get_by_role('button', name='Cancel').count() >= 1)
	pg.screenshot(path=f'{OUT}/21-inbox-scheduled.png', full_page=True)
	api(ctx, 'titan_desk.desk.cancel_scheduled', {'name': a['name']})
	api(ctx, 'titan_desk.desk.bulk_reject', {'names': [a['name']], 'reason': 'Browser check clean-up'})

	# Pipeline and Today
	pg.goto(B + '/titan-desk/pipeline'); pg.wait_for_timeout(1800)
	check('2/3 Pipeline filters', pg.get_by_text('Quote sent, no reply').count() >= 1 and pg.get_by_text('Documents overdue').count() >= 1)
	pg.screenshot(path=f'{OUT}/30-pipeline.png', full_page=True)
	pg.goto(B + '/titan-desk/today'); pg.wait_for_timeout(1800)
	check('2/3 Today: quotes waiting and documents owed', pg.get_by_text('Quotes waiting for a reply').count() >= 1 and pg.get_by_text('Documents owed').count() >= 1)
	pg.screenshot(path=f'{OUT}/40-today.png', full_page=True)
	pg.evaluate("document.documentElement.dataset.theme='dark'"); pg.wait_for_timeout(300)
	pg.screenshot(path=f'{OUT}/41-today-dark.png', full_page=True)
	api(ctx, 'titan_desk.leads.set_repeat_buyer', {'lead': lead, 'value': 0})
	ctx.close()

	# Mobile, sales user
	sc, sp = session(br, 'sales@titan.test', (390, 844))
	sp.goto(f'{B}/titan-desk/inbox/{lead}'); sp.wait_for_timeout(1800)
	check('mobile: the chat renders with the document actions', sp.get_by_text('Send MTC').count() >= 1)
	check('mobile: no sideways scrolling', sp.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'))
	sp.screenshot(path=f'{OUT}/50-inbox-mobile.png', full_page=True)
	sc.close()
	br.close()

errors = [e for e in errors if 'favicon' not in e and '403' not in e]
check('no browser console errors', not errors)
for e in errors[:10]:
	print('  console:', e[:200])
print(f'{sum(res)}/{len(res)} passed')
sys.exit(0 if all(res) else 1)
