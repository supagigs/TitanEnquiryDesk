<template>
  <h2 class="hello" style="margin-top:0">{{ archived ? 'Archived leads' : 'Pipeline' }}</h2>
  <p class="lede">{{ archived
    ? 'Archived leads are hidden everywhere else and the AI is stopped. Restore one to bring it back.'
    : 'Stage is set by sales; Hot, Warm or Cold by the AI. Drag a lead to another stage or use the stage menu on the card. Changes are sent to Zoho.' }}</p>

  <div class="card pp-fil">
    <div class="td-chips" role="group" aria-label="Temperature">
      <button v-for="t in ['', 'Hot', 'Warm', 'Cold']" :key="'t' + t" type="button" :aria-pressed="temp === t" @click="set('temp', t)">{{ t || 'All' }}</button>
    </div>
    <span class="td-sep" aria-hidden="true"></span>
    <div class="td-chips" role="group" aria-label="AI status">
      <button v-for="a in aiOpts" :key="'a' + a.v" type="button" :aria-pressed="ai === a.v" @click="set('ai', a.v)">{{ a.label }}</button>
    </div>
    <span class="td-sep" aria-hidden="true"></span>
    <div class="td-chips" role="group" aria-label="Follow-through">
      <button type="button" :aria-pressed="esc" @click="set('esc', !esc)">Escalated only</button>
      <button type="button" :aria-pressed="qnr" @click="set('qnr', !qnr)">Quote sent, no reply</button>
      <button type="button" :aria-pressed="dov" @click="set('dov', !dov)">Documents overdue</button>
    </div>
    <label class="pp-sel"><span class="sr">Owner</span>
      <select v-model="owner" aria-label="Owner" @change="load"><option value="">All owners</option><option v-for="o in owners" :key="o.name" :value="o.name">{{ o.full_name || o.name }}</option></select>
    </label>
    <label class="pp-sel"><span class="sr">Product line</span>
      <select v-model="line" aria-label="Product line" @change="load"><option value="">All product lines</option><option v-for="p in lines" :key="p" :value="p">{{ p }}</option></select>
    </label>
    <span style="flex:1"></span>
    <button v-if="filtered" type="button" class="pp-clear" @click="clear">Clear filters</button>
    <div class="td-chips"><button type="button" :aria-pressed="archived" @click="set('archived', !archived)"><Icon name="archive" style="width:15px;height:15px;vertical-align:-3px;margin-right:4px" />Archived</button></div>
  </div>

  <div v-if="error" class="err">{{ error }}</div>
  <div v-if="loading" class="skel" style="height:300px"></div>
  <div v-else-if="d" class="board" :class="{ 'pp-busy': busy }" :aria-busy="busy">
    <div v-for="st in stages" :key="st" class="col" :class="{ over: over === st }"
      @dragover.prevent="!archived && (over = st)" @dragleave="over = null" @drop="drop(st)">
      <h3><span>{{ st }}</span><span class="mut">{{ by(st).length }}</span></h3>
      <div v-for="l in by(st)" :key="l.name" class="jc" :class="{ 'pp-arch': archived }" :draggable="!archived" @dragstart="drag = l.name" @dragend="drag = null; over = null">
        <div class="pp-top">
          <router-link :to="`/inbox/${l.name}`" class="pp-name" :title="archived ? 'Archived: the chat opens for reading; restore the lead to act on it' : null">{{ l.organization || l.lead_name || l.name }}</router-link>
          <span class="pp-tags"><span v-if="l.titan_is_test" class="chip td-test">Test</span><span v-if="l.lead_temperature" class="tag" :class="l.lead_temperature">{{ l.lead_temperature }}</span></span>
        </div>
        <div v-if="l.repeat_buyer || l.quote_sent_on || overdueOf(l).length || unconfirmedOf(l).length || waitingOf(l).length" class="pp-kv pp-tr">
          <span v-if="l.repeat_buyer" class="chip pp-rb">Repeat buyer</span>
          <span v-if="l.quote_sent_on" class="chip" :class="l.quote_no_reply ? 'pp-qnr' : 'pp-qs'">Quote sent {{ dayLabel(l.quote_sent_on) }}{{ l.quote_no_reply ? ' · no reply' : '' }}</span>
          <span v-if="overdueOf(l).length" class="chip td-due" :title="`Overdue: ${overdueOf(l).join(', ')}`">Documents overdue: {{ overdueOf(l).join(', ') }}</span>
          <span v-if="unconfirmedOf(l).length" class="chip td-due" :title="`No confirmation after 3 reminders: ${unconfirmedOf(l).join(', ')}`">Receipt not confirmed: {{ unconfirmedOf(l).join(', ') }}</span>
          <span v-if="waitingOf(l).length" class="chip td-due" :title="`A due reminder couldn't be sent: ${waitingOf(l).join(', ')}`">Reminder waiting: {{ waitingOf(l).join(', ') }}</span>
        </div>
        <div class="mut sm">{{ l.titan_product_line || 'No product line' }} · {{ l.owner_name || l.lead_owner || 'Unassigned' }}</div>
        <div class="tr" role="img" :aria-label="`Requirement ${pct(l)}% captured`"><i :style="{ width: pct(l) + '%' }"></i></div>
        <div class="mut sm">Requirement {{ pct(l) }}%</div>
        <div class="pp-kv">
          <span class="td-pill" :class="aiCls(l)">{{ aiLabel(l) }}</span>
          <span v-if="l.titan_escalation_reason" class="chip pp-esc" :title="l.titan_escalation_reason">{{ l.titan_escalation_reason }}</span>
        </div>
        <div v-if="l.last_in && (l.last_in.text || l.last_in.at)" class="pp-last">
          <span v-if="l.last_in.text">“{{ snip(l.last_in.text) }}”</span> <span class="mut">{{ ago(l.last_in.at) }}</span>
        </div>
        <div class="mut sm">Next follow-up: {{ nextFu(l.titan_next_followup) }}</div>
        <div class="pp-acts">
          <select v-if="!archived" :value="st" aria-label="Move stage" @change="move(l.name, $event.target.value)"><option v-for="s in stages" :key="s">{{ s }}</option></select>
          <router-link v-if="!archived" :to="`/inbox/${l.name}`" class="td-btnlink sec">Chat</router-link>
          <button v-if="archived && boot.is_manager" type="button" @click="restore(l)"><Icon name="restore" style="width:15px;height:15px;vertical-align:-3px;margin-right:4px" />Restore</button>
          <div v-if="!archived && menuItems(l).length" class="td-menuw">
            <button :ref="(el) => el && (btns[l.name] = el)" type="button" class="td-menubtn" aria-haspopup="menu" :aria-expanded="menuFor === l.name"
              :aria-label="`More actions for ${l.organization || l.lead_name || l.name}`" @click.stop="toggleMenu(l.name)"><Icon name="more" /></button>
            <div v-if="menuFor === l.name" :ref="(el) => (menuEl = el)" class="td-menu" role="menu" @click.stop @keydown="menuKey($event, l.name)">
              <button v-for="m in menuItems(l)" :key="m.label" type="button" class="opt" role="menuitem" @click="m.run()"><Icon :name="m.icon" /><span>{{ m.label }}</span></button>
            </div>
          </div>
        </div>
      </div>
      <div v-if="!by(st).length" class="pp-empty mut sm">{{ archived ? 'None' : 'No leads' }}</div>
    </div>
  </div>
  <div v-if="d && !loading && !shown.length" class="card empty" style="margin-top:12px">{{ archived ? 'No archived leads.' : filtered ? 'No leads match these filters.' : 'No leads yet.' }}</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ago, api, dayLabel } from '../api'
