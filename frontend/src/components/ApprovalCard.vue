<template>
  <article class="apc" :class="{ inl: inline, done: !actionable }" :aria-label="inline ? 'Reply waiting for approval' : `Approval for ${leadLabel}`">
    <header class="aph">
      <input v-if="selectable && pending" type="checkbox" class="apsel" :checked="selected" :aria-label="`Select approval for ${leadLabel}`" @change="emit('select', $event.target.checked)" />
      <div class="aphm">
        <div class="apt">
          <b>{{ title }}</b>
          <span v-if="a.is_test" class="chip ap-tst">Test</span>
          <span v-if="a.held" class="chip ap-held" title="Supervised mode: this automated message was held and waits for a person">Held in supervised mode</span>
          <span v-if="a.purpose && a.purpose !== 'Reply'" class="chip">{{ a.purpose }}</span>
          <span v-if="a.is_quote && !pending" class="chip ap-quote">Quote{{ a.quote_reference ? ' · ' + a.quote_reference : '' }}</span>
          <span v-if="a.auto_send" class="chip ap-auto" title="FlowForge asked for this reply to be sent at once">Auto-send</span>
          <span v-if="!pending" class="chip" :class="`ap-st-${(a.status || '').toLowerCase()}`">{{ a.status }}</span>
        </div>
        <div class="mut ap-meta">{{ meta }}</div>
        <!-- 1.1.2: why an auto-send reply waits here instead of going out -->
        <div v-if="a.auto_send && pending && a.auto_send_hold" class="ahold">Not auto-sent: {{ a.auto_send_hold }}</div>
      </div>
      <button v-if="!inline && a.lead" type="button" class="ap-open" @click="router.push(`/inbox/${a.lead}`)">Open chat</button>
    </header>

    <ol v-if="!inline && snippet.length" class="apq" aria-label="Latest messages">
      <li v-for="(m, i) in snippet" :key="i" :class="{ out: m.out }"><span class="mut">{{ m.out ? 'Sent' : 'Customer' }} · {{ ago(m.at) }}</span> {{ m.text }}</li>
    </ol>

    <!-- 1.1.1: a scheduled reply that came back because the 24-hour window closed first (owner, 8 Dec 2026) -->
    <div v-if="!scheduled && a.status === 'Pending' && a.send_note" class="ap-note warn" role="note"><span aria-hidden="true">⚠</span><span>{{ a.send_note }}</span></div>
    <!-- 1.1.1: approved with a send time; held until then (Send now / Cancel) -->
    <template v-if="scheduled">
      <div class="ap-sched">
        <span class="ap-clock" aria-hidden="true">🕑</span>
        <span><b>Scheduled for {{ whenLabel(a.send_after) || 'later' }}</b><span v-if="a.decided_by" class="mut"> · approved by {{ a.decided_by }}</span></span>
      </div>
      <div v-if="scheduledText || tplName(a.template)" class="ap-sent">
        <span class="mut sm">Will send{{ a.chosen_option ? ` (${a.chosen_option}${a.edited ? ', edited' : ''})` : '' }}{{ tplName(a.template) ? ` · template ${tplName(a.template)}` : '' }}</span>
        <div v-if="scheduledText">{{ scheduledText }}</div>
      </div>
      <div v-if="a.send_note" class="ap-note warn" role="note"><span aria-hidden="true">⚠</span><span>{{ a.send_note }}</span></div>
      <div v-if="err" class="ap-err sm" role="alert">{{ err }}</div>
      <div class="apb">
        <button type="button" class="blk" :disabled="busy" @click="sendNow">{{ busy === 'now' ? 'Sending…' : 'Send now' }}</button>
        <button type="button" :disabled="busy" title="Cancel the schedule; the reply goes back to Approvals › Pending" @click="cancelSchedule">{{ busy === 'cancel' ? 'Cancelling…' : 'Cancel' }}</button>
        <span class="mut sm ap-bhint">Cancel puts it back in Pending.</span>
      </div>
    </template>

    <!-- 1.1.2: superseded by a newer reply from FlowForge: never sent, nothing to do -->
    <template v-else-if="a.status === 'Superseded'">
      <div class="mut sm">Replaced by a newer reply{{ a.superseded_by ? ` (${a.superseded_by})` : '' }}{{ a.decided_on ? ' at ' + hhmm(a.decided_on) : '' }}</div>
      <div v-if="a.draft" class="ap-sent">
        <span class="mut sm">Draft{{ a.options?.length ? ` (${(a.options.find(o => o.label === 'Standard') || a.options[0]).label})` : '' }}, never sent</span>
        <div>{{ (a.options?.length ? (a.options.find(o => o.label === 'Standard') || a.options[0]).text : a.draft) }}</div>
      </div>
    </template>

    <!-- decided: read-only summary (a Failed one can be tried again, below) -->
    <template v-else-if="!actionable">
      <div v-if="a.sent_text || a.draft" class="ap-sent">
        <span class="mut sm">{{ a.status === 'Sent' ? 'Sent' : 'Draft' }}{{ a.chosen_option ? ` (${a.chosen_option}${a.edited ? ', edited' : ''})` : '' }}{{ a.template ? ` · template ${tplName(a.template)}` : '' }}{{ notification ? ` · WhatsApp Notification ${notification}` : '' }}</span>
        <div>{{ a.sent_text || a.draft }}</div>
      </div>
      <div v-if="a.reject_reason" class="mut sm">Reason: {{ a.reject_reason }}</div>
      <div v-if="a.decided_by" class="mut sm">{{ a.decided_by }}{{ a.decided_on ? ' · ' + ago(a.decided_on) : '' }}</div>
    </template>

    <template v-else>
      <div v-if="failed" class="ap-note bad" role="note"><span aria-hidden="true">⛔</span><span><b>Not sent.</b> {{ a.reject_reason || 'The send failed.' }}<span v-if="a.decided_by" class="mut"> · {{ a.decided_by }}{{ a.decided_on ? ' · ' + ago(a.decided_on) : '' }}</span></span></div>
      <!-- 1.1.1: FlowForge put a send time on the draft: approving without choosing a time schedules it -->
      <div v-if="askedAt" class="ap-sched ap-asked">
        <span class="ap-clock" aria-hidden="true">🕑</span>
        <span><b>FlowForge asks to send at {{ whenLabel(askedAt) }}</b><span class="mut"> · approving schedules it for then</span></span>
      </div>
      <div v-if="askedWarning" class="ap-note warn" role="note"><span aria-hidden="true">⚠</span><span>{{ askedWarning }}</span></div>
      <div v-if="a.contains_price" class="ap-note warn" role="note"><span aria-hidden="true">⚠</span><span><b>Contains a price.</b> Check the figures before you send.</span></div>

      <div v-if="options.length" class="opts">
        <div role="tablist" aria-label="Draft options" class="optl" @keydown="onTabKey">
          <button v-for="(o, i) in options" :key="o.label" :id="`${uid}-tab-${i}`" type="button" role="tab" :aria-selected="i === pick" :aria-controls="`${uid}-panel`" :tabindex="i === pick ? 0 : -1" :class="{ on: i === pick }" @click="pick = i">
            {{ o.label }}<span v-if="isEdited(i)" class="dot" aria-label="edited"></span>
          </button>
        </div>
        <span class="mut sm ap-hint">{{ useTemplate ? 'Draft for reference' : 'Pick one; you can edit it' }}</span>
      </div>

      <!-- A WhatsApp Notification's send held in supervised mode: sent as its own template, as the notification built it. -->
      <div v-if="notification" class="ap-notif">
        <div class="ap-note info" role="note"><span aria-hidden="true">✉</span><span><b>WhatsApp Notification · {{ notification }}:</b> sends its template {{ tplName(a.template) || '—' }} as set up</span></div>
        <div class="prev">
          <span class="mut sm">Preview</span>
          <div class="bub">{{ a.draft || a.template?.preview || '—' }}</div>
        </div>
      </div>

      <div v-else :id="`${uid}-panel`" role="tabpanel" :aria-labelledby="options.length ? `${uid}-tab-${pick}` : null">
        <template v-if="!useTemplate && options.length">
          <label class="vh" :for="`${uid}-txt`">Message to send</label>
          <textarea :id="`${uid}-txt`" v-model="texts[pick]" :rows="inline ? 3 : 4"></textarea>
          <div class="ap-row mut sm">
            <span v-if="isEdited(pick)" class="chip ap-ed">Edited</span>
            <button v-if="isEdited(pick)" type="button" class="ap-link" @click="texts[pick] = options[pick].text">Undo edits</button>
            <span>Within WhatsApp's 24-hour window: this text is sent as written.</span>
          </div>
        </template>
        <template v-else-if="useTemplate">
          <div v-if="options.length" class="draftro"><span class="mut sm">Draft ({{ options[pick]?.label }}), for reference</span><div>{{ options[pick]?.text }}</div></div>
          <div class="ap-note warn" role="note"><span aria-hidden="true">⚠</span><span v-if="!a.in_window"><b>Outside the 24-hour window.</b> WhatsApp only allows an approved template here{{ options.length ? ', so the draft above will not be sent' : '' }}. This template will be sent instead.</span><span v-else>This message is sent as a WhatsApp template.</span></div>
          <div class="tplrow">
            <label :for="`${uid}-tpl`">Template</label>
            <select :id="`${uid}-tpl`" v-model="tpl" :disabled="!tplChoices.length" @change="loadPreview">
              <option v-if="!tplChoices.length" value="">No template set</option>
              <option v-for="t in tplChoices" :key="t.value + t.label" :value="t.value" :disabled="!t.approved">{{ t.label }}{{ t.approved ? '' : ' (waiting for Meta)' }}</option>
            </select>
          </div>
          <div v-if="tpl" class="prev">
            <span class="mut sm">{{ noLead ? 'Preview' : 'Preview, filled from the lead' }}{{ previewLoading ? ' …' : '' }}</span>
            <div class="bub">{{ preview.text || '—' }}</div>
            <div v-if="preview.missing?.length" class="ap-err sm">Missing values for {{ preview.missing.join(', ') }}. {{ noLead ? 'This message has no lead, so choose a template without them.' : 'Fill them on the lead before sending.' }}</div>
            <div v-if="preview.approved === false" class="ap-err sm">This template is not approved by Meta yet, so it can't be sent.</div>
          </div>
        </template>
      </div>

      <div v-if="showBlocked" class="ap-note bad" role="alert"><span aria-hidden="true">⛔</span><span>{{ a.blocked }}</span></div>

      <!-- 1.1.1: quote tracking -->
      <div v-if="canQuote" class="ap-qrow">
        <label class="ap-tick"><input v-model="isQuote" type="checkbox" /> This is a quote</label>
        <input v-if="isQuote" v-model.trim="quoteRef" class="ap-qref" :aria-label="'Quote reference (optional)'" placeholder="Quote reference (optional)" maxlength="140" />
      </div>

      <!-- 1.1.1: Approve & send later -->
      <form v-if="later" class="ap-later" :aria-label="'Approve and send later'" @submit.prevent="scheduleLater" @keydown.esc.stop="later = false">
        <div class="ap-row">
          <div class="seg" role="group" aria-label="Send later by">
            <button type="button" :class="{ on: laterMode === 'time' }" :aria-pressed="laterMode === 'time'" @click="laterMode = 'time'">At a time</button>
            <button type="button" :class="{ on: laterMode === 'delay' }" :aria-pressed="laterMode === 'delay'" @click="laterMode = 'delay'">After a delay</button>
          </div>
          <label v-if="laterMode === 'time'" class="ap-lf"><span class="vh">Send at</span><input ref="laterEl" v-model="laterAt" type="datetime-local" :min="minLocal" required /></label>
          <label v-else class="ap-lf"><span class="vh">Delay in minutes</span><input ref="laterEl" v-model.number="laterMin" type="number" min="1" step="1" inputmode="numeric" required /><span class="mut sm">minutes</span></label>
          <span v-if="laterTarget && laterMode === 'delay'" class="mut sm">Sends at {{ whenLabel(laterTarget) }}</span>
        </div>
        <div v-if="windowWarning" class="ap-note warn" role="note" aria-live="polite"><span aria-hidden="true">⚠</span><span>{{ windowWarning }}</span></div>
        <div v-if="laterError" class="ap-err sm" role="alert">{{ laterError }}</div>
        <div class="apb">
          <button class="blk" :disabled="!canSchedule">{{ busy === 'later' ? 'Scheduling…' : 'Approve & schedule' }}</button>
          <button type="button" :disabled="!!busy" @click="later = false">Cancel</button>
        </div>
      </form>

      <div v-if="err" class="ap-err sm" role="alert">{{ err }}</div>

      <form v-if="rejecting" class="ap-rej" @submit.prevent="reject" @keydown.esc.stop="cancelReject">
        <label :for="`${uid}-why`" class="sm">Why reject? <span class="mut">(saved on the approval; the lead is not changed)</span></label>
        <div class="ap-row">
          <input :id="`${uid}-why`" ref="whyEl" v-model.trim="why" required placeholder="Reason" />
          <button class="ap-danger" :disabled="busy || !why">Reject</button>
          <button type="button" :disabled="busy" @click="cancelReject">Cancel</button>
        </div>
      </form>
      <div v-else-if="!later" class="apb">
        <button type="button" class="blk" :disabled="!canApprove" @click="approve">{{ busy ? (askedAt ? 'Scheduling…' : 'Sending…') : failed ? 'Try again' : askedAt ? 'Approve & schedule' : useTemplate ? 'Send template' : 'Approve & send' }}</button>
        <button v-if="canLater" type="button" :disabled="!canApprove" @click="openLater">Approve &amp; send later</button>
        <button type="button" :disabled="!!busy" @click="startReject">{{ failed ? 'Dismiss' : options.length > 1 ? 'Reject all options' : 'Reject' }}</button>
      </div>
    </template>
  </article>
