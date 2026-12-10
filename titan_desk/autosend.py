"""1.1.2 (2): auto-send and superseded drafts (FlowForge request, 10 Dec 2026; owner answers in plan.md section 2).

FlowForge creates a Titan Reply Approval (desk.create_approval, or a REST insert) with:
- auto_send = 1: Titan Desk sends it at once through its normal approval send path (desk._send_approved), inside the
  WhatsApp 24-hour window only, recorded as Sent by AI (decided by the FlowForge user, titan_by_person = 0). When it
  can't, the approval stays Pending and auto_send_hold says why (the card shows "Not auto-sent: <reason>").
  Supervised mode wins: while it is on, auto-send never sends (BR13).
- supersedes_pending = 1: the lead's older Pending AI drafts become Superseded ("Replaced by a newer reply"), with
  superseded_by naming the new approval. They are never sent and can't be approved (desk.decide_approval refuses).

Both run in the approval's after_insert (hooks.doc_events) and never raise to FlowForge's insert: a failure leaves the
new approval Pending with the error as its hold reason.
"""

import json

import frappe
from frappe.utils import cint, now_datetime

APPROVAL = "Titan Reply Approval"
SUPERSEDED = "Superseded"
SUPERSEDED_NOTE = "Replaced by a newer reply"
# Drafts the desk itself makes are not FlowForge's AI drafts: a supervised-mode hold (held_message / notification) or
# a follow-up scheduler draft is never superseded.
NOT_AI_DRAFT_SOURCES = ("Follow-up scheduler", "Supervised hold")

HOLD_OFF = "auto-send is off in Settings"
HOLD_TEST_ONLY = "auto-send is on for test leads only"
HOLD_ESCALATED = "the lead is escalated"
HOLD_WINDOW = "outside the 24-hour window"
HOLD_PRICE = "it mentions a price"
HOLD_ARCHIVED = "the lead is archived"
HOLD_NOT_FLOWFORGE = "auto-send is for FlowForge replies only"


def _settings():
	return frappe.get_single("Titan Desk Settings")


def _bot_user(s=None):
	"""Who an auto-send is recorded as decided by: the FlowForge API user (Settings), else whoever created it."""
	s = s or _settings()
	return s.get("flowforge_user") or frappe.session.user


def _supervised_reason(s):
	from titan_desk.api import supervised_mode_active
	if not supervised_mode_active(s):
		return None
	end = s.get("supervised_end")
	return f"supervised mode is on until {frappe.utils.getdate(end).strftime('%-d %b %Y')}" if end else "supervised mode is on"


def hold_reason(doc, s=None):
	"""Why this auto_send approval can't go out now (None: it can). Order as the prototype's autoHold: supervised mode,
	Settings, test leads only, escalated, window, price; then the desk's other refusals (conservative, see questions P2)."""
	from titan_desk.desk import _no_lead_held, in_session_window
	s = s or _settings()
	reason = _supervised_reason(s)
	if reason:
		return reason
	if not cint(s.get("auto_send_replies")):
		return HOLD_OFF
	if not doc.lead or _no_lead_held(doc) or doc.get("held_message") or doc.get("notification"):
		return "it is not a FlowForge reply to a lead"
	lead = frappe.db.get_value("CRM Lead", doc.lead, ["titan_is_test", "titan_archived", "titan_ai_status",
		"titan_escalation_reason"], as_dict=True) or frappe._dict()
	if cint(s.get("auto_send_test_only")) and not cint(lead.titan_is_test):
		return HOLD_TEST_ONLY
	ai = lead.titan_ai_status or ""
	if lead.titan_escalation_reason or ai.startswith("Paused (escalated)"):
		return HOLD_ESCALATED
	if doc.channel != "WhatsApp":
		return "auto-send is for WhatsApp replies only"
	if not in_session_window(doc.lead):
		return HOLD_WINDOW
	if cint(doc.get("contains_price")) or cint(doc.get("mentions_price")) or cint(doc.get("is_quote")):
		return HOLD_PRICE
	if cint(lead.titan_archived):
		return HOLD_ARCHIVED
	if ai and ai != "Active":
		return f"the AI is {ai.lower()} on this lead"
	if doc.get("send_after"):
		return "it has a send time set"
	if not _send_text(doc)[1]:
		return "it proposes a template, not a reply text"
	return None