import { store } from '../store'
import { act } from '../use'
import Icon from '../components/Icon.vue'

const boot = computed(() => store.boot || {})
const d = ref(null), error = ref(''), loading = ref(true), busy = ref(false)
const drag = ref(null), over = ref(null)
const temp = ref(''), ai = ref(''), esc = ref(false), owner = ref(''), line = ref(''), archived = ref(false)
const qnr = ref(false), dov = ref(false)  // 1.1.1: quote sent with no reply; documents overdue
const overdueOf = (l) => (Array.isArray(l.documents_overdue) ? l.documents_overdue : [])
const unconfirmedOf = (l) => (Array.isArray(l.receipt_not_confirmed) ? l.receipt_not_confirmed : [])
const waitingOf = (l) => (Array.isArray(l.reminder_waiting) ? l.reminder_waiting : [])
const aiOpts = [{ v: '', label: 'Any AI status' }, { v: 'Active', label: 'AI active' }, { v: 'hold', label: 'AI on hold' }]
const filtered = computed(() => !!(temp.value || ai.value || esc.value || owner.value || line.value || qnr.value || dov.value))

let seq = 0
async function load() {
  const n = ++seq
  busy.value = true; error.value = ''
  try {
    // AI status is filtered here (the server's value set for "on hold" is not fixed); the rest goes to the server.
    const r = await api.pipelineFiltered({ temperature: temp.value || null, escalated: esc.value ? 1 : null, owner: owner.value || null,
      product_line: line.value || null, archived: archived.value ? 1 : 0, quote_no_reply: qnr.value ? 1 : null, documents_overdue: dov.value ? 1 : null })
    if (n === seq) d.value = r
  } catch (e) { if (n === seq) error.value = e.message } finally { if (n === seq) { loading.value = false; busy.value = false } }
}
function set(k, v) { ({ temp, ai, esc, archived, qnr, dov })[k].value = v; menuFor.value = null; load() }
function clear() { temp.value = ''; ai.value = ''; esc.value = false; owner.value = ''; line.value = ''; qnr.value = false; dov.value = false; load() }

