<template>
  <h2 class="hello" style="margin-top:0">Inbox</h2>
  <p class="lede">WhatsApp chats and emails for each lead, with the requirement sheet beside them. Replies waiting for approval appear right in the chat.</p>
  <div class="inbox">
    <div class="card lst">
      <div class="whd"><b>Chats</b></div>
      <div class="wsrch"><input v-model="q" placeholder="Search name, company or number" aria-label="Search chats" @input="debounced" /></div>
      <div class="tabs" role="group" aria-label="View"><button v-for="v in views" :key="v" type="button" :class="{ on: v === view }" :aria-pressed="v === view" @click="view = v; loadList()">{{ v }}</button></div>
      <div class="tabs tempf" role="group" aria-label="Filter by temperature"><button v-for="t in temps" :key="t" type="button" :class="[t, { on: t === temp }]" :aria-pressed="t === temp" @click="temp = temp === t ? '' : t; loadList()">{{ t }}</button></div>
      <div v-if="listErr" class="err" style="margin:10px" role="alert">{{ listErr }}</div>
      <div v-if="!list.length && !listErr" class="empty">No chats here.</div>
      <div v-for="l in list" :key="l.name" class="wl" :class="{ sel: l.name === sel }" tabindex="0" role="button" :aria-current="l.name === sel ? 'true' : null" @click="open(l.name)" @keydown.enter.prevent="open(l.name)" @keydown.space.prevent="open(l.name)">
        <span class="wav" :style="{ background: avatarColor(l.name) }">{{ initials(l.organization || l.lead_name) }}</span>
        <div class="wb"><div class="wr1"><span class="wn">{{ l.organization || l.lead_name }} <span v-if="l.titan_is_test" class="chip itst">Test</span></span><span class="wt" :class="{ g: l.last && l.last.type === 'Incoming' }">{{ ago(l.last?.creation || l.modified) }}</span></div>
          <div class="wr2"><span class="wm">{{ preview(l) }}</span>
          <span v-if="isPhotoQuery(l.titan_escalation_reason)" class="chip ibadge" title="Escalated with a photo or drawing">Photo + query</span>
          <span v-else-if="l.last && l.last.type === 'Incoming'" class="wu">1</span><span v-else-if="l.lead_temperature === 'Hot'" class="tag Hot">Hot</span></div></div>
      </div>
    </div>

    <div class="card thr">
      <template v-if="c">
        <div class="wch">
          <span class="wav" :style="{ background: avatarColor(c.lead.name) }">{{ initials(c.lead.organization || c.lead.lead_name) }}</span>
          <div class="iwho">
            <div class="iwho-n"><b style="font-weight:500">{{ c.lead.organization || c.lead.lead_name }}</b><span v-if="c.lead.titan_is_test" class="chip itst">Test</span><span v-if="c.lead.titan_archived" class="chip">Archived</span><span v-if="photoQuery" class="chip ibadge">Photo + query</span></div>
            <div class="mut sm iwho-s">{{ c.lead.mobile_no || 'No number' }}{{ c.lead.source ? ' · ' + c.lead.source : '' }} · <span :class="{ iai: aiState === 'AI replying' }">{{ aiState }}</span></div>
          </div>
          <button v-if="primary" type="button" :class="primary === 'Pause AI' ? 'iquiet' : 'blk'" :disabled="!c.can_act || busy" :title="primaryTitle" @click="doAction(primary)">{{ primary }}</button>
          <InboxMoreMenu :items="menuItems" @select="onMenu" />
        </div>
        <div ref="msgs" class="msgs">
          <div class="wsys" style="background:light-dark(#fdf4c5,#2a2a1a)">Messages are saved on the CRM lead{{ boot.zoho_mode === 'Simulated' ? ' · Zoho sync simulated' : '' }}</div>
          <div v-if="!(c.messages || []).length" class="wsys">No messages yet.</div>
          <InboxMessage v-for="(m, i) in c.messages || []" :key="m.name || i" :m="m" :can-act="!!c.can_act" :busy="unignoring === m.name" @unignore="unignore" />
          <div v-if="escalated && c.lead.titan_escalation_reason" class="wsys">AI on hold · escalated to sales: {{ c.lead.titan_escalation_reason }}</div>
          <div v-if="archived" class="wsys">Archived lead: hidden from lists and the AI stays off. You can still reply, take over or book a call. {{ c.can_archive ? 'Restore it from ⋯ to hand it back to the AI.' : 'A manager can restore it.' }}</div>
          <div v-else-if="!escalated && aiState === 'AI on hold'" class="wsys">AI on hold{{ c.lead.lead_owner ? ` · ${c.lead.lead_owner} is handling this chat` : '' }}</div>
        </div>

        <ApprovalCard v-if="c.pending_approval" :key="c.pending_approval.name" :approval="c.pending_approval" inline @done="afterApproval" @reload="refresh" />

        <div v-if="!c.in_window && channel === 'WhatsApp'" class="wsys" style="margin:6px auto">More than 24 h since the customer's last message: choose an approved template.</div>
        <form class="wcmp icmp" @submit.prevent="send">
          <select v-model="channel" aria-label="Channel"><option>WhatsApp</option><option>Email</option></select>
          <select v-if="channel === 'WhatsApp' && !c.in_window" v-model="template" aria-label="Template" class="itpl"><option value="">Choose template…</option><option v-for="t in c.templates || []" :key="t">{{ t }}</option></select>
          <input v-else v-model="text" :placeholder="`Message as ${boot.full_name || 'you'}`" aria-label="Message" />
          <label v-if="!archived" class="ikeep" :title="escalated ? 'Escalated lead: tick to hand it back to the AI after your reply' : 'Untick to put the AI on hold after your reply'"><input v-model="keepAi" type="checkbox" /> AI keeps handling this lead</label>
          <button class="wsend" :disabled="busy || !c.can_act || !canSend" aria-label="Send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20l18-8L3 4l2 7 9 1-9 1z"/></svg></button>
        </form>
        <form v-if="boot.is_manager && waSim" class="wcmp" style="border-top:1px solid var(--line)" @submit.prevent="simIn"><label for="inbox-sim" class="mut sm">Test: customer says</label><input id="inbox-sim" v-model="simText" placeholder="Simulated incoming message" /><button>Add</button></form>
      </template>
      <div v-else class="empty" style="margin:auto">{{ convErr || 'Choose a chat.' }}</div>
    </div>

    <InboxSheet v-if="c" :c="c" :busy="busy" :photo-query="photoQuery" @conv="setConv" @action="doAction" />
    <div v-else class="card pad spec"></div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ApprovalCard from '../components/ApprovalCard.vue'
