<template>
  <!-- 1.1.2 (Direct chats): a WhatsApp chat from a number with no lead. Renders the thread card and the side card
       (two grid cells of the Inbox). No reply box until the chat is on a lead (owner, 10 Dec 2026). -->
  <div class="card thr wchat dirc">
    <template v-if="d">
      <div class="wch">
        <span class="wav dav" aria-hidden="true">{{ avatar }}</span>
        <div class="whn"><b>{{ d.profile_name || d.number }}<span class="chip dir">Direct</span><span v-if="d.is_test" class="chip itst">Test</span></b>
          <div class="mut">{{ d.profile_name ? d.number + ' · ' : '' }}WhatsApp · not in CRM</div></div>
        <button class="blk" type="button" :disabled="busy" @click="mode = 'create'">Create lead</button>
        <details ref="more" class="dmore"><summary class="wib" aria-label="More actions">⋯</summary>
          <div class="dmenu"><button type="button" @click="setMode('link')">Link to existing lead</button><button type="button" class="dspam" :disabled="busy" @click="spam">Mark as spam</button></div></details>
      </div>
      <div ref="msgs" class="msgs wbg">
        <template v-for="(m, i) in d.messages" :key="m.name">
          <div v-if="dayOf(m) !== dayOf(d.messages[i - 1])" class="wday">{{ dayOf(m) }}</div>
          <div class="wm2" :class="m.type === 'Incoming' ? 'in' : 'out'">
            <span v-if="m.attach && m.content_type === 'image'" class="dimg" role="img" aria-label="Photo from customer">📷 Photo</span>
            <span v-else-if="m.attach" class="dimg">📎 {{ m.preview }}</span>
            <template v-if="m.message">{{ m.message }}</template>
            <span class="wtm">{{ hm(m.creation) }}</span>
          </div>
        </template>
      </div>
      <div class="dcmp" role="note">Create a lead or link this chat to one to reply.</div>
    </template>
    <div v-else-if="err" class="err" style="margin:14px" role="alert">{{ err }}</div>
    <div v-else class="empty">Loading…</div>
  </div>

  <div class="card pad spec">
    <template v-if="d && mode === 'create'">
      <h2 class="dh">Create lead</h2>
      <p class="mut dsub">From this WhatsApp chat. The chat moves onto the new lead.</p>
      <form class="dform" @submit.prevent="create">
        <label>Contact name<input v-model="f.first_name" placeholder="Name" required /></label>
        <label>Company<input v-model="f.organization" placeholder="Company" /></label>
        <label>Mobile (WhatsApp)<input :value="d.number" disabled /></label>
        <label>Product line<select v-model="f.product_line"><option value="">Choose…</option><option v-for="p in lines" :key="p">{{ p }}</option></select></label>
        <label>City<input v-model="f.city" placeholder="City" /></label>
        <label>Owner<select v-model="f.owner" :disabled="!boot.is_manager"><option v-for="u in owners" :key="u.name" :value="u.name">{{ u.full_name || u.name }}</option></select></label>
        <label class="row"><input v-model="f.ai_active" type="checkbox" /> AI starts qualifying this lead</label>
        <div class="acts"><button class="blk" :disabled="busy || !f.first_name.trim()">Create lead</button><button type="button" @click="mode = ''">Cancel</button></div>
      </form>
    </template>
    <template v-else-if="d && mode === 'link'">
      <h2 class="dh">Link to an existing lead</h2>
      <p class="mut dsub">For a customer writing from another number. The chat and this number are added to the lead.</p>
      <input v-model="lq" class="dlq" placeholder="Search leads by name, company or number" aria-label="Search leads" @input="searchLeads" />
      <div class="dll" role="radiogroup" aria-label="Leads">
        <label v-for="l in cand" :key="l.name" class="dlr" :class="{ on: pick === l.name }"><input v-model="pick" type="radio" name="dl" :value="l.name" />
          <span><b>{{ l.organization || l.lead_name }}</b><span class="mut"> · {{ l.lead_name }}{{ l.lead_owner ? ' · ' + ownerName(l.lead_owner) : ' · Unassigned' }}</span></span></label>
        <p v-if="!cand.length" class="mut">No leads match.</p>
      </div>
      <div class="acts"><button class="blk" type="button" :disabled="!pick || busy" @click="link">Link chat</button><button type="button" @click="mode = ''">Cancel</button></div>
    </template>
    <template v-else-if="d">
      <h2 class="dh">No lead yet</h2>
      <p class="mut dsub">This number isn't on any lead in CRM.</p>
      <dl><dt>WhatsApp name</dt><dd><template v-if="d.profile_name">{{ d.profile_name }}</template><span v-else class="mut">Not shared</span></dd>
        <dt>Number</dt><dd>{{ d.number }}</dd><dt>First message</dt><dd>{{ d.first_at ? dayOf({ creation: d.first_at }) + ' ' + hm(d.first_at) : '—' }}</dd>
        <dt>Messages</dt><dd>{{ d.count }}</dd></dl>
      <p class="dnote">FlowForge decides whether this becomes a lead or spam. If it hasn't, you can:</p>
      <div class="dacts"><button class="blk" type="button" :disabled="busy" @click="mode = 'create'">Create lead</button><button type="button" :disabled="busy" @click="setMode('link')">Link to existing lead</button><button type="button" class="dspam" :disabled="busy" @click="spam">Mark as spam</button></div>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { api, dayLabel, initials, toDate } from '../api'
