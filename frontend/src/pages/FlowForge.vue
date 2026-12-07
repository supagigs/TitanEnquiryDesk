<template>
  <div class="ff">
    <div class="ff-head">
      <h2 class="hello" style="margin-top:0">Automations run on FlowForge</h2>
      <a v-if="d?.open_url" :href="d.open_url" class="td-btnlink">Open FlowForge <Icon name="ext" /></a>
    </div>
    <p class="lede">The workflows and agents that drive the enquiry desk, with their runs over the last 7 days. This page is read-only; change them in FlowForge.</p>

    <div v-if="error" class="err">{{ error }}</div>
    <div v-else-if="!d"><div class="skel" v-for="n in 3" :key="n"></div></div>
    <template v-else>
      <div v-if="!d.installed || !d.configured" class="note warn ff-notice" role="status">
        <span aria-hidden="true">⚠</span>
        <div><b style="font-weight:500">{{ !d.installed ? 'FlowForge is not installed on this site' : 'FlowForge is not set up for the desk yet' }}</b>
          <p>{{ d.notice || (!d.installed ? 'There are no workflows or agents to show.' : 'The desk cannot read FlowForge\'s workflows yet, so there is nothing to show.') }}</p></div>
      </div>
      <div class="note"><span aria-hidden="true">ⓘ</span><span>Replies waiting for approval are in <router-link to="/approvals">Approvals</router-link> and the Inbox.</span></div>

      <template v-if="d.installed && d.configured || workflows.length || agents.length">
        <div class="ff-sec"><h3>Workflows</h3><span class="mut sm">{{ workflows.length }}</span></div>
        <div class="card">
          <div v-if="!workflows.length" class="empty">No Titan workflows found.</div>
          <div v-for="w in workflows" :key="w.id || w.name" class="ff-wf">
            <div class="ff-wf1">
              <div style="min-width:0">
                <b>{{ w.name || w.id }}</b>
                <div class="mut sm">{{ [w.id, w.trigger].filter(Boolean).join(' · ') }}</div>
              </div>
              <div class="ff-stats">
                <span class="td-pill" :class="w.enabled ? 'ok' : 'off'">{{ w.enabled ? 'On' : 'Off' }}</span>
                <span class="mut sm" :title="w.last_run ? fmt(w.last_run) : ''"><span class="ff-dot" :class="resultCls(w.last_result)" aria-hidden="true"></span>{{ w.last_run ? `Last run ${ago(w.last_run)}` : 'Not run yet' }}{{ w.last_result ? ` · ${w.last_result}` : '' }}</span>
                <span class="mut sm">{{ w.runs_7d ?? 0 }} {{ (w.runs_7d ?? 0) === 1 ? 'run' : 'runs' }}{{ w.success_rate_7d != null && w.runs_7d ? ` · ${rate(w.success_rate_7d)} ok` : '' }}</span>
              </div>
            </div>
            <details v-if="w.failures?.length" class="ff-fail">
              <summary>{{ w.failures.length }} {{ w.failures.length === 1 ? 'failure' : 'failures' }} in 7 days</summary>
              <ul>
                <li v-for="f in w.failures" :key="f.run || f.at">
                  <a v-if="f.link" :href="f.link">{{ f.run || 'Run' }}</a><span v-else>{{ f.run || 'Run' }}</span>
                  <span class="mut"> · {{ fmt(f.at) }}</span>
                </li>
              </ul>
            </details>
          </div>
        </div>

        <div class="ff-sec"><h3>Agents</h3><span class="mut sm">{{ agents.length }}</span></div>
        <div v-if="!agents.length" class="card empty">No agents found.</div>
        <div v-else class="ff-agents">
          <div v-for="a in agents" :key="a.name" class="card pad">
            <div class="cap"><span>AGENT</span><span>{{ a.model || 'No model' }}</span></div>
            <b class="ff-an">{{ a.name }}</b>
            <div class="ff-skills">
              <span v-for="s in a.skills || []" :key="s" class="chip">{{ s }}</span>
              <span v-if="!(a.skills || []).length" class="mut sm">No skills</span>
            </div>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ago, api } from '../api'
import Icon from '../components/Icon.vue'

const d = ref(null), error = ref('')
const workflows = computed(() => d.value?.workflows || [])
const agents = computed(() => d.value?.agents || [])
const fmt = (x) => { if (!x) return ''; const t = new Date(String(x).replace(' ', 'T')); return isNaN(t) ? String(x) : t.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) }
// success_rate_7d may come as 0–1 or 0–100
const rate = (r) => { const n = Number(r); if (isNaN(n)) return ''; const p = n <= 1 ? n * 100 : n; return `${Math.round(p * 10) / 10}%` }
const resultCls = (r) => { const s = String(r || '').toLowerCase(); return !s ? 'none' : /fail|error|cancel/.test(s) ? 'bad' : /success|ok|complete|done/.test(s) ? 'ok' : 'warn' }
onMounted(async () => { try { d.value = (await api.flowforge()) || {} } catch (e) { error.value = e.message } })
</script>

<style scoped>
.ff-head{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:flex-start}
.ff-head .td-btnlink .ic{width:15px;height:15px}
.ff-notice p{margin:2px 0 0;color:var(--mut)}
.ff-sec{display:flex;gap:8px;align-items:baseline;margin:20px 0 8px}.ff-sec h3{font-size:16px}
.ff-wf{padding:14px 20px;border-bottom:1px solid var(--line)}.ff-wf:last-child{border-bottom:0}
.ff-wf1{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.ff-wf1 b{font-weight:500}
.ff-stats{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.ff-dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:var(--line)}
.ff-dot.ok{background:var(--ok)}.ff-dot.bad{background:var(--hot)}.ff-dot.warn{background:var(--warm)}
.ff-fail{margin-top:8px;font-size:13.5px}
.ff-fail summary{cursor:pointer;color:var(--hot);font-weight:500;width:max-content;border-radius:6px}
.ff-fail ul{margin:6px 0 0;padding-left:18px}.ff-fail a{color:var(--blue)}
.ff-agents{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.ff-an{font-weight:600;font-size:16px;display:block}
.ff-skills{display:flex;gap:4px;flex-wrap:wrap;margin-top:8px}
</style>