import InboxMessage from '../components/InboxMessage.vue'
import InboxMoreMenu from '../components/InboxMoreMenu.vue'
import InboxSheet from '../components/InboxSheet.vue'
import { ago, api, avatarColor, initials } from '../api'
import { connected, leadOf, onRealtime } from '../realtime'
import { store, toast } from '../store'
import { act } from '../use'

const route = useRoute(), router = useRouter()
const boot = computed(() => store.boot || {})
const views = ['Needs human', 'Following up', 'All']
const temps = ['Hot', 'Warm', 'Cold'], temp = ref('')
const view = ref('All'), q = ref(''), list = ref([]), listErr = ref(''), sel = ref(route.params.lead || null)
const c = ref(null), convErr = ref(''), text = ref(''), template = ref(''), channel = ref('WhatsApp'), busy = ref(false), simText = ref(''), msgs = ref(null)
const waSim = ref(false), keepAi = ref(true), unignoring = ref(null)
let keepFor = null

const PHOTO = /photo|drawing|image|picture/i
const isPhotoQuery = (r) => !!r && PHOTO.test(r)
const photoQuery = computed(() => isPhotoQuery(c.value?.lead?.titan_escalation_reason))
const escalated = computed(() => (c.value?.state ? !!c.value.state.escalated : !!c.value?.lead?.titan_escalation_reason))
const aiActive = computed(() => c.value?.lead?.titan_ai_status === 'Active')
const archived = computed(() => !!(c.value?.state?.archived ?? c.value?.lead?.titan_archived))
const aiState = computed(() => (archived.value ? 'AI off (archived)' : escalated.value ? 'Escalated' : aiActive.value ? 'AI replying' : 'AI on hold'))
// B2: one main button, from the lead's state
const primary = computed(() => {
  if (!c.value || archived.value) return null  // BR10: no AI action on an archived lead until it is restored
  const p = c.value.state?.primary
  if (['Mark handled', 'Resume AI', 'Pause AI'].includes(p)) return p
  if (c.value.state) return null
  return escalated.value ? 'Mark handled' : aiActive.value ? 'Pause AI' : 'Resume AI'
})
const primaryTitle = computed(() => ({ 'Mark handled': 'Ends the escalation and hands the lead back to the AI', 'Resume AI': 'Hands the lead back to the AI', 'Pause AI': 'Puts the AI on hold for this lead' })[primary.value] || '')
const isAdmin = computed(() => !!(c.value?.is_admin ?? boot.value.is_admin))
const menuItems = computed(() => {
  const x = c.value; if (!x) return []
  const L = x.lead || {}, out = []
  out.push({ key: 'takeover', label: 'Take over (assign to me)', disabled: !x.can_act })  // allowed on archived leads too (owner, 7 Dec)
  if (x.can_archive) out.push(L.titan_archived ? { key: 'restore', label: 'Restore lead' } : { key: 'archive', label: 'Archive lead' })
  if (isAdmin.value) {
    out.push(L.titan_is_test ? { key: 'untest', label: 'Unmark as test lead' } : { key: 'test', label: 'Mark as test lead' })
    if (L.titan_is_test) {
      out.push({ key: 'reset', label: 'Reset test lead', danger: true, confirm: { question: 'Reset this test lead? Its messages, requirement details and status are cleared.', confirm: 'Reset' } })
      out.push({ key: 'delete', label: 'Delete test lead', danger: true, confirm: { question: 'Delete this test lead and all its records? This can’t be undone.', confirm: 'Delete' } })
    }
  }
  return out
})
const canSend = computed(() => (channel.value === 'WhatsApp' && c.value && !c.value.in_window ? !!template.value : !!text.value.trim()))

