<template>
  <h2 class="hello" style="margin-top:0">Settings</h2><p class="lede">Your follow-up timing. Site-wide settings are in <a href="/app/titan-desk-settings">Titan Desk Settings</a>; roles in <a href="/app/user">Users &amp; Permissions</a>.</p>
  <div v-if="boot.automation_engine === 'FlowForge'" class="note" style="max-width:560px;margin-bottom:12px"><span>ⓘ</span><span>Automation runs in FlowForge. The desk's own follow-ups and Zoho pull are off; keyword escalation stays on as a safety net.</span></div>
  <div v-if="error" class="err">{{ error }}</div>
  <form v-if="p" class="card pad" style="max-width:560px;display:grid;gap:12px" @submit.prevent="save">
    <label>Follow-up intervals (hours) <input v-model="p.followup_hours" :placeholder="`Site default: ${p.default_hours}`" style="width:100%" /></label>
    <label>Maximum follow-ups <input v-model="p.max_followups" type="number" min="1" :placeholder="`Site default: ${p.default_max}`" style="width:100%" /></label>
    <div style="display:flex;gap:10px"><label style="flex:1">Quiet hours from <input v-model="p.quiet_start" type="time" style="width:100%" /></label><label style="flex:1">to <input v-model="p.quiet_end" type="time" style="width:100%" /></label></div>
    <label><input v-model="p.enabled" type="checkbox" :true-value="1" :false-value="0" /> Use my own timing</label>
    <div><button class="blk">Save</button></div>
  </form>
  <div class="card pad pk" style="max-width:860px;margin-top:14px">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap">
      <div><h3 style="font-size:16px">Product knowledge</h3><p class="mut" style="margin:4px 0 0">Approved answers the automation may use when customers ask questions.{{ boot.is_manager ? '' : ' Only Sales Managers can edit them.' }}</p></div>
      <button v-if="boot.is_manager && !editing" class="blk" @click="startEdit()">Add question</button>
    </div>
    <div v-if="kErr" class="err" style="margin-top:12px">{{ kErr }}</div>
    <div v-else-if="kLoading" class="skel" style="margin-top:12px;height:60px"></div>
    <form v-if="editing" class="pkform" @submit.prevent="saveK">
      <label>Question <input v-model="editing.question" required style="width:100%" /></label>
      <label>Approved answer <textarea v-model="editing.answer" rows="3" required style="width:100%"></textarea></label>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
        <label>Product line <select v-model="editing.product_line"><option value="">All product lines</option><option v-for="p in lines" :key="p">{{ p }}</option></select></label>
        <label><input v-model="editing.active" type="checkbox" :true-value="1" :false-value="0" /> Active</label>
      </div>
      <div style="display:flex;gap:8px"><button class="blk" :disabled="saving">Save</button><button type="button" @click="editing = null">Cancel</button></div>
    </form>
    <div v-if="!kLoading && !kErr && !k.length && !editing" class="empty">No approved answers yet.</div>
    <div v-for="r in k" :key="r.name" class="pkrow" :class="{ off: !r.active }">
      <div style="flex:1;min-width:0"><b style="font-weight:500">{{ r.question }}</b>
        <div style="white-space:pre-wrap;margin-top:2px">{{ r.answer }}</div>
        <div class="mut sm" style="margin-top:4px">{{ r.product_line || 'All product lines' }} · {{ r.active ? 'Active' : 'Inactive' }}</div></div>
      <div v-if="boot.is_manager" style="display:flex;gap:6px;flex:none"><button @click="toggleK(r)">{{ r.active ? 'Deactivate' : 'Activate' }}</button><button @click="startEdit(r)">Edit</button><button @click="delK(r)">Delete</button></div>
    </div>
  </div>
  <div v-if="boot.is_manager" class="card pad" style="max-width:560px;margin-top:14px"><h3 style="font-size:16px">Demo data</h3><p class="mut">Load sample Zoho leads and conversations into this site (simulated Zoho, simulated WhatsApp only).</p><button @click="seed">Load demo data</button></div>
</template>
<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'
import { store } from '../store'
import { act, useLoad } from '../use'
const boot = computed(() => store.boot)
const { data: p, error, load } = useLoad(async () => { const r = await api.myPref(); r.enabled ??= 1; return r })
async function save() { try { await act(api.setMyPref({ followup_hours: p.value.followup_hours, max_followups: p.value.max_followups, quiet_start: p.value.quiet_start, quiet_end: p.value.quiet_end, enabled: p.value.enabled }), 'Saved'); load() } catch {} }
const k = ref([]), kErr = ref(''), kLoading = ref(true), lines = ref([]), editing = ref(null), saving = ref(false)
async function loadK() { kLoading.value = true; kErr.value = ''; try { k.value = await api.productKnowledge() } catch (e) { kErr.value = e.message } finally { kLoading.value = false } }
function startEdit(r) { editing.value = r ? { ...r, product_line: r.product_line || '' } : { name: null, question: '', answer: '', product_line: '', active: 1 } }
async function saveK() {
  saving.value = true
  try { await act(api.saveProductKnowledge({ name: editing.value.name, question: editing.value.question, answer: editing.value.answer, product_line: editing.value.product_line || null, active: editing.value.active }), 'Saved'); editing.value = null; loadK() } catch {} finally { saving.value = false }
}
async function toggleK(r) { try { await act(api.saveProductKnowledge({ name: r.name, question: r.question, answer: r.answer, product_line: r.product_line || null, active: r.active ? 0 : 1 }), r.active ? 'Deactivated' : 'Activated'); loadK() } catch {} }
async function delK(r) { if (!window.confirm(`Delete "${r.question}"?`)) return; try { await act(api.deleteProductKnowledge(r.name), 'Deleted'); loadK() } catch {} }
onMounted(async () => { loadK(); try { lines.value = await api.productLines() } catch {} })
async function seed() { try { await act(api.seedDemo(), 'Demo data loaded') } catch {} }
</script>

<style>
.pkform{display:grid;gap:10px;margin-top:14px;padding:12px;border:1px solid var(--line);border-radius:12px}
.pkrow{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid var(--line);flex-wrap:wrap}.pkrow:first-of-type{margin-top:10px}.pkrow.off{opacity:.6}
</style>
