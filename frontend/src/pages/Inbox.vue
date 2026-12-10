<template>
  <h2 class="hello" style="margin-top:0">Inbox</h2>
  <p class="lede">WhatsApp chats and emails for each lead, with the requirement sheet beside them. Replies waiting for approval appear right in the chat.</p>
  <div class="inbox wa">
    <div class="card lst">
      <div class="whd"><b>Chats</b><span class="mut iwhd-s">Titan WhatsApp Business</span></div>
      <div class="wsrch"><input v-model="q" placeholder="Search name, company or number" aria-label="Search chats" @input="debounced" /></div>
      <div class="tabs" role="group" aria-label="View"><button v-for="v in views" :key="v" type="button" :class="{ on: v === view }" :aria-pressed="v === view" @click="view = v; if (v === 'Direct') { sel = null; c = null; router.replace('/inbox') }; loadList()">{{ v }}<span v-if="v === 'Direct' && directCount" class="tabn">{{ directCount }}</span></button></div>
      <div v-if="view !== 'Direct'" class="tabs tempf" role="group" aria-label="Filter by temperature"><button v-for="t in temps" :key="t" type="button" :class="[t, { on: t === temp }]" :aria-pressed="t === temp" @click="temp = temp === t ? '' : t; loadList()">{{ t }}</button></div>
      <div v-if="listErr" class="err" style="margin:10px" role="alert">{{ listErr }}</div>
      <div v-if="!list.length && !directs.length && !listErr" class="empty">No chats here.</div>
      <!-- 1.1.2 Direct chats (own "Direct" tab, newest first, owner 10 Dec 2026): WhatsApp from numbers with no lead -->
      <DirectRow v-for="d in directs" :key="'dir-' + d.key" :d="d" :sel="d.key === dkey" @open="openDirect(d)" />
      <!-- /1.1.2 Direct chats -->
      <div v-for="l in list" :key="l.name" class="wl" :class="{ sel: l.name === sel }" tabindex="0" role="button" :aria-current="l.name === sel ? 'true' : null" @click="open(l.name)" @keydown.enter.prevent="open(l.name)" @keydown.space.prevent="open(l.name)">
        <span class="wav" :style="{ background: avatarColor(l.name) }">{{ initials(l.organization || l.lead_name) }}</span>
        <div class="wb"><div class="wr1"><span class="wn">{{ l.organization || l.lead_name }} <span v-if="l.titan_is_test" class="chip itst">Test</span></span><span class="wt" :class="{ g: l.last && l.last.type === 'Incoming' }">{{ ago(l.last?.creation || l.modified) }}</span></div>
          <div class="wr2"><span class="wm">{{ preview(l) }}</span>
          <span v-if="isPhotoQuery(l.titan_escalation_reason)" class="chip ibadge" title="Escalated with a photo or drawing">Photo + query</span>
          <span v-else-if="l.last && l.last.type === 'Incoming'" class="wu">1</span><span v-else-if="l.lead_temperature === 'Hot'" class="tag Hot">Hot</span></div></div>
      </div>
    </div>

    <!-- 1.1.2 Direct chats: thread and side card of a number with no lead -->
    <DirectChat v-if="dsel" :number="dsel" @lead="directToLead" @done="directDone" />
    <template v-else>
    <!-- /1.1.2 Direct chats -->
    <div class="card thr wchat">
      <template v-if="c">
        <div class="wch">
          <span class="wav" :style="{ background: avatarColor(c.lead.name) }">{{ initials(c.lead.organization || c.lead.lead_name) }}</span>
          <div class="iwho">
            <div class="iwho-n"><b class="iwho-b">{{ c.lead.organization || c.lead.lead_name }}</b><span v-if="c.lead.titan_is_test" class="chip itst">Test</span><span v-if="c.lead.titan_repeat_buyer" class="chip irb">Repeat buyer</span><span v-if="c.lead.titan_archived" class="chip">Archived</span><span v-if="photoQuery" class="chip ibadge">Photo + query</span>
              <span v-if="quote.sent_on" class="chip" :class="quote.no_reply ? 'iqnr' : 'iqs'" :title="quoteTitle">Quote sent {{ dayLabel(quote.sent_on) }}{{ quote.no_reply ? ' · no reply' : '' }}</span>
              <span v-if="docsOverdue.length" class="chip td-due" :title="`Overdue: ${docsOverdue.join(', ')}`">Documents overdue</span>
              <span v-if="docsUnconfirmed.length" class="chip td-due" :title="`No confirmation after 3 reminders: ${docsUnconfirmed.join(', ')}`">Receipt not confirmed</span>
              <span v-if="docsWaiting.length" class="chip td-due" :title="`A due reminder couldn't be sent: ${docsWaiting.join(', ')} (see Documents in the requirement sheet)`">Reminder waiting</span></div>
            <div class="mut sm iwho-s">{{ c.lead.mobile_no || 'No number' }}{{ c.lead.source ? ' · ' + c.lead.source : '' }} · <span :class="{ iai: aiState === 'AI replying' }">{{ aiState }}</span></div>
          </div>
          <button v-if="primary" type="button" :class="primary === 'Pause AI' ? 'iquiet' : 'blk'" :disabled="!c.can_act || busy" :title="primaryTitle" @click="doAction(primary)">{{ primary }}</button>
          <InboxMoreMenu :items="menuItems" @select="onMenu" />
        </div>
        <div ref="msgs" class="msgs">
          <div class="wsys isaved">Messages are saved on the CRM lead{{ boot.zoho_mode === 'Simulated' ? ' · Zoho sync simulated' : '' }}</div>
          <div v-if="!(c.messages || []).length && !scheduled.length" class="wsys">No messages yet.</div>
          <template v-for="(m, i) in c.messages || []" :key="m.name || i">
            <div v-if="msgDay(i)" class="wday">{{ msgDay(i) }}</div>
            <InboxMessage :m="m" :can-act="!!c.can_act" :busy="unignoring === m.name" @unignore="unignore" />
          </template>
          <InboxMessage v-for="s in scheduled" :key="'sch-' + s.name" :scheduled="s" :can-act="!!c.can_act" :busy="schedBusy === s.name" @sendnow="schedAct('now', $event)" @cancelscheduled="schedAct('cancel', $event)" />
          <div v-if="escalated && c.lead.titan_escalation_reason" class="wsys">AI on hold · escalated to sales: {{ c.lead.titan_escalation_reason }}</div>
          <div v-if="archived" class="wsys">Archived lead: hidden from lists and the AI stays off. You can still reply, take over or book a call. {{ c.can_archive ? 'Restore it from ⋯ to hand it back to the AI.' : 'A manager can restore it.' }}</div>
          <div v-else-if="!escalated && aiState === 'AI on hold'" class="wsys">AI on hold{{ c.lead.lead_owner ? ` · ${c.lead.lead_owner} is handling this chat` : '' }}</div>
        </div>

        <ApprovalCard v-if="c.pending_approval" :key="c.pending_approval.name" :approval="c.pending_approval" inline @done="afterApproval" @reload="refresh" />

        <div v-if="!c.in_window && channel === 'WhatsApp'" class="wsys" style="margin:6px auto">More than 24 h since the customer's last message: choose an approved template.</div>
        <!-- 1.1.1: Send MTC / LR / invoice: emailed only (the file stays private); with no email on the lead, the customer is asked for it on WhatsApp -->
        <form v-if="docFor" ref="docForm" class="idoc" :aria-label="docNoEmail ? `Ask for email to send the ${docLabel(docFor)}` : `Email ${docLabel(docFor)}`" @submit.prevent="sendDoc" @keydown.esc.stop.prevent="closeDoc(true)">
          <div class="idoc-h"><b>{{ docNoEmail ? `Send ${docLabel(docFor)}` : `Email ${docLabel(docFor)}` }}</b><span v-if="!docNoEmail" class="mut sm">to {{ c.lead.email }}</span><span v-if="docSentOn" class="mut sm">· Last sent {{ dayLabel(docSentOn) }}</span></div>
          <div v-if="!docNoEmail" class="idoc-r">
            <label class="idoc-f idoc-file"><span>File</span><input ref="docFileEl" type="file" :disabled="docBusy" @change="docFile = $event.target.files?.[0] || null" /></label>
            <label class="idoc-f idoc-cap"><span>Message <span class="mut">(optional)</span></span><input v-model="docCaption" :disabled="docBusy" maxlength="1000" :placeholder="`Please find the ${docLabel(docFor)} attached.`" /></label>
          </div>
          <div v-if="docNoEmail" class="idoc-w" role="note"><span aria-hidden="true">⚠</span> This lead has no email address, and documents are sent by email only. Ask the customer for it on WhatsApp, then send the {{ docLabel(docFor) }} once the email is added.</div>
          <div v-else class="mut sm">After the email, the customer is asked on WhatsApp to confirm they received it.</div>
          <div class="idoc-b">
            <button ref="docSendEl" class="blk" :disabled="!canSendDoc">{{ docBusy === 'upload' ? 'Uploading…' : docBusy ? 'Sending…' : docNoEmail ? 'Ask for email on WhatsApp' : `Email ${docLabel(docFor)}` }}</button>
            <button type="button" :disabled="!!docBusy" @click="closeDoc(true)">Cancel</button>
          </div>
        </form>

        <form class="wcmp icmp" @submit.prevent="send">
          <select v-model="channel" aria-label="Channel"><option>WhatsApp</option><option>Email</option></select>
          <select v-if="channel === 'WhatsApp' && !c.in_window" v-model="template" aria-label="Template" class="itpl"><option value="">Choose template…</option><option v-for="t in c.templates || []" :key="t">{{ t }}</option></select>
          <input v-else v-model="text" :placeholder="`Message as ${boot.full_name || 'you'}`" aria-label="Message" />
          <button class="wsend" :disabled="busy || !c.can_act || !canSend" aria-label="Send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 20l18-8L3 4l2 7 9 1-9 1z"/></svg></button>
          <div class="iopts">
            <label v-if="!archived" class="ikeep" :title="escalated ? 'Escalated lead: tick to hand it back to the AI after your reply' : 'Untick to put the AI on hold after your reply'"><input v-model="keepAi" type="checkbox" /> AI keeps handling this lead</label>
            <label class="ikeep"><input v-model="isQuote" type="checkbox" /> This is a quote</label>
            <input v-if="isQuote" v-model.trim="quoteRef" class="iqref" aria-label="Quote reference (optional)" placeholder="Quote reference (optional)" maxlength="140" />
            <span class="idocb" role="group" aria-label="Send a dispatch document">
              <button v-for="d in DOCS" :key="d" type="button" :aria-pressed="docFor === d" :disabled="!c.can_act" @click="openDoc(d, $event.currentTarget)">Send {{ docLabel(d) }}</button>
            </span>
          </div>
        </form>
        <form v-if="boot.is_manager && waSim" class="wcmp" style="border-top:1px solid var(--line)" @submit.prevent="simIn"><label for="inbox-sim" class="mut sm">Test: customer says</label><input id="inbox-sim" v-model="simText" placeholder="Simulated incoming message" /><button>Add</button></form>
      </template>
      <div v-else class="empty" style="margin:auto">{{ convErr || 'Choose a chat.' }}</div>
    </div>

    <InboxSheet v-if="c" :c="c" :busy="busy" :photo-query="photoQuery" @conv="setConv" @action="doAction" @reload="refresh" @senddoc="openDoc" />
    <div v-else class="card pad spec"></div>
    </template><!-- 1.1.2 Direct chats: end of v-else -->
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ApprovalCard from '../components/ApprovalCard.vue'
import InboxMessage from '../components/InboxMessage.vue'
import InboxMoreMenu from '../components/InboxMoreMenu.vue'
import InboxSheet from '../components/InboxSheet.vue'
import DirectChat from '../components/DirectChat.vue'  // 1.1.2 Direct chats
import DirectRow from '../components/DirectRow.vue'  // 1.1.2 Direct chats
import { ago, api, avatarColor, dayLabel, initials, toDate, toDateValue, toLocalInput, uploadFile } from '../api'
import { connected, leadOf, onRealtime } from '../realtime'
import { store, toast } from '../store'
import { act } from '../use'

