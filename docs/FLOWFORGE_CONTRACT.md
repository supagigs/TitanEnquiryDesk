# FlowForge integration contract

The desk works without FlowForge. FlowForge plugs in through documents and functions only; no desk code changes needed.

| FlowForge needs to… | Use |
|---|---|
| Create/update leads from live Zoho | `titan_desk.zoho.upsert_lead_from_zoho(z: dict, direction="Pull")` with keys `zoho_id, company, contact_name, mobile, email, lead_source, description`; idempotent on `zoho_id` |
| Replace the Zoho simulator | Implement `ZohoClient` (`list_leads`, `list_modified_since`, `push_lead`) and return it from `titan_desk.zoho.get_client()` when Zoho mode is Live |
| React to desk activity | DocType events on **Titan Desk Event** (`event`: Lead created, Message in/out, Taken over, AI paused/resumed, Assigned, Stage changed, Escalated, Approval decided, Call booked) |
| Propose an AI reply | Insert **Titan Reply Approval** (`lead`, `channel`, `draft`, `source` = run ID); the desk sends it when approved |
| Send directly (after supervised mode) | Insert an Outgoing **WhatsApp Message** linked to the CRM Lead; respect the 24 h rule (`titan_desk.desk.in_session_window(lead)`) |
| Write AI results | CRM Lead fields `lead_temperature`, `titan_product_line`, `titan_spec_json`, `titan_spec_completeness`, `titan_ai_summary`, `titan_escalation_reason` |
| Respect people | Only act when `titan_ai_status == "Active"`; any human reply or take over sets it to a Paused value |

## Added in 1.0.0

| Need | Use |
|---|---|
| **Phone numbers** | Send lead and contact numbers in any format; the desk stores them with the country code (+91 when missing). Unclear values (two numbers in one field) are kept as sent and WhatsApp will refuse them |
| **Access** | Both calls below need a user with Titan Desk Admin or Titan Sales Manager. Give FlowForge its own API user with Titan Desk Admin |
| Read the shared rules (business hours, cadence, supervised mode and end date, automation sources, default escalation user, Zoho owner map and fallback, WhatsApp mode) | `GET /api/method/titan_desk.api.get_automation_settings` |
| Queue a draft for a person to approve | `POST titan_desk.desk.create_approval(lead, draft, channel="WhatsApp"\|"Email", flowforge_run_id)` — idempotent on `flowforge_run_id`; the desk sends on approve and sets status Sent or Failed (reason in `reject_reason`) |
| Enquiry text and source reference at intake | CRM Lead fields `titan_enquiry_message`, `titan_source_ref` |
| HOT/WARM/COLD | CRM Lead `lead_temperature` (Hot / Warm / Cold). Setting it to Hot fires the desk's "Hot lead" escalation rule |
| Lead owner from Zoho | Apply `zoho_owner_map` from the settings API; use `zoho_fallback_user` when no match |
| Approved answers | `titan_desk.desk.get_product_knowledge(product_line=None, active_only=1)` |
| Phone numbers | The desk normalises `mobile_no`/`phone` to E.164 on every save; match on the normalised value |
| Who automates | When `automation_engine` = FlowForge the desk sends no follow-ups and does not pull Zoho; keyword escalation rules still run on incoming WhatsApp messages |