function preview(l) {
  if (!l.last) return l.titan_escalation_reason || 'No messages yet'
  const st = String(l.last.status || '').toLowerCase()
  const pre = l.last.type === 'Outgoing' ? ({ simulated: 'Simulated: ', held: 'Held: ', rejected: 'Rejected: ', failed: 'Failed: ' })[st] || '✓✓ ' : ''
  return pre + (l.last.message || (l.last.attach ? '📎 Attachment' : ''))
}

let t
const debounced = () => { clearTimeout(t); t = setTimeout(loadList, 250) }
async function loadList() {
  try {
    list.value = (await api.inbox(view.value === 'Following up' ? 'AI active' : view.value, q.value || null, temp.value)) || []; listErr.value = ''
    if (!sel.value && list.value[0]) open(list.value[0].name, true)
  } catch (e) { listErr.value = e.message }
}
let openSeq = 0
async function open(name, silent) {
  const n = ++openSeq
  sel.value = name; if (!silent) router.replace(`/inbox/${encodeURIComponent(name)}`)
  try { const x = await api.conversation(name); if (n === openSeq) { setConv(x); convErr.value = '' } } catch (e) { if (n === openSeq) { c.value = null; convErr.value = e.message } }
}
function setConv(x) {
  if (!x || !x.lead) return
  const changed = c.value?.lead?.name !== x.lead.name
  const atBottom = !msgs.value || msgs.value.scrollHeight - msgs.value.scrollTop - msgs.value.clientHeight < 80
  c.value = x
  if (keepFor !== x.lead.name) { keepFor = x.lead.name; keepAi.value = x.state ? !!x.state.keep_ai_default : !x.lead.titan_escalation_reason }
  if (changed) { text.value = ''; template.value = '' }
  if (changed || atBottom) nextTick(() => msgs.value && (msgs.value.scrollTop = msgs.value.scrollHeight))
}
async function refresh() { if (sel.value) await open(sel.value, true) }

