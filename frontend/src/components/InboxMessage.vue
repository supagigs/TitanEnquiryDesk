<template>
  <div v-if="m.ignored" class="iign" :class="m.out ? 'out' : 'in'">
    <div><b>Ignored</b><template v-if="m.ignore_reason"> · {{ m.ignore_reason }}</template> <span class="mut">· {{ time(m.at) }}</span></div>
    <div class="iign-t">
      <template v-if="kind">{{ kind === 'image' ? 'Photo' : fileName }}{{ body ? ': ' : '' }}</template>{{ body }}
    </div>
    <button v-if="m.name && canAct" type="button" :disabled="busy" @click="emit('unignore', m.name)">Un-ignore</button>
  </div>
  <div v-else class="wm2" :class="[m.out ? 'out' : 'in', m.channel === 'Email' && 'mail', m.status === 'Simulated' && 'sim', held && 'held']">
    <span v-if="held" class="iheld">Held for approval</span>
    <span v-if="m.out && m.by" class="wby">{{ m.by }}</span>
    <b v-if="m.subject" class="isubj">{{ m.subject }}</b>
    <a v-if="kind === 'image' && !broken" class="iimg" :href="m.attach" target="_blank" rel="noopener" :aria-label="`Open photo${m.caption ? ': ' + m.caption : ''} in a new tab`">
      <img :src="m.attach" :alt="m.caption || 'Photo from the chat'" loading="lazy" @error="broken = true" />
    </a>
    <a v-else-if="kind" class="ifile" :href="m.attach" target="_blank" rel="noopener" :aria-label="`Open ${fileName} in a new tab`">
      <span class="ifile-ic" aria-hidden="true">{{ icon }}</span><span class="ifile-n">{{ fileName }}</span><span class="mut ifile-k">{{ kindLabel }}</span>
    </a>
    <span v-if="body" class="itext">{{ body }}</span>
    <span class="wtm">{{ m.channel === 'Email' ? 'Email · ' : '' }}{{ time(m.at) }}<template v-if="m.out && notSent"> · {{ notSent }}</template><template v-else-if="m.out"> ✓✓</template></span>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { time } from '../api'

const props = defineProps({ m: { type: Object, required: true }, canAct: Boolean, busy: Boolean })
const emit = defineEmits(['unignore'])
const broken = ref(false)
const held = computed(() => !!props.m.held || props.m.status === 'Held')
// Messages that never reached the customer show what happened instead of the delivered ticks.
const notSent = computed(() => {
  const st = String(props.m.status || '').toLowerCase()
  if (held.value) return 'Not sent yet'
  if (st === 'rejected') return 'Rejected, not sent'
  if (st === 'simulated') return 'Simulated, not sent'
  if (st === 'failed') return 'Failed'
  return ''
})
const IMG = /\.(jpe?g|png|gif|webp|heic|bmp)(\?|$)/i
const kind = computed(() => {
  const m = props.m
  if (!m.attach) return null
  const ct = String(m.content_type || '').toLowerCase()
  if (ct === 'image' || ct.startsWith('image/')) return 'image'
  if (['document', 'video', 'audio', 'sticker'].includes(ct)) return ct === 'sticker' ? 'image' : ct
  return IMG.test(m.attach) ? 'image' : 'document'
})
const kindLabel = computed(() => ({ image: 'Photo', document: 'Document', video: 'Video', audio: 'Audio' })[kind.value] || 'File')
const icon = computed(() => ({ image: '🖼', video: '🎞', audio: '🎵' })[kind.value] || '📄')
const fileName = computed(() => {
  try { return decodeURIComponent(String(props.m.attach).split('?')[0].split('/').pop()) || 'File' } catch { return 'File' }
})
// With an attachment the caption is the message text; show it once.
const body = computed(() => {
  const m = props.m
  if (m.attach) return m.caption || (m.text && m.text !== m.attach ? m.text : '')
  return m.text || ''
})
</script>

<style scoped>
.iign{align-self:center;max-width:85%;font-size:12.5px;color:var(--mut);background:light-dark(#ffffffb3,#182229b3);border:1px dashed light-dark(#cfcfcf,#3a3a3a);border-radius:8px;padding:6px 10px;margin:6px 0;text-align:center;display:grid;gap:2px;justify-items:center}
.iign b{font-weight:600}
.iign-t{opacity:.75;white-space:pre-wrap;overflow-wrap:anywhere;max-height:4.5em;overflow:hidden}
.iign button{min-height:24px;font-size:12px;margin-top:2px;background:var(--bg)}
.held{border:1px dashed light-dark(#c98a0a,#f3c66b)}
.iheld{display:inline-block;font-size:11.5px;font-weight:600;color:light-dark(#8a5a00,#f3c66b);background:light-dark(#fff3d6,#3a2c0c);border-radius:5px;padding:0 6px;margin-bottom:3px}
.isubj{display:block}
.iimg{display:block;margin:2px 0 4px;border-radius:6px;overflow:hidden;width:max-content;max-width:100%}
.iimg img{display:block;max-width:min(260px,100%);max-height:240px;object-fit:cover;border-radius:6px;background:var(--soft)}
.iimg:hover img{opacity:.92}
.ifile{display:flex;align-items:center;gap:8px;background:light-dark(#0000000d,#ffffff12);border-radius:8px;padding:8px 10px;margin:2px 0 4px;text-decoration:none;white-space:normal;max-width:300px}
.ifile:hover{background:light-dark(#00000014,#ffffff1c)}
.ifile-ic{font-size:18px;flex:none}.ifile-n{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13.5px}.ifile-k{font-size:12px;flex:none}
.itext{white-space:pre-wrap}
</style>
