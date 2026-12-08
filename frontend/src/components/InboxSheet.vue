<template>
  <div class="card pad spec isheet">
    <!-- G5: context at the top -->
    <section v-if="reason || summary" class="ictx" aria-label="Context">
      <div v-if="reason" class="ictx-r">
        <div><span class="ictx-k">Escalated</span><b>{{ reason }}</b><span v-if="photoQuery" class="chip ibadge">Photo + query</span></div>
        <button v-if="ctxAction" type="button" class="blk" :disabled="!c.can_act || busy" @click="emit('action', ctxAction)">{{ ctxAction }}</button>
      </div>
      <div v-if="summary">
        <span class="ictx-k">AI summary</span>
        <div class="ictx-s">{{ summary }}</div>
        <div v-if="summaryNote" class="mut ictx-n">{{ summaryNote }}</div>
      </div>
      <div v-if="!reason && ctxAction" class="ictx-r"><span class="mut sm">AI on hold · {{ c.lead.titan_ai_status }}</span><button type="button" :disabled="!c.can_act || busy" @click="emit('action', ctxAction)">{{ ctxAction }}</button></div>
    </section>

    <div class="ihd">
      <div><h2 style="font-size:17px">Requirement sheet</h2><div class="mut sm">{{ c.lead.titan_product_line ? c.lead.titan_product_line + ' · ' : '' }}{{ pct }}% captured</div></div>
      <span><span v-if="c.lead.titan_is_test" class="chip itst">Test</span> <span v-if="c.lead.lead_temperature" class="tag" :class="c.lead.lead_temperature">{{ c.lead.lead_temperature }}</span></span>
    </div>
    <div class="tr"><i :style="{ width: pct + '%', background: '#25a35a' }"></i></div>

    <div v-if="hasOriginal" class="seg ilang" role="group" aria-label="Language">
      <button type="button" :class="{ on: !orig }" :aria-pressed="!orig" @click="orig = false">English</button>
      <button type="button" :class="{ on: orig }" :aria-pressed="orig" @click="orig = true">View original</button>
    </div>

    <h3>Enquiry</h3>
    <p v-if="enquiry" class="enq">{{ enquiry }}</p>
    <p v-else class="mut sm" style="margin:0">No enquiry text</p>
    <div v-if="enquiryNote" class="mut ictx-n">{{ enquiryNote }}</div>
    <div v-if="c.lead.titan_source_ref" class="mut sm" style="margin-top:6px">Source ref: <b style="font-weight:500;color:var(--ink)">{{ c.lead.titan_source_ref }}</b></div>

    <h3><label :for="`${uid}-line`">Product line</label></h3>
    <select :id="`${uid}-line`" v-model="line" :disabled="!c.can_act" style="width:100%" @change="save(true)"><option value="">Choose…</option><option v-for="p in c.product_lines || []" :key="p">{{ p }}</option></select>

    <template v-if="spec.length">
      <h3>Details</h3>
      <dl v-if="!orig">
        <template v-for="f in spec" :key="f.fieldname">
          <dt><label :for="`${uid}-${f.fieldname}`">{{ f.label }}</label></dt>
          <dd>
            <input :id="`${uid}-${f.fieldname}`" v-model="vals[f.fieldname]" :placeholder="f.required ? 'Missing' : ''" :disabled="!c.can_act" @focus="editing = f.fieldname" @blur="editing = null" @change="save(false)" />
            <div v-if="!f.value && f.original" class="mut ictx-n">Original: {{ f.original }} (not in English yet)</div>
          </dd>
        </template>
      </dl>
      <dl v-else>
        <template v-for="f in spec" :key="f.fieldname"><dt>{{ f.label }}</dt><dd><span v-if="f.original || f.value">{{ f.original || f.value }}</span><span v-else class="miss">Missing</span></dd></template>
      </dl>
    </template>

    <h3>Status</h3>
    <dl><dt>Owner</dt><dd>{{ c.lead.lead_owner || 'Unassigned' }}</dd><dt>Stage</dt><dd>{{ c.lead.status }}</dd><dt>AI</dt><dd>{{ c.lead.titan_ai_status || '—' }}</dd><dt>Next follow-up</dt><dd>{{ c.lead.titan_next_followup || '—' }}</dd><dt>Zoho ID</dt><dd>{{ c.lead.titan_zoho_id || '—' }}</dd></dl>
    <div class="acts"><button type="button" @click="router.push('/calendar')">Book a call</button><a class="ilinkbtn" :href="`/crm/leads/${encodeURIComponent(c.lead.name)}`">Open in CRM</a></div>

    <!-- G1: activity -->
    <h3>Activity</h3>
    <ul v-if="events.length" class="iact">
      <li v-for="(e, i) in shownEvents" :key="i">
        <div class="iact-h"><span class="chip" :class="e.actor === 'Automation' ? 'iauto' : 'iperson'">{{ e.actor || 'Person' }}</span><span class="iact-who">{{ e.by || (e.actor === 'Automation' ? 'Automation' : '') }}</span><span class="mut iact-at" :title="e.at">{{ ago(e.at) }}</span></div>
        <div>{{ what(e) }}<template v-if="!e.changes?.length && hasChange(e)">: <span class="iold">{{ e.old_value || '—' }}</span> → <b class="inew">{{ e.new_value || '—' }}</b></template></div>
        <ul v-if="e.changes?.length" class="iact-ch">
          <li v-for="(ch, j) in e.changes" :key="j">{{ ch.label || 'Field' }}: <span class="iold">{{ ch.old_value || '—' }}</span> → <b class="inew">{{ ch.new_value || '—' }}</b></li>
        </ul>
      </li>
    </ul>
    <p v-else class="mut sm" style="margin:0">No changes yet</p>
    <button v-if="events.length > 6" type="button" class="ilink" @click="allEvents = !allEvents">{{ allEvents ? 'Show fewer' : `Show all ${events.length}` }}</button>
  </div>
