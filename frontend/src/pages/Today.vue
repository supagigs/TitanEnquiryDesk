<template>
  <div v-if="loading" ><div class="skel" v-for="n in 4" :key="n"></div></div>
  <div v-else-if="error" class="err">{{ error }}</div>
  <div v-else-if="d">
    <div v-if="boot.automation_engine === 'FlowForge'" class="note"><span>ⓘ</span><span>Automation runs in FlowForge. The desk's own follow-ups and Zoho pull are off; keyword escalation stays on as a safety net.</span></div>
    <!-- the supervised-mode banner is shown on every page by App.vue (G10) -->
    <div class="mut">{{ new Date(d.date).toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) }}</div>
    <h2 class="hello">{{ greet }}, {{ first }}. {{ d.needs.length }} {{ d.needs.length === 1 ? 'enquiry needs' : 'enquiries need' }} a person today.</h2>
    <p class="lede">Escalated enquiries first, then leads being followed up automatically, and how the week is going.</p>
    <div class="row3">
      <div class="card hero">
        <h2 style="font-size:21px">{{ d.response.median_minutes != null ? `First replies in ${d.response.median_minutes} min` : 'No replies measured yet' }}</h2>
        <small>{{ d.response.answered || 0 }} of {{ d.response.count }} WhatsApp enquiries answered this week · {{ d.open_count }} open · {{ d.hot_count }} hot</small>
        <div style="font-size:14.5px;color:#dfe8fb">Target: first reply within the response target set in Titan Desk Settings.</div>
      </div>
      <div class="card pad"><div class="cap"><span>THIS WEEK'S GOALS</span></div>
        <div v-for="g in d.goals" :key="g.label" class="goal"><div><span>{{ g.label }}</span><span class="mut">{{ g.done }}/{{ g.target }}</span></div><div class="tr"><i :style="{ width: Math.min(100, (100 * g.done) / (g.target || 1)) + '%' }"></i></div></div>
      </div>
      <div class="card pad"><div class="cap"><span>WHERE ENQUIRIES CAME FROM</span></div>
        <div v-for="(n, k) in d.sources" :key="k" class="hb"><span>{{ k }}</span><div><i :style="{ width: (100 * n) / maxSrc + '%' }"></i></div><b>{{ n }}</b></div>
        <div v-if="!Object.keys(d.sources).length" class="mut">No open enquiries yet.</div>
      </div>
    </div>
    <div v-if="d.daily && d.daily.length" class="card pad daily" style="margin-top:14px">
      <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:10px"><h2 style="font-size:16px">This week, day by day</h2>
        <div class="lgd"><span v-for="s in series" :key="s.key"><i :style="{ background: s.color }"></i>{{ s.label }}</span></div></div>
      <div class="dgrid">
        <div v-for="day in d.daily" :key="day.date" class="dcol" :class="{ fut: day.hot_calls == null, now: day.date === d.date }">
          <div class="bars">
            <div v-for="s in series" :key="s.key" class="bar" :title="`${s.label}: ${day[s.key] ?? '—'}`">
              <span class="v">{{ day[s.key] ?? '' }}</span><i :style="{ height: ((day[s.key] || 0) / dailyMax) * 100 + '%', background: s.color }"></i>
            </div>
          </div>
          <div class="dl">{{ new Date(day.date).toLocaleDateString('en-IN', { weekday: 'short' }) }}</div>
        </div>
      </div>
    </div>
    <div class="week"><div v-for="w in d.week" :key="w.date" class="day" :class="{ now: w.date === d.date }">{{ new Date(w.date).toLocaleDateString('en-IN', { weekday: 'short' }).toUpperCase() }}<b>{{ new Date(w.date).getDate() }}</b><small>{{ w.count != null ? w.count + ' new' : '' }}</small></div></div>
    <div data-tour="needs">
      <div style="display:flex;justify-content:space-between;margin:6px 0 8px"><b>Needs a person</b><span class="mut">{{ d.needs.length }} left</span></div>
      <div v-if="!d.needs.length" class="card empty">Nothing escalated right now.</div>
      <div v-for="(l, i) in d.needs" :key="l.name" class="task" :class="{ first: i === 0 }">
        <div style="flex:1;min-width:0"><b style="font-weight:500">{{ l.titan_escalation_reason }}: {{ l.organization || l.lead_name }}</b>
          <div class="mut sm">{{ l.titan_product_line || 'Product not set' }} · {{ l.source || 'Unknown source' }} · {{ l.lead_owner || 'Unassigned' }}</div></div>
        <div class="end"><span v-if="l.lead_temperature" class="tag" :class="l.lead_temperature">{{ l.lead_temperature }}</span><router-link :to="`/inbox/${l.name}`"><button :class="{ blk: i === 0 }">Open chat</button></router-link></div>
      </div>
    </div>
    <!-- 1.1.1: quotes waiting for a reply; documents owed (own leads for sales, all for managers) -->
    <div v-if="qnr || owed" class="two td-fol">
      <section v-if="qnr" class="card" aria-labelledby="td-qnr-h">
        <div class="hd"><h2 id="td-qnr-h" style="font-size:18px">Quotes waiting for a reply</h2><span class="mut">{{ qnr.count ?? (qnr.leads || []).length }}</span></div>
        <div v-if="!(qnr.leads || []).length" class="empty">No quotes waiting. A quote shows here until the customer writes back.</div>
        <div v-for="l in qnr.leads || []" :key="l.name" class="it">
          <div style="flex:1;min-width:0"><div style="font-weight:500">{{ l.organization || l.lead_name || l.name }}</div>
            <div class="mut sm">Quote sent {{ dayLabel(l.quote_sent_on) || '—' }}{{ l.quote_sent_on ? ` · ${daysSince(l.quote_sent_on)}` : '' }}</div></div>
          <router-link :to="`/inbox/${l.name}`" class="td-btnlink sec">Open chat</router-link>
        </div>
      </section>
      <section v-if="owed" class="card" aria-labelledby="td-owed-h">
        <div class="hd" style="gap:8px;flex-wrap:wrap"><h2 id="td-owed-h" style="font-size:18px">Documents owed <span class="chip" style="font-weight:500;vertical-align:2px">{{ owed.scope === 'mine' ? 'Your leads' : 'Team' }}</span></h2><span class="mut">{{ owed.count ?? owedLeads.length }}</span></div>
        <div v-if="!owedLeads.length" class="empty">No documents owed. MTC, LR and invoices appear here once a dispatch date is set.</div>
        <div v-for="l in owedLeads" :key="l.name" class="it" :class="{ 'td-od': (l.overdue || []).length }">
          <div style="flex:1;min-width:0"><div style="font-weight:500">{{ l.organization || l.lead_name || l.name }}</div>
            <div class="td-docs"><span v-for="x in l.overdue || []" :key="'o' + x" class="td-pill bad">{{ x }} overdue</span><span v-for="x in l.due || []" :key="'d' + x" class="td-pill off">{{ x }} due</span><span v-for="x in l.receipt_not_confirmed || []" :key="'r' + x" class="td-pill hold">{{ x }} receipt not confirmed</span><span v-for="x in l.reminder_waiting || []" :key="'w' + x" class="td-pill hold">{{ x }} reminder waiting</span></div>
            <div v-for="w in l.waiting_reasons || []" :key="'wr' + w.label" class="mut sm td-wait" role="note"><span aria-hidden="true">⚠</span> {{ w.label }}: {{ w.reason || 'the reminder could not be sent' }}</div></div>
          <router-link :to="`/inbox/${l.name}`" class="td-btnlink sec">Open chat</router-link>
        </div>
      </section>
    </div>
    <div class="two">
      <div class="card"><div class="hd"><h2 style="font-size:18px">Being followed up</h2><span class="mut">{{ d.ai_active.length }}</span></div>
        <div v-if="!d.ai_active.length" class="empty">No leads on automatic follow-up.</div>
        <div v-for="(l, i) in d.ai_active" :key="l.name" class="it"><div class="num">{{ i + 1 }}</div>
          <div style="flex:1;min-width:0"><span class="chip">Spec {{ l.titan_spec_completeness || 0 }}%</span> <span class="mut sm">{{ l.last && l.last.type === 'Incoming' ? 'Customer is waiting for a reply' : l.titan_next_followup ? 'Next follow-up ' + new Date(l.titan_next_followup.replace(' ', 'T')).toLocaleString('en-IN', { weekday: 'short', hour: '2-digit', minute: '2-digit' }) : 'No follow-up scheduled' }}</span>
            <div style="font-weight:500;margin:4px 0 2px">{{ l.organization || l.lead_name }}</div><div class="mut sm">Missing: {{ l.missing.join(', ') || 'nothing' }}</div></div>
          <router-link :to="`/inbox/${l.name}`"><button class="blk">Open</button></router-link></div>
      </div>
      <div class="card"><div class="hd"><h2 style="font-size:18px">Product lines</h2></div>
        <div class="pad"><div v-for="(n, k) in d.lines" :key="k" class="hb"><span>{{ k }}</span><div><i :style="{ width: (100 * n) / maxLine + '%' }"></i></div><b>{{ n }}</b></div>
        <div v-if="!Object.keys(d.lines).length" class="mut">Set a product line on a lead's requirement sheet to see it here.</div></div></div>
    </div>
    <section v-if="esc" class="card td-esc" data-tour="escalations" aria-labelledby="td-esc-h">
      <div class="hd" style="flex-wrap:wrap;gap:8px">
        <h2 id="td-esc-h" style="font-size:18px">Escalations this week <span class="chip" style="font-weight:500;vertical-align:2px">{{ esc.scope === 'mine' ? 'Your leads' : 'Team' }}</span></h2>
        <span class="mut sm">{{ esc.target_minutes ? `Target: first reply within ${esc.target_minutes} min` : 'No response target set' }}</span>
      </div>
      <div v-if="!esc.count" class="empty">No escalations this week.</div>
      <div v-else class="td-escg">
        <ul class="td-escb" aria-label="Escalations by reason">
          <li v-for="r in esc.by_reason || []" :key="r.reason"><span>{{ r.reason || 'Other' }}</span><div aria-hidden="true"><i :style="{ width: (100 * r.count) / maxReason + '%' }"></i></div><b>{{ r.count }}</b></li>
        </ul>
        <dl class="td-escm">
          <div><dt>Escalations</dt><dd>{{ esc.count }}</dd></div>
          <div><dt>Median first reply</dt><dd>{{ mins(esc.median_minutes) }}</dd></div>
          <div><dt>Slowest</dt><dd>{{ mins(esc.worst_minutes) }}</dd></div>
          <div><dt>Within target</dt><dd>{{ esc.within_target_pct != null ? Math.round(esc.within_target_pct) + '%' : '—' }}</dd></div>
        </dl>
      </div>
    </section>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import { api, dayLabel, toDate } from '../api'
