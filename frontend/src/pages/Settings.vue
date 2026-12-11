<template>
  <h2 class="hello" style="margin-top:0">Settings</h2>
  <p class="lede">The rules both the desk and FlowForge follow. Everything else is in <a href="/app/titan-desk-settings">Titan Desk Settings</a>; roles in <a href="/app/user">Users &amp; Permissions</a>.</p>
  <div v-if="dsErr" class="err">{{ dsErr }}</div>
  <div v-else-if="ds && !canEdit" class="note"><span aria-hidden="true">ⓘ</span><span>Only Sales Managers can change the site settings on this page. Your own follow-up timing is yours to set.</span></div>

  <div class="st-grid">
    <!-- personal follow-up preference (kept from 1.0) -->
    <form v-if="p" class="card pad st-card" @submit.prevent="savePref" aria-labelledby="st-fu">
      <h3 id="st-fu" class="td-sh">Your follow-up timing <span v-if="flowforge" class="chip td-ff">Used by FlowForge</span></h3>
      <p v-if="flowforge" class="td-help">FlowForge reads this timing and the site defaults from here; there is no second copy in FlowForge.</p>
      <label class="td-field">Follow-up intervals (hours) <input v-model="p.followup_hours" :placeholder="`Site default: ${p.default_hours ?? ''}`" /></label>
      <label class="td-field">Maximum follow-ups <input v-model="p.max_followups" type="number" min="1" :placeholder="`Site default: ${p.default_max ?? ''}`" /></label>
      <div class="st-two"><label class="td-field">Quiet hours from <input v-model="p.quiet_start" type="time" /></label><label class="td-field">to <input v-model="p.quiet_end" type="time" /></label></div>
      <label class="sm"><input v-model="p.enabled" type="checkbox" :true-value="1" :false-value="0" /> Use my own timing</label>
      <div><button class="blk" :disabled="busy.pref">Save</button></div>
    </form>
    <div v-else-if="prefErr" class="card pad st-card"><h3 class="td-sh">Your follow-up timing</h3><div class="err">{{ prefErr }}</div></div>
    <div v-else class="skel"></div>

    <div class="card pad st-card">
      <h3 class="td-sh">Supervised mode <span class="td-pill" :class="boot.supervised_mode ? 'hold' : 'off'">{{ boot.supervised_mode ? 'On' : 'Off' }}</span></h3>
      <p v-if="boot.supervised_mode" class="st-p">Every automated WhatsApp message waits in <router-link to="/approvals">Approvals</router-link>{{ boot.supervised_end ? ` until ${fmtDate(boot.supervised_end)}` : '' }}. Manual replies by sales still go out directly.</p>
      <p v-else class="st-p mut">Automated messages go out without approval.</p>
      <p v-if="canEdit" class="td-help">Start date and number of weeks are set in <a href="/app/titan-desk-settings">Titan Desk Settings</a>.</p>
    </div>

    <form v-if="ds" class="card pad st-card" @submit.prevent="saveEsc" aria-labelledby="st-esc">
      <h3 id="st-esc" class="td-sh">Escalations</h3>
      <label class="td-field">Response target (minutes)
        <input v-model.number="f.response_target_minutes" type="number" min="1" step="1" required :disabled="!canEdit" aria-describedby="st-esc-h" /></label>
      <p id="st-esc-h" class="td-help">How long the assigned salesperson has to reply to an escalated lead. Today's Escalations card measures against it.</p>
      <div class="td-field">
        <span id="st-mgr-l">Managers to notify</span>
        <div class="st-msel" @click.stop>
          <button ref="mselBtn" type="button" class="st-msum" :disabled="!canEdit" aria-haspopup="true" :aria-expanded="mselOpen" aria-controls="st-mopts" aria-labelledby="st-mgr-l st-mgr-v" @click="mselOpen = !mselOpen">
            <span id="st-mgr-v" class="st-mval">
              <template v-if="f.escalation_managers.length"><span v-for="u in f.escalation_managers" :key="u" class="chip">{{ userName(u) }}</span></template>
              <span v-else class="mut">All Titan Sales Managers</span>
            </span>
            <Icon name="down" />
          </button>
          <div v-if="mselOpen" id="st-mopts" class="st-mopts" role="group" aria-label="Managers to notify" @keydown.esc.stop.prevent="closeMsel(true)">
            <label v-for="u in mgrOptions" :key="u.name" class="st-mopt"><input v-model="f.escalation_managers" type="checkbox" :value="u.name" /> {{ u.full_name || u.name }}<span v-if="u.stale" class="mut sm"> (no longer a manager)</span></label>
            <div v-if="!mgrOptions.length" class="mut sm" style="padding:8px 10px">No enabled users have the Titan Sales Manager role.</div>
          </div>
        </div>
        <p class="td-help">Notified when the salesperson hasn't replied to an escalation within the response target. Only users with the Titan Sales Manager role can be chosen.{{ f.escalation_managers.length ? '' : ' Nobody chosen: every Titan Sales Manager is notified.' }}</p>
      </div>
      <div v-if="canEdit"><button class="blk" :disabled="busy.esc">Save</button></div>
    </form>

    <!-- 1.1.3: unattended alerts (managers and admins change them, like the escalation settings) -->
    <form v-if="ds" class="card pad st-card" @submit.prevent="saveAlerts" aria-labelledby="st-al">
      <h3 id="st-al" class="td-sh">Unattended alerts</h3>
      <p class="td-help" style="margin-top:-4px">Bell alerts to the lead owner (the default escalation user if the lead has none; test leads: the default escalation user only), in business hours on working days. Once per draft and once per unanswered customer message. They never change the lead. 0 turns an alert off.</p>
      <label class="td-field">Alert on reply drafts pending after (minutes) <input v-model.number="f.alert_draft_minutes" type="number" min="0" step="1" required :disabled="!canEdit" /></label>
      <label class="td-field">Alert on unanswered customer messages after (minutes) <input v-model.number="f.alert_unanswered_minutes" type="number" min="0" step="1" required :disabled="!canEdit" /></label>
      <label class="td-field">Alert managers after (minutes) <input v-model.number="f.alert_manager_minutes" type="number" min="0" step="1" required :disabled="!canEdit" aria-describedby="st-al-h" /></label>
      <p id="st-al-h" class="td-help">The same draft or message still unattended this long alerts the managers to notify (above). Not for test leads.</p>
      <label class="td-field">Check every (minutes) <input v-model.number="f.alert_check_minutes" type="number" min="1" step="1" required :disabled="!canEdit" /></label>
      <div v-if="canEdit"><button class="blk" :disabled="busy.al">Save</button></div>
    </form>

    <HolidaysCard v-if="ds" />  <!-- 1.1.3: working days and holidays -->
    <form v-if="ds" class="card pad st-card" @submit.prevent="saveCompany" aria-labelledby="st-co">
      <h3 id="st-co" class="td-sh">Company details for messages</h3>
      <p class="td-help" style="margin-top:-4px">Available to the template placeholders on the <router-link to="/whatsapp">WhatsApp</router-link> page and to FlowForge.</p>
      <label class="td-field">Website <input v-model.trim="f.company_website" inputmode="url" placeholder="www.example.com" :disabled="!canEdit" /></label>
      <label class="td-field">Email <input v-model.trim="f.company_email" type="email" placeholder="sales@example.com" :disabled="!canEdit" /></label>
      <label class="td-field">Review knowledge entries every (days) <input v-model.number="f.knowledge_review_days" type="number" min="1" step="1" :disabled="!canEdit" /></label>
      <div v-if="canEdit"><button class="blk" :disabled="busy.co">Save</button></div>
    </form>

    <form v-if="ds?.is_admin" class="card pad st-card" @submit.prevent="saveTest" aria-labelledby="st-test">
      <h3 id="st-test" class="td-sh">Test leads <span class="chip">Admins only</span></h3>
      <p class="td-help" style="margin-top:-4px">Leads from these numbers are marked Test. Only Titan Desk Admins see and work on them; everyone else never sees them, and they are left out of every count and never sent to Zoho.</p>
      <label class="td-field">Test phone numbers <textarea v-model="f.test_phone_numbers" rows="4" placeholder="+91 98xxxxxxxx" aria-describedby="st-test-h"></textarea></label>
      <p id="st-test-h" class="td-help">One number per line, with the country code.</p>
      <div><button class="blk" :disabled="busy.test">Save</button></div>
    </form>

    <!-- 1.1.2: auto-send AI replies (Titan Desk Admins only; supervised mode takes priority) -->
    <div v-if="ds" id="autoc" class="card pad st-card">
      <h3 class="td-sh">Auto-send AI replies <span class="chip">Admins only</span></h3>
      <p class="td-help" style="margin-top:-4px">Simple replies FlowForge flags for auto-send (asking for details, acknowledgements, holding replies) go out at once, recorded as sent by AI. Never for a reply that mentions a price, an escalated lead, or outside the 24-hour window: those wait in <router-link to="/approvals">Approvals</router-link> with the reason.</p>
      <label class="st-chk"><input type="checkbox" :checked="!!ds.auto_send_replies" :disabled="!ds.is_admin || busy.auto" @change="saveAuto('auto_send_replies', $event.target.checked)" /> Auto-send AI replies</label>
      <label class="st-chk"><input type="checkbox" :checked="!!ds.auto_send_test_only" :disabled="!ds.is_admin || busy.auto" @change="saveAuto('auto_send_test_only', $event.target.checked)" /> Test leads only</label>
      <div v-if="ds.supervised_active" class="note warn st-p" style="margin:0" role="note"><span aria-hidden="true">⚠</span><span>Supervised mode is on{{ ds.supervised_end ? ` until ${fmtDate(ds.supervised_end)}` : '' }} and takes priority: auto-send replies still wait in Approvals until it ends or is switched off.</span></div>
      <p v-if="!ds.is_admin" class="td-help">Only Titan Desk Admins can change these.</p>
    </div>

    <div class="card pad st-card">
      <h3 class="td-sh">WhatsApp templates by purpose</h3>
      <p class="st-p mut">Set on the <router-link to="/whatsapp">WhatsApp</router-link> page, next to each template and its Meta approval status.</p>
      <h3 class="td-sh" style="margin-top:8px">Knowledge base</h3>
      <p class="st-p mut">FAQs, product notes, documents and policies, with the ERPNext catalogue, are on the <router-link to="/knowledge">Knowledge</router-link> page.</p>
    </div>

    <SpamNumbersCard /><!-- 1.1.2 Direct chats: Settings › Spam numbers -->
    <div v-if="boot.is_manager" class="card pad st-card"><h3 class="td-sh">Demo data</h3><p class="st-p mut">Load sample Zoho leads and conversations into this site (simulated Zoho, simulated WhatsApp only).</p><div><button type="button" :disabled="busy.seed" @click="seed">Load demo data</button></div></div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { store } from '../store'
