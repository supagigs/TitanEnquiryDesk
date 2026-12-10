<template>
  <!-- 1.1.1: an approved reply waiting for its send time (conversation.scheduled) -->
  <div v-if="scheduled" class="wm2 out isch" role="group" :aria-label="`Scheduled message, to be sent ${schedWhen}`">
    <span class="isch-h"><span aria-hidden="true">🕑</span> Scheduled for {{ schedWhen }}</span>
    <span v-if="scheduled.is_quote" class="isch-q">Quote{{ scheduled.quote_reference ? ' · ' + scheduled.quote_reference : '' }}</span>
    <span v-if="schedTpl" class="isch-t mut">Template {{ schedTpl }}</span>
    <span v-if="schedText" class="itext">{{ schedText }}</span>
    <span v-if="scheduled.send_note" class="isch-w" role="note"><span aria-hidden="true">⚠</span> {{ scheduled.send_note }}</span>
    <span v-if="canAct" class="isch-a">
      <button type="button" class="isch-now" :disabled="busy" @click="emit('sendnow', scheduled.name)">Send now</button>
      <button type="button" :disabled="busy" title="Cancel the schedule; the reply goes back to Approvals › Pending" @click="emit('cancelscheduled', scheduled.name)">Cancel</button>
    </span>
    <span class="wtm">{{ scheduled.channel === 'Email' ? 'Email · ' : '' }}Not sent yet</span>
  </div>
  <div v-else-if="m.ignored" class="iign" :class="m.out ? 'out' : 'in'">
    <div><b>Ignored</b><template v-if="m.ignore_reason"> · {{ m.ignore_reason }}</template> <span class="mut">· {{ time(m.at) }}</span></div>
    <div class="iign-t">
      <template v-if="kind">{{ kind === 'image' ? 'Photo' : fileName }}{{ body ? ': ' : '' }}</template>{{ body }}
    </div>
    <button v-if="m.name && canAct" type="button" :disabled="busy" @click="emit('unignore', m.name)">Un-ignore</button>
  </div>
  <div v-else class="wm2" :class="[m.out ? 'out' : 'in', m.channel === 'Email' && 'mail', m.status === 'Simulated' && 'sim', held && 'held']">
    <span v-if="held" class="iheld">Held for approval</span>
    <span v-if="m.out && m.auto_sent" class="wby ai">AI assistant · auto-sent</span><span v-else-if="m.out && m.by" class="wby">{{ m.by }}</span>
    <b v-if="m.subject" class="isubj">{{ m.subject }}</b>
    <a v-if="kind === 'image' && !broken" class="iimg" :href="m.attach" target="_blank" rel="noopener" :aria-label="`Open photo${m.caption ? ': ' + m.caption : ''} in a new tab`">
      <img :src="m.attach" :alt="m.caption || 'Photo from the chat'" loading="lazy" @error="broken = true" />
    </a>
    <a v-else-if="kind" class="ifile" :href="m.attach" target="_blank" rel="noopener" :aria-label="`Open ${fileName} in a new tab`">
      <span class="ifile-ic" aria-hidden="true">{{ icon }}</span><span class="ifile-n">{{ fileName }}</span><span class="mut ifile-k">{{ kindLabel }}</span>
    </a>
    <span v-if="body" class="itext">{{ body }}</span>
    <span class="wtm">{{ m.channel === 'Email' ? 'Email · ' : '' }}{{ time(m.at) }}<template v-if="m.out && notSent"> · {{ notSent }}</template><svg v-else-if="m.out" class="tk" viewBox="0 0 18 11" role="img" aria-label="Sent"><path d="M1 6l3 3 6-7M7 9l1 1 7-8" /></svg></span>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { time, whenLabel } from '../api'

// scheduled: a Titan Reply Approval row with status Scheduled (1.1.1); m is then not used
const props = defineProps({ m: { type: Object, default: () => ({}) }, canAct: Boolean, busy: Boolean, scheduled: { type: Object, default: null } })
const emit = defineEmits(['unignore', 'sendnow', 'cancelscheduled'])
const schedWhen = computed(() => whenLabel(props.scheduled?.send_after) || 'later')
const schedTpl = computed(() => { const t = props.scheduled?.template; return (t && typeof t === 'object' ? t.name : t) || '' })
const schedText = computed(() => {
  const x = props.scheduled; if (!x) return ''
  if (x.sent_text) return x.sent_text
  const o = (Array.isArray(x.options) ? x.options : []).find((y) => y && y.label === x.chosen_option)
  return o?.text || (schedTpl.value ? x.template?.preview || '' : x.draft || '')
})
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
.isch{border:1px dashed light-dark(#2b63c6,#7fa6f0);background:light-dark(#eef4ff,#172338);display:grid;gap:3px}
.isch-h{font-size:12.5px;font-weight:600;color:var(--blue)}
.isch-q{justify-self:start;font-size:11.5px;font-weight:600;color:var(--ok);background:light-dark(#e3f5ea,#12301f);border-radius:5px;padding:0 6px}
.isch-t{font-size:12px}
.isch-w{font-size:12.5px;color:light-dark(#8a5a00,#f3c66b);background:light-dark(#fff3d6,#3a2c0c);border-radius:6px;padding:4px 8px;white-space:normal}
.isch-a{display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;white-space:normal}
.isch-a button{min-height:28px;font-size:12.5px;background:var(--bg);transition:transform .1s ease-out}
.isch-a button:active:not(:disabled){transform:scale(.97)}
.isch-a .isch-now{background:var(--btn);color:var(--btnink)}
.isch .wtm{float:none;justify-self:end;margin:0 0 -4px}
</style>
