"""FlowForge page (1.1.0, G14, BR22): a read-only list of FlowForge's workflows on this site.

Record names from the FlowForge repo (supagigs/flowforge): app "flowforge", workflows FF Workflow, runs FF Execution.
Owner decisions (7 Dec 2026): list every workflow on the site (FlowForge on Titan's site runs only Titan's automations);
workflows only, no agents or skills.
"""

import json

import frappe
from frappe.utils import add_days, get_datetime, now_datetime

from titan_desk.permissions import require_manager

# Computed keys (prefixed _) are filled in _read() from FlowForge's own fields.
MAPPING = {
	"app": "flowforge", "open_url": "/flowforge/workflows",
	"workflow": {"doctype": "FF Workflow", "id": "name", "name": "workflow_name", "trigger": "_trigger", "enabled": "_enabled",
		"fields": ["name", "workflow_name", "status", "graph"], "filters": {}},
	"run": {"doctype": "FF Execution", "workflow": "workflow", "at": "_at", "status": "status",
		"fields": ["name", "workflow", "status", "started_at", "creation"], "filters": {"is_test": 0},  # test runs left out
		"success": ["Succeeded", "Succeeded with warnings"],
		# Queued, running and waiting runs are neither a success nor a failure yet; a cancelled run is neither either
		"pending": ["Queued", "Running", "Waiting", "Waiting for approval", "Cancelled"],
		"link": "/flowforge/executions?run={name}"},
}

TRIGGER_LABELS = {"doctype_event": "Record event", "schedule": "Schedule", "webhook": "Webhook", "manual": "Manual",
	"app_event": "App event"}


def trigger_label(graph):
	"""A short description of the workflow's trigger step(s), from its graph (FlowForge graph format 2)."""
	try:
		g = json.loads(graph) if isinstance(graph, str) else (graph or {})
	except Exception:
		return None
	out = []
	for n in g.get("nodes") or []:
		if n.get("kind") != "trigger":
			continue
		cfg = n.get("cfg") or {}
		t = cfg.get("type")
		label = TRIGGER_LABELS.get(t, t or "Trigger")
		if t == "doctype_event" and cfg.get("doctype"):
			label += f": {cfg.get('doctype')} ({str(cfg.get('event') or '').replace('_', ' ')})"
		elif t == "schedule" and cfg.get("cron"):
			label += f": {cfg.get('cron')}"
		elif t == "app_event" and cfg.get("connector"):
			label += f": {cfg.get('connector')} {cfg.get('trigger') or ''}".rstrip()
		out.append(label)
	return ", ".join(out) or None


NOT_CONFIGURED = ("FlowForge's workflows can't be shown yet: the desk needs FlowForge's record names, which are still "
	"to be confirmed. Nothing else is affected.")


def shape_overview(workflows, runs, mapping, now=None):
	"""Turn FlowForge rows (dicts keyed by FlowForge's own field names) into the page's shape."""
	now = get_datetime(now or now_datetime())
	since = add_days(now, -7)
	wf, rn = mapping["workflow"], mapping["run"]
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
		pending = set(rn.get("pending") or [])
		done = [r for r in recent if r.get(rn["status"]) not in pending]
		ok = [r for r in done if r.get(rn["status"]) in success]
		failed = [r for r in done if r.get(rn["status"]) not in success]
		out.append({
			"id": wid, "name": w.get(wf["name"]), "trigger": w.get(wf["trigger"]), "enabled": bool(w.get(wf["enabled"])),
			"last_run": last.get(rn["at"]) if last else None, "last_result": last.get(rn["status"]) if last else None,
			"runs_7d": len(recent), "success_rate_7d": round(100 * len(ok) / len(done)) if done else None,
			"failures": [{"run": r.get("name"), "at": r.get(rn["at"]),
				"link": rn["link"].format(name=r.get("name")) if rn.get("link") else None} for r in failed[:10]],
		})
	return {"workflows": out}


def _read(mapping):
	wf, rn = mapping["workflow"], mapping["run"]
	workflows = frappe.get_all(wf["doctype"], filters=wf.get("filters") or {}, fields=wf["fields"], order_by="workflow_name asc")
	for w in workflows:
		w["_trigger"] = trigger_label(w.pop("graph", None))
		w["_enabled"] = w.get("status") == "Active"
	ids = [w.get(wf["id"]) for w in workflows]
	since = add_days(now_datetime(), -7)
	runs = frappe.get_all(rn["doctype"], filters={**(rn.get("filters") or {}), rn["workflow"]: ["in", ids], "creation": [">=", since]}, fields=rn["fields"],
		order_by="creation desc", limit=5000) if ids else []
	# the last run of each workflow, even if it is older than 7 days
	have = {r.workflow for r in runs}
	for wid in ids:
		if wid not in have:
			runs += frappe.get_all(rn["doctype"], filters={**(rn.get("filters") or {}), rn["workflow"]: wid}, fields=rn["fields"], order_by="creation desc", limit=1)
	for r in runs:
		r["_at"] = r.get("started_at") or r.get("creation")
	return workflows, runs


@frappe.whitelist()
def get_flowforge_overview():
	"""Managers and admins (BR22). Read-only."""
	require_manager()
	empty = {"workflows": []}
	if not MAPPING:
		return {"installed": False, "configured": False, "notice": NOT_CONFIGURED, "open_url": None, **empty}
	if MAPPING.get("app") not in frappe.get_installed_apps():
		return {"installed": False, "configured": True, "notice": "FlowForge isn't installed on this site.", "open_url": None, **empty}
	return {"installed": True, "configured": True, "notice": None, "open_url": MAPPING.get("open_url"),
		**shape_overview(*_read(MAPPING), MAPPING)}
