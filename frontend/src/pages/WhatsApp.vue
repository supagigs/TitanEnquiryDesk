<template>
  <h2 class="hello" style="margin-top:0">WhatsApp Business</h2>
  <p class="lede">Runs on the WhatsApp app installed on this site and Meta's WhatsApp Cloud API.</p>
  <div v-if="error" class="err">{{ error }}</div>
  <div v-else-if="!d"><div class="skel" v-for="n in 3" :key="n"></div></div>
  <template v-else>
    <div v-if="!d.installed" class="note warn">The WhatsApp app is not installed on this site.</div>
    <template v-else>
      <div v-if="d.mode === 'Simulated'" class="note"><span>ⓘ</span><span>Simulated mode: messages are saved and every automation runs as usual, but nothing is sent to Meta. Switch to Live in Titan Desk Settings once the Meta business is verified.</span></div>
      <div v-if="d.webhook_secret === 'unreadable'" class="note err" role="alert"><span>⚠</span><span>The stored <b>Meta app secret</b> can't be read, so incoming WhatsApp messages are being refused. A Titan Desk Admin enters it again in <a href="/app/titan-desk-settings">Titan Desk Settings</a>.</span></div>
      <div v-else-if="d.webhook_signed === false" class="note warn" role="note"><span>⚠</span><span>The WhatsApp webhook can't check that messages really come from Meta yet. A Titan Desk Admin enters the <b>Meta app secret</b> in <a href="/app/titan-desk-settings">Titan Desk Settings</a>.</span></div>
      <div v-if="d.other_autoreply" class="note warn"><span>⚠</span><span>Another app may also auto-reply on this number. Check the WhatsApp chatbot app so customers don't get two answers.</span></div>
      <div class="kpis">
        <div class="kpi"><span class="mut">Accounts</span><b>{{ (d.accounts || []).length }}</b></div>
        <div class="kpi"><span class="mut">Approved templates</span><b>{{ approvedCount }}/{{ tplList.length }}</b></div>
        <div class="kpi"><span class="mut">Today in / out</span><b>{{ d.today?.in ?? 0 }} / {{ d.today?.out ?? 0 }}</b></div>
        <div class="kpi"><span class="mut">Failed today</span><b>{{ d.today?.failed ?? 0 }}</b></div>
      </div>
      <div class="two" style="margin-top:0">
        <div class="card pad"><h2 style="font-size:18px">How it works</h2><ol class="mut" style="padding-left:18px;line-height:1.7;margin-bottom:0">
          <li>Meta sends customer messages to the site's webhook; each becomes a WhatsApp message linked to the CRM lead.</li>
          <li>The desk checks escalation rules on every incoming message and resets follow-ups.</li>
          <li>Replies are sent by creating an outgoing WhatsApp message.</li>
          <li>Meta reports Sent, Delivered, Read or Failed back on each message.</li></ol></div>
        <div class="card pad"><h2 style="font-size:18px">The 24-hour rule</h2>
          <p class="mut" style="margin:6px 0 0">Within 24 hours of the customer's last message, free text can be sent. Outside that window only an <b>approved template</b> can be sent, so welcomes and late follow-ups use the templates below, with the lead's details filled in.</p></div>
      </div>

      <div class="card" style="margin-top:14px" data-tour="templates">
        <div class="hd" style="flex-wrap:wrap;gap:10px">
          <div><h2 style="font-size:18px">Templates and what they're used for</h2>
            <div class="mut sm">Give each purpose one template and map its placeholders to lead fields. Approvers see the filled preview.{{ canEdit ? '' : ' Only Sales Managers can change these.' }}</div></div>
          <a href="/app/whatsapp-templates" class="td-btnlink sec">Manage templates</a>
        </div>
        <div v-if="tpErr" class="err" style="margin:12px 16px">Template purposes could not be loaded: {{ tpErr }}</div>
        <div class="wa-scroll">
          <table class="wa-tt">
            <thead><tr><th>Template</th><th>Meta status</th><th>Used for</th><th>Placeholders → lead fields</th><th>Preview</th><th v-if="canEdit"><span class="sr">Actions</span></th></tr></thead>
            <tbody>
              <tr v-for="t in tplList" :key="t.name">
                <td><code>{{ t.template_name || t.name }}</code><div class="mut sm">{{ [t.category, t.language_code].filter(Boolean).join(' · ') }}</div></td>
                <td><span class="td-pill" :class="statusCls(t)">{{ statusLabel(t) }}</span></td>
                <td>
                  <select v-if="rows[t.name]" v-model="rows[t.name].purpose" :disabled="!canEdit || rows[t.name].saving" :aria-label="`Used for: ${t.template_name || t.name}`" @change="purposeChanged(t)">
                    <option value="">Not used</option><option v-for="p in PURPOSES" :key="p">{{ p }}</option>
                  </select>
                  <span v-else class="mut">—</span>
                  <div v-if="rows[t.name]?.also.length" class="mut sm">Also: {{ rows[t.name].also.join(', ') }}</div>
                  <div v-if="replaces(t)" class="mut sm wa-note">Replaces {{ replaces(t) }} for {{ rows[t.name].purpose }}</div>
                  <div v-if="rows[t.name]?.purpose && !isApproved(t)" class="td-warn wa-note">Not approved by Meta yet: it can be assigned but not sent until it is.</div>
                </td>
                <td>
                  <template v-if="rows[t.name] && count(t)">
                    <label v-for="i in count(t)" :key="i" class="wa-map"><span>{{ ph(i) }}</span>
                      <select v-model="rows[t.name].map[i]" :disabled="!canEdit || !rows[t.name].purpose || rows[t.name].saving" :aria-label="`Placeholder ${i} of ${t.template_name || t.name}`" @change="previewSoon(t)">
                        <option value="">Choose a field…</option><option v-for="f in fieldsFor(rows[t.name].purpose, rows[t.name].map[i])" :key="f.value" :value="f.value">{{ f.label }}</option>
                      </select></label>
                  </template>
                  <span v-else class="mut sm">No placeholders</span>
                </td>
                <td class="wa-pv">
                  <template v-if="rows[t.name]?.purpose">
                    <div class="wa-bub" aria-live="polite">{{ rows[t.name].preview?.text ?? localFill(t) }}</div>
                    <div v-if="rows[t.name].preview?.missing?.length" class="td-warn wa-note">Not filled: {{ rows[t.name].preview.missing.join(', ') }}</div>
                  </template>
                  <span v-else class="mut sm">Choose a purpose to map and preview</span>
                </td>
                <td v-if="canEdit" class="wa-act">
                  <template v-if="rows[t.name] && dirty(t)">
                    <button type="button" class="blk" :disabled="rows[t.name].saving || !complete(t)" :title="complete(t) ? '' : 'Map every placeholder first'" @click="save(t)">Save</button>
                    <button type="button" :disabled="rows[t.name].saving" @click="reset(t)">Undo</button>
                  </template>
                </td>
              </tr>
              <tr v-if="!tplList.length"><td :colspan="canEdit ? 6 : 5" class="mut">No templates yet. Create them in WhatsApp Templates and sync from Meta.</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </template>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { store, toast } from '../store'