const route = useRoute(), router = useRouter()
const boot = computed(() => store.boot || {})
const views = ['Needs human', 'Following up', 'All', 'Direct']
const temps = ['Hot', 'Warm', 'Cold'], temp = ref('')
const view = ref('All'), q = ref(''), list = ref([]), listErr = ref(''), sel = ref(route.params.lead || null)
const c = ref(null), convErr = ref(''), text = ref(''), template = ref(''), channel = ref('WhatsApp'), busy = ref(false), simText = ref(''), msgs = ref(null)
const waSim = ref(false), keepAi = ref(true), unignoring = ref(null)
const isQuote = ref(false), quoteRef = ref(''), schedBusy = ref(null)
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
  // 1.1.1
  out.push({ key: 'escalate', label: 'Escalate…', disabled: !x.can_act, form: {
    title: 'Escalate to sales',
    help: archived.value ? 'Assigns the salesperson and logs the reason. The AI stays off.' : 'Puts the AI on hold, assigns the salesperson and logs the reason.',
    submit: 'Escalate',
    fields: [{ key: 'reason', label: 'Reason', type: 'select', options: reasons.value, required: true, empty: 'No escalation reasons set up' },
      { key: 'note', label: 'Note', type: 'textarea', maxlength: 280, placeholder: 'What the salesperson should know' }] } })
  out.push({ key: 'quote', label: 'Mark quote sent…', disabled: !x.can_act, form: {
    title: 'Mark quote sent', help: 'For a quote sent by email or outside the desk.', submit: 'Mark sent',
    // date and time (owner, 8 Dec 2026), so "quote sent, no reply" knows exactly which customer messages came after it.
    // Default and latest are "now" when the form opens, not when the chat loaded (review, 8 Dec 2026).
    fields: [{ key: 'date', label: 'Sent on (date and time)', type: 'datetime-local', required: true,
      value: () => toLocalInput(new Date()), max: () => toLocalInput(new Date()) },
      { key: 'reference', label: 'Quote reference', maxlength: 140 }] } })
  out.push(L.titan_repeat_buyer ? { key: 'unrepeat', label: 'Not a repeat buyer', disabled: !x.can_act } : { key: 'repeat', label: 'Mark as repeat buyer', disabled: !x.can_act })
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
// 1.1.1 header tags, escalation reasons, scheduled messages
const quote = computed(() => c.value?.quote || {})
const quoteTitle = computed(() => [quote.value.reference ? `Reference ${quote.value.reference}` : '', quote.value.count > 1 ? `${quote.value.count} quotes sent` : '', quote.value.no_reply ? 'No customer reply since' : ''].filter(Boolean).join(' · ') || null)
const docsOverdue = computed(() => (c.value?.documents?.items || []).filter((d) => d && d.overdue).map((d) => d.label || d.doc))
const docsUnconfirmed = computed(() => (c.value?.documents?.items || []).filter((d) => d && d.receipt_not_confirmed).map((d) => d.label || d.doc))
const docsWaiting = computed(() => (c.value?.documents?.items || []).filter((d) => d && d.reminder_waiting && !d.received_on).map((d) => d.label || d.doc))
const scheduled = computed(() => (Array.isArray(c.value?.scheduled) ? c.value.scheduled : []).filter((x) => x && x.name))
const fallbackReasons = ref(null)
const reasonLabel = (r) => (r && typeof r === 'object' ? r.reason_label || r.reason || r.label || r.name : r)
const reasons = computed(() => {
  const own = Array.isArray(c.value?.escalation_reasons) ? c.value.escalation_reasons : null
  return [...new Set((own && own.length ? own : fallbackReasons.value || []).map(reasonLabel).filter(Boolean))]
})
watch(() => c.value?.lead?.name, () => {
  if (c.value && !(c.value.escalation_reasons || []).length && fallbackReasons.value == null) {
    fallbackReasons.value = []
    api.escalationReasons().then((r) => { fallbackReasons.value = Array.isArray(r) ? r : [] }).catch(() => {})
  }
})
function applyOrRefresh(r) { if (r && r.lead && !r.access_lost) setConv(r); else return refresh() }
async function schedAct(kind, name) {
  if (schedBusy.value) return
  schedBusy.value = name
  try {
    if (kind === 'now') {
      const r = await act(api.sendScheduledNow(name))
      toast(r?.status === 'Failed' ? `Not sent: ${r.reject_reason || 'WhatsApp did not send'}. Try again from Approvals › Failed.` : 'Sent')
    } else await act(api.cancelScheduled(name), 'Schedule cancelled; the reply is back in Approvals › Pending')
    await refresh(); loadList()
  } catch {} finally { schedBusy.value = null }
}

