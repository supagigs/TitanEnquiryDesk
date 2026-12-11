<template>
  <!-- 1.1.3: Settings › Holidays. Weekly offs and public holidays per calendar year, kept in ERPNext's Holiday List
       "<Company> <year>" (titan_desk/holidays.py). Every desk user sees it; Titan Desk Admins change it (owner H3).
       Full width in the Settings grid, laid out as the owner's design reference. -->
  <section class="card st-card hl" aria-labelledby="st-hol">
    <div class="hl-head">
      <div class="hl-titles">
        <div class="hl-tl">
          <h3 id="st-hol" class="hl-h">Holidays,</h3>
          <div class="hl-years" role="group" aria-label="Year">
            <button v-for="y in years" :key="y" type="button" class="hl-yr" :class="{ on: y === year }" :aria-pressed="y === year"
              @click="pick(y)">{{ y }}</button>
          </div>
        </div>
        <p class="hl-sub">Weekly offs and public holidays: Titan Desk sends no follow-ups, reminders or alerts on these days.
          <template v-if="d?.needs_company">Set a default company in ERPNext (Global Defaults) to manage holidays here: the lists are named after it.</template>
          <template v-else-if="d?.exists">Saved in ERPNext › Holiday List "{{ d.list }}", the single source.</template>
          <template v-else-if="d">Saved in ERPNext › Holiday List "{{ d.list_name }}" (made with the first change), the single source.</template></p>
      </div>
      <button v-if="canEdit && !adding" type="button" class="hl-addbtn" @click="openAdd"><span aria-hidden="true">+</span> Add holiday</button>
    </div>
    <form v-if="canEdit && adding" class="hl-add hl-sec" @submit.prevent="add">
      <label class="td-field">Date <input ref="dateIn" v-model="nw.date" type="date" :min="`${year}-01-01`" :max="`${year}-12-31`" required /></label>
      <label class="td-field">Holiday <input v-model="nw.description" maxlength="140" placeholder="e.g. Independence Day" required /></label>
      <div class="hl-btns"><button class="blk" :disabled="busy">Add</button><button type="button" @click="adding = false">Cancel</button></div>
    </form>
    <div v-if="err" class="err hl-err" role="alert">{{ err }}</div>
    <template v-if="d">
      <div class="hl-sec hl-wk">
        <div id="st-hol-wk" class="hl-wkl">Weekly offs</div>
        <div class="hl-chips" role="group" aria-labelledby="st-hol-wk">
          <button v-for="day in DAYS" :key="day" type="button" class="hl-chip" :class="{ on: offs.includes(day), part: partial.includes(day) }"
            :aria-pressed="offs.includes(day) ? 'true' : partial.includes(day) ? 'mixed' : 'false'"
            :title="partial.includes(day) ? `Some ${FULL[day]}s are off` : undefined"
            :disabled="!canEdit || busy" @click="toggle(day)">{{ day }}</button>
        </div>
      </div>
      <div class="hl-sec hl-pub">
        <div class="hl-lbl">Public holidays · {{ d.holidays.length }}</div>
        <table v-if="d.holidays.length" class="hl-t">
          <thead><tr><th>Date</th><th>Holiday</th><th v-if="canEdit"><span class="sr">Remove</span></th></tr></thead>
          <tbody>
            <tr v-for="h in d.holidays" :key="h.date">
              <td class="hl-d">{{ fmt(h.date) }}<span v-if="h.weekly_off_day" class="hl-any"> (weekly off anyway)</span></td>
              <td>{{ h.description }}</td>
              <td v-if="canEdit" class="hl-x"><button type="button" class="hl-del" :aria-label="`Remove ${h.description}`" :disabled="busy" @click="remove(h)"><Icon name="trash" /></button></td>
            </tr>
          </tbody>
        </table>
        <p v-else class="hl-none">No public holidays in {{ year }}.</p>
      </div>
    </template>
    <div v-else-if="!err" class="skel hl-skel"></div>
  </section>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { act } from '../use'
