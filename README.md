# Titan Enquiry Desk (`titan_desk`)

Enquiry inbox, WhatsApp chat and follow-up workspace for Titan Steel & Engineers, built on Frappe 16, Frappe CRM and `frappe_whatsapp`.

- Docs: [docs/README.md](docs/README.md) (index of releases, plans, reports and guides) · UI prototype: [prototype/](prototype/)
- Required apps: `frappe` 16.x. Optional at runtime: `crm` (CRM Lead), `frappe_whatsapp`, `erpnext` 16 (knowledge base catalogue: items, prices, stock).
- Zoho CRM sync is **simulated** in this release (`Titan Desk Settings → Zoho mode = Simulated`); live sync will come from FlowForge.

```bash
bench get-app https://github.com/supagigs/TitanEnquiryDesk.git
bench --site <site> install-app titan_desk
```
