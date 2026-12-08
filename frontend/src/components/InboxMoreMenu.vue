<template>
  <div ref="root" class="imore" @focusout="onFocusOut">
    <button ref="btn" type="button" class="imore-btn" aria-label="More actions" aria-haspopup="menu" :aria-expanded="open" @click="toggle" @keydown.down.prevent="show(true)">⋯</button>
    <!-- A list of actions is a menu; once a confirm step or a form is shown it is a small non-modal dialog (review). -->
    <div v-if="open" ref="menu" class="imore-menu" :class="{ l: alignLeft }" :role="step ? 'dialog' : 'menu'"
      :aria-modal="step ? 'false' : null" :aria-label="step ? stepLabel : 'More actions'"
      :aria-describedby="confirming ? `${uid}-q` : null" @keydown="onKey">
      <template v-if="confirming">
        <div class="imore-conf">
          <p :id="`${uid}-q`">{{ confirming.question }}</p>
          <div class="imore-row">
            <button type="button" class="imore-danger" @click="pick(confirming.key)">{{ confirming.confirm }}</button>
            <button type="button" @click="confirming = null; focusFirst()">Cancel</button>
          </div>
        </div>
      </template>
      <!-- 1.1.1: a small inline form (Escalate…, Mark quote sent…) instead of a browser dialog -->
      <form v-else-if="forming" class="imore-form" @submit.prevent="submitForm">
        <b class="imore-ft">{{ forming.title || forming.label }}</b>
        <p v-if="forming.help" class="mut imore-help">{{ forming.help }}</p>
        <label v-for="f in forming.fields" :key="f.key" class="imore-f">
          <span>{{ f.label }}<span v-if="!f.required" class="mut"> (optional)</span></span>
          <select v-if="f.type === 'select'" v-model="vals[f.key]" :required="f.required" :disabled="!(f.options || []).length">
            <option value="" disabled>{{ (f.options || []).length ? 'Choose…' : f.empty || 'Nothing to choose' }}</option>
            <option v-for="o in f.options || []" :key="o" :value="o">{{ o }}</option>
          </select>
          <textarea v-else-if="f.type === 'textarea'" v-model="vals[f.key]" rows="2" :maxlength="f.maxlength || 280" :placeholder="f.placeholder || ''"></textarea>
          <input v-else v-model="vals[f.key]" :type="f.type || 'text'" :required="f.required" :min="f.min" :max="f.max" :maxlength="f.maxlength" :placeholder="f.placeholder || ''" />
        </label>
        <div class="imore-row">
          <button class="blk" :disabled="!formValid">{{ forming.submit || 'Save' }}</button>
          <button type="button" @click="forming = null; focusFirst()">Cancel</button>
        </div>
      </form>
      <template v-else>
        <button v-for="it in items" :key="it.key" type="button" role="menuitem" class="imore-opt" :class="{ danger: it.danger }" :disabled="it.disabled" @click="choose(it)">{{ it.label }}</button>
        <div v-if="!items.length" class="mut sm" style="padding:8px 10px">No actions</div>
      </template>
    </div>
  </div>
</template>

<script>
let uidN = 0
</script>

<script setup>
import { computed, nextTick, onUnmounted, reactive, ref } from 'vue'

// items: [{ key, label, danger?, disabled?, confirm?: { question, confirm },
//   form?: { title?, help?, submit, fields: [{ key, label, type: 'select'|'text'|'date'|'textarea', options?, required?, value?, placeholder?, min?, max?, maxlength?, empty? }] } }]
// value, min and max may be functions, called when the form opens.
// A form item emits select(key, values) on submit.
const props = defineProps({ items: { type: Array, default: () => [] } })
const emit = defineEmits(['select'])
const open = ref(false), confirming = ref(null), forming = ref(null), vals = reactive({}), alignLeft = ref(false)
const formValid = computed(() => !!forming.value && forming.value.fields.every((f) => !f.required || String(vals[f.key] ?? '').trim()))
const root = ref(null), btn = ref(null), menu = ref(null)
const uid = `imore${++uidN}`
// a confirm step or a form is open: the popup is a dialog, labelled by what it asks for
const step = computed(() => !!(confirming.value || forming.value))
const stepLabel = computed(() => confirming.value ? confirming.value.label : forming.value ? (forming.value.title || forming.value.label) : '')