import { act } from '../use'
import Icon from '../components/Icon.vue'
import SpamNumbersCard from '../components/SpamNumbersCard.vue'  // 1.1.2 Direct chats
import HolidaysCard from '../components/HolidaysCard.vue'  // 1.1.3 working days and holidays

const boot = computed(() => store.boot || {})
const fmtDate = (x) => { const d = new Date(String(x).slice(0, 10) + 'T00:00:00'); return isNaN(d) ? String(x) : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) }
const busy = reactive({ pref: false, esc: false, al: false, co: false, test: false, seed: false })

// personal preference
const p = ref(null), prefErr = ref('')
async function loadPref() { try { const r = await api.myPref(); r.enabled ??= 1; p.value = r } catch (e) { prefErr.value = e.message } }
async function savePref() {
  busy.pref = true
  try { await act(api.setMyPref({ followup_hours: p.value.followup_hours, max_followups: p.value.max_followups, quiet_start: p.value.quiet_start, quiet_end: p.value.quiet_end, enabled: p.value.enabled }), 'Saved'); loadPref() } catch {} finally { busy.pref = false }
}

// site settings (managers edit, others read)
const ds = ref(null), dsErr = ref('')
const f = reactive({ response_target_minutes: null, escalation_managers: [], company_website: '', company_email: '', knowledge_review_days: null, test_phone_numbers: '',
  alert_draft_minutes: 30, alert_unanswered_minutes: 30, alert_manager_minutes: 0, alert_check_minutes: 5 })
