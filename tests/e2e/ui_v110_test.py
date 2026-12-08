"""1.1.0 browser checks (staging only). Run after http_test.py and http_v110_test.py.
Screenshots go to /tmp by default; OUT=docs/releases/1.1.0__developer-report-fixes/screenshots to refresh the release set."""
import json
import os
import sys

from playwright.sync_api import sync_playwright

B = 'http://127.0.0.1:8000'
OUT = os.environ.get('OUT', '/tmp/titan-desk-110')
os.makedirs(OUT, exist_ok=True)
errors, res = [], []


def check(n, c):
	res.append(bool(c))
	print('PASS' if c else 'FAIL', n)


def api(ctx, method, data=None, get=False):
	if get:
		return ctx.request.get(f'{B}/api/method/{method}', params=data or {}).json().get('message')
	tok = ctx._tok
	r = ctx.request.post(f'{B}/api/method/{method}', data=json.dumps(data or {}), headers={'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': tok})
	return r.json().get('message')


def session(br, user, vp=(1440, 900)):
	ctx = br.new_context(viewport={'width': vp[0], 'height': vp[1]})
	assert ctx.request.post(B + '/api/method/login', form={'usr': user, 'pwd': 'Titan@12345'}).ok
	html = ctx.request.get(B + '/titan-desk').text()
	ctx._tok = html.split("window.csrf_token = '")[1].split("'")[0]
	pg = ctx.new_page()
	pg.add_init_script("localStorage.setItem('titan.toured','1');sessionStorage.setItem('titan.gsShown','1')")
	pg.on('console', lambda m: m.type == 'error' and errors.append(m.text))
	pg.on('pageerror', lambda e: errors.append(str(e)))
	return ctx, pg