// 1.1.1 dispatch documents
const DOCS = ['MTC', 'LR', 'Invoice']
const docLabel = (d, cap) => (d === 'Invoice' ? (cap ? 'Invoice' : 'invoice') : d)
const docFor = ref(null), docFile = ref(null), docCaption = ref(''), docBusy = ref(false), docFileEl = ref(null), docForm = ref(null), docSendEl = ref(null)
let docOpener = null
const docSentOn = computed(() => (c.value?.documents?.items || []).find((d) => d && d.doc === docFor.value)?.sent_on || null)
const docNoEmail = computed(() => !!c.value && !String(c.value.lead?.email || '').trim())
// No email: nothing is uploaded or sent; the button asks the customer for their email on WhatsApp.
const canSendDoc = computed(() => !!docFor.value && (docNoEmail.value || !!docFile.value) && !docBusy.value && !!c.value?.can_act)
function openDoc(d, opener) {
  docOpener = opener instanceof HTMLElement ? opener : document.activeElement
  if (docFor.value !== d) { docFile.value = null; docCaption.value = '' }
  docFor.value = d
  nextTick(() => { docForm.value?.scrollIntoView?.({ block: 'nearest' }); (docFileEl.value || docSendEl.value)?.focus() })
}
function closeDoc(refocus) {
  if (docBusy.value) return
  docFor.value = null; docFile.value = null; docCaption.value = ''
  if (refocus && docOpener?.isConnected) docOpener.focus()
}
async function sendDoc() {
  if (!canSendDoc.value) return
  const lead = sel.value, d = docFor.value, ask = docNoEmail.value
  try {
    let url = null
    if (!ask) {
      docBusy.value = 'upload'
      url = await act(uploadFile(docFile.value))  // unattached: send_document attaches it to the lead after checking access
    }
    docBusy.value = 'send'
    const r = await act(api.sendDocument(lead, d, url, ask ? null : docCaption.value.trim() || null))
    // the server's note says what happened when there was more to it (no email; the WhatsApp confirmation waits)
    toast(r?.note || `${docLabel(d, true)} emailed; the customer is asked on WhatsApp to confirm receipt`)
    docBusy.value = false
    closeDoc(false)
    await applyOrRefresh(r); loadList()
  } catch {} finally { docBusy.value = false }
}

