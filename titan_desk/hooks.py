app_name = "titan_desk"
app_title = "Titan Enquiry Desk"
app_publisher = "Renocrew Solutions LLP"
app_description = "Enquiry inbox, WhatsApp and follow-up workspace for Titan Steel & Engineers"
app_email = "hello@renocrew.com"
app_license = "mit"
required_apps = ["frappe"]

add_to_apps_screen = [
	{
		"name": "titan_desk",
		"logo": "/assets/titan_desk/logo.png",
		"title": "Titan Enquiry Desk",
		"route": "/titan-desk",
		"has_permission": "titan_desk.permissions.has_app_permission",
	}
]

after_install = "titan_desk.install.after_install"
after_migrate = "titan_desk.install.after_migrate"
before_uninstall = "titan_desk.install.before_uninstall"

website_route_rules = [{"from_route": "/titan-desk/<path:app_path>", "to_route": "titan-desk"}]

scheduler_events = {
	"daily": ["titan_desk.retention.purge_old_records", "titan_desk.knowledge.send_review_reminders", "titan_desk.holidays.switch_year"],
	"cron": {
		"*/15 * * * *": ["titan_desk.zoho.scheduled_pull", "titan_desk.followups.run"],
		# 1.1.1: managers notified when an escalation passes the response target; replies scheduled to send later
		"* * * * *": ["titan_desk.escalation.notify_managers", "titan_desk.desk.run_scheduled_sends",
			# 1.1.3: bell alerts for unattended drafts / customer messages (works only every "Check every (minutes)")
			"titan_desk.alerts.run"],
		# 1.1.1 (3): WhatsApp reminders to confirm receipt of emailed documents (business-day based)
		"0 * * * *": ["titan_desk.dispatch.send_document_reminders"],
	},
}

doc_events = {
	# 1.1.2 (Direct chats): validate links a new incoming message CRM left unlinked to the lead that has its number
	"WhatsApp Message": {"validate": "titan_desk.direct.on_message_validate", "after_insert": "titan_desk.events.on_whatsapp_message"},
	"Contact": {"before_validate": "titan_desk.events.on_contact_validate"},
	# 1.1.0 (E2): a test lead is never shared with non-admins (a share would bypass the permission hooks)
	"DocShare": {"after_insert": "titan_desk.events.on_docshare_insert"},
	# A held approval names its WhatsApp Notification as text: keep it right when the notification is renamed
	"WhatsApp Notification": {"after_rename": "titan_desk.events.on_notification_rename"},
	# 1.1.0 security review: customer media frappe_whatsapp's webhook attaches to an incoming WhatsApp Message is private
	"File": {"before_insert": "titan_desk.files.on_file_before_insert", "after_insert": "titan_desk.files.on_file_after_insert"},
	# 1.1.1 (owner, D5b/E1): a document email marked read (opened) shows "Email opened" on that document (not received)
	"Communication": {"on_update": "titan_desk.dispatch.on_communication_update"},
	# 1.1.3 (Holidays): Titan Desk caches Holiday Lists (dispatch.load_holiday_list); any change to one clears it
	"Holiday List": {"on_update": "titan_desk.dispatch.clear_holiday_cache", "on_trash": "titan_desk.dispatch.clear_holiday_cache",
		"after_rename": "titan_desk.dispatch.clear_holiday_cache"},
	# 1.1.2 (Direct chats): when a lead gets a number (insert or mobile / phone change, by anyone), the number's earlier
	# unlinked WhatsApp chats move onto it (titan_desk/direct.py)
	# 1.1.2 (2): FlowForge's auto_send / supersedes_pending flags act when the approval is created
	"Titan Reply Approval": {"after_insert": "titan_desk.autosend.on_approval_insert"},
	"CRM Lead": {"before_insert": "titan_desk.events.on_lead_before_insert", "validate": "titan_desk.events.on_lead_validate", "after_insert": ["titan_desk.events.on_lead_insert", "titan_desk.direct.on_lead_numbers"],
		"on_update": ["titan_desk.events.on_lead_update", "titan_desk.direct.on_lead_numbers"], "on_trash": "titan_desk.events.on_lead_trash"},
}

# Every outgoing WhatsApp message (desk, CRM panel, API) gets its country code checked before it is sent.
# 1.1.0 security review: WhatsApp Notification sends are held as approvals while supervised mode is active (BR13).
override_doctype_class = {"WhatsApp Message": "titan_desk.overrides.TitanWhatsAppMessage",
	"WhatsApp Notification": "titan_desk.overrides.TitanWhatsAppNotification"}

# 1.1.0 (E2, BR9): test leads are hidden from everyone but Titan Desk Admins. Frappe ANDs these with Frappe CRM's own
# CRM Lead rules, so CRM's list and form keep working as before for real leads.
# Records linked to a lead (WhatsApp messages, approvals, desk events) follow the same rule through REST and private file
# downloads; Titan Sales Users additionally see only their own and unassigned leads' records (see permissions.py).
permission_query_conditions = {
	"CRM Lead": "titan_desk.permissions.lead_query_conditions",
	"WhatsApp Message": "titan_desk.permissions.whatsapp_query_conditions",
	"Titan Reply Approval": "titan_desk.permissions.approval_query_conditions",
	"Titan Desk Event": "titan_desk.permissions.event_query_conditions",
}
has_permission = {
	"CRM Lead": "titan_desk.permissions.lead_has_permission",
	"WhatsApp Message": "titan_desk.permissions.related_has_permission",
	"Titan Reply Approval": "titan_desk.permissions.related_has_permission",
	"Titan Desk Event": "titan_desk.permissions.related_has_permission",
}

# 1.1.0 security (owner, 7 Dec 2026): check Meta's signature on the WhatsApp webhook (titan_desk/webhook.py)
override_whitelisted_methods = {"frappe_whatsapp.utils.webhook.webhook": "titan_desk.webhook.webhook",
	# 1.1.1 (owner, D5b): Frappe's email-open tracking image (anonymous): Frappe's handler runs, then the document the
	# opened email carries shows "Email opened" (shown only, owner E1; titan_desk/dispatch.py)
	"frappe.core.doctype.communication.email.mark_email_as_seen": "titan_desk.dispatch.mark_email_as_seen"}
