<template>
  <div class="app" :class="{ collapsed: store.collapsed }">
    <aside class="side" aria-label="Main navigation">
      <button ref="orgBtn" class="orgsw" type="button" @click.stop="toggleMenu" aria-haspopup="menu" :aria-expanded="menuOpen" :title="store.collapsed ? 'Titan Steel & Engineers' : ''">
        <span class="tile" role="img" aria-label="Titan Steel & Engineers"></span>
        <span class="lb ot"><b>Titan Steel &amp; Engineers</b><span>{{ boot.full_name || 'Sales' }}</span></span>
        <Icon class="lb" name="down" />
      </button>
      <template v-for="n in nav" :key="n.label">
        <div v-if="n.group" class="grp"><span>{{ n.group }}</span></div>
        <router-link v-else class="nv" :to="n.to" :title="store.collapsed ? n.label : ''" :aria-label="n.count && counts[n.count] ? `${n.label}, ${counts[n.count]}` : null">
          <Icon :name="n.icon" /><span class="lb">{{ n.label }}</span>
          <em v-if="n.count && counts[n.count]" class="lb">{{ counts[n.count] }}</em>
        </router-link>
      </template>
      <div class="sfoot">
        <a class="nv" href="/crm" title="Open in CRM"><Icon name="ext" /><span class="lb">Open in CRM</span></a>
        <button ref="gsBtn" class="nv" type="button" :aria-expanded="store.gsOpen" @click="store.gsOpen = !store.gsOpen" :title="`Get started ${setup.done}/${setup.total}`"><Icon name="rocket" /><span class="lb">Get started</span><kbd class="lb">{{ setup.done }}/{{ setup.total }}</kbd></button>
        <button class="nv collapse-btn" type="button" @click="toggleCollapse" :title="store.collapsed ? 'Expand' : 'Collapse'"><Icon name="side" /><span class="lb">{{ store.collapsed ? 'Expand' : 'Collapse' }}</span></button>
      </div>
    </aside>
    <div>
      <header class="topbar"><h1>{{ route.name }}</h1><button type="button" @click="reload">↻ Refresh</button></header>
      <main class="wrap">
        <div v-if="boot.supervised_mode" class="td-supb" role="status">
          <Icon name="shield" />
          <span>Supervised mode{{ boot.supervised_end ? ` until ${fmtDate(boot.supervised_end)}` : ' is on' }}: automated WhatsApp messages are held in <router-link to="/approvals">Approvals</router-link>{{ boot.supervised_end ? ' until then' : '' }}. Nothing reaches a customer without a person's approval.</span>
        </div>
        <router-view :key="viewKey" />
      </main>
    </div>

    <div v-if="menuOpen" class="pop orgmenu" :style="menuPos" role="menu" aria-label="Account menu" @click.stop @keydown.esc="closeMenu(true)">
      <button ref="appsBtn" class="opt" role="menuitem" aria-haspopup="menu" :aria-expanded="appsOpen" :class="{ hl: appsOpen }"
        @mouseenter="openApps" @click="openApps" @keydown.right.prevent="openApps(true)" @keydown.enter.prevent="openApps(true)">
        <Icon name="grid" /><span>Apps</span><Icon name="right" class="ar" />
      </button>
      <button class="opt" role="menuitem" @mouseenter="appsOpen = false" @click="toggleTheme"><Icon name="moon" /><span>Toggle theme</span></button>
      <a class="opt" role="menuitem" href="/?cmd=web_logout" @mouseenter="appsOpen = false"><Icon name="logout" /><span>Log out</span></a>
    </div>
    <div v-if="menuOpen && appsOpen" ref="appsMenu" class="pop appsmenu" :style="appsPos" role="menu" aria-label="Apps" @click.stop @keydown.esc.stop.prevent="appsOpen = false; $refs.appsBtn?.focus()" @keydown.left.prevent="appsOpen = false; $refs.appsBtn?.focus()">
      <div v-if="appsState === 'loading'" class="mut sm" style="padding:8px 10px">Loading apps…</div>
      <div v-else-if="appsState === 'error'" class="mut sm" style="padding:8px 10px">Could not load apps</div>
      <div v-else-if="!appList.length" class="mut sm" style="padding:8px 10px">No apps</div>
      <a v-for="a in appList" :key="a.name" class="opt" role="menuitem" :href="a.route" :class="{ cur: a.name === 'titan_desk' }" :aria-current="a.name === 'titan_desk' ? 'page' : null">
        <img v-if="a.logo && !a.broken" class="atl" :src="a.logo" alt="" @error="a.broken = true" />
        <span v-else class="at" :style="{ background: avatarColor(a.name) }">{{ (a.title || a.name)[0] }}</span>
        <span>{{ a.title || a.name }}</span>
      </a>
    </div>

    <section v-if="store.gsOpen" class="gs" role="dialog" aria-label="Getting started">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px">
        <div><h3 style="font-size:17px">Getting started</h3><div class="mut sm">Welcome to Titan Enquiry Desk</div></div>
        <button type="button" aria-label="Close" @click="closeGs">✕</button>
      </div>
      <div class="mut sm" style="margin-top:6px">{{ setup.done }}/{{ setup.total }} steps completed</div>
      <div class="tr"><i :style="{ width: (setup.total ? (100 * setup.done) / setup.total : 0) + '%' }"></i></div>
      <div v-for="s in setup.steps" :key="s.key" class="gsi" :class="{ dn: s.done }">
        <span class="gsc">{{ s.done ? '✓' : '' }}</span>
        <div style="flex:1"><b style="font-weight:500;display:block">{{ s.title }}</b><div class="mut sm">{{ s.done ? 'Done' : s.description }}</div></div>
        <a v-if="!s.done" :href="s.link"><button type="button">Open</button></a>
      </div>
      <button type="button" style="width:100%;margin-top:12px" @click="startTour">Take the 2-minute tour</button>
    </section>

    <Tour />
    <div v-if="store.toast" class="toast" role="status">{{ store.toast }}</div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, avatarColor } from './api'