const canSend = computed(() => (channel.value === 'WhatsApp' && c.value && !c.value.in_window ? !!template.value : !!text.value.trim()))
// 1.1.2: WhatsApp-style day separators (TODAY, YESTERDAY, 8 DEC) before the first message of each day, as in the prototype
const dayKey = (dt) => { const d = toDate(dt); return d ? d.toDateString() : '' }
function msgDay(i) {
  const ms = c.value?.messages || [], k = dayKey(ms[i]?.at)
  if (!k || (i > 0 && dayKey(ms[i - 1]?.at) === k)) return ''
  const y = new Date(); y.setDate(y.getDate() - 1)
  return (k === new Date().toDateString() ? 'Today' : k === y.toDateString() ? 'Yesterday' : dayLabel(ms[i].at)).toUpperCase()
}

function preview(l) {
  if (!l.last) return l.titan_escalation_reason || 'No messages yet'
  const st = String(l.last.status || '').toLowerCase()
  const pre = l.last.type === 'Outgoing' ? ({ simulated: 'Simulated: ', held: 'Held: ', rejected: 'Rejected: ', failed: 'Failed: ' })[st] || '✓✓ ' : ''
  return pre + (l.last.message || (l.last.attach ? '📎 Attachment' : ''))
}

let t
const debounced = () => { clearTimeout(t); t = setTimeout(loadList, 250) }
// ---- 1.1.2 Direct chats (WhatsApp from numbers with no lead; components/DirectChat.vue)
const directCount = ref(0)  // shown on the Direct tab whichever tab is open
const directs = ref([]), dsel = ref(null), dkey = ref(null)  // dsel: the number the APIs take; dkey: the chat's key (compare by it)
function openDirect(d) { openSeq++; sel.value = null; c.value = null; dsel.value = d.number; dkey.value = d.key; router.replace('/inbox') }
async function directToLead(lead) { dsel.value = null; dkey.value = null; view.value = 'All'; temp.value = ''; await loadList(); open(lead); refreshDirectCount(true) }  // the new lead is in All (no temperature yet)
function directDone() { dsel.value = null; dkey.value = null; loadList(); refreshDirectCount(true) }
// ---- /1.1.2 Direct chats
let loadSeq = 0, countAt = 0
function refreshDirectCount(force) {  // the Direct tab's badge: a light call, at most every 30 s (review, 10 Dec 2026)
  if (!force && Date.now() - countAt < 30000) return
  countAt = Date.now()
  api.directCount().then((n) => { directCount.value = n || 0 }).catch(() => {})
}
async function loadList() {
  const n = ++loadSeq  // a slower, older response never overwrites a newer one (or a tab switch)
  try {
    // 1.1.2 Direct chats: their own "Direct" tab (owner, 10 Dec 2026), newest first; the other tabs list leads only
    if (view.value === 'Direct') {
      const d = (await api.directChats(q.value || null)) || []
      if (n !== loadSeq || view.value !== 'Direct') return
      list.value = []; listErr.value = ''; directs.value = d
      if (!q.value) { directCount.value = d.length; countAt = Date.now() }
      if (dsel.value && !d.some((x) => x.key === dkey.value)) { dsel.value = null; dkey.value = null }
      if (!dsel.value && !sel.value && d[0]) openDirect(d[0])  // never replaces a lead chat the user opened
      return
    }
    const l = (await api.inbox(view.value === 'Following up' ? 'AI active' : view.value, q.value || null, temp.value)) || []
    if (n !== loadSeq || view.value === 'Direct') return
    list.value = l; listErr.value = ''
    directs.value = []
    if (dsel.value) { dsel.value = null; dkey.value = null }
    refreshDirectCount()
    if (!sel.value && !dsel.value && list.value[0]) open(list.value[0].name, true)
  } catch (e) { if (n === loadSeq) listErr.value = e.message }
}
let openSeq = 0
async function open(name, silent) {
  const n = ++openSeq
  dsel.value = null; dkey.value = null  // 1.1.2 Direct chats
  sel.value = name; if (!silent) router.replace(`/inbox/${encodeURIComponent(name)}`)
  try { const x = await api.conversation(name); if (n === openSeq) { setConv(x); convErr.value = '' } } catch (e) { if (n === openSeq) { c.value = null; convErr.value = e.message } }
}
function setConv(x) {
  if (!x || !x.lead) return
  const changed = c.value?.lead?.name !== x.lead.name
  const atBottom = !msgs.value || msgs.value.scrollHeight - msgs.value.scrollTop - msgs.value.clientHeight < 80
  c.value = x
  if (keepFor !== x.lead.name) { keepFor = x.lead.name; keepAi.value = x.state ? !!x.state.keep_ai_default : !x.lead.titan_escalation_reason }
  if (changed) { text.value = ''; template.value = ''; isQuote.value = false; quoteRef.value = ''; docFor.value = null; docFile.value = null; docCaption.value = '' }
  if (changed || atBottom) nextTick(() => msgs.value && (msgs.value.scrollTop = msgs.value.scrollHeight))
}
async function refresh() { if (sel.value) await open(sel.value, true) }