const stages = computed(() => d.value?.stages || [])
// Same filters applied again on the client, so the board is right whatever the server supports.
const shown = computed(() => (d.value?.leads || []).filter((l) =>
  !!l.titan_archived === archived.value &&
  (!temp.value || l.lead_temperature === temp.value) &&
  (!ai.value || (ai.value === 'Active' ? l.titan_ai_status === 'Active' : String(l.titan_ai_status || '').startsWith('Paused'))) &&
  (!esc.value || !!l.titan_escalation_reason) &&
  (!owner.value || l.lead_owner === owner.value) &&
  (!line.value || l.titan_product_line === line.value) &&
  (!qnr.value || !!l.quote_no_reply) &&
  (!dov.value || overdueOf(l).length > 0 || unconfirmedOf(l).length > 0 || waitingOf(l).length > 0)))
const by = (st) => shown.value.filter((l) => l.status === st)
const owners = computed(() => {
  if (d.value?.owners?.length) return d.value.owners
  const m = new Map(); (d.value?.leads || []).forEach((l) => l.lead_owner && m.set(l.lead_owner, { name: l.lead_owner, full_name: l.owner_name || l.lead_owner })); return [...m.values()]
})
const lines = computed(() => d.value?.product_lines?.length ? d.value.product_lines : [...new Set((d.value?.leads || []).map((l) => l.titan_product_line).filter(Boolean))].sort())

const pct = (l) => Math.max(0, Math.min(100, Math.round(l.spec_pct ?? l.titan_spec_completeness ?? 0)))
const snip = (t) => { const s = String(t || '').replace(/\s+/g, ' ').trim(); return s.length > 80 ? s.slice(0, 78) + '…' : s }
const nextFu = (x) => { if (!x) return 'none'; const t = new Date(String(x).replace(' ', 'T')); return isNaN(t) ? x : t.toLocaleString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) }
const aiLabel = (l) => { const s = l.titan_ai_status || ''; if (!s) return 'AI off'; if (s === 'Active') return 'AI active'; if (s === 'Stopped') return 'AI stopped'; return 'AI ' + s.replace(/^Paused/, 'on hold') }
const aiCls = (l) => { const s = l.titan_ai_status || ''; return s === 'Active' ? 'ok' : s.startsWith('Paused') ? 'hold' : 'off' }
const name = (l) => l.organization || l.lead_name || l.name