import { store } from '../store'
import { useLoad } from '../use'
const boot = computed(() => store.boot)
const series = [
  { key: 'hot_calls', label: 'Hot leads called', color: '#d43d2a' },
  { key: 'specs_complete', label: 'Specs fully captured', color: '#2b63c6' },
  { key: 'followups_answered', label: 'Follow-ups answered', color: '#2f8a57' },
]
const { data: d, error, loading } = useLoad(api.today)
const first = computed(() => { const n = d.value?.user || ''; const f = n.split(' ')[0]; return (f.endsWith('.') ? n : f).replace(/\.$/, '') })
const greet = computed(() => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening' })
const maxSrc = computed(() => Math.max(1, ...Object.values(d.value?.sources || {})))
const dailyMax = computed(() => Math.max(1, ...(d.value?.daily || []).flatMap((x) => series.map((s) => x[s.key] || 0))))
const maxLine = computed(() => Math.max(1, ...Object.values(d.value?.lines || {})))
// 1.1.1 follow-through cards (absent until the server sends them)
const qnr = computed(() => d.value?.quotes_no_reply || null)
const owed = computed(() => d.value?.documents_owed || null)
const owedLeads = computed(() => [...(owed.value?.leads || [])].sort((a, b) => ((b.overdue || []).length > 0) - ((a.overdue || []).length > 0)))
const daysSince = (dt) => { const t = toDate(dt); if (!t) return ''; const n = Math.floor((Date.now() - t) / 86400000); return n <= 0 ? 'today' : n === 1 ? '1 day ago' : `${n} days ago` }
// G13: this week's escalations (test and archived leads already left out by the server)
const esc = computed(() => d.value?.escalations || null)
const maxReason = computed(() => Math.max(1, ...(esc.value?.by_reason || []).map((r) => r.count || 0)))
const mins = (m) => { if (m == null || m === '') return '—'; const n = Math.round(Number(m)); if (isNaN(n)) return '—'; if (n < 60) return `${n} min`; const h = Math.floor(n / 60), r = n % 60; return r ? `${h} h ${r} min` : `${h} h` }
</script>

<style>
.daily .lgd{display:flex;gap:12px;flex-wrap:wrap;font-size:12.5px;color:var(--mut)}.daily .lgd i{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:5px}
.dgrid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}
.dcol{display:flex;flex-direction:column;align-items:stretch}.dcol.fut{opacity:.4}
.bars{display:flex;gap:3px;align-items:flex-end;height:110px;justify-content:center}
.bar{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;width:14px}.bar i{display:block;width:100%;border-radius:3px 3px 0 0;min-height:2px}
.bar .v{font-size:10.5px;color:var(--mut);line-height:1.4}
.dl{text-align:center;font-size:12.5px;color:var(--mut);margin-top:6px}.dcol.now .dl{color:var(--blue);font-weight:600}
@media(max-width:600px){.bar{width:8px}.bar .v{display:none}}
.td-esc{margin-top:14px}
.td-escg{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:18px;padding:16px 20px}
.td-escb{list-style:none;margin:0;padding:0}
.td-escb li{display:grid;grid-template-columns:minmax(110px,170px) minmax(0,1fr) 28px;gap:8px;align-items:center;font-size:13.5px;margin-bottom:7px}
.td-escb li div{height:8px;background:var(--line);border-radius:4px}.td-escb i{display:block;height:100%;border-radius:4px;background:var(--hot)}.td-escb b{text-align:right;font-weight:500}
.td-escm{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:0}
.td-escm dt{color:var(--mut);font-size:13px}.td-escm dd{margin:0;font-size:20px;font-weight:600;letter-spacing:-.01em}
.td-fol{grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr))}
.td-fol .it{align-items:center}
.td-od{background:light-dark(#fff6f5,#2a1816)}
.td-docs{display:flex;gap:4px;flex-wrap:wrap;margin-top:3px}
@media(max-width:900px){.td-escg{grid-template-columns:1fr}}
</style>
