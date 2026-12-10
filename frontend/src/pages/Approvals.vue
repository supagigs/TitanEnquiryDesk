<template>
  <div class="aphd">
    <div>
      <h2 class="hello" style="margin-top:0">{{ heading }}</h2>
      <p v-if="status === 'Scheduled'" class="lede">Approved replies waiting for their send time. Send one now, or cancel it to put it back in Pending. Nothing free-form is held past WhatsApp's 24-hour window.</p>
      <p v-else-if="status === 'Superseded'" class="lede">Older AI drafts retired because FlowForge created a newer reply for the same lead. They were never sent and need nothing from you; they are kept apart from rejections.</p>
      <p v-else class="lede">One card per message. Pick one of the drafts (Short, Standard or Detailed), adjust it if needed, and send. Only one option can ever be sent.</p>
    </div>
    <div class="seg" role="group" aria-label="Status">
      <button v-for="s in statuses" :key="s" type="button" :class="{ on: status === s }" :aria-pressed="status === s" @click="setStatus(s)">{{ s }}<span v-if="s === 'Superseded' && supCount" class="mut"> {{ supCount }}</span></button>
    </div>
  </div>

  <div class="card">
    <div class="tabs apbar">
      <div class="apf" role="group" aria-label="Filter approvals">
        <button v-for="f in filters" :key="f.v" type="button" :class="{ on: filter === f.v }" :aria-pressed="filter === f.v" @click="setFilter(f.v)">{{ f.label }}</button>
      </div>
      <div v-if="canBulk" class="apbulk">
        <label class="apall sm"><input type="checkbox" :checked="allSelected" :indeterminate.prop="someSelected" @change="toggleAll($event.target.checked)" /> Select all</label>
        <template v-if="sel.size">
          <span class="mut sm">{{ sel.size }} selected</span>
          <button v-if="!bulkOpen" type="button" @click="openBulk">Reject selected</button>
        </template>
        <span v-else class="mut sm apbhint">Tick cards to reject several at once</span>
      </div>
    </div>
    <form v-if="bulkOpen && sel.size" class="apbr" @submit.prevent="bulkReject" @keydown.esc="bulkOpen = false">
      <label for="ap-bulk-why" class="sm">Reason for rejecting {{ sel.size }} {{ sel.size === 1 ? 'approval' : 'approvals' }}</label>
      <input id="ap-bulk-why" ref="bulkEl" v-model.trim="bulkWhy" required placeholder="Reason" />
      <button class="ap-danger" :disabled="bulkBusy || !bulkWhy">Reject {{ sel.size }}</button>
      <button type="button" :disabled="bulkBusy" @click="bulkOpen = false">Cancel</button>
    </form>

    <div v-if="loading && !list" style="padding:16px 20px"><div v-for="n in 3" :key="n" class="skel"></div></div>
    <div v-else-if="error" class="err" style="margin:16px 20px" role="alert">{{ error }} <button type="button" style="margin-left:8px" @click="load()">Try again</button></div>
    <div v-else-if="!list || !list.length" class="empty">{{ emptyText }}</div>
    <div v-else>
      <ApprovalCard v-for="a in list" :key="a.name" :approval="a" :selectable="canBulk" :selected="sel.has(a.name)" @select="(on) => toggle(a.name, on)" @done="onDone" @reload="load(true)" />
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import ApprovalCard from '../components/ApprovalCard.vue'
import { api } from '../api'
import { connected, onRealtime } from '../realtime'
import { store, toast } from '../store'

// 1.1.1: Scheduled (approved, sent at a set time). 1.1.2: Superseded (replaced by a newer FlowForge reply, never sent)
const statuses = ['Pending', 'Scheduled', 'Sent', 'Rejected', 'Failed', 'Superseded']
const supCount = ref(0)
async function loadSupCount() { try { const r = await api.approvalsFiltered('Superseded', null); supCount.value = Array.isArray(r) ? r.length : 0 } catch { /* the count is a hint only */ } }
const status = ref('Pending'), filter = ref('all')
const list = ref(null), error = ref(''), loading = ref(true)
const sel = ref(new Set())
const bulkOpen = ref(false), bulkWhy = ref(''), bulkBusy = ref(false), bulkEl = ref(null)