function onDoc(e) { if (open.value && root.value && !root.value.contains(e.target)) close(false) }
function onFocusOut(e) { if (open.value && e.relatedTarget && !root.value?.contains(e.relatedTarget)) close(false) }
function onEsc(e) { if (e.key === 'Escape' && open.value) { e.stopPropagation(); close(true) } }
function show(focus) {
  open.value = true; confirming.value = null; forming.value = null
  // on a narrow screen the button may sit near the left edge: open the menu towards the right then
  alignLeft.value = (btn.value?.getBoundingClientRect().right || 999) < Math.min(320, window.innerWidth - 8)
  document.addEventListener('pointerdown', onDoc, true)
  document.addEventListener('keydown', onEsc, true)
  if (focus !== false) focusFirst()
}
function close(refocus) {
  open.value = false; confirming.value = null; forming.value = null
  document.removeEventListener('pointerdown', onDoc, true)
  document.removeEventListener('keydown', onEsc, true)
  if (refocus) btn.value?.focus()
}
function toggle() { open.value ? close(false) : show(true) }
function focusFirst() { nextTick(() => menu.value?.querySelector('select:not(:disabled), input, textarea, button:not(:disabled)')?.focus()) }
function choose(it) {
  if (it.confirm) { confirming.value = { key: it.key, label: it.label, ...it.confirm }; focusFirst(); return }
  if (it.form) {
    Object.keys(vals).forEach((k) => delete vals[k])
    // value / min / max may be functions: worked out now, when the form opens (e.g. "now" for a date and time)
    const at = (v) => (typeof v === 'function' ? v() : v)
    const fields = (it.form.fields || []).map((f) => ({ ...f, value: at(f.value), min: at(f.min), max: at(f.max) }))
    for (const f of fields) vals[f.key] = f.value ?? ''
    forming.value = { key: it.key, label: it.label, ...it.form, fields }; focusFirst(); return
  }
  pick(it.key)
}
function pick(key, values) { close(true); emit('select', key, values) }
function submitForm() {
  if (!formValid.value) return
  const out = {}
  for (const f of forming.value.fields) out[f.key] = typeof vals[f.key] === 'string' ? vals[f.key].trim() : vals[f.key]
  pick(forming.value.key, out)
}
function onKey(e) {
  if (forming.value) return  // arrows belong to the form's fields
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return
  e.preventDefault()
  const bs = [...menu.value.querySelectorAll('button:not(:disabled)')]
  if (!bs.length) return
  const i = bs.indexOf(document.activeElement)
  const j = e.key === 'Home' ? 0 : e.key === 'End' ? bs.length - 1 : (i + (e.key === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length
  bs[j].focus()
}
onUnmounted(() => close(false))
defineExpose({ close })
</script>

<style scoped>
.imore{position:relative;flex:none}
.imore-btn{min-height:36px;min-width:40px;padding:0;border:1px solid var(--line);border-radius:10px;background:var(--bg);font-size:18px;line-height:1;transition:transform .1s ease-out}
.imore-btn:active{transform:scale(.96)}
.imore-btn[aria-expanded=true]{background:var(--soft)}
.imore-menu{position:absolute;right:0;top:calc(100% + 6px);z-index:20;background:var(--bg);border-radius:12px;box-shadow:0 14px 36px -10px #0003,0 0 0 1px var(--line);display:grid;min-width:230px;padding:6px;transform-origin:top right;animation:imore-in .16s cubic-bezier(.32,.72,0,1)}
.imore-menu.l{right:auto;left:0;transform-origin:top left}
@keyframes imore-in{from{opacity:0;transform:scale(.96)}}
.imore-opt{background:none;text-align:left;font-weight:400;border-radius:8px;padding:8px 10px;min-height:0;font-size:14px}
.imore-opt:hover,.imore-opt:focus-visible{background:var(--soft)}
.imore-opt.danger{color:var(--hot)}
.imore-conf{padding:6px 8px;max-width:260px}.imore-conf p{margin:0 0 8px;font-size:13.5px}
.imore-row{display:flex;gap:6px}
.imore-danger{background:var(--hot);color:#fff}
.imore-form{display:grid;gap:8px;padding:6px 8px 4px;width:min(300px,calc(100vw - 40px))}
.imore-ft{font-weight:600;font-size:14px}
.imore-help{margin:-4px 0 0;font-size:12.5px}
.imore-f{display:grid;gap:3px;font-size:13px}
.imore-f select,.imore-f input,.imore-f textarea{width:100%;font-size:14px;border:1px solid var(--line);background:var(--bg);border-radius:8px}
.imore-f input,.imore-f textarea{padding:5px 9px}.imore-f textarea{resize:vertical}.imore-danger:hover{background:var(--hot);opacity:.9}
</style>
