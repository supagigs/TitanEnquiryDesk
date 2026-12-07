"""Build a read-only review page for a release folder's documents.

The repo files stay the single source: this renders them into one self-contained HTML page
(tabs for the plan, the FlowForge requirements and the source report) to publish for review.

Usage:
    python3 scripts/build_review_page.py [release_folder] [out.html]
Defaults: docs/releases/1.1.0__developer-report-fixes  /tmp/titan-desk-review.html
Needs: pip install markdown
"""

import html
import re
import subprocess
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
REL = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs/releases/1.1.0__developer-report-fixes"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/titan-desk-review.html")

TABS = [
	("plan", "Plan", REL / "plan.md"),
	("flowforge", "FlowForge requirements", REL / "contract.md"),
	("report", "Source report", REL / "research/developer-report/report.md"),
]


def render(path):
	text = path.read_text()
	# The docs indent nested lists by 2 spaces; Python-Markdown needs 4.
	text = re.sub(r"^( +)(?=[-*] |\d+\. )", lambda m: m.group(1) * 2, text, flags=re.M)
	body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
	# Links between repo files don't work on the page: keep their text, drop the link.
	body = re.sub(r'<a href="(?!https?://)[^"]*">(.*?)</a>', r"<span class=\"rl\">\1</span>", body)
	return re.sub(r"<table>", '<div class="scroll"><table>', body).replace("</table>", "</table></div>")


def summary():
	plan = (REL / "plan.md").read_text()
	total = re.search(r"\| \*\*Total\*\* \| \*\*(\d+)\*\* \| \*\*(\d+)\*\* \|", plan)
	items = len(re.findall(r"^\| [A-G]\d+ \| .*?\| (?:Defect|CR) \| .*\| \d+ \|$", plan, re.M))
	status = re.search(r"^Status: (.*)$", (REL / "README.md").read_text(), re.M)
	return items, total.groups() if total else ("?", "?"), status.group(1) if status else ""


def commit():
	try:
		return subprocess.check_output(["git", "-C", str(ROOT), "log", "-1", "--format=%h · %cd", "--date=format:%d %b %Y %H:%M"], text=True).strip()
	except Exception:
		return "unknown"


items, (defect_h, cr_h), status = summary()
panels = "".join(
	f'<section id="{k}" class="doc" role="tabpanel" aria-labelledby="t-{k}"{"" if i == 0 else " hidden"}>{render(p)}</section>'
	for i, (k, _, p) in enumerate(TABS)
)
tabs = "".join(
	f'<button role="tab" id="t-{k}" aria-controls="{k}" aria-selected="{"true" if i == 0 else "false"}" data-k="{k}">{html.escape(label)}</button>'
	for i, (k, label, _) in enumerate(TABS)
)

page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Titan Desk 1.1.0 review</title>
<style>
/* VOICE: a well-set internal memo, plain and exact.
   IDEA: the release folder read as one bound document with tabs.
   PICTURE: the three key numbers up top; the documents below.
   COLOUR and TYPE: black on white, one cobalt accent; Inter-like system sans.
   LAYOUT: one 860px reading column, sticky tab bar, wide tables scroll. */