import { store } from '../store'
import { act } from '../use'

const props = defineProps({ number: { type: String, required: true } })
const emit = defineEmits(['lead', 'done'])
const boot = computed(() => store.boot || {})
const d = ref(null), err = ref(''), busy = ref(false), mode = ref(''), msgs = ref(null), more = ref(null)
const lines = ref([]), users = ref([]), lq = ref(''), cand = ref([]), pick = ref(null)
const f = reactive({ first_name: '', organization: '', product_line: '', city: '', owner: '', ai_active: true })

const avatar = computed(() => (d.value?.profile_name ? initials(d.value.profile_name) : '#'))
const owners = computed(() => {
  const me = boot.value.user, list = users.value.slice()
  if (me && !list.some((u) => u.name === me)) list.unshift({ name: me, full_name: boot.value.full_name })
  return list
})
const ownerName = (u) => users.value.find((x) => x.name === u)?.full_name || u
const hm = (dt) => { const x = toDate(dt); return x ? x.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '' }
const dayOf = (m) => (m && m.creation ? String(dayLabel(m.creation) || '').toUpperCase() : null)

async function load() {
  const n = props.number
  err.value = ''; mode.value = ''; pick.value = null
  try {
    const x = await api.directChat(n)
    if (n !== props.number) return
    if (x.lead) { emit('lead', x.lead); return }  // the number has got a lead meanwhile
    d.value = x
    Object.assign(f, { first_name: x.profile_name || '', organization: '', product_line: '', city: '', owner: boot.value.user || '', ai_active: true })
    nextTick(() => msgs.value && (msgs.value.scrollTop = msgs.value.scrollHeight))
  } catch (e) { d.value = null; err.value = e.message }
}
watch(() => props.number, load, { immediate: true })
watch(mode, async (m) => {
  if (m === 'create' && !lines.value.length) {
    lines.value = (await api.productLines().catch(() => [])) || []
  }
  if (m && !users.value.length) users.value = (await api.users().catch(() => [])) || []
})

function setMode(m) { if (more.value) more.value.open = false; mode.value = m; if (m === 'link') searchLeads() }
let t
function searchLeads() {
  clearTimeout(t)
  t = setTimeout(async () => { cand.value = ((await api.inbox('All', lq.value || null).catch(() => [])) || []).slice(0, 40) }, 200)
}