with sync_playwright() as p:
	br = p.chromium.launch(args=['--no-sandbox'])
	ctx, pg = session(br, 'mirza@titan.test')
	inbox = api(ctx, 'titan_desk.desk.get_inbox', {'view': 'All'}, get=True)
	lead = next(l['name'] for l in inbox if l['organization'] == 'Vardhan Valves')
	stale = [x['name'] for x in api(ctx, 'titan_desk.desk.get_approvals', get=True) if x['lead'] == lead]
	if stale:
		api(ctx, 'titan_desk.desk.bulk_reject', {'names': stale, 'reason': 'Earlier test run'})

	# G15 sidebar + G10 banner
	pg.goto(B + '/titan-desk/today'); pg.wait_for_timeout(1500)
	side = pg.locator('aside.side').inner_text()
	order = [side.find(x) for x in ('Today', 'Calendar', 'Inbox', 'Pipeline', 'Approvals', 'FlowForge', 'WhatsApp', 'Knowledge', 'Settings')]
	check('G15 sidebar sections in the approved order', all(i >= 0 for i in order) and order == sorted(order))
	check('G15 groups Sell / Automate / Run', all(g.lower() in side.lower() for g in ('Sell', 'Automate', 'Run')))
	boot = api(ctx, 'titan_desk.api.get_boot', get=True)
	check('G10 supervised banner shown while supervised mode is on', (pg.locator('.td-supb').count() >= 1) == bool(boot['supervised_mode']))
	check('G13 Today escalations card', pg.locator('text=Escalations this week').count() == 1)
	pg.screenshot(path=f'{OUT}/10-today-escalations.png', full_page=True)

	# Inbox: header, menu, keep AI, image, approval card, view original, activity
	api(ctx, 'titan_desk.desk.simulate_incoming', {'lead': lead, 'text': 'Kindly share the price for 40 flanges'})
	opts = [{'label': 'Short', 'text': 'Thanks, we will quote today.'}, {'label': 'Standard', 'text': 'Thanks for the drawing — we will send the quote today.'},
		{'label': 'Detailed', 'text': 'Thanks for the drawing. We will send the quote today with the 3.1 certificate.'}]
	api(ctx, 'titan_desk.desk.create_approval', {'lead': lead, 'options': opts, 'contains_price': 1})
	pg.goto(f'{B}/titan-desk/inbox/{lead}'); pg.wait_for_timeout(2000)
	check('B2 header shows one state-based button (Mark handled)', pg.locator('.wch button', has_text='Mark handled').count() == 1)
	pg.click('.imore-btn'); pg.wait_for_timeout(300)
	menu = pg.locator('.imore-menu').inner_text()
	check('B2 ⋯ menu has Take over and Archive', 'Take over' in menu and 'Archive' in menu)
	pg.keyboard.press('Escape'); pg.wait_for_timeout(200)
	check('⋯ menu closes on Escape', pg.locator('.imore-menu').count() == 0)
	check('B4 keep-AI box unticked on an escalated lead', not pg.get_by_role('checkbox', name='AI keeps handling this lead').is_checked())
	check('G3 photo shown as a thumbnail', pg.locator('.iimg').count() >= 1)
	check('C3 approval card above the composer with three option tabs', pg.locator('.thr .apc [role=tab]').count() == 3)
	check('C2 price warning on the card', pg.locator('.thr .apc', has_text='Contains a price').count() == 1)
	check('G5 summary and reason at the top of the sheet', pg.locator('.ictx').count() >= 1)
	check('G1 activity list', pg.locator('.iact').count() >= 1)
	pg.screenshot(path=f'{OUT}/20-inbox-approval.png', full_page=True)
	pg.locator('.thr .apc [role=tab]', has_text='Detailed').click()
	pg.locator('.thr .apc textarea').fill('Thanks for the drawing. Quote today, with the 3.1 certificate.')
	check('C2 edited option is marked', pg.locator('.thr .apc .ap-ed').count() == 1)
	pg.locator('.thr .apc').get_by_role('button', name='Approve & send', exact=True).click(); pg.wait_for_timeout(1800)
	check('C2 approved option appears in the chat', pg.locator('.msgs', has_text='Quote today, with the 3.1 certificate').count() == 1 and pg.locator('.thr .apc').count() == 0)
	pg.locator('.wch button', has_text='Mark handled').click(); pg.wait_for_timeout(1500)
	check('B2 Mark handled turns the button into Pause AI', pg.locator('.wch button', has_text='Pause AI').count() == 1)
	check('B4 keep-AI box ticked once the lead is not escalated', pg.get_by_role('checkbox', name='AI keeps handling this lead').is_checked())

	# Approvals page
	a = api(ctx, 'titan_desk.desk.create_approval', {'lead': lead, 'draft': 'Shall we call you at 4 pm?'})
	pg.goto(B + '/titan-desk/approvals'); pg.wait_for_timeout(1800)
	check('C3 approvals page shows cards', pg.locator('.apc').count() >= 1)
	check('C5 managers get bulk select', pg.locator('.apsel').count() >= 1)
	check('E2 admins get the Test leads filter', pg.locator('.apf', has_text='Test').count() >= 1)
	pg.screenshot(path=f'{OUT}/30-approvals.png', full_page=True)
	card = pg.locator('.apc').first  # newest first: the draft created above (its text sits in the edit box)
	card.locator('button', has_text='Reject').click(); card.locator('input[required]').fill('Call already booked'); card.locator('.ap-rej button.ap-danger').click()
	pg.wait_for_timeout(1500)
	check('B1 reject with a reason, inline', api(ctx, 'titan_desk.desk.get_approvals', {'status': 'Rejected'}, get=True)[0]['name'] == a['name'])

	# Pipeline
	pg.goto(B + '/titan-desk/pipeline'); pg.wait_for_timeout(1800)
	check('G2 pipeline filters', pg.locator('.td-chips').count() >= 1 and pg.locator('select').count() >= 2)
	check('G2 cards show requirement %', pg.locator('.board').inner_text().count('%') >= 1)
	pg.screenshot(path=f'{OUT}/40-pipeline.png', full_page=True)

	# Knowledge: own scroll, review due
	pg.goto(B + '/titan-desk/knowledge'); pg.wait_for_timeout(1800)
	ov = pg.evaluate("getComputedStyle(document.querySelector('.kb-scroll')).overflowY")
	check('F3 catalogue list scrolls inside its panel', ov in ('auto', 'scroll'))
	pg.locator('.catrow').first.click(); pg.wait_for_timeout(1000)
	check('F2 item shows the Titan catalogue fields', 'Titan catalogue' in pg.locator('.kb-det').inner_text())
	pg.screenshot(path=f'{OUT}/50-knowledge.png')
	pg.click('.kbtabs >> text=FAQs'); pg.wait_for_timeout(1000)
	check('G8 Review due filter', pg.locator('.kb-due').count() == 1)
	check('F3 FAQs: title list with its own scroll and a detail panel', pg.locator('.kb-entries .kbentry').count() >= 1 and pg.locator('.kb-edet').count() == 1
		and pg.evaluate("getComputedStyle(document.querySelector('.kb-entries .kb-scroll')).overflowY") in ('auto', 'scroll'))
	pg.screenshot(path=f'{OUT}/51-knowledge-faqs.png')

	# WhatsApp templates by purpose, Settings, FlowForge
	pg.goto(B + '/titan-desk/whatsapp'); pg.wait_for_timeout(1800)
	check('C4 templates with Used for', pg.locator('text=Templates and what they\'re used for').count() == 1)
	pg.screenshot(path=f'{OUT}/60-whatsapp.png', full_page=True)
	pg.goto(B + '/titan-desk/settings'); pg.wait_for_timeout(1800)
	check('G16 Escalations card with managers', pg.locator('#st-esc').count() == 1 and 'every Titan Sales Manager' in pg.locator('.wrap').inner_text())
	check('E2 test numbers card for admins', pg.locator('#st-test').count() == 1)
	pg.screenshot(path=f'{OUT}/70-settings.png', full_page=True)
	pg.goto(B + '/titan-desk/flowforge'); pg.wait_for_timeout(1500)
	check('G14 FlowForge page shows its notice', pg.locator('.wrap').inner_text().strip() != '' and pg.locator('.err').count() == 0)
	pg.screenshot(path=f'{OUT}/80-flowforge.png', full_page=True)
	pg.evaluate("document.documentElement.dataset.theme='dark'"); pg.goto(B + '/titan-desk/approvals'); pg.wait_for_timeout(1200)
	pg.evaluate("document.documentElement.dataset.theme='dark'"); pg.wait_for_timeout(300); pg.screenshot(path=f'{OUT}/31-approvals-dark.png', full_page=True)
	ctx.close()

	# Sales user: no FlowForge, read-only settings; mobile inbox
	sc, sp = session(br, 'sales@titan.test', (390, 844))
	sp.goto(B + '/titan-desk/today'); sp.wait_for_timeout(1500)
	check('G14 sales user has no FlowForge item', 'FlowForge' not in sp.locator('aside.side').inner_text())
	sp.goto(B + '/titan-desk/flowforge'); sp.wait_for_timeout(1200)
	check('G14 FlowForge route refused or redirected for sales', '/flowforge' not in sp.url or sp.locator('text=FlowForge').count() == 0 or sp.locator('.err, .empty').count() >= 1)
	sp.goto(B + '/titan-desk/settings'); sp.wait_for_timeout(1500)
	check('Settings read-only for sales (no test numbers)', sp.locator('#st-test').count() == 0)
	sp.goto(f'{B}/titan-desk/inbox/{lead}'); sp.wait_for_timeout(1800)
	check('mobile inbox renders the chat', sp.locator('.wm2').count() >= 1)
	sp.screenshot(path=f'{OUT}/21-inbox-mobile.png', full_page=True)
	sc.close()
	br.close()

errors = [e for e in errors if 'favicon' not in e and '403' not in e]
check('no browser console errors', not errors)
for e in errors[:10]:
	print('  console:', e[:200])
print(f'{sum(res)}/{len(res)} passed')
sys.exit(0 if all(res) else 1)