:root{{color-scheme:light dark;--bg:light-dark(#fff,#111418);--ink:light-dark(#16181d,#e8eaee);--mut:light-dark(#5d6470,#9aa3b0);--line:light-dark(#e3e6eb,#2a3038);--soft:light-dark(#f5f7fa,#191d23);--acc:light-dark(#1240e0,#7f9bff)}}
:root[data-theme=light]{{color-scheme:light}}:root[data-theme=dark]{{color-scheme:dark}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif;overflow-x:clip}}
@media (prefers-reduced-motion:reduce){{*,*::before,*::after{{animation:none!important;transition:none!important}}}}
.wrap{{max-width:900px;margin:0 auto;padding:28px max(4vw,16px) 64px}}
h1{{font-size:clamp(26px,4vw,36px);line-height:1.1;margin:0 0 6px;text-wrap:balance}}
.meta{{color:var(--mut);font-size:14px;margin:0 0 18px}}
.kpi{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:0 0 18px}}
.kpi div{{border:1px solid var(--line);border-radius:12px;padding:12px 14px}}.kpi b{{display:block;font-size:26px;line-height:1.2}}.kpi span{{color:var(--mut);font-size:13.5px}}
.note{{background:var(--soft);border-radius:10px;padding:10px 14px;font-size:14px;color:var(--mut);margin-bottom:18px}}
.tabs{{display:flex;gap:6px;flex-wrap:wrap;position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);z-index:2}}
.tabs button{{font:inherit;font-size:14.5px;min-height:40px;padding:6px 14px;border:1px solid var(--line);border-radius:999px;background:none;color:inherit;cursor:pointer}}
.tabs button[aria-selected=true]{{background:var(--acc);border-color:var(--acc);color:#fff}}
.tabs button:focus-visible{{outline:2px solid var(--acc);outline-offset:2px}}
.doc h1{{font-size:28px;margin:22px 0 8px}}.doc h2{{font-size:21px;margin:30px 0 8px;padding-top:6px;border-top:1px solid var(--line)}}.doc h3{{font-size:17px;margin:22px 0 6px}}
.doc p,.doc li{{max-width:72ch}}.doc code{{font-size:.9em;background:var(--soft);padding:1px 5px;border-radius:5px;overflow-wrap:anywhere}}
.scroll{{overflow-x:auto;margin:10px 0 16px;border:1px solid var(--line);border-radius:10px}}
table{{border-collapse:collapse;width:100%;font-size:14px}}th,td{{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}}th{{background:var(--soft);font-weight:600}}tr:last-child td{{border-bottom:0}}
td:last-child{{white-space:nowrap}}.rl{{color:var(--acc)}}
pre{{overflow-x:auto;background:var(--soft);padding:10px;border-radius:8px}}
@media(max-width:600px){{table{{font-size:13px}}}}
</style></head><body><div class="wrap">
<h1>Titan Desk 1.1.0: plan and FlowForge requirements</h1>
<p class="meta">Read-only review copy · generated from the TitanEnquiryDesk repo ({html.escape(commit())}) · {html.escape(status)}</p>
<div class="kpi"><div><b>{items}</b><span>items in the plan</span></div><div><b>{defect_h} h</b><span>defects (under maintenance)</span></div><div><b>{cr_h} h</b><span>change requests (to price)</span></div></div>
<p class="note">The repo is the source: <code>docs/releases/1.1.0__developer-report-fixes/</code>. Send review comments for the repo; this page is regenerated after each change. Links between repo files show as plain text here.</p>
<nav class="tabs" role="tablist" aria-label="Documents">{tabs}</nav>
{panels}
</div>
<script>
{{
const tabs=[...document.querySelectorAll('[role=tab]')];
function show(k,focus){{tabs.forEach(t=>{{const on=t.dataset.k===k;t.setAttribute('aria-selected',on);document.getElementById(t.dataset.k).hidden=!on;if(on&&focus)t.focus()}});if(location.hash.slice(1)!==k)history.replaceState(null,'','#'+k)}}
tabs.forEach((t,i)=>{{t.onclick=()=>{{show(t.dataset.k);window.scrollTo({{top:0}})}};t.onkeydown=e=>{{if(e.key==='ArrowRight')show(tabs[(i+1)%tabs.length].dataset.k,1);if(e.key==='ArrowLeft')show(tabs[(i-1+tabs.length)%tabs.length].dataset.k,1)}}}});
const h=location.hash.slice(1);if(tabs.some(t=>t.dataset.k===h))show(h);
addEventListener('hashchange',()=>{{const k=location.hash.slice(1);if(tabs.some(t=>t.dataset.k===k))show(k)}});
}}
</script></body></html>
"""
OUT.write_text(page)
print(f"wrote {OUT} ({len(page) // 1024} KB): {items} items, {defect_h} h defects, {cr_h} h change requests")