// card menu
const menuFor = ref(null), btns = reactive({})
let menuEl = null
function menuItems(l) {
  const out = []
  if (String(l.titan_ai_status || '').startsWith('Paused')) out.push({ label: 'Resume AI', icon: 'play', run: () => resume(l) })
  if (boot.value.is_manager) out.push({ label: 'Archive', icon: 'archive', run: () => archive(l) })
  return out
}
function toggleMenu(n) {
  menuFor.value = menuFor.value === n ? null : n
  if (menuFor.value) nextTick(() => menuEl?.querySelector('.opt')?.focus())
}
function closeMenu(focus) { const n = menuFor.value; menuFor.value = null; if (focus && n) btns[n]?.focus() }
function menuKey(e, n) {
  const opts = [...(menuEl?.querySelectorAll('.opt') || [])], i = opts.indexOf(document.activeElement)
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenu(true) }
  else if (e.key === 'ArrowDown') { e.preventDefault(); opts[(i + 1) % opts.length]?.focus() }
  else if (e.key === 'ArrowUp') { e.preventDefault(); opts[(i - 1 + opts.length) % opts.length]?.focus() }
  else if (e.key === 'Tab') closeMenu(false)
}
const outside = () => { menuFor.value = null }
const escKey = (e) => { if (e.key === 'Escape' && menuFor.value) closeMenu(true) }
onMounted(() => { document.addEventListener('click', outside); document.addEventListener('keydown', escKey); load() })
onBeforeUnmount(() => { document.removeEventListener('click', outside); document.removeEventListener('keydown', escKey) })

// actions
async function move(lead, status) {
  const l = d.value.leads.find((x) => x.name === lead); if (!l || l.status === status) return
  const old = l.status; l.status = status
  try { await act(api.moveStage(lead, status), `Moved to ${status}`) } catch { l.status = old }
}
function drop(st) { over.value = null; if (drag.value && !archived.value) move(drag.value, st); drag.value = null }
async function resume(l) {
  closeMenu(false)
  try { await act(api.resumeAi(l.name), `AI resumed on ${name(l)}`); load() } catch {}
}
async function archive(l) {
  closeMenu(false)
  try { await act(api.archive(l.name), `${name(l)} archived. Find it under Archived.`); d.value.leads = d.value.leads.filter((x) => x.name !== l.name) } catch {}
}
async function restore(l) {
  try { await act(api.restore(l.name), `${name(l)} restored`); d.value.leads = d.value.leads.filter((x) => x.name !== l.name) } catch {}
}
</script>

<style scoped>
.pp-fil{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 12px;margin:-6px 0 14px}
.pp-sel select{min-height:30px;font-size:13px;border-radius:99px;max-width:200px}
.pp-clear{min-height:30px;font-size:13px;background:none;color:var(--blue)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.board{transition:opacity .15s}.pp-busy{opacity:.6}
.pp-top{display:flex;justify-content:space-between;gap:6px;align-items:flex-start}
.pp-name{font-weight:500;font-size:14.5px;text-decoration:none}.pp-name:hover{text-decoration:underline}
.pp-tags{display:flex;gap:4px;flex:none}
.pp-kv{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 4px}
.pp-tr{margin:6px 0 2px}
.pp-rb{background:light-dark(#efe9ff,#2a2244);color:light-dark(#6e4ff0,#b9a6ff)}
.pp-qs{background:light-dark(#e3f5ea,#12301f);color:var(--ok)}
.pp-qnr{background:light-dark(#fff3d6,#3a2c0c);color:light-dark(#8a5a00,#f3c66b)}
.pp-tr .chip{max-width:100%;overflow:hidden;text-overflow:ellipsis}
.pp-esc{background:light-dark(#fde7e4,#3d1c18);color:light-dark(#b8321f,#ff9b8f);max-width:100%;overflow:hidden;text-overflow:ellipsis}
.pp-last{font-size:12.5px;margin:4px 0;overflow-wrap:anywhere}
.pp-acts{display:flex;gap:6px;align-items:center;margin-top:10px;flex-wrap:wrap}
.pp-acts select{flex:1;min-width:110px;font-size:13px}
.pp-acts button,.pp-acts .td-btnlink{font-size:13px}
.pp-arch{opacity:.75;cursor:default}
.pp-empty{padding:6px 4px}
@media(max-width:760px){.pp-fil{gap:6px}.pp-fil .td-sep{display:none}.board{grid-auto-columns:minmax(78vw,1fr)}}
</style>
