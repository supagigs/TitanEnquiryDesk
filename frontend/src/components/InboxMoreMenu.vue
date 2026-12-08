<template>
  <div ref="root" class="imore" @focusout="onFocusOut">
    <button ref="btn" type="button" class="imore-btn" aria-label="More actions" aria-haspopup="menu" :aria-expanded="open" @click="toggle" @keydown.down.prevent="show(true)">⋯</button>
    <div v-if="open" ref="menu" class="imore-menu" role="menu" aria-label="More actions" @keydown="onKey">
      <template v-if="confirming">
        <div class="imore-conf" role="group" :aria-label="confirming.label">
          <p>{{ confirming.question }}</p>
          <div class="imore-row">
            <button type="button" role="menuitem" class="imore-danger" @click="pick(confirming.key)">{{ confirming.confirm }}</button>
            <button type="button" role="menuitem" @click="confirming = null; focusFirst()">Cancel</button>
          </div>
        </div>
      </template>
      <template v-else>
        <button v-for="it in items" :key="it.key" type="button" role="menuitem" class="imore-opt" :class="{ danger: it.danger }" :disabled="it.disabled" @click="choose(it)">{{ it.label }}</button>
        <div v-if="!items.length" class="mut sm" style="padding:8px 10px">No actions</div>
      </template>
    </div>
  </div>
</template>

<script setup>
import { nextTick, onUnmounted, ref } from 'vue'

// items: [{ key, label, danger?, disabled?, confirm?: { question, confirm } }]
const props = defineProps({ items: { type: Array, default: () => [] } })
const emit = defineEmits(['select'])
const open = ref(false), confirming = ref(null)
const root = ref(null), btn = ref(null), menu = ref(null)

function onDoc(e) { if (open.value && root.value && !root.value.contains(e.target)) close(false) }
function onFocusOut(e) { if (open.value && e.relatedTarget && !root.value?.contains(e.relatedTarget)) close(false) }
function onEsc(e) { if (e.key === 'Escape' && open.value) { e.stopPropagation(); close(true) } }
function show(focus) {
  open.value = true; confirming.value = null
  document.addEventListener('pointerdown', onDoc, true)
  document.addEventListener('keydown', onEsc, true)
  if (focus !== false) focusFirst()
}
function close(refocus) {
  open.value = false; confirming.value = null
  document.removeEventListener('pointerdown', onDoc, true)
  document.removeEventListener('keydown', onEsc, true)
  if (refocus) btn.value?.focus()
}
function toggle() { open.value ? close(false) : show(true) }
function focusFirst() { nextTick(() => menu.value?.querySelector('button:not(:disabled)')?.focus()) }
function choose(it) {
  if (it.confirm) { confirming.value = { key: it.key, label: it.label, ...it.confirm }; focusFirst(); return }
  pick(it.key)
}
function pick(key) { close(true); emit('select', key) }
function onKey(e) {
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
@keyframes imore-in{from{opacity:0;transform:scale(.96)}}
.imore-opt{background:none;text-align:left;font-weight:400;border-radius:8px;padding:8px 10px;min-height:0;font-size:14px}
.imore-opt:hover,.imore-opt:focus-visible{background:var(--soft)}
.imore-opt.danger{color:var(--hot)}
.imore-conf{padding:6px 8px;max-width:260px}.imore-conf p{margin:0 0 8px;font-size:13.5px}
.imore-row{display:flex;gap:6px}
.imore-danger{background:var(--hot);color:#fff}.imore-danger:hover{background:var(--hot);opacity:.9}
</style>