const filters = computed(() => [{ v: 'all', label: 'All' }, { v: 'outside', label: 'Outside 24h' }, ...(store.boot?.is_admin ? [{ v: 'test', label: 'Test leads' }] : [])])
const canBulk = computed(() => !!store.boot?.is_manager && status.value === 'Pending' && !!list.value?.length)
const allSelected = computed(() => !!list.value?.length && list.value.every((a) => sel.value.has(a.name)))
const someSelected = computed(() => sel.value.size > 0 && !allSelected.value)
const heading = computed(() => {
  if (status.value === 'Scheduled') return list.value?.length === 1 ? '1 reply scheduled' : list.value?.length ? `${list.value.length} replies scheduled` : 'Scheduled replies'
  if (status.value !== 'Pending') return `${status.value} approvals`
  const n = list.value?.length
  if (n == null) return 'Approvals'
  return n === 1 ? '1 reply waiting' : `${n} replies waiting`
})
const emptyText = computed(() => {
  if (status.value === 'Scheduled') return 'Nothing scheduled. Replies approved with “Approve & send later” wait here until their send time.'
  if (status.value === 'Superseded') return 'No superseded drafts.'
  if (status.value === 'Failed') return 'Nothing failed. Replies that WhatsApp did not send appear here, to try again.'
  if (status.value !== 'Pending') return `Nothing ${status.value.toLowerCase()}.`
  return filter.value === 'outside' ? 'Nothing waiting outside the 24-hour window.' : filter.value === 'test' ? 'No test-lead approvals waiting.' : 'Nothing waiting. New drafts appear here as customers write in.'
})

let seq = 0
async function load(quiet) {
  const n = ++seq
  if (!quiet) loading.value = true
  try {
    const r = await api.approvalsFiltered(status.value, filter.value === 'all' ? null : filter.value)
    if (n !== seq) return
    list.value = Array.isArray(r) ? r : []
    if (status.value === 'Superseded') supCount.value = list.value.length
    else loadSupCount()
    error.value = ''
    const names = new Set(list.value.map((a) => a.name))
    sel.value = new Set([...sel.value].filter((x) => names.has(x)))
    if (!sel.value.size) bulkOpen.value = false
  } catch (e) { if (n === seq) error.value = e.message } finally { if (n === seq) loading.value = false }
}
function setStatus(s) { if (s === status.value) return; status.value = s; list.value = null; sel.value = new Set(); load() }
function setFilter(f) { if (f === filter.value) return; filter.value = f; list.value = null; sel.value = new Set(); load() }
function toggle(name, on) { const s = new Set(sel.value); on ? s.add(name) : s.delete(name); sel.value = s }
function toggleAll(on) { sel.value = on ? new Set((list.value || []).map((a) => a.name)) : new Set() }
function openBulk() { bulkOpen.value = true; nextTick(() => bulkEl.value?.focus()) }
function onDone(row) {
  // e.g. sent from Pending, or a Failed one sent on "Try again": it leaves this view
  if (row?.name && row.status && row.status !== status.value) list.value = (list.value || []).filter((a) => a.name !== row.name)
  if (row?.name) toggle(row.name, false)
  load(true)
}
async function bulkReject() {
  if (!bulkWhy.value || !sel.value.size) return
  bulkBusy.value = true
  try {
    const r = await api.bulkReject([...sel.value], bulkWhy.value)
    const n = r?.rejected ?? sel.value.size
    toast(`Rejected ${n} ${n === 1 ? 'approval' : 'approvals'}`)
    sel.value = new Set(); bulkOpen.value = false; bulkWhy.value = ''
    load(true)
  } catch (e) { toast(e.message) } finally { bulkBusy.value = false }
}

// Live updates: new drafts and decisions made elsewhere appear without a page refresh.
let liveT
function onLive() { clearTimeout(liveT); liveT = setTimeout(() => { if (!document.hidden) load(true) }, 400) }
const stopLive = onRealtime(['titan_desk_update', 'whatsapp_message'], onLive)
const pollT = setInterval(() => { if (!connected.value && !document.hidden) load(true) }, 20000)
function onVisible() { if (!document.hidden) onLive() }
onMounted(() => { load(); document.addEventListener('visibilitychange', onVisible) })
onUnmounted(() => { stopLive(); clearInterval(pollT); clearTimeout(liveT); document.removeEventListener('visibilitychange', onVisible) })
</script>

<style scoped>
.aphd{display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px;align-items:flex-start}
.apbar{display:flex;align-items:center;gap:10px;padding:10px 16px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.apf{display:flex;gap:6px;flex-wrap:wrap}
.apbulk{margin-left:auto;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.apall{display:flex;align-items:center;gap:6px;cursor:pointer}.apall input{width:16px;height:16px;accent-color:var(--btn)}
.apbr{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 16px;border-bottom:1px solid var(--line);background:var(--soft)}
.apbr input{flex:1;min-width:200px}
.ap-danger{background:var(--hot);color:#fff}.ap-danger:hover{background:var(--hot);opacity:.9}
@media(max-width:760px){.apbulk{margin-left:0;width:100%}.apbhint{display:none}}
</style>