const canEdit = computed(() => !!ds.value?.can_edit)
const flowforge = computed(() => (ds.value?.automation_engine || boot.value.automation_engine) === 'FlowForge')
const candidates = computed(() => ds.value?.manager_candidates || [])
const mgrOptions = computed(() => [...candidates.value, ...f.escalation_managers.filter((u) => !candidates.value.some((c) => c.name === u)).map((u) => ({ name: u, full_name: u, stale: true }))])
const userName = (u) => candidates.value.find((c) => c.name === u)?.full_name || u
async function loadDs() {
  try {
    const r = (await api.deskSettings()) || {}
    ds.value = r; dsErr.value = ''
    Object.assign(f, { response_target_minutes: r.response_target_minutes ?? null, escalation_managers: [...(r.escalation_managers || [])].map((m) => (typeof m === 'string' ? m : m?.user)).filter(Boolean),
      company_website: r.company_website || '', company_email: r.company_email || '', knowledge_review_days: r.knowledge_review_days ?? null, test_phone_numbers: r.test_phone_numbers || '',
      alert_draft_minutes: r.alert_draft_minutes ?? 0, alert_unanswered_minutes: r.alert_unanswered_minutes ?? 0, alert_manager_minutes: r.alert_manager_minutes ?? 0, alert_check_minutes: r.alert_check_minutes || 5 })
  } catch (e) { dsErr.value = e.message }
}
async function saveDs(key, values, msg) {
  busy[key] = true
  try { await act(api.saveDeskSettings(JSON.stringify(values)), msg); await loadDs() } catch {} finally { busy[key] = false }
}
const saveEsc = () => { mselOpen.value = false; saveDs('esc', { response_target_minutes: f.response_target_minutes, escalation_managers: f.escalation_managers }, 'Escalation settings saved') }
const saveAlerts = () => saveDs('al', { alert_draft_minutes: f.alert_draft_minutes, alert_unanswered_minutes: f.alert_unanswered_minutes, alert_manager_minutes: f.alert_manager_minutes, alert_check_minutes: f.alert_check_minutes }, 'Alert settings saved')
const saveCompany = () => saveDs('co', { company_website: f.company_website, company_email: f.company_email, knowledge_review_days: f.knowledge_review_days }, 'Company details saved')
const saveTest = () => saveDs('test', { test_phone_numbers: f.test_phone_numbers }, 'Test numbers saved')
const saveAuto = (key, on) => saveDs('auto', { [key]: on ? 1 : 0 }, `${key === 'auto_send_replies' ? 'Auto-send' : 'Test leads only'} ${on ? 'on' : 'off'}`)