def _send_text(doc):
	"""The text auto-send sends: the Standard option (as Approve with no choice does), else the draft."""
	from titan_desk.desk import _approval_options
	options = _approval_options(doc)
	if options:
		pick = next((o for o in options if o["label"] == "Standard"), None) or options[0]
		return pick["label"], (pick["text"] or "").strip()
	return None, (doc.draft or "").strip()


def on_approval_insert(doc, method=None):
	"""doc_events after_insert of Titan Reply Approval. Never raises."""
	if not (cint(doc.get("auto_send")) or cint(doc.get("supersedes_pending"))):
		return
	if doc.get("held_message") or doc.get("notification") or (doc.status or "Pending") != "Pending":
		return
	# Review 10 Dec 2026: only the FlowForge API user (Settings) may auto-send or retire drafts. A person's
	# create_approval or REST insert with these flags is an ordinary Pending approval (auto_send_hold says why).
	if not _created_by_flowforge(doc):
		if cint(doc.get("auto_send")):
			_set_hold(doc, HOLD_NOT_FLOWFORGE)
		return
	if cint(doc.get("supersedes_pending")) and doc.lead:
		frappe.db.savepoint("titan_supersede")
		try:
			supersede_older(doc)
		except Exception:
			frappe.db.rollback(save_point="titan_supersede")
			frappe.log_error(title="Titan Desk: superseding older drafts failed", reference_doctype=APPROVAL,
				reference_name=doc.name)
	if cint(doc.get("auto_send")):
		auto_send(doc)


def _created_by_flowforge(doc):
	"""The approval is being inserted by the FlowForge API user (checked at insert: the session user, and the owner)."""
	from titan_desk.desk import is_flowforge_user
	return is_flowforge_user(frappe.session.user) and is_flowforge_user(doc.owner or frappe.session.user)


def supersede_older(doc):
	"""The lead's older Pending AI drafts become Superseded, linked to the new approval. Scheduled, Sent, Rejected,
	Failed and supervised-mode holds are left alone; so are other leads' drafts."""
	from titan_desk.desk import _save_approval
	from titan_desk.events import log_event
	rows = frappe.db.sql(f"""select name from `tab{APPROVAL}` where lead=%(lead)s and status='Pending' and name!=%(name)s
		and ifnull(held_message, '')='' and ifnull(notification, '')='' and ifnull(source, '') not in %(skip)s
		and creation <= %(creation)s for update""",
		{"lead": doc.lead, "name": doc.name, "skip": NOT_AI_DRAFT_SOURCES, "creation": doc.creation}, pluck="name")
	user, now = _bot_user(), now_datetime()
	for name in rows:
		old = frappe.get_doc(APPROVAL, name)
		old.update({"status": SUPERSEDED, "superseded_by": doc.name, "send_note": SUPERSEDED_NOTE,
			"decided_by": user, "decided_on": now})
		_save_approval(old)
	if rows:
		log_event("Reply superseded", doc.lead, {"approvals": rows, "superseded_by": doc.name})
	return rows


def _set_hold(doc, reason):
	reason = (reason or "")[:500] or None
	frappe.db.set_value(APPROVAL, doc.name, "auto_send_hold", reason, update_modified=False)
	doc.auto_send_hold = reason