</template>

<script>
let uidN = 0
</script>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ago, api } from '../api'
import { act } from '../use'

const props = defineProps({ c: { type: Object, required: true }, busy: Boolean, photoQuery: Boolean })
const emit = defineEmits(['conv', 'action'])
const router = useRouter()
const uid = `ish${++uidN}`
const orig = ref(false), allEvents = ref(false), editing = ref(null)
const line = ref(''), vals = reactive({})

const L = computed(() => props.c.lead || {})
const spec = computed(() => props.c.spec || [])
const pct = computed(() => Math.round(Number(props.c.completeness ?? L.value.titan_spec_completeness ?? 0)) || 0)
const reason = computed(() => L.value.titan_escalation_reason || '')
const escalated = computed(() => props.c.state ? !!props.c.state.escalated : !!reason.value)
const ctxAction = computed(() => {
  if (props.c.state?.archived || L.value.titan_archived) return null  // BR10: restore the lead first
  if (escalated.value) return 'Mark handled'
  const p = props.c.state?.primary
  if (props.c.state) return p === 'Resume AI' ? 'Resume AI' : null
  return L.value.titan_ai_status && L.value.titan_ai_status !== 'Active' ? 'Resume AI' : null
})

// D1: English by default, original one click away; original shown with a note when there's no English yet.
const differs = (en, o) => !!o && String(o).trim() !== String(en || '').trim()
const hasOriginal = computed(() => differs(L.value.titan_enquiry_message, L.value.titan_enquiry_original) || differs(L.value.titan_ai_summary, L.value.titan_summary_original) || spec.value.some((f) => differs(f.value, f.original)))
function pickText(en, o) {
  if (orig.value) return { text: o || en || '', note: !o && en ? 'No original stored; showing English.' : '' }
  if (!en && o) return { text: o, note: 'Not in English yet; showing the original.' }
  return { text: en || '', note: '' }
}
const enq = computed(() => pickText(L.value.titan_enquiry_message, L.value.titan_enquiry_original))
const sum = computed(() => pickText(L.value.titan_ai_summary, L.value.titan_summary_original))
const enquiry = computed(() => enq.value.text), enquiryNote = computed(() => (enq.value.text ? enq.value.note : ''))
const summary = computed(() => sum.value.text), summaryNote = computed(() => (sum.value.text ? sum.value.note : ''))