async function send() {
  if (busy.value || !canSend.value) return; busy.value = true
  const keep = keepAi.value && !archived.value
  try {
    const q = isQuote.value
    const x = await act(api.sendReply({ lead: sel.value, text: text.value, channel: channel.value, template: template.value || null, keep_ai: keep ? 1 : 0,
      is_quote: q ? 1 : 0, quote_reference: q ? quoteRef.value || null : null }),
    (keep ? 'Sent; the AI keeps handling this lead' : archived.value || c.value?.lead?.titan_ai_status === 'Stopped' ? 'Sent; the AI stays off' : 'Sent; AI on hold for this lead') + (q ? ' · marked as a quote' : ''))
    text.value = ''; template.value = ''; isQuote.value = false; quoteRef.value = ''; keepFor = null; setConv(x); loadList()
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
async function onMenu(key, v = {}) {
  const lead = sel.value; if (!lead || busy.value) return
  busy.value = true
  try {
    if (key === 'escalate') {
      const r = await act(api.escalateLead(lead, v.reason, v.note || null), `Escalated: ${v.reason}`)
      if (r && r.access_lost) {
        // Escalating an unassigned lead hands it to the default escalation user, so this person can no longer open it.
        toast('Escalated. It is now assigned to the escalation user, so it has left your inbox.')
        await loadList()
        c.value = null; sel.value = null; router.replace('/inbox')
      } else await applyOrRefresh(r)
    }
    else if (key === 'quote') {
      // "YYYY-MM-DDTHH:MM" from the form → "YYYY-MM-DD HH:MM:00"; nothing (or unchanged "now") = the server's now
      const nowLocal = toLocalInput(new Date())
      const when = v.date && v.date !== nowLocal ? `${v.date.replace('T', ' ')}:00` : null
      await applyOrRefresh(await act(api.markQuoteSent(lead, when, v.reference || null), 'Quote marked as sent'))
    }
    else if (key === 'repeat' || key === 'unrepeat') await applyOrRefresh(await act(api.setRepeatBuyer(lead, key === 'repeat'), key === 'repeat' ? 'Marked as a repeat buyer' : 'No longer marked as a repeat buyer'))
    else if (key === 'takeover') { await act(api.takeOver(lead), 'You own this lead now'); await refresh() }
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
watch(() => route.params.lead, (v) => { if (!v || v === sel.value) return; if (view.value === 'Direct') { view.value = 'All'; loadList() } open(v, true) })  // a lead link while on Direct goes to All
</script>

<style scoped>
.tempf button{background:var(--soft)}
/* 1.1.2: closer to the prototype's WhatsApp inbox */
.iwhd-s{font-size:13px}
.tempf{padding-top:0}
.iwho-b{font-weight:500;font-size:15.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.isaved{margin-top:0;font-size:12px}
.icmp select,.icmp>input{border:0;border-radius:8px;background:var(--bg);color:var(--ink);min-height:40px;padding:0 10px}
.icmp select:not(.itpl){flex:none;max-width:130px}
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
.iopts{order:5;width:100%;display:flex;align-items:center;gap:4px 14px;flex-wrap:wrap;padding:0 4px}
.ikeep{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--mut);cursor:pointer;min-height:28px}
.icmp .ikeep input{flex:none;min-height:0;width:15px;height:15px;margin:0;accent-color:#00a884}
.icmp .iqref{flex:0 1 220px;min-height:28px;font-size:13px;padding:2px 8px;border:1px solid var(--line)}
.idocb{display:flex;gap:4px;margin-left:auto;flex-wrap:wrap}
.idocb button{min-height:28px;font-size:12.5px;padding:0 10px;background:var(--bg);border:1px solid var(--line);transition:transform .1s ease-out}
.idocb button[aria-pressed=true]{background:var(--btn);color:var(--btnink);border-color:var(--btn)}
.idocb button:active:not(:disabled){transform:scale(.97)}
.irb{background:light-dark(#efe9ff,#2a2244);color:light-dark(#6e4ff0,#b9a6ff);font-size:11.5px;padding:0 7px}
.iqs{background:light-dark(#e3f5ea,#12301f);color:var(--ok);font-size:11.5px;padding:0 7px}
.iqnr{background:light-dark(#fff3d6,#3a2c0c);color:light-dark(#8a5a00,#f3c66b);font-size:11.5px;padding:0 7px}
.iwho-n .td-due{font-size:11.5px;padding:0 7px}
.idoc{display:grid;gap:8px;margin:6px 10px;padding:10px 12px;border:1px solid var(--line);border-radius:12px;background:var(--bg);transform-origin:bottom right;animation:idoc-in .18s cubic-bezier(.32,.72,0,1)}
@keyframes idoc-in{from{opacity:0;transform:scale(.98)}}
.idoc-h{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap}.idoc-h b{font-weight:600}
.idoc-r{display:flex;gap:8px 12px;flex-wrap:wrap;align-items:flex-end}
.idoc-f{display:grid;gap:3px;font-size:12.5px;color:var(--mut)}
.idoc-f select,.idoc-f input{color:var(--ink);font-size:13.5px;min-height:32px}
.idoc-f select{border:1px solid var(--line);background:var(--bg)}
.idoc-file input{padding:4px 6px;max-width:260px}
.idoc-cap{flex:1 1 200px}.idoc-cap input{width:100%;padding:4px 10px}
.idoc-w{font-size:12.5px;color:light-dark(#8a5a00,#f3c66b);background:var(--warnbg);border-radius:8px;padding:6px 10px}
.idoc-b{display:flex;gap:8px}
@media(max-width:760px){
  .wch{gap:8px}
  .iwho{flex-basis:calc(100% - 52px)}
  .idocb{margin-left:0;width:100%}
  .idoc{margin:6px}.idoc-file input{max-width:100%}.idoc-b button{flex:1}
}
</style>