async function send() {
  if (busy.value || !canSend.value) return; busy.value = true
  const keep = keepAi.value && !archived.value
  try {
    const x = await act(api.sendReply({ lead: sel.value, text: text.value, channel: channel.value, template: template.value || null, keep_ai: keep ? 1 : 0 }), keep ? 'Sent; the AI keeps handling this lead' : archived.value || c.value?.lead?.titan_ai_status === 'Stopped' ? 'Sent; the AI stays off' : 'Sent; AI on hold for this lead')
    text.value = ''; template.value = ''; keepFor = null; setConv(x); loadList()
  } catch {} finally { busy.value = false }
}
async function doAction(a) {
  if (busy.value || !sel.value) return; busy.value = true
  try {
    if (a === 'Mark handled') setConv(await act(api.resolve(sel.value), 'Marked handled; the AI is back on this lead'))
    else if (a === 'Resume AI') setConv(await act(api.resumeAi(sel.value), 'AI resumed'))
    else if (a === 'Pause AI') setConv(await act(api.pauseAi(sel.value), 'AI on hold for this lead'))
    keepFor = null; if (c.value) setConv(c.value)
    loadList()
  } catch {} finally { busy.value = false }
}
async function onMenu(key) {
  const lead = sel.value; if (!lead || busy.value) return
  busy.value = true
  try {
    if (key === 'takeover') { await act(api.takeOver(lead), 'You own this lead now'); await refresh() }
    else if (key === 'archive') { await act(api.archive(lead), 'Archived. Find it under Pipeline › Archived'); await refresh() }
    else if (key === 'restore') { await act(api.restore(lead), 'Restored'); await refresh() }
    else if (key === 'test' || key === 'untest') { await act(api.setTestLead(lead, key === 'test'), key === 'test' ? 'Marked as a test lead' : 'No longer a test lead'); await refresh() }
    else if (key === 'reset') { await act(api.resetTestLead(lead), 'Test lead reset'); await refresh() }
    else if (key === 'delete') { await act(api.deleteTestLead(lead), 'Test lead deleted'); c.value = null; sel.value = null; convErr.value = ''; router.replace('/inbox') }
    loadList()
  } catch {} finally { busy.value = false }
}
async function unignore(name) {
  unignoring.value = name
  try { await act(api.unignore(name), 'Message un-ignored'); await refresh(); loadList() } catch {} finally { unignoring.value = null }
}
function afterApproval() { refresh(); loadList() }
async function simIn() { if (!simText.value) return; try { setConv(await act(api.simulateIncoming(sel.value, simText.value))); simText.value = ''; loadList() } catch {} }
onMounted(async () => { loadList(); if (sel.value) open(sel.value, true); try { waSim.value = (await api.whatsapp())?.mode === 'Simulated' } catch {} })

// Live updates: a new or updated WhatsApp message reloads the open chat and the list without a page refresh.
let liveT
function onLive(msg) {
  const lead = leadOf(msg)
  clearTimeout(liveT)
  liveT = setTimeout(() => {
    if (document.hidden) return
    loadList()
    if (sel.value && (!lead || lead === sel.value)) open(sel.value, true)
  }, 300)
}
const stopLive = onRealtime(['titan_desk_update', 'whatsapp_message'], onLive)
// Safety net if the realtime connection is down (blocked proxy, server restart): check every 20 seconds.
const pollT = setInterval(() => { if (!connected.value && !document.hidden) onLive(null) }, 20000)
function onVisible() { if (!document.hidden) onLive(null) }
document.addEventListener('visibilitychange', onVisible)
onUnmounted(() => { stopLive(); clearInterval(pollT); clearTimeout(liveT); clearTimeout(t); document.removeEventListener('visibilitychange', onVisible) })
watch(() => route.params.lead, (v) => v && v !== sel.value && open(v, true))
</script>

<style scoped>
.tempf button{background:var(--soft)}
.tempf button.on.Hot{background:var(--hot);color:#fff}.tempf button.on.Warm{background:var(--warm);color:#fff}.tempf button.on.Cold{background:var(--cold);color:#fff}
.itst{background:light-dark(#e8eefc,#1b2742);color:light-dark(#2b56c4,#9db8ff);font-size:11.5px;padding:0 7px;vertical-align:1px}
.ibadge{background:light-dark(#fff3d6,#3a2c0c);color:light-dark(#8a5a00,#f3c66b);font-size:11.5px;padding:0 7px;flex:none}
.iwho{flex:1;min-width:0}
.iwho-n{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.iwho-s{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.iai{color:#1fa855}
.wch button{transition:transform .1s ease-out}.wch button:active:not(:disabled){transform:scale(.97)}
.iquiet{background:var(--bg);border:1px solid var(--line)}
.icmp{flex-wrap:wrap;row-gap:4px}
.icmp>input{flex:1 1 160px}
.itpl{flex:1 1 160px}
.ikeep{order:5;width:100%;display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--mut);cursor:pointer;padding:0 4px}
.icmp .ikeep input{flex:none;min-height:0;width:15px;height:15px;margin:0;accent-color:#00a884}
@media(max-width:760px){
  .wch{gap:8px}
  .iwho{flex-basis:calc(100% - 52px)}
}
</style>