const ph = (i) => `{{${i}}}`
const PURPOSES = ['Welcome', 'Follow-up', 'Quote reminder', 'Late reply', 'Document sent', 'Ask for email']
const d = ref(null), error = ref('')
const tp = ref(null), tpErr = ref('')
const rows = reactive({})
const canEdit = computed(() => !!store.boot?.is_manager && !!tp.value)

const tplList = computed(() => tp.value?.templates?.length ? tp.value.templates : (d.value?.templates || []))
const fields = computed(() => tp.value?.fields || [])
// Some values exist only for some purposes (the document title: "Document sent" and "Ask for email"); a value already
// chosen stays listed so the select never shows it blank.
const fieldsFor = (purpose, chosen) => fields.value.filter((f) => !Array.isArray(f.purposes) || f.purposes.includes(purpose) || f.value === chosen)
const isApproved = (t) => t.approved ?? String(t.status || '').toUpperCase() === 'APPROVED'
const approvedCount = computed(() => tplList.value.filter(isApproved).length)
const statusLabel = (t) => { const s = String(t.status || 'Unknown').toLowerCase(); return s.charAt(0).toUpperCase() + s.slice(1) }
const statusCls = (t) => isApproved(t) ? 'ok' : String(t.status || '').toUpperCase() === 'REJECTED' ? 'bad' : 'hold'
const count = (t) => {
  if (t.placeholders != null) return Number(t.placeholders) || 0
  const m = [...String(t.body || '').matchAll(/\{\{\s*(\d+)\s*\}\}/g)].map((x) => +x[1]); return m.length ? Math.max(...m) : 0
}
const parseMap = (m) => { if (!m) return {}; if (typeof m === 'object') return { ...m }; try { return JSON.parse(m) || {} } catch { return {} } }
const cleanMap = (t) => { const r = rows[t.name], o = {}; for (let i = 1; i <= count(t); i++) if (r.map[i]) o[String(i)] = r.map[i]; return o }
const sig = (purpose, map) => purpose + '|' + JSON.stringify(Object.keys(map).sort().map((k) => [k, map[k]]))