// G1 activity
const events = computed(() => (Array.isArray(props.c.events) ? props.c.events : []))
const shownEvents = computed(() => (allEvents.value ? events.value : events.value.slice(0, 6)))
const hasChange = (e) => e.old_value != null || e.new_value != null
function what(e) {
  const how = e.how ? ` (${e.how})` : ''
  if (e.event === 'Field changed') return e.changes?.length > 1 ? `Changed ${e.changes.length} fields${how}` : `Changed ${e.label || e.field || 'a field'}${how}`
  return `${e.event || 'Event'}${how}${e.field && hasChange(e) && !e.changes?.length ? ` · ${e.label || e.field}` : ''}`
}

// spec editing (kept from 1.0; a live refresh doesn't overwrite the field being typed in)
let leadName = null
function sync() {
  const x = props.c
  const same = leadName === x.lead?.name
  leadName = x.lead?.name
  if (!same) { orig.value = false; allEvents.value = false; Object.keys(vals).forEach((k) => delete vals[k]) }
  line.value = x.lead?.titan_product_line || ''
  for (const f of x.spec || []) if (!same || f.fieldname !== editing.value) vals[f.fieldname] = f.value || ''
}
watch(() => props.c, sync, { immediate: true })
// The product line is sent only when it was changed here: "" clears it, null leaves it as it is on the server.
async function save(lineChanged) {
  try { emit('conv', await act(api.updateSpec(L.value.name, lineChanged ? line.value || '' : null, { ...vals }))) } catch {}
}
</script>

<style scoped>
.ictx{background:var(--soft);border-radius:10px;padding:10px 12px;margin-bottom:14px;display:grid;gap:10px;font-size:13.5px}
.ictx-r{display:flex;justify-content:space-between;gap:8px;align-items:center;flex-wrap:wrap}
.ictx-r b{color:var(--hot);font-weight:600;margin-right:6px}
.ictx-r button{min-height:28px;font-size:12.5px}
.ictx-k{display:block;font-size:11.5px;letter-spacing:.04em;text-transform:uppercase;color:var(--mut)}
.ictx-s{white-space:pre-wrap;overflow-wrap:anywhere}
.ictx-n{font-size:12px;margin-top:3px}
.ibadge{background:light-dark(#fff3d6,#3a2c0c);color:light-dark(#8a5a00,#f3c66b)}
.itst{background:light-dark(#e8eefc,#1b2742);color:light-dark(#2b56c4,#9db8ff)}
.ihd{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}
.ilang{margin-top:10px}
.enq{margin:0;white-space:pre-wrap;font-size:13.5px;background:var(--soft);border-radius:8px;padding:8px 10px;max-height:160px;overflow:auto}
.ilinkbtn{display:inline-flex;align-items:center;min-height:32px;padding:0 12px;border-radius:8px;background:var(--soft);font-weight:500;text-decoration:none}
.ilinkbtn:hover{background:light-dark(#ebebeb,#2e2e2e)}
.iact{list-style:none;margin:0;padding:0;display:grid;gap:8px;font-size:13px}
.iact li{border-left:2px solid var(--line);padding-left:10px;overflow-wrap:anywhere}
.iact-h{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:1px}
.iact-ch{list-style:none;margin:2px 0 0;padding:0;display:grid;gap:1px;font-size:12.5px}
.iact .iact-ch li{border-left:0;padding-left:0}
.iact-who{font-weight:500}.iact-at{margin-left:auto;font-size:12px}
.iact .chip{font-size:11.5px;padding:0 7px}
.iperson{background:light-dark(#e3f5ea,#12301f);color:var(--ok)}
.iauto{background:light-dark(#efe9ff,#2a2244);color:light-dark(#6e4ff0,#b9a6ff)}
.iold{color:var(--mut);text-decoration:line-through;text-decoration-color:light-dark(#0004,#fff4)}.inew{font-weight:500}
.ilink{background:none;padding:0;min-height:0;margin-top:8px;color:var(--blue);font-size:13px}
.ilink:hover{background:none;text-decoration:underline}
</style>