import { store } from './store'
import { onRealtime } from './realtime'
import Icon from './components/Icon.vue'
import Tour from './components/Tour.vue'

const route = useRoute()
const boot = computed(() => store.boot)
const menuOpen = ref(false)
const appsOpen = ref(false)
const appList = ref([])
const appsState = ref('idle')
const orgBtn = ref(null), appsBtn = ref(null), appsMenu = ref(null)
const menuPos = ref({}), appsPos = ref({})
const viewKey = ref(0)
const counts = reactive({ needs: 0, approvals: 0 })
const setup = reactive({ steps: [], done: 0, total: 0 })
const gsBtn = ref(null)
// Sidebar sections as approved in the prototype (G15). FlowForge only for managers and admins (boot.flowforge_page).
const nav = computed(() => [
  { label: 'Today', to: '/today', icon: 'today' },
  { label: 'Calendar', to: '/calendar', icon: 'cal' },
  { group: 'Sell' },
  { label: 'Inbox', to: '/inbox', icon: 'inbox', count: 'needs' },
  { label: 'Pipeline', to: '/pipeline', icon: 'pipe' },
  { label: 'Approvals', to: '/approvals', icon: 'approve', count: 'approvals' },
  { group: 'Automate' },
  ...(store.boot?.flowforge_page ? [{ label: 'FlowForge', to: '/flowforge', icon: 'flow' }] : []),
  { label: 'WhatsApp', to: '/whatsapp', icon: 'wa' },
  { label: 'Knowledge', to: '/knowledge', icon: 'kb' },
  { group: 'Run' },
  { label: 'Settings', to: '/settings', icon: 'gear' },
])
const fmtDate = (x) => { const d = new Date(String(x).slice(0, 10) + 'T00:00:00'); return isNaN(d) ? String(x) : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) }
function closeGs() { store.gsOpen = false; nextTick(() => gsBtn.value?.focus()) }

let sideT
function liveSide() { clearTimeout(sideT); sideT = setTimeout(refreshSide, 500) }
async function refreshSide() {
  try {
    const t = await api.today()
    counts.needs = t?.needs?.length || 0
    counts.approvals = t?.pending_approvals || 0
    if (t?.setup) Object.assign(setup, t.setup)
  } catch {}
}
function reload() { viewKey.value++; refreshSide() }
function toggleCollapse() { store.collapsed = !store.collapsed; localStorage.setItem('titan.collapsed', store.collapsed ? '1' : '0') }
function toggleMenu() {
  if (menuOpen.value) return closeMenu()
  const r = orgBtn.value.getBoundingClientRect()
  menuPos.value = { left: r.left + 'px', top: r.bottom + 6 + 'px', minWidth: Math.max(220, store.collapsed ? 220 : r.width) + 'px' }
  appsOpen.value = false
  menuOpen.value = true
  nextTick(() => document.querySelector('.orgmenu .opt')?.focus())
}
function closeMenu(focus) { menuOpen.value = false; appsOpen.value = false; if (focus) orgBtn.value?.focus() }
async function loadApps() {
  if (appsState.value === 'ok' || appsState.value === 'loading') return
  appsState.value = 'loading'
  try {
    const res = await fetch('/api/method/frappe.apps.get_apps', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
    if (!res.ok) throw new Error(res.status)
    appList.value = ((await res.json()).message || []).map((a) => ({ ...a, broken: false }))
    appsState.value = 'ok'
  } catch { appsState.value = 'error' }
}
function openApps(focus) {
  const r = appsBtn.value.getBoundingClientRect()
  const w = 260, left = r.right + 8 + w > innerWidth ? Math.max(8, r.left - w - 8) : r.right + 8
  appsPos.value = { left: left + 'px', top: Math.max(8, r.top - 6) + 'px', width: w + 'px' }
  appsOpen.value = true
  loadApps()
  if (focus === true) nextTick(() => appsMenu.value?.querySelector('.opt')?.focus())
}
function toggleTheme() { const d = document.documentElement; d.dataset.theme = d.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('titan.theme', d.dataset.theme); closeMenu() }
function startTour() { store.gsOpen = false; store.tour = 0 }
onRealtime(['titan_desk_update', 'whatsapp_message'], liveSide) // Inbox / Approvals counts stay current
onMounted(async () => {
  const th = localStorage.getItem('titan.theme'); if (th) document.documentElement.dataset.theme = th
  document.addEventListener('click', () => closeMenu())
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return
    if (menuOpen.value) closeMenu(true)
    else if (store.gsOpen && store.tour < 0) closeGs()
  })
  if (!store.boot.user) { try { store.boot = await api.boot() } catch {} }
  await refreshSide()
  if (!localStorage.getItem('titan.toured')) { localStorage.setItem('titan.toured', '1'); store.tour = 0 }
  else if (setup.done < setup.total && !sessionStorage.getItem('titan.gsShown')) { sessionStorage.setItem('titan.gsShown', '1'); store.gsOpen = true }
})
</script>