function init(res) {
  tp.value = res
  Object.keys(rows).forEach((k) => delete rows[k])
  const byTpl = {}
  for (const p of res?.purposes || []) if (p.template) (byTpl[p.template] ||= []).push(p)
  for (const t of res?.templates || []) {
    const ps = byTpl[t.name] || [], first = ps[0]
    const map = {}; const pm = parseMap(first?.placeholder_map); for (let i = 1; i <= count(t); i++) map[i] = pm[String(i)] || ''
    rows[t.name] = { purpose: first?.purpose || '', also: ps.slice(1).map((p) => p.purpose), map, savedPurpose: first?.purpose || '', saved: '', preview: null, saving: false }
    rows[t.name].saved = sig(rows[t.name].purpose, cleanMap(t))
    if (first) preview(t)
  }
}
const dirty = (t) => { const r = rows[t.name]; return r && sig(r.purpose, cleanMap(t)) !== r.saved }
const complete = (t) => !rows[t.name]?.purpose || Object.keys(cleanMap(t)).length === count(t)
function replaces(t) {
  const r = rows[t.name]; if (!r?.purpose || r.purpose === r.savedPurpose) return ''
  const other = (tp.value?.purposes || []).find((p) => p.purpose === r.purpose && p.template && p.template !== t.name)
  if (!other) return ''
  const o = tplList.value.find((x) => x.name === other.template); return o?.template_name || other.template
}
function purposeChanged(t) { if (rows[t.name].purpose) preview(t); else rows[t.name].preview = null }
function reset(t) {
  const r = rows[t.name], p = (tp.value?.purposes || []).find((x) => x.template === t.name && x.purpose === r.savedPurpose)
  const pm = parseMap(p?.placeholder_map); r.purpose = r.savedPurpose
  for (let i = 1; i <= count(t); i++) r.map[i] = pm[String(i)] || ''
  if (r.purpose) preview(t); else r.preview = null
}

// live preview (server fills it from a sample lead and the company details)
const timers = {}
function previewSoon(t) { clearTimeout(timers[t.name]); timers[t.name] = setTimeout(() => preview(t), 300) }
async function preview(t) {
  const r = rows[t.name]; if (!r) return
  const key = sig(r.purpose, cleanMap(t))
  try { const res = await api.previewTemplate(t.name, cleanMap(t)); if (rows[t.name] && sig(rows[t.name].purpose, cleanMap(t)) === key) rows[t.name].preview = res || null }
  catch { r.preview = null }
}
function localFill(t) {
  const label = (v) => fields.value.find((f) => f.value === v)?.label || v
  return String(t.body || '').replace(/\{\{\s*(\d+)\s*\}\}/g, (m, i) => (rows[t.name]?.map[i] ? `[${label(rows[t.name].map[i])}]` : m)) || '—'
}

async function save(t) {
  const r = rows[t.name]; r.saving = true
  try {
    let res
    if (r.purpose) {
      res = await api.saveTemplatePurpose(r.purpose, t.name, JSON.stringify(cleanMap(t)))
      // The template moved from another purpose: free that purpose.
      if (r.savedPurpose && r.savedPurpose !== r.purpose) res = await api.saveTemplatePurpose(r.savedPurpose, null, null)
    } else res = await api.saveTemplatePurpose(r.savedPurpose, null, null)
    toast(r.purpose ? `${t.template_name || t.name} is now the ${r.purpose} template` : `${t.template_name || t.name} is no longer used`)
    if (res?.templates) init(res); else await loadPurposes()
  } catch (e) { toast(e.message); r.saving = false }
}

async function loadPurposes() { try { init(await api.templatePurposes()); tpErr.value = '' } catch (e) { tpErr.value = e.message } }
onMounted(async () => {
  try { d.value = await api.whatsapp() } catch (e) { error.value = e.message; return }
  if (d.value?.installed) loadPurposes()
})
</script>

<style scoped>
.wa-scroll{overflow-x:auto}
.wa-tt{min-width:860px}
.wa-tt th,.wa-tt td{padding:10px 12px}
.wa-tt th:first-child,.wa-tt td:first-child{padding-left:20px}
.wa-tt select{font-size:13px;min-height:30px;border:1px solid var(--line);background:var(--bg);max-width:200px}
.wa-map{display:flex;gap:6px;align-items:center;font-size:12.5px;margin-bottom:4px;white-space:nowrap}.wa-map span{font-family:ui-monospace,monospace;color:var(--mut);min-width:34px}
.wa-pv{max-width:340px}
.wa-bub{background:light-dark(#dcf8c6,#144d37);border-radius:10px;padding:8px 10px;font-size:13.5px;white-space:pre-wrap;overflow-wrap:anywhere}
.wa-note{margin-top:4px;max-width:220px}
.wa-act{white-space:nowrap}.wa-act button{min-height:30px;font-size:13px;margin-right:4px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
code{font-size:13px}
</style>