// managers multi-select
const mselOpen = ref(false), mselBtn = ref(null)
function closeMsel(focus) { mselOpen.value = false; if (focus) nextTick(() => mselBtn.value?.focus()) }
const outside = () => { mselOpen.value = false }
const escKey = (e) => { if (e.key === 'Escape' && mselOpen.value) closeMsel(true) }

async function seed() { busy.seed = true; try { await act(api.seedDemo(), 'Demo data loaded') } catch {} finally { busy.seed = false } }
onMounted(() => { loadPref(); loadDs(); document.addEventListener('click', outside); document.addEventListener('keydown', escKey) })
onBeforeUnmount(() => { document.removeEventListener('click', outside); document.removeEventListener('keydown', escKey) })
</script>

<style scoped>
.st-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:14px;align-items:start;max-width:1100px}
.st-card{display:grid;gap:12px;align-content:start}
.st-card .td-sh{margin:0}
.st-p{margin:0;font-size:14px}
.st-chk{display:flex;gap:8px;align-items:center;font-size:14px}
.st-two{display:flex;gap:10px}.st-two>*{flex:1}
.st-msel{position:relative}
.st-msum{display:flex;align-items:center;gap:6px;width:100%;min-height:40px;padding:6px 10px;border:1px solid var(--line);border-radius:10px;background:var(--bg);text-align:left;font-weight:400}
.st-msum:hover:not(:disabled){background:var(--bg);border-color:light-dark(#d6d6d6,#3a3a3a)}
.st-msum .ic{margin-left:auto;color:var(--mut)}
.st-mval{display:flex;gap:6px;flex-wrap:wrap;flex:1}
.st-mopts{position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:20;background:var(--bg);border-radius:10px;box-shadow:0 14px 36px -10px #0003,0 0 0 1px var(--line);padding:4px;display:grid;max-height:280px;overflow:auto;transform-origin:top;animation:td-pop .16s cubic-bezier(.32,.72,0,1)}
.st-mopt{display:flex;gap:8px;align-items:center;padding:8px 10px;border-radius:8px;font-size:14px;cursor:pointer}.st-mopt:hover{background:var(--soft)}
input:disabled,textarea:disabled{background:var(--soft);color:var(--ink);opacity:1}
</style>
