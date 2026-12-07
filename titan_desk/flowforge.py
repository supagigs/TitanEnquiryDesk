"""FlowForge page (1.1.0, G14, BR22): a read-only view of Titan's FlowForge workflows and agents.

FlowForge's app name and its DocType and field names for workflows, runs and agents are not confirmed yet (open owner
question G14). Nothing is guessed: until MAPPING is filled in, the page says so. Once the names are confirmed, fill in
MAPPING and the reader below starts working; shape_overview() does the rest and is unit-tested with fake rows.
"""

import frappe
from frappe.utils import add_days, get_datetime, now_datetime

from titan_desk.permissions import require_manager

# Fill in once FlowForge's record names are confirmed. Expected keys (all values are names in FlowForge's schema):
# {
#   "app": "<app name>", "open_url": "/<flowforge page>",
#   "workflow": {"doctype": ..., "id": ..., "name": ..., "trigger": ..., "enabled": ..., "filters": {<only Titan's workflows>}},
#   "run": {"doctype": ..., "workflow": ..., "at": ..., "status": ..., "success": [<status values meaning success>],
#           "link": "/app/<run route>/{name}"},
#   "agent": {"doctype": ..., "name": ..., "model": ..., "skills": <field holding the skills, or None>, "filters": {...}},
# }
MAPPING = None

NOT_CONFIGURED = ("FlowForge's workflows can't be shown yet: the desk needs FlowForge's record names, which are still "
	"to be confirmed. Nothing else is affected.")


def shape_overview(workflows, runs, agents, mapping, now=None):
	"""Turn FlowForge rows (dicts keyed by FlowForge's own field names) into the page's shape."""
	now = get_datetime(now or now_datetime())
	since = add_days(now, -7)
	wf, rn, ag = mapping["workflow"], mapping["run"], mapping["agent"]
	success = set(rn.get("success") or [])
	by_wf = {}
	for r in runs:
		by_wf.setdefault(r.get(rn["workflow"]), []).append(r)
	out = []
	for w in workflows:
		wid = w.get(wf["id"])
		wruns = sorted(by_wf.get(wid, []), key=lambda r: get_datetime(r.get(rn["at"])), reverse=True)
		last = wruns[0] if wruns else None
		recent = [r for r in wruns if get_datetime(r.get(rn["at"])) >= since]
		ok = [r for r in recent if r.get(rn["status"]) in success]
		failed = [r for r in recent if r.get(rn["status"]) not in success]
		out.append({
			"id": wid, "name": w.get(wf["name"]), "trigger": w.get(wf["trigger"]), "enabled": bool(w.get(wf["enabled"])),
			"last_run": last.get(rn["at"]) if last else None, "last_result": last.get(rn["status"]) if last else None,
			"runs_7d": len(recent), "success_rate_7d": round(100 * len(ok) / len(recent)) if recent else None,
			"failures": [{"run": r.get("name"), "at": r.get(rn["at"]),
				"link": rn["link"].format(name=r.get("name")) if rn.get("link") else None} for r in failed[:10]],
		})
	agents_out = []
	for a in agents:
		skills = a.get(ag["skills"]) if ag.get("skills") else None
		if isinstance(skills, str):
			skills = [s.strip() for s in skills.replace(",", "\n").splitlines() if s.strip()]
		agents_out.append({"name": a.get(ag["name"]), "model": a.get(ag["model"]), "skills": list(skills or [])})
	return {"workflows": out, "agents": agents_out}


def _read(mapping):
	wf, rn, ag = mapping["workflow"], mapping["run"], mapping["agent"]
	workflows = frappe.get_all(wf["doctype"], filters=wf.get("filters") or {}, fields=["*"])
	ids = [w.get(wf["id"]) for w in workflows]
	runs = frappe.get_all(rn["doctype"], filters={rn["workflow"]: ["in", ids or [""]]}, fields=["*"],
		order_by=f"{rn['at']} desc", limit=2000) if ids else []
	agents = frappe.get_all(ag["doctype"], filters=ag.get("filters") or {}, fields=["*"])
	return workflows, runs, agents


@frappe.whitelist()
def get_flowforge_overview():
	"""Managers and admins (BR22). Read-only."""
	require_manager()
	empty = {"workflows": [], "agents": []}
	if not MAPPING:
		return {"installed": False, "configured": False, "notice": NOT_CONFIGURED, "open_url": None, **empty}
	if MAPPING.get("app") not in frappe.get_installed_apps():
		return {"installed": False, "configured": True, "notice": "FlowForge isn't installed on this site.", "open_url": None, **empty}
	return {"installed": True, "configured": True, "notice": None, "open_url": MAPPING.get("open_url"),
		**shape_overview(*_read(MAPPING), MAPPING)}