async function create() {
  if (busy.value) return; busy.value = true
  try {
    const r = await act(api.createDirectLead({ number: d.value.number, first_name: f.first_name.trim(), organization: f.organization.trim() || null,
      product_line: f.product_line || null, city: f.city.trim() || null, owner: f.owner || null, ai_active: f.ai_active ? 1 : 0 }),
      `Lead created for ${f.organization.trim() || f.first_name.trim()}${f.ai_active ? '; the AI starts qualifying it' : ''}`)
    emit('lead', r.lead)
  } catch { /* toast shown */ } finally { busy.value = false }
}
async function link() {
  if (busy.value || !pick.value) return; busy.value = true
  const l = cand.value.find((x) => x.name === pick.value)
  try {
    await act(api.linkDirectChat(d.value.number, pick.value), `Chat linked to ${l?.organization || l?.lead_name || pick.value}; ${d.value.number} added to the lead`)
    emit('lead', pick.value)
  } catch { /* toast shown */ } finally { busy.value = false }
}
async function spam() {
  if (more.value) more.value.open = false
  if (busy.value) return; busy.value = true
  try {
    await act(api.markSpam(d.value.number), `${d.value.number} marked as spam; its messages stay out of the Inbox. Undo in Settings › Spam numbers`)
    emit('done')
  } catch { /* toast shown */ } finally { busy.value = false }
}
</script>

<style>
.dirc .wch{flex-wrap:nowrap}.dirc .whn{flex:1;min-width:0}.dirc .whn b,.dirc .whn .mut{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.dirc .whn .chip{margin-left:6px}
/* 1.1.2 Direct chats (prototype: .chip.dir, .wav.dav, .dnote, .dacts, .dspam) */
.chip.dir{background:light-dark(#e6f6ec,#173326);color:light-dark(#1d7a45,#7fdca5);margin-left:4px}
.wl .chip.dir{font-size:11.5px;padding:1px 6px}
.wl .wn:has(.chip.dir){display:flex;align-items:center;gap:2px;min-width:0}.wl .wn:has(.chip.dir) .chip{flex:none}
.wav.dav{background:#8a94a3}
.dh{font-size:17px;margin:0}.dsub{font-size:13px;margin-top:2px}
.dnote{font-size:13px;color:var(--mut);margin:14px 0 8px}.dacts{display:grid;gap:7px}.dacts button{width:100%}
.dspam{color:light-dark(#b3261e,#ff9b8f)}
.dcmp{padding:12px 16px;text-align:center;font-size:13.5px;color:var(--mut);background:light-dark(#f0f2f5,#202c33);border-top:1px solid var(--line)}
.dimg{display:block;font-size:13px;color:var(--mut);margin-bottom:2px}
.dform{display:grid;gap:10px;margin-top:10px}.dform label{display:grid;gap:4px;font-size:13px;color:var(--mut)}
.dform label.row{display:flex;align-items:center;gap:8px;color:inherit}.dform label.row input{width:auto}
.dform input,.dform select{width:100%}
.dlq{width:100%;margin:10px 0 8px}
.dll{display:grid;gap:4px;max-height:320px;overflow:auto;margin-bottom:10px}
.dlr{display:flex;gap:8px;align-items:flex-start;padding:7px 8px;border-radius:8px;cursor:pointer;font-size:13.5px}
.dlr.on,.dlr:hover{background:light-dark(#f0f2f5,#202c33)}.dlr input{width:auto;margin-top:3px}
.dmore{position:relative}.dmore>summary{list-style:none;cursor:pointer}.dmore>summary::-webkit-details-marker{display:none}
.dmenu{position:absolute;right:0;top:calc(100% + 4px);z-index:20;display:grid;min-width:200px;background:var(--card,#fff);border:1px solid var(--line);border-radius:8px;box-shadow:0 4px 14px #0002;padding:4px}
.dmenu button{border:0;background:none;text-align:left;padding:8px 10px;border-radius:6px}.dmenu button:hover{background:light-dark(#f0f2f5,#202c33)}
</style>
