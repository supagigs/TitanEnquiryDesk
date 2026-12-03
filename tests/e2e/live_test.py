"""Inbox updates live: a WhatsApp message that arrives while the Inbox is open shows up without a page refresh.
Run against the staging site only (bench start, realtime server on its port)."""
import sys, time, requests
from playwright.sync_api import sync_playwright
B = 'http://127.0.0.1:8000'
res = []
def check(n, c): res.append(c); print('PASS' if c else 'FAIL', n)
m = requests.Session(); m.post(B + '/api/method/login', data={'usr': 'mirza@titan.test', 'pwd': 'Titan@12345'})
tok = m.get(B + '/titan-desk').text.split("window.csrf_token = '")[1].split("'")[0]
with sync_playwright() as p:
    br = p.chromium.launch(args=['--no-sandbox']); ctx = br.new_context(viewport={'width': 1440, 'height': 900}); pg = ctx.new_page()
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    ws = []; pg.on('websocket', lambda w: ws.append(w.url))
    assert ctx.request.post(B + '/api/method/login', form={'usr': 'mirza@titan.test', 'pwd': 'Titan@12345'}).ok
    pg.add_init_script("localStorage.setItem('titan.toured','1');sessionStorage.setItem('titan.gs.shown','1')")
    pg.goto(B + '/titan-desk/inbox'); pg.wait_for_timeout(2500)
    check('realtime connection opened', any('socket.io' in u for u in ws))
    lead = pg.url.rstrip('/').split('/')[-1]
    if lead == 'inbox':
        lead = m.get(B + '/api/method/titan_desk.desk.get_inbox', params={'view': 'All'}).json()['message'][0]['name']
        pg.goto(B + '/titan-desk/inbox/' + lead); pg.wait_for_timeout(2500)
    text = f'Live check {int(time.time())}: need 25 flanges'
    r = m.post(B + '/api/method/titan_desk.desk.simulate_incoming', json={'lead': lead, 'text': text}, headers={'X-Frappe-CSRF-Token': tok})
    check('message arrives from outside the page', r.ok)
    t0 = time.time(); seen = False
    while time.time() - t0 < 8:
        if pg.locator('.wm2', has_text=text).count(): seen = True; break
        pg.wait_for_timeout(250)
    check(f'new message shows without refresh ({time.time() - t0:.1f}s)', seen)
    pg.screenshot(path='/tmp/live.png')
    check('no page errors', not errs)
    br.close()
print(f'{sum(res)}/{len(res)} passed'); sys.exit(0 if all(res) else 1)
