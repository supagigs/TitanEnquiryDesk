<template>
  <!-- 1.1.2 (Direct chats): Settings › Spam numbers. Every desk user sees the list; managers and admins can Restore. -->
  <div class="card pad st-card" aria-labelledby="st-spam">
    <h3 id="st-spam" class="td-sh">Spam numbers</h3>
    <p class="st-p mut sp-help">WhatsApp numbers marked as spam, by FlowForge or a salesperson. Their messages stay out of the Inbox. Restore a number to see its new messages again.</p>
    <div v-if="err" class="err" role="alert">{{ err }}</div>
    <table v-else-if="rows.length" class="spt"><tbody>
      <tr v-for="r in rows" :key="r.number">
        <td><b class="sp-n">{{ r.number }}</b><span v-if="r.profile_name" class="mut"> {{ r.profile_name }}</span>
          <div class="mut sp-by">Marked by {{ r.marked_by_name }}{{ r.marked_on ? ', ' + dayLabel(r.marked_on) : '' }}{{ r.reason ? ' · ' + r.reason : '' }}</div></td>
        <td class="sp-a"><button v-if="canRestore" type="button" :disabled="busy === r.number" @click="restore(r.number)">Restore</button></td>
      </tr>
    </tbody></table>
    <p v-else-if="loaded" class="mut sp-help">No spam numbers.</p>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api, dayLabel } from '../api'
import { act } from '../use'

const rows = ref([]), canRestore = ref(false), err = ref(''), busy = ref(null), loaded = ref(false)
async function load() {
  try { const x = await api.spamNumbers(); rows.value = x.numbers || []; canRestore.value = !!x.can_restore; err.value = '' } catch (e) { err.value = e.message } finally { loaded.value = true }
}
async function restore(n) {
  busy.value = n
  try { await act(api.restoreSpam(n), `${n} restored: new messages from it show in the Inbox again`); await load() } catch { /* toast shown */ } finally { busy.value = null }
}
onMounted(load)
</script>

<style scoped>
.sp-help{font-size:13px;margin-top:0}.spt{width:100%;border-collapse:collapse}.spt td{padding:8px 0;border-top:1px solid var(--line);vertical-align:top}
.sp-n{font-weight:500}.sp-by{font-size:12px}.sp-a{text-align:right}
</style>
