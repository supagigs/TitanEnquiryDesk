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
| **Phone numbers** | Send lead and contact numbers in any format. Set CRM Lead `titan_country` (a Country name, e.g. "United Arab Emirates") when the source gives a country. The desk adds the country code from: lead Country → the lead's Organization address country → Default country in Titan Desk Settings (India). Contacts use their address country. Numbers already starting with + or 00 keep their code. Unclear values (two numbers in one field) are kept as sent and WhatsApp will refuse them |
| **Access** | The settings, approval and knowledge calls below need a user with Titan Desk Admin or Titan Sales Manager. Give FlowForge its own API user with Titan Desk Admin |
| Read the shared rules (business hours, cadence, supervised mode and end date, automation sources, default escalation user, Zoho owner map and fallback, WhatsApp mode) | `GET /api/method/titan_desk.api.get_automation_settings` |
| Queue a draft for a person to approve | `POST titan_desk.desk.create_approval(lead, draft, channel="WhatsApp"\|"Email", flowforge_run_id)` — idempotent on `flowforge_run_id`; the desk sends on approve and sets status Sent or Failed (reason in `reject_reason`) |
| Enquiry text and source reference at intake | CRM Lead fields `titan_enquiry_message`, `titan_source_ref` |
| HOT/WARM/COLD | CRM Lead `lead_temperature` (Hot / Warm / Cold). Setting it to Hot fires the desk's "Hot lead" escalation rule |
| Lead owner from Zoho | Apply `zoho_owner_map` from the settings API; use `zoho_fallback_user` when no match |
| Knowledge to answer customers | `GET titan_desk.knowledge.get_for_automation(item_code=None, query=None, product_line=None)` returns active entries (FAQ, Product note, Document, Policy; `customer_facing` says whether it may be quoted or sent; documents carry a private `attachment` URL readable with the API user) and, from ERPNext, matching items with specs, variants, stock (`available_qty` per warehouse) and prices. **Prices are internal** (`prices_internal: true`): any reply that contains a price must be queued with `create_approval`, never sent directly. The "Price asked" escalation rule stays on |
| Phone numbers | The desk stores `mobile_no`/`phone` with the country code on every save; match on the stored value |
| Who automates | When `automation_engine` = FlowForge the desk sends no follow-ups and does not pull Zoho; keyword escalation rules still run on incoming WhatsApp messages |

## Planned for 1.1.0

See the FlowForge requirements for 1.1.0 [../1.1.0__developer-report-fixes/contract.md](../1.1.0__developer-report-fixes/contract.md): what the automations must achieve with Titan Desk 1.1.0 (approval proposals with options and template purposes, English and original text, ignored messages, knowledge found by meaning, timing read from Titan Desk).