import Icon from './Icon.vue'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const FULL = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' }
const year = ref(new Date().getFullYear()), d = ref(null), err = ref(''), busy = ref(false), adding = ref(false), dateIn = ref(null)
const knownYears = ref([])
const nw = reactive({ date: '', description: '' })
const canEdit = computed(() => !!d.value?.can_edit)
const offs = computed(() => d.value?.weekly_offs || [])
const partial = computed(() => d.value?.partial_offs || [])
const years = computed(() => (knownYears.value.length ? knownYears.value : [year.value]))
const fmt = (x) => new Date(x + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

// A response for a year the card has since moved away from is dropped (no stale rows or enabled chips).
function show(r, y) {
  if (!r || y !== year.value || (r.year != null && r.year !== year.value)) return false
  d.value = r
  if (r.years?.length) knownYears.value = r.years
  return true
}
async function load() {
  const y = year.value
  try { if (show(await api.holidays(y), y)) err.value = '' } catch (e) { if (y === year.value) err.value = e.message }
}
function pick(y) {
  if (y === year.value) return
  year.value = y; d.value = null; err.value = ''; adding.value = false
  load()
}
async function run(p, msg) {
  const y = year.value
  busy.value = true
  try { show(await act(p, msg), y); err.value = ''; return true } catch { await load(); return false } finally { busy.value = false }
}
function toggle(day) {
  // A partly-off weekday (e.g. 2nd/4th Saturdays) becomes off on every date; an off weekday becomes a working day.
  const next = offs.value.includes(day) ? offs.value.filter((x) => x !== day) : [...offs.value, day]
  run(api.setWeeklyOffs(year.value, next), next.length ? `Weekly offs: ${DAYS.filter((x) => next.includes(x)).join(', ')}` : 'No weekly offs')
}
function openAdd() { nw.date = ''; nw.description = ''; adding.value = true; nextTick(() => dateIn.value?.focus()) }
async function add() { if (await run(api.addHoliday(year.value, nw.date, nw.description), `${nw.description} added`)) adding.value = false }
const remove = (h) => run(api.removeHoliday(year.value, h.date), `${h.description} removed`)
onMounted(load)
</script>

<style scoped>
.hl{grid-column:1/-1;padding:0;gap:0;overflow:hidden}
.hl-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;padding:16px 20px 14px}
.hl-titles{min-width:0}
.hl-tl{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}
.hl-h{margin:0;font-size:20px;font-weight:700;letter-spacing:-.01em}
.hl-years{display:flex;gap:10px}
.hl-yr{background:none;border:0;border-radius:0;padding:0 1px 2px;min-height:0;font-size:18px;font-weight:500;color:var(--mut);border-bottom:2px solid transparent;font-variant-numeric:tabular-nums}
.hl-yr:hover{color:var(--ink);background:none}
.hl-yr.on{color:var(--ink);font-weight:700;border-bottom-color:var(--ink)}
.hl-sub{margin:6px 0 0;font-size:13px;line-height:1.5;color:var(--mut);max-width:76ch}
.hl-addbtn{flex:none;background:var(--btn);color:var(--btnink);border:0;border-radius:10px;padding:8px 14px;font-weight:600;white-space:nowrap}
.hl-addbtn:hover{background:var(--btn);opacity:.9}
.hl-sec{border-top:1px solid var(--line);padding:12px 20px}
.hl-err{margin:0 20px 12px}
.hl-add{display:grid;grid-template-columns:minmax(0,200px) minmax(0,1fr) auto;gap:10px;align-items:end}
.hl-btns{display:flex;gap:8px}
.hl-wk{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.hl-wkl{font-size:14px;color:var(--ink)}
.hl-chips{display:flex;gap:6px;flex-wrap:wrap}
.hl-chip{min-width:52px;min-height:34px;padding:6px 14px;border-radius:99px;border:1px solid transparent;background:var(--soft);color:var(--ink);font-weight:500;font-size:14px}
.hl-chip:hover:not(:disabled){background:var(--line)}
.hl-chip.on,.hl-chip.on:hover:not(:disabled){background:var(--ink);color:var(--bg)}
.hl-chip.part{border:1.5px dashed var(--ink);background:linear-gradient(135deg,var(--soft) 50%,var(--line) 50%)}
.hl-chip:disabled{cursor:default;opacity:1}
.hl-pub{padding:0}
.hl-lbl{font-size:13px;color:var(--mut);padding:12px 20px 0}
.hl-t{width:100%;border-collapse:collapse}
.hl-t th{font-weight:400;font-size:13px;color:var(--mut);text-align:left;padding:10px 20px 10px;border-bottom:1px solid var(--line)}
.hl-t td{padding:14px 20px;border-bottom:1px solid var(--line);font-size:14px}
.hl-t tr:last-child td{border-bottom:0}
.hl-t th:first-child,.hl-t td:first-child{width:52%}
.hl-d{white-space:nowrap}.hl-any{color:var(--mut)}
.hl-x{text-align:right;width:1%}
.hl-del{padding:4px 6px;background:none;border:0;color:var(--ink);min-height:0}.hl-del:hover:not(:disabled){background:var(--soft)}
.hl-none{margin:0;padding:10px 20px 16px;font-size:13px;color:var(--mut)}
.hl-skel{margin:0 20px 16px;height:120px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
@media (max-width:640px){
  .hl-head{flex-direction:column;align-items:stretch;gap:12px;padding:14px 16px}
  .hl-addbtn{align-self:flex-start}
  .hl-sec{padding:12px 16px}.hl-sec.hl-pub{padding:0}.hl-lbl{padding:12px 16px 0}
  .hl-t th,.hl-t td{padding-left:16px;padding-right:16px}
  .hl-t td{padding-top:12px;padding-bottom:12px}
  .hl-d{white-space:normal}
  .hl-add{grid-template-columns:1fr}
}
</style>