def auto_send(doc):
	"""Send the new approval `doc` now if nothing holds it; otherwise record why it waits. Never raises."""
	from titan_desk.desk import _save_approval, _send_approved
	from titan_desk.events import log_event
	from titan_desk.titan_desk.doctype.titan_reply_approval.titan_reply_approval import desk_write
	s = _settings()
	try:
		reason = hold_reason(doc, s)
	except Exception as e:
		reason = f"it could not be checked ({str(e)[:200]})"
	if reason:
		_set_hold(doc, reason)
		return None
	frappe.db.savepoint("titan_autosend")
	messages = list(frappe.local.message_log or [])
	d = None
	try:
		d = frappe.get_doc(APPROVAL, doc.name, for_update=True)
		chosen, text = _send_text(d)
		d.update({"decided_by": _bot_user(s), "decided_on": now_datetime(), "chosen_option": chosen, "edited": 0,
			"auto_send_hold": None})
		# log_failed=False: a failed auto-send is not a decision (it goes back to Pending), so no "Approval decided" event.
		_send_approved(d, text, None, None, chosen, 0, False, decision="Auto-sent", by_person=False, log_failed=False)
	except Exception as e:
		if _was_sent(d):
			# The message was accepted and only a later step failed: never roll back a send (the approval would go
			# back to Pending and a person could send it a second time).
			frappe.log_error(title="Titan Desk: after auto-send", reference_doctype=APPROVAL, reference_name=doc.name)
		else:
			frappe.db.rollback(save_point="titan_autosend")
			frappe.local.message_log = messages
			frappe.log_error(title="Titan Desk: auto-send failed", reference_doctype=APPROVAL, reference_name=doc.name)
			_set_hold(doc, f"the send failed: {frappe.utils.strip_html(str(e))[:300] or 'error'}")
			return None
	if d.status != "Sent":
		# The send failed (_send_approved marked it Failed and rolled its own writes back): it stays Pending with the
		# error as the reason.
		error = d.reject_reason or "the send failed"
		d.update({"status": "Pending", "reject_reason": None, "decided_by": None, "decided_on": None,
			"chosen_option": None, "auto_send_hold": f"the send failed: {error}"[:500]})
		try:
			_save_approval(d)
		except Exception:
			frappe.log_error(title="Titan Desk: auto-send failed", reference_doctype=APPROVAL, reference_name=doc.name)
			frappe.db.set_value(APPROVAL, doc.name, {k: d.get(k) for k in ("status", "reject_reason", "decided_by",
				"decided_on", "chosen_option", "auto_send_hold")}, update_modified=False)
	else:
		# After the send: a failure here is logged, never rolled back.
		try:
			log_event("Reply auto-sent", d.lead, {"approval": d.name, "message": d.sent_message, "by": d.decided_by})
		except Exception:
			frappe.log_error(title="Titan Desk: after auto-send", reference_doctype=APPROVAL, reference_name=doc.name)
	frappe.local.message_log = messages
	# The caller (create_approval / REST insert) returns `doc`: show it as it now is.
	for k in ("status", "decided_by", "decided_on", "chosen_option", "edited", "sent_text", "sent_message", "template",
			"reject_reason", "auto_send_hold", "send_note", "modified"):
		doc.set(k, d.get(k))
	return d.status


def _was_sent(d):
	"""The send went out (the approval reached Sent with its message), whatever failed afterwards."""
	return bool(d is not None and d.get("status") == "Sent" and d.get("sent_message"))


def mark_auto_sent(lead, msgs):
	"""get_conversation: flag the outgoing WhatsApp messages an auto-send sent (chat label "AI assistant · auto-sent")."""
	# Only approvals auto_send() itself sent (it logs "Reply auto-sent" with the approval), not an auto_send approval
	# that was held and later approved by a person (D, 10 Dec 2026 review).
	approvals = set()
	for (data,) in frappe.db.sql("""select data from `tabTitan Desk Event` where lead = %s and event = 'Reply auto-sent'""", lead):
		try:
			approvals.add(json.loads(data or "{}").get("approval"))
		except Exception:
			pass
	approvals.discard(None)
	sent = set(frappe.get_all(APPROVAL, filters={"name": ["in", list(approvals)], "status": "Sent"}, pluck="sent_message")) if approvals else set()
	for m in msgs:
		m["auto_sent"] = bool(m.get("out") and m.get("channel") == "WhatsApp" and m.get("name") in sent)
	return msgs


def get_settings_values(s=None):
	s = s or _settings()
	return {"auto_send_replies": cint(s.get("auto_send_replies")), "auto_send_test_only": cint(s.get("auto_send_test_only"))}