</template>

<script>
// Template purposes are the same for every card: load them once per page view.
let purposesPromise = null
let uidN = 0
</script>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ago, api, hhmm, toDate, toLocalInput, toServer, whenLabel } from '../api'
import { toast } from '../store'

const props = defineProps({
  approval: { type: Object, required: true },
  inline: Boolean,
  selectable: Boolean,
  selected: Boolean,
})
// reload: the card's data is out of date (e.g. the 24-hour window closed); the page refetches it.
const emit = defineEmits(['done', 'select', 'reload'])
const router = useRouter()
const uid = `apc${++uidN}`
const a = computed(() => props.approval || {})
const pending = computed(() => (a.value.status || 'Pending') === 'Pending')
const failed = computed(() => a.value.status === 'Failed')
const scheduled = computed(() => a.value.status === 'Scheduled')
const actionable = computed(() => pending.value || failed.value)  // a Failed approval can be tried again
// A message held in supervised mode with no lead (sent from a deal or contact page): titled by its number.
const noLead = computed(() => !a.value.lead && !!a.value.held)
const leadLabel = computed(() => noLead.value ? `No lead · to ${a.value.to || 'unknown number'}` : a.value.organization || a.value.lead_name || a.value.lead || 'lead')
// Held WhatsApp Notification send: no options, no template picker; approving sends the notification's own template.
const notification = computed(() => (a.value.held && a.value.notification) || '')
const options = computed(() => notification.value ? [] : (Array.isArray(a.value.options) && a.value.options.length ? a.value.options : a.value.draft ? [{ label: 'Standard', text: a.value.draft }] : []).filter((o) => o && o.text != null))
const useTemplate = computed(() => !notification.value && (!a.value.in_window || !options.value.length))
const snippet = computed(() => (a.value.snippet || []).filter((m) => m && m.text))

const title = computed(() => {
  if (!props.inline) return leadLabel.value
  const p = a.value.purpose && a.value.purpose !== 'Reply' ? a.value.purpose : 'Reply'
  return `${p} waiting for your approval`
})
const meta = computed(() => [a.value.channel, a.value.source ? `from ${a.value.source}` : null, a.value.creation ? ago(a.value.creation) : null, props.inline ? null : a.value.lead_name && a.value.organization ? a.value.lead_name : null].filter(Boolean).join(' · '))

// option tabs and edits (kept locally; a live refresh of the list doesn't wipe them)
const pick = ref(Math.max(0, options.value.findIndex((o) => o.label === (a.value.chosen_option || 'Standard'))))
const texts = reactive(options.value.map((o) => o.text || ''))
const isEdited = (i) => options.value[i] && texts[i] != null && texts[i] !== (options.value[i].text || '')
function onTabKey(e) {
  const n = options.value.length
  if (!n || !['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return
  e.preventDefault()
  pick.value = e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : (pick.value + (e.key === 'ArrowRight' ? 1 : n - 1)) % n
  nextTick(() => document.getElementById(`${uid}-tab-${pick.value}`)?.focus())
}

// template (outside the window, or a purpose approval with no drafts)
const tplName = (t) => (t && typeof t === 'object' ? t.name : t) || ''
const tpl = ref(tplName(a.value.template))
const purposes = ref(null)
const tplChoices = computed(() => {
  const out = []
  const cur = a.value.template
  for (const p of purposes.value?.purposes || []) {
    if (p.template && !out.some((x) => x.value === p.template)) out.push({ value: p.template, label: `${p.purpose} · ${p.template}`, approved: !!p.approved })
  }
  if (cur?.name && !out.some((x) => x.value === cur.name)) out.unshift({ value: cur.name, label: `${cur.purpose ? cur.purpose + ' · ' : ''}${cur.name}`, approved: !!cur.approved })
  return out
})
const preview = reactive({ text: a.value.template?.preview || '', missing: [], approved: a.value.template ? !!a.value.template.approved : null })
const previewLoading = ref(false)
const previewFor = ref('')  // the template the preview above was loaded for
let previewSeq = 0
async function loadPreview() {
  if (!tpl.value || !a.value.name) return
  const n = ++previewSeq, want = tpl.value
  previewLoading.value = true
  try {
    const r = await api.previewApproval(a.value.name, want)
    if (n !== previewSeq) return
    Object.assign(preview, { text: r?.text || '', missing: r?.missing || [], approved: r?.approved ?? null })
    previewFor.value = want
  } catch (e) { if (n === previewSeq) err.value = e.message } finally { if (n === previewSeq) previewLoading.value = false }
}
// The row's "blocked" is about the default template; once another template is picked, its own preview decides.
const showBlocked = computed(() => !!a.value.blocked && (!useTemplate.value || !tpl.value || tpl.value === tplName(a.value.template)))

const busy = ref(false), err = ref(''), rejecting = ref(false), why = ref(''), whyEl = ref(null)
const canApprove = computed(() => {
  if (busy.value) return false
  if (notification.value) return true
  // Template: only the chosen template's own preview counts (approved by Meta, every placeholder filled).
  if (useTemplate.value) return !!tpl.value && previewFor.value === tpl.value && !previewLoading.value && preview.approved === true && !preview.missing?.length
  if (a.value.blocked) return false
  return !!(texts[pick.value] || '').trim()
})

// 1.1.1 quote tick (FlowForge may have ticked it on the draft)
const canQuote = computed(() => !!a.value.lead && !notification.value)
const isQuote = ref(!!a.value.is_quote), quoteRef = ref(a.value.quote_reference || '')
const quoteArgs = () => (canQuote.value ? { is_quote: isQuote.value, quote_reference: isQuote.value ? quoteRef.value : null } : {})

// 1.1.1 Approve & send later. Free-form text is never held past the 24-hour window: the server brings the time
// forward to 10 minutes before it closes (or sends at once). Templates can be scheduled at any time.
const canLater = computed(() => pending.value && !notification.value)
const later = ref(false), laterMode = ref('time'), laterAt = ref(''), laterMin = ref(60), laterEl = ref(null)
const now = ref(Date.now())
let nowT = null
watch(later, (v) => { clearInterval(nowT); if (v) { now.value = Date.now(); nowT = setInterval(() => (now.value = Date.now()), 30000) } })
onUnmounted(() => clearInterval(nowT))
const minLocal = computed(() => toLocalInput(new Date(now.value)))
const laterTarget = computed(() => {
  if (laterMode.value === 'time') return toDate(laterAt.value)
  const m = Number(laterMin.value)
  return m > 0 ? new Date(now.value + m * 60000) : null
})
const laterError = computed(() => {
  if (laterMode.value === 'delay') return laterMin.value !== '' && !(Number(laterMin.value) >= 1) ? 'Enter a delay of at least 1 minute.' : ''
  const t = laterTarget.value
  return t && t.getTime() <= now.value ? 'Choose a time in the future.' : ''
})
const windowCloses = computed(() => toDate(a.value.window_closes_at))
const windowWarning = computed(() => {
  const t = laterTarget.value, close = windowCloses.value
  if (!t || !close || useTemplate.value || t <= close) return ''
  const fwd = new Date(close.getTime() - 10 * 60000)
  return fwd.getTime() <= now.value
    ? `The WhatsApp window closes at ${hhmm(close)}: it will be sent right away instead`
    : `The WhatsApp window closes at ${hhmm(close)}: it will be sent at ${hhmm(fwd)} instead`
})
const canSchedule = computed(() => canApprove.value && !!laterTarget.value && !laterError.value)
// The draft's own send time (FlowForge's send_after), while it is still ahead: approving without a time schedules it.
const cardNow = ref(Date.now())
let cardT = null
onMounted(() => { cardT = setInterval(() => (cardNow.value = Date.now()), 30000) })
onUnmounted(() => clearInterval(cardT))
const askedAt = computed(() => {
  if (!pending.value || notification.value || !a.value.send_after) return null
  const t = toDate(a.value.send_after)
  return t && t.getTime() > cardNow.value ? t : null
})
const askedWarning = computed(() => {
  const t = askedAt.value, close = windowCloses.value
  if (!t || !close || useTemplate.value || t <= close) return ''
  const fwd = new Date(close.getTime() - 10 * 60000)
  return fwd.getTime() <= cardNow.value
    ? `The WhatsApp window closes at ${hhmm(close)}: it will be sent right away instead`
    : `The WhatsApp window closes at ${hhmm(close)}: it will be sent at ${hhmm(fwd)} instead`
})
function openLater() {
  if (!laterAt.value) laterAt.value = toLocalInput(new Date(Date.now() + 60 * 60000))
  later.value = true; err.value = ''
  nextTick(() => laterEl.value?.focus())
}
async function scheduleLater() {
  if (!canSchedule.value) return
  busy.value = 'later'; err.value = ''
  const o = options.value[pick.value]
  const args = { ...(useTemplate.value ? { option: o?.label || null, template: tpl.value } : { option: o?.label || null, text: texts[pick.value] }), ...quoteArgs() }
  if (laterMode.value === 'time') args.send_after = toServer(laterTarget.value)
  else args.send_delay_minutes = Math.round(Number(laterMin.value))
  try {
    const row = await api.decideOption(a.value.name, 'Approved', args)
    if (row?.status === 'Failed') { err.value = row.reject_reason || 'WhatsApp did not send.'; emit('done', row); return }
    const when = whenLabel(row?.send_after) || whenLabel(laterTarget.value)
    toast(row?.status === 'Sent' ? 'Sent now: the WhatsApp window was about to close' : `Scheduled for ${when}${row?.send_note ? '. ' + row.send_note : ''}`)
    later.value = false
    emit('done', row || { name: a.value.name, status: 'Scheduled' })
  } catch (e) {
    err.value = e.message
    if (/24-hour window has closed/i.test(e.message || '')) emit('reload')
  } finally { busy.value = false }
}

// 1.1.1 a Scheduled approval: what it will send, Send now, Cancel (back to Pending)
const scheduledText = computed(() => {
  const x = a.value
  if (x.sent_text) return x.sent_text
  const o = (Array.isArray(x.options) ? x.options : []).find((y) => y && y.label === x.chosen_option)
  return o?.text || (tplName(x.template) ? x.template?.preview || '' : x.draft || '')
})
async function sendNow() {
  if (busy.value) return
  busy.value = 'now'; err.value = ''
  try {
    const row = await api.sendScheduledNow(a.value.name)
    if (row?.status === 'Failed') { err.value = row.reject_reason || 'WhatsApp did not send.'; toast('Not sent. It is under Approvals › Failed, where you can try again.'); emit('done', row); return }
    toast('Sent')
    emit('done', row && row.name ? row : { name: a.value.name, status: 'Sent' })
  } catch (e) { err.value = e.message } finally { busy.value = false }
}
async function cancelSchedule() {
  if (busy.value) return
  busy.value = 'cancel'; err.value = ''
  try {
    const row = await api.cancelScheduled(a.value.name)
    toast('Schedule cancelled; the reply is back in Approvals › Pending')
    emit('done', row && row.name ? row : { name: a.value.name, status: 'Pending' })
  } catch (e) { err.value = e.message } finally { busy.value = false }
}

async function approve() {
  if (!canApprove.value) return
  busy.value = true; err.value = ''
  const o = options.value[pick.value]
  const args = notification.value ? {} : { ...(useTemplate.value ? { option: o?.label || null, template: tpl.value } : { option: o?.label || null, text: texts[pick.value] }), ...quoteArgs() }
  try {
    const row = await api.decideOption(a.value.name, 'Approved', args)
    if (row?.status === 'Failed') {
      err.value = row.reject_reason || 'WhatsApp did not send.'
      if (!failed.value) toast('Not sent. It is under Approvals › Failed, where you can try again.')
      emit('done', row); return
    }
    // The toast follows what the server did: a draft with FlowForge's send time is Scheduled, not sent.
    if (row?.status === 'Scheduled') {
      toast(`Scheduled for ${whenLabel(row.send_after) || 'later'}${row.send_note ? '. ' + row.send_note : ''}`)
    } else if (row?.status === 'Sent') {
      toast((notification.value || useTemplate.value ? 'Template sent' : `${o?.label || 'Reply'} sent; the other options are closed`) + (row.send_note ? '. ' + row.send_note : '') + (canQuote.value && isQuote.value ? ' · marked as a quote' : ''))
    } else {
      toast(row?.status ? `Reply ${String(row.status).toLowerCase()}` : 'Done')
    }
    emit('done', row)
  } catch (e) {
    err.value = e.message
    // C1/BR6: the window closed after this card was loaded. Refetch, so the template picker appears; nothing was sent.
    if (/24-hour window has closed/i.test(e.message || '')) emit('reload')
  } finally { busy.value = false }
}
function startReject() { rejecting.value = true; err.value = ''; nextTick(() => whyEl.value?.focus()) }
function cancelReject() { rejecting.value = false; why.value = '' }
async function reject() {
  if (!why.value) return
  busy.value = true; err.value = ''
  try {
    const row = await api.decideOption(a.value.name, 'Rejected', { reason: why.value })
    toast('Rejected; the reason is saved on the approval')
    rejecting.value = false
    emit('done', row)
  } catch (e) { err.value = e.message } finally { busy.value = false }
}

async function initTemplate() {
  if (!actionable.value || !useTemplate.value) return
  if (!purposesPromise) purposesPromise = api.templatePurposes().catch(() => { purposesPromise = null; return null })
  purposes.value = await purposesPromise
  if (!tpl.value) tpl.value = tplName(a.value.template) || tplChoices.value.find((t) => t.approved)?.value || ''
  loadPreview()
}
onMounted(initTemplate)
// After a reload the card may switch to a template (window closed): set up the picker and preview then.
watch(useTemplate, (v) => { if (v) initTemplate() })
</script>

<style scoped>
.apc{display:grid;gap:10px;padding:16px 20px;border-bottom:1px solid var(--line)}
.apc:last-child{border-bottom:0}
.apc.inl{border:1px solid light-dark(#d9cffd,#4b3c8f);background:light-dark(#f7f4ff,#1d1830);border-radius:12px;margin:8px 12px;padding:12px 14px;max-height:52vh;overflow:auto}
.aph{display:flex;gap:10px;align-items:flex-start}
.apsel{margin-top:4px;width:16px;height:16px;flex:none;accent-color:var(--btn)}
.aphm{flex:1;min-width:0}
.apt{display:flex;gap:6px;align-items:center;flex-wrap:wrap}.apt b{font-weight:600}
.ap-meta{font-size:12.5px}
.ap-auto{background:light-dark(#e8f3ff,#16263a);color:light-dark(#1f5fae,#8fc1ff);font-size:11.5px;padding:1px 6px}
.ahold{font-size:12.5px;color:light-dark(#8a5a00,#f1c470);margin-top:2px}
.ap-st-superseded{background:var(--soft);color:var(--mut, inherit)}
.ap-tst{background:light-dark(#e8eefc,#1b2742);color:light-dark(#2b56c4,#9db8ff)}
.ap-held{background:light-dark(#fff3d6,#3a2c0c);color:light-dark(#8a5a00,#f3c66b)}
.ap-ed{background:light-dark(#efe9ff,#2a2244);color:light-dark(#6e4ff0,#b9a6ff)}
.ap-st-sent{background:light-dark(#e3f5ea,#12301f);color:var(--ok)}.ap-st-rejected,.ap-st-failed{background:light-dark(#fff0f0,#3a1a1a);color:var(--hot)}
.apq{list-style:none;margin:0;padding:0 0 0 10px;border-left:3px solid var(--line);font-size:13.5px;display:grid;gap:3px}
.apq li{overflow-wrap:anywhere}.apq li.out{color:var(--mut)}.apq .mut{font-size:12px}
.opts{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.optl{display:inline-flex;gap:4px;background:var(--soft);border-radius:9px;padding:2px}
.optl button{min-height:30px;font-size:13px;background:none;display:inline-flex;align-items:center;gap:5px;transition:background-color .15s ease,transform .1s ease-out}
.optl button:active{transform:scale(.97)}
.optl button.on{background:var(--bg);box-shadow:0 1px 2px #0002}
.dot{width:6px;height:6px;border-radius:50%;background:light-dark(#6e4ff0,#b9a6ff)}
.ap-hint{margin-left:auto}
textarea{width:100%;font-size:14px;border-radius:10px;padding:8px 10px;resize:vertical;line-height:1.45}
.ap-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:4px}
.ap-rej .ap-row input{flex:1;min-width:180px}
.ap-link{background:none;min-height:0;padding:0;color:var(--blue);font-size:12.5px;font-weight:500}
.ap-link:hover{background:none;text-decoration:underline}
.draftro{border:1px dashed var(--line);border-radius:10px;padding:8px 10px;font-size:13.5px;color:var(--mut);white-space:pre-wrap;overflow-wrap:anywhere}
.ap-note{display:flex;gap:8px;align-items:flex-start;border-radius:10px;padding:8px 12px;font-size:13.5px}
.ap-note.warn{background:var(--warnbg)}.ap-note.info{background:var(--soft)}
.ap-notif{display:grid;gap:8px}.ap-note.bad{background:light-dark(#fff0f0,#3a1a1a);color:var(--hot)}
.ap-note b{font-weight:600}
.tplrow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:13.5px}.tplrow select{max-width:100%}
.prev .bub{background:light-dark(#dcf8c6,#144d37);border-radius:10px;padding:8px 10px;margin-top:4px;font-size:14px;max-width:520px;white-space:pre-wrap;overflow-wrap:anywhere}
.ap-err{color:var(--hot);margin-top:4px}
.apb{display:flex;gap:8px;flex-wrap:wrap}
.apb button,.ap-open,.ap-rej button{transition:transform .1s ease-out}
.apb button:active:not(:disabled),.ap-rej button:active:not(:disabled){transform:scale(.97)}
.ap-danger{background:var(--hot);color:#fff}.ap-danger:hover{background:var(--hot);opacity:.9}
.ap-st-scheduled{background:var(--blue2);color:var(--blue)}
.ap-quote{background:light-dark(#e3f5ea,#12301f);color:var(--ok)}
.ap-qrow{display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;font-size:13.5px}
.ap-tick{display:inline-flex;align-items:center;gap:6px;cursor:pointer;min-height:32px}
.ap-tick input{width:16px;height:16px;margin:0;accent-color:var(--btn)}
.ap-qref{flex:1 1 200px;max-width:320px;font-size:14px;padding:4px 10px}
.ap-later{display:grid;gap:8px;background:var(--soft);border-radius:10px;padding:10px 12px;transform-origin:top left;animation:ap-in .18s cubic-bezier(.32,.72,0,1)}
.apc.inl .ap-later{background:light-dark(#fff,#15121f)}
@keyframes ap-in{from{opacity:0;transform:scale(.98)}}
.ap-lf{display:inline-flex;align-items:center;gap:6px}
.ap-lf input{font-size:14px;padding:4px 8px;min-height:32px}
.ap-lf input[type=number]{width:90px}
.ap-sched{display:flex;gap:8px;align-items:flex-start;font-size:14px}
.ap-sched b{font-weight:600}
.ap-bhint{align-self:center}
.ap-sent{font-size:13.5px;white-space:pre-wrap;overflow-wrap:anywhere}.ap-sent div{margin-top:2px}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media(max-width:760px){.apc{padding:14px}.apc.inl{margin:8px 6px;max-height:none}.ap-hint{margin-left:0;width:100%}.apb button{flex:1 1 auto}.ap-bhint{width:100%}.ap-qref{max-width:none}}
</style>
