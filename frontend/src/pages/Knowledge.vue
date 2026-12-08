<template>
  <div class="kb">
    <div class="kbhead">
      <div>
        <h2 class="hello" style="margin-top:0">Knowledge</h2>
        <p class="lede">What sales and the automation may use: the product catalogue from ERPNext, FAQs, product notes, documents and policies.{{ meta && !meta.can_edit ? ' Only Sales Managers can add or change entries.' : '' }}</p>
      </div>
      <button v-if="meta?.can_edit && !editing" type="button" class="blk" @click="startEdit()">Add entry</button>
    </div>
    <div v-if="metaErr" class="err">{{ metaErr }}</div>

    <form v-if="editing" ref="formEl" class="card pad kbform" @submit.prevent="saveEntry" aria-label="Knowledge entry">
      <div class="kbrow">
        <label class="td-field">Type <select v-model="editing.entry_type"><option v-for="t in meta.entry_types" :key="t">{{ t }}</option></select></label>
        <label class="td-field" style="flex:1;min-width:240px">{{ editing.entry_type === 'FAQ' ? 'Customer question' : 'Title' }} <input v-model="editing.title" required /></label>
      </div>
      <label class="td-field">{{ textLabel }} <textarea v-model="editing.content" rows="4" :required="editing.entry_type !== 'Document'"></textarea></label>
      <div v-if="editing.entry_type === 'Document'" class="kbrow">
        <label class="td-field">Document (PDF, image, spreadsheet) <input type="file" @change="upload" :disabled="uploading" /></label>
        <span v-if="uploading" class="mut sm">Uploading…</span>
        <a v-else-if="safeUrl(editing.attachment)" :href="editing.attachment" target="_blank" rel="noopener" class="sm">{{ fileName(editing.attachment) }}</a>
      </div>
      <label class="td-field">Keywords <input v-model="editing.keywords" placeholder="MTC, 3.1, test certificate" aria-describedby="kb-kw-help" />
        <span id="kb-kw-help" class="td-help">Words customers use for this, separated by commas. The automation uses them to find the entry.</span></label>
      <div class="kbgrid">
        <label class="td-field">Audience
          <select v-model="editing.customer_facing"><option :value="1">Customer-facing: may be shared with customers</option><option :value="0">Internal only: never sent or quoted</option></select></label>
        <label class="td-field">Owner
          <select v-model="editing.entry_owner"><option value="">No owner (managers are reminded)</option><option v-for="u in users" :key="u.name" :value="u.name">{{ u.full_name || u.name }}</option></select></label>
        <label class="td-field">Last reviewed on <input v-model="editing.last_reviewed_on" type="date" /></label>
        <label class="td-field">Source <input v-model="editing.source" placeholder="e.g. 2026 catalogue, page 12" /></label>
        <label class="td-field">Product line <select v-model="editing.product_line"><option value="">Any</option><option v-for="p in meta.product_lines" :key="p">{{ p }}</option></select></label>
        <label v-if="meta.erpnext" class="td-field">Item Group <select v-model="editing.item_group"><option value="">None</option><option v-for="g in meta.item_groups" :key="g">{{ g }}</option></select></label>
      </div>
      <div v-if="meta.erpnext">
        <span class="sm">Linked ERPNext items</span>
        <div class="chips">
          <span v-for="(it, i) in editing.items" :key="it.item" class="chip">{{ it.item_name || it.item }} <button type="button" class="x" :aria-label="`Remove ${it.item}`" @click="editing.items.splice(i, 1)">✕</button></span>
        </div>
        <div class="pick">
          <input v-model="pickTxt" placeholder="Search items to link" @input="pickSearch" @keydown.esc="pickRes = []" aria-label="Search items to link" style="width:100%" />
          <div v-if="pickRes.length" class="pickres" role="listbox" aria-label="Items">
            <button v-for="r in pickRes" :key="r.item_code" type="button" role="option" @click="addItem(r)">{{ r.item_name }} <span class="mut sm">{{ r.item_code }} · {{ r.item_group }}</span></button>
          </div>
        </div>
      </div>
      <label class="kbrow sm"><input v-model="editing.active" type="checkbox" :true-value="1" :false-value="0" /> Active</label>
      <div style="display:flex;gap:8px"><button class="blk" :disabled="saving || uploading">Save</button><button type="button" @click="editing = null">Cancel</button></div>
    </form>

    <div class="kb-tabrow">
      <div class="tabs kbtabs" role="tablist" aria-label="Knowledge sections">
        <button v-for="t in tabs" :key="t.key" type="button" role="tab" :aria-selected="tab === t.key" :class="{ on: tab === t.key }" @click="setTab(t.key)">{{ t.label }}<span v-if="t.count != null" class="mut sm cnt">{{ t.count }}</span></button>
      </div>
    </div>

    <!-- Catalogue -->
    <template v-if="tab === 'catalogue'">
      <div v-if="!cs" class="skel"></div>
      <div v-else-if="!cs.erpnext" class="card kb-empty"><b>No product catalogue</b><p>ERPNext is not installed on this site, so there is no catalogue. FAQs, notes, documents and policies still work.</p></div>
      <div v-else-if="!cs.groups.length" class="card kb-empty"><b>No Item Groups chosen yet</b><p>Choose the Item Groups to show in <a href="/app/titan-desk-settings">Titan Desk Settings</a> → Knowledge base.</p></div>
      <div v-else-if="cs.items_in_groups === 0" class="card kb-empty"><b>No items to show yet</b>
        <p>Item Groups chosen: <template v-for="(g, i) in cs.groups" :key="g"><b>{{ g }}</b>{{ i < cs.groups.length - 1 ? ', ' : '' }}</template>. They contain no <b>enabled sales Items</b>.
          Open the <a :href="cs.item_list_link || '/app/item'">Item list</a>, tick “Is Sales Item” and untick “Disabled” on the items, or choose other groups in <a href="/app/titan-desk-settings">Titan Desk Settings</a>.</p></div>
      <div v-else class="kb-split">
        <div class="card kb-list">
          <div class="kb-filter">
            <input v-model="txt" type="search" placeholder="Search name, code or description" aria-label="Search items" @input="searchSoon" />
            <select v-model="group" aria-label="Item Group" @change="search"><option value="">All groups</option><option v-for="g in cs.groups" :key="g">{{ g }}</option></select>
          </div>
          <div class="kb-scroll" aria-label="Items" :aria-busy="itemsLoading">
            <div v-if="itemsErr" class="err" style="margin:10px">{{ itemsErr }}</div>
            <div v-else-if="itemsLoading && !items.length" class="skel" style="margin:10px"></div>
            <div v-else-if="!items.length" class="kb-empty sm">
              <b>No items match{{ txt ? ` “${txt}”` : '' }}{{ group ? ` in ${group}` : '' }}</b>
              <p><button v-if="txt || group" type="button" @click="txt = ''; group = ''; search()">Clear search</button></p>
            </div>
            <button v-for="r in items" :key="r.item_code" type="button" class="catrow" :class="{ cur: sel?.item_code === r.item_code }" :aria-current="sel?.item_code === r.item_code ? 'true' : null" @click="openItem(r.item_code)">
              <b>{{ r.item_name }}</b><span class="mut sm">{{ r.item_code }} · {{ r.item_group }}{{ r.has_variants ? ' · template' : '' }}</span>
            </button>
          </div>
        </div>
        <div ref="detEl" class="card pad kb-det" role="region" tabindex="-1" aria-label="Item details">
          <div v-if="!sel && !selLoading" class="empty">Choose an item to see its catalogue fields, specs, prices, stock and notes.</div>
          <div v-else-if="selLoading" class="skel"></div>
          <template v-else>
            <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap">
              <div><h3 style="font-size:18px;margin:0">{{ sel.item_name }}</h3><div class="mut sm">{{ sel.item_code }} · {{ sel.item_group }}{{ sel.stock_uom ? ' · ' + sel.stock_uom : '' }}</div></div>
              <div style="display:flex;gap:6px;align-items:flex-start;flex-wrap:wrap">
                <span v-if="cat('titan_product_line')" class="chip">Product line: {{ cat('titan_product_line') }}</span>
                <a v-if="meta?.can_edit" class="btnlink" :href="`/app/item/${encodeURIComponent(sel.item_code)}`">Open in ERPNext</a>
                <button v-if="meta?.can_edit" type="button" @click="startEdit(null, sel)">Add note for this item</button>
              </div>
            </div>
            <h4>Titan catalogue</h4>
            <dl class="td-kdl">
              <template v-for="f in catFields" :key="f.k"><dt>{{ f.label }}</dt><dd :class="{ mut: !cat(f.k) }" style="white-space:pre-wrap">{{ cat(f.k) || 'Not set' }}</dd></template>
            </dl>
            <p v-if="!catFields.some((f) => cat(f.k))" class="mut sm">Fill these on the item in ERPNext (section “Titan catalogue”).</p>
            <template v-if="sel.description"><h4>Description</h4><p style="white-space:pre-wrap;margin:0">{{ sel.description }}</p></template>
            <h4>Specifications</h4>
            <table v-if="sel.specs?.length" class="kt"><tr v-for="s in sel.specs" :key="s.attribute"><th>{{ s.attribute }}</th><td>{{ s.value }}</td></tr></table>
            <p v-else class="mut sm">No attributes in ERPNext.</p>
            <p v-if="sel.variants?.length" class="sm">Variants: {{ sel.variants.map(v => v.item_name).join(', ') }}</p>
            <h4>Prices <span class="tag" style="background:var(--warm)">Internal</span></h4>
            <table v-if="sel.prices?.length" class="kt"><tr v-for="p in sel.prices" :key="p.price_list + p.uom"><th>{{ p.price_list }}</th><td>{{ money(p.price_list_rate, p.currency) }} / {{ p.uom || sel.stock_uom }}</td></tr></table>
            <p v-else class="mut sm">No current selling price.</p>
            <p class="mut sm">Prices never go to a customer automatically: a reply with a price waits in Approvals.</p>
            <h4>Stock</h4>
            <table v-if="sel.stock?.length" class="kt"><tr><th>Warehouse</th><td><b>Available</b></td><td class="mut">In stock</td><td class="mut">Reserved</td></tr>
              <tr v-for="b in sel.stock" :key="b.warehouse"><th>{{ b.warehouse }}</th><td><b>{{ qty(b.available_qty) }}</b></td><td class="mut">{{ qty(b.actual_qty) }}</td><td class="mut">{{ qty(b.reserved_qty) }}</td></tr></table>
            <p v-else class="mut sm">No stock records.</p>
            <h4>Notes, FAQs and documents</h4>
            <div v-if="!sel.entries?.length" class="mut sm">Nothing linked yet.</div>
            <EntryRow v-for="e in sel.entries || []" :key="e.name" :e="e" :edit="!!meta?.can_edit" :review="canReview(e)" @edit="startEdit(e)" @toggle="toggle(e)" @del="del(e)" @reviewed="reviewed(e)" />
          </template>
        </div>
      </div>
    </template>

    <!-- FAQs, notes, documents, policies -->
    <div v-else class="kb-split">
      <div class="card kb-list kb-entries">
        <div class="kb-filter">
          <input v-model="eTxt" type="search" :placeholder="`Search ${plural}`" :aria-label="`Search ${plural}`" @input="entriesSoon" />
          <select v-model="aud" aria-label="Audience" @change="loadEntries"><option value="">All audiences</option><option value="Customer">Customer-facing</option><option value="Internal">Internal only</option></select>
          <button type="button" class="kb-due" :aria-pressed="String(due)" @click="due = !due; loadEntries()">Review due</button>
        </div>
        <div class="kb-scroll" :aria-label="curTab.label" :aria-busy="eLoading">
          <div v-if="eErr" class="err" style="margin:10px">{{ eErr }}</div>
          <div v-else-if="eLoading && !entries.length" class="skel" style="margin:10px"></div>
          <div v-else-if="!shownEntries.length" class="kb-empty sm">
            <template v-if="eTxt || aud || due"><b>Nothing matches{{ eTxt ? ` “${eTxt}”` : '' }}</b><p><button type="button" @click="eTxt = ''; aud = ''; due = false; loadEntries()">Clear filters</button></p></template>
            <template v-else><b>No {{ plural }} yet</b><p v-if="meta?.can_edit">Use Add entry to write the first one.</p></template>
          </div>
          <button v-for="e in shownEntries" :key="e.name" type="button" class="catrow kbentry" :class="{ cur: eSel === e.name, off: !e.active }" :aria-current="eSel === e.name ? 'true' : null" @click="openEntry(e.name)">
            <span class="kbr-top"><b>{{ e.title }}</b><span v-if="e.review_due" class="chip td-due">Review due</span><span v-if="!e.active" class="chip">Inactive</span></span>
            <span class="mut sm">{{ e.customer_facing ? 'Customer' : 'Internal' }}<template v-if="e.items?.length"> · <span class="kbr-items">{{ itemNames(e) }}</span></template></span>
          </button>
        </div>
      </div>
      <div ref="eDetEl" class="card pad kb-det kb-edet" role="region" tabindex="-1" :aria-label="`${typeName} details`">
        <div v-if="eLoading && !entries.length" class="skel"></div>
        <div v-else-if="!eCur" class="empty">{{ shownEntries.length ? 'Choose an entry to see it in full.' : 'Nothing to show here yet.' }}</div>
        <template v-else>
          <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap">
            <div style="flex:1;min-width:220px">
              <h3 style="font-size:18px;margin:0;overflow-wrap:anywhere">{{ eCur.title }}</h3>
              <div class="kbd-chips">
                <span class="chip">{{ eCur.entry_type }}</span>
                <span class="chip">{{ eCur.customer_facing ? 'Customer-facing' : 'Internal only' }}</span>
                <span v-if="eCur.review_due" class="chip td-due">Review due</span>
                <span v-if="!eCur.active" class="chip">Inactive</span>
              </div>
            </div>
            <EntryActions :key="eCur.name" :e="eCur" :edit="!!meta?.can_edit" :review="canReview(eCur)" @edit="startEdit(eCur)" @toggle="toggle(eCur)" @del="del(eCur)" @reviewed="reviewed(eCur)" />
          </div>
          <h4>{{ contentLabel(eCur.entry_type) }}</h4>
          <p v-if="eCur.content" style="white-space:pre-wrap;margin:0;overflow-wrap:anywhere">{{ eCur.content }}</p>
          <p v-else class="mut sm" style="margin:0">No text.</p>
          <template v-if="eCur.entry_type === 'Document' || eCur.attachment">
            <h4>Document</h4>
            <a v-if="safeUrl(eCur.attachment)" :href="eCur.attachment" target="_blank" rel="noopener" class="btnlink">{{ fileName(eCur.attachment) }}</a>
            <p v-else class="mut sm" style="margin:0">No file attached.</p>
          </template>
          <template v-if="meta?.erpnext || eCur.items?.length">
            <h4>Linked items</h4>
            <div v-if="eCur.items?.length" class="chips" aria-label="Linked items"><span v-for="it in eCur.items" :key="it.item" class="chip">{{ it.item_name || it.item }}<span v-if="it.item_name && it.item_name !== it.item" class="mut"> · {{ it.item }}</span></span></div>
            <p v-else class="mut sm" style="margin:0">None. The entry applies to {{ eCur.product_line ? `the ${eCur.product_line} product line` : 'any product' }}.</p>
          </template>
          <h4>Details</h4>
          <dl class="td-kdl">
            <dt>Audience</dt><dd>{{ eCur.customer_facing ? 'Customer-facing: may be shared with customers' : 'Internal only: never sent or quoted' }}</dd>
            <dt>Product line</dt><dd :class="{ mut: !eCur.product_line }">{{ eCur.product_line || 'Any' }}</dd>
            <template v-if="eCur.item_group || meta?.erpnext"><dt>Item Group</dt><dd :class="{ mut: !eCur.item_group }">{{ eCur.item_group || 'None' }}</dd></template>
            <dt>Keywords</dt><dd><span v-if="kwList(eCur.keywords).length" class="kbkw" style="margin:0" aria-label="Keywords"><span v-for="k in kwList(eCur.keywords)" :key="k" class="chip">{{ k }}</span></span><span v-else class="mut">None</span></dd>
            <dt>Owner</dt><dd :class="{ mut: !eCur.entry_owner }">{{ eCur.owner_name || eCur.entry_owner || 'No owner (managers are reminded)' }}</dd>
            <dt>Source</dt><dd :class="{ mut: !eCur.source }" style="overflow-wrap:anywhere">{{ eCur.source || 'Not set' }}</dd>
            <dt>Last reviewed</dt><dd :class="{ mut: !eCur.last_reviewed_on }">{{ eCur.last_reviewed_on ? fmtDay(eCur.last_reviewed_on) : 'Never' }}</dd>
            <dt>Status</dt><dd>{{ eCur.active ? 'Active: the automation may use it' : 'Inactive: not used' }}</dd>
          </dl>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, defineComponent, h, nextTick, onMounted, ref, watch } from 'vue'
import { api, uploadFile } from '../api'
import { store } from '../store'
import { act } from '../use'

const fmtDay = (x) => { if (!x) return ''; const d = new Date(String(x).slice(0, 10) + 'T00:00:00'); return isNaN(d) ? String(x) : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) }
const kwList = (k) => String(k || '').split(/[,\n]/).map((x) => x.trim()).filter(Boolean)

// Manager / owner actions for one entry: Mark reviewed, Activate/Deactivate, Edit, Delete with an inline confirm.
// Used in the catalogue's linked entries (EntryRow) and in the FAQs / notes / documents / policies detail panel.
const EntryActions = defineComponent({
  props: { e: Object, edit: Boolean, review: Boolean },
  emits: ['edit', 'toggle', 'del', 'reviewed'],
  setup(p, { emit }) {
    const confirming = ref(false)
    return () => h('div', { class: 'kbbtns' }, [
      p.review && p.e.review_due ? h('button', { type: 'button', class: 'blk', onClick: () => emit('reviewed') }, 'Mark reviewed') : null,
      ...(p.edit ? (confirming.value
        ? [h('button', { type: 'button', class: 'kbdanger', onClick: () => { confirming.value = false; emit('del') } }, 'Yes, delete'),
          h('button', { type: 'button', onClick: () => (confirming.value = false) }, 'Cancel')]
        : [h('button', { type: 'button', onClick: () => emit('toggle') }, p.e.active ? 'Deactivate' : 'Activate'),
          h('button', { type: 'button', onClick: () => emit('edit') }, 'Edit'),
          h('button', { type: 'button', 'aria-label': `Delete ${p.e.title}`, onClick: () => (confirming.value = true) }, 'Delete')]) : []),
    ])
  },
})

const EntryRow = defineComponent({
  props: { e: Object, edit: Boolean, review: Boolean },
  emits: ['edit', 'toggle', 'del', 'reviewed'],
  setup(p, { emit }) {
    return () => h('div', { class: ['kbentry', { off: !p.e.active }] }, [
      h('div', { style: 'flex:1;min-width:240px' }, [
        h('div', { style: 'display:flex;gap:6px;align-items:center;flex-wrap:wrap' }, [
          h('span', { class: 'chip' }, p.e.entry_type), h('b', { style: 'font-weight:500' }, p.e.title),
          p.e.review_due ? h('span', { class: 'chip td-due' }, 'Review due') : null,
          !p.e.active ? h('span', { class: 'chip' }, 'Inactive') : null]),
        p.e.content ? h('div', { style: 'white-space:pre-wrap;margin-top:4px' }, p.e.content) : null,
        safeUrl(p.e.attachment) ? h('a', { href: p.e.attachment, target: '_blank', rel: 'noopener', class: 'sm' }, fileName(p.e.attachment)) : null,
        kwList(p.e.keywords).length ? h('div', { class: 'kbkw', 'aria-label': 'Keywords' }, kwList(p.e.keywords).map((k) => h('span', { class: 'chip' }, k))) : null,
        h('div', { class: 'mut sm', style: 'margin-top:4px' }, [p.e.product_line || 'Any product line', p.e.item_group ? ` · ${p.e.item_group}` : '',
          (p.e.items || []).length ? ` · ${p.e.items.map((i) => i.item_name || i.item).join(', ')}` : ''].join('')),
      ]),
      h('div', { class: 'kbmeta mut sm' }, [
        h('div', null, `Owner: ${p.e.owner_name || p.e.entry_owner || 'none'}`),
        h('div', null, `Reviewed: ${p.e.last_reviewed_on ? fmtDay(p.e.last_reviewed_on) : 'never'}`),
        h('div', null, p.e.customer_facing ? 'Customer-facing' : 'Internal only'),
        p.e.source ? h('div', null, `Source: ${p.e.source}`) : null,
        h(EntryActions, { e: p.e, edit: p.edit, review: p.review, onEdit: () => emit('edit'), onToggle: () => emit('toggle'), onDel: () => emit('del'), onReviewed: () => emit('reviewed') }),
      ]),
    ])
  },
})

const boot = computed(() => store.boot || {})
const meta = ref(null), metaErr = ref('')
const cs = ref(null) // catalogue state (F1)
const tab = ref('catalogue')
const TYPES = { faq: 'FAQ', notes: 'Product note', docs: 'Document', policies: 'Policy' }
const tabs = computed(() => [
  { key: 'catalogue', label: 'Catalogue' },
  { key: 'faq', label: 'FAQs', count: meta.value?.counts?.FAQ },
  { key: 'notes', label: 'Product notes', count: meta.value?.counts?.['Product note'] },
  { key: 'docs', label: 'Documents', count: meta.value?.counts?.Document },
  { key: 'policies', label: 'Policies', count: meta.value?.counts?.Policy },
])
const curTab = computed(() => tabs.value.find((t) => t.key === tab.value))
const plural = computed(() => (tab.value === 'faq' ? 'FAQs' : curTab.value.label.toLowerCase()))
const catFields = [
  { k: 'titan_grade_equivalents', label: 'Grade and equivalents' },
  { k: 'titan_size_range', label: 'Size range' },
  { k: 'titan_supply_condition', label: 'Supply condition' },
  { k: 'titan_testing_documents', label: 'Testing and documents' },
  { k: 'titan_product_line', label: 'Product line' },
]

// catalogue
const txt = ref(''), group = ref(''), items = ref([]), itemsErr = ref(''), itemsLoading = ref(false)
const sel = ref(null), selLoading = ref(false), detEl = ref(null)
const cat = (k) => sel.value?.[k] ?? sel.value?.catalogue?.[k] ?? ''
let t1, sq = 0
function searchSoon() { clearTimeout(t1); t1 = setTimeout(search, 250) }
async function search() {
  const n = ++sq
  itemsLoading.value = true; itemsErr.value = ''
  try { const r = await api.kbItems(txt.value || null, group.value || null); if (n === sq) items.value = r || [] }
  catch (e) { if (n === sq) itemsErr.value = e.message } finally { if (n === sq) itemsLoading.value = false }
}
// On narrow screens the detail opens below the list: bring it into view and move focus to it (desktop: focus stays on the row).
function showDetail(el) {
  if (window.matchMedia('(max-width: 900px)').matches) nextTick(() => { el.value?.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); el.value?.focus({ preventScroll: true }) })
}
async function openItem(code) {
  selLoading.value = true
  try { sel.value = await api.kbItem(code) } catch (e) { itemsErr.value = e.message; sel.value = null } finally { selLoading.value = false }
  showDetail(detEl)
}

// entries: list on the left, the selected entry in full on the right (same layout as the catalogue)
const entries = ref([]), eErr = ref(''), eLoading = ref(false), eTxt = ref(''), aud = ref(''), due = ref(false)
const shownEntries = computed(() => entries.value.filter((e) => !aud.value || (aud.value === 'Customer' ? !!e.customer_facing : !e.customer_facing)))
const eSel = ref(null), eDetEl = ref(null)
const eCur = computed(() => shownEntries.value.find((e) => e.name === eSel.value) || null)
// Keep the selection when the list reloads if the entry is still there; otherwise select the first entry.
watch(shownEntries, (list) => { if (!list.some((e) => e.name === eSel.value)) eSel.value = list[0]?.name || null })
function openEntry(name) { eSel.value = name; showDetail(eDetEl) }
const typeName = computed(() => TYPES[tab.value] || 'Entry')
const contentLabel = (t) => ({ FAQ: 'Approved answer', 'Product note': 'Note', Document: 'About this document', Policy: 'Policy text' })[t] || 'Text'
const itemNames = (e) => (e.items || []).map((i) => i.item_name || i.item).join(', ')
let t2, eq = 0
function entriesSoon() { clearTimeout(t2); t2 = setTimeout(loadEntries, 250) }
async function loadEntries() {
  if (!TYPES[tab.value]) return
  const n = ++eq
  eLoading.value = true; eErr.value = ''
  try { const r = await api.kbEntriesFiltered(TYPES[tab.value], eTxt.value || null, due.value, aud.value || null); if (n === eq) entries.value = r || [] }
  catch (e) { if (n === eq) eErr.value = e.message } finally { if (n === eq) eLoading.value = false }
}
function setTab(k) { if (tab.value === k) return; tab.value = k; eTxt.value = ''; entries.value = []; if (TYPES[k]) loadEntries() }
const canReview = (e) => !!(meta.value?.can_edit || (e.entry_owner && e.entry_owner === boot.value.user))

// editor
const editing = ref(null), saving = ref(false), uploading = ref(false), formEl = ref(null)
const users = ref([])
const pickTxt = ref(''), pickRes = ref([])
const textLabel = computed(() => ({ FAQ: 'Approved answer', 'Product note': 'Note', Document: 'What this document is (optional)', Policy: 'Policy text' })[editing.value?.entry_type] || 'Text')
async function loadUsers() { if (users.value.length) return; try { users.value = (await api.users()) || [] } catch {} }
function startEdit(e, item) {
  const type = TYPES[tab.value] || (item ? 'Product note' : 'FAQ')
  editing.value = e
    ? { ...e, product_line: e.product_line || '', item_group: e.item_group || '', items: [...(e.items || [])], keywords: e.keywords || '',
      entry_owner: e.entry_owner || '', last_reviewed_on: e.last_reviewed_on || '', source: e.source || '', customer_facing: e.customer_facing ? 1 : 0 }
    : { name: null, entry_type: type, title: '', content: '', attachment: '', product_line: item?.titan_product_line || '', item_group: '',
      items: item ? [{ item: item.item_code, item_name: item.item_name }] : [], active: 1, customer_facing: 1,
      keywords: '', entry_owner: boot.value.user || '', last_reviewed_on: new Date().toISOString().slice(0, 10), source: '' }
  pickTxt.value = ''; pickRes.value = []
  loadUsers()
  nextTick(() => { formEl.value?.scrollIntoView({ block: 'start', behavior: 'smooth' }); formEl.value?.querySelector('input:not([type=file]),select')?.focus({ preventScroll: true }) })
}
let t3
function pickSearch() {
  clearTimeout(t3)
  t3 = setTimeout(async () => { pickRes.value = pickTxt.value ? ((await api.kbItems(pickTxt.value, null).catch(() => [])) || []).slice(0, 8) : [] }, 250)
}
function addItem(r) {
  if (!editing.value.items.some((i) => i.item === r.item_code)) editing.value.items.push({ item: r.item_code, item_name: r.item_name })
  pickTxt.value = ''; pickRes.value = []
}
async function upload(ev) {
  const f = ev.target.files?.[0]; if (!f) return
  uploading.value = true
  try { editing.value.attachment = await act(uploadFile(f)) } catch {} finally { uploading.value = false }
}
function fileName(u) { const n = String(u || '').split('/').pop(); try { return decodeURIComponent(n) } catch { return n } }
function safeUrl(u) { return /^\/(private\/)?files\//.test(String(u || '')) }
function payload(e, extra = {}) {
  return { name: e.name, entry_type: e.entry_type, title: e.title, content: e.content || '', attachment: e.attachment || null,
    product_line: e.product_line || null, item_group: e.item_group || null, items: (e.items || []).map((i) => i.item),
    active: e.active, customer_facing: e.customer_facing ? 1 : 0,
    keywords: kwList(e.keywords).join(', ') || null, entry_owner: e.entry_owner || null, last_reviewed_on: e.last_reviewed_on || null, source: e.source || null, ...extra }
}
async function refresh() {
  await loadMeta()
  if (TYPES[tab.value]) await loadEntries()
  if (sel.value) { try { sel.value = await api.kbItem(sel.value.item_code) } catch {} }
}
async function saveEntry() {
  saving.value = true
  try {
    const r = await act(api.kbSave(payload(editing.value)), 'Saved'); editing.value = null
    // Show the saved entry in the detail panel when it belongs to the open tab.
    if (r?.name && r.entry_type === TYPES[tab.value]) eSel.value = r.name
    refresh()
  } catch {} finally { saving.value = false }
}
async function toggle(e) { try { await act(api.kbSave(payload(e, { active: e.active ? 0 : 1 })), e.active ? 'Deactivated' : 'Activated'); refresh() } catch {} }
async function del(e) {
  try {
    await act(api.kbDelete(e.name), `Deleted “${e.title}”`)
    const fromDetail = eSel.value === e.name && TYPES[tab.value]
    await refresh()
    // The Delete button was in the detail panel and is gone: keep keyboard focus on the panel, not the page body.
    if (fromDetail) nextTick(() => eDetEl.value?.focus({ preventScroll: true }))
  } catch {}
}
async function reviewed(e) { try { await act(api.kbReviewed(e.name), 'Marked reviewed'); refresh() } catch {} }

const money = (v, c) => { try { return new Intl.NumberFormat('en-IN', { style: 'currency', currency: c || 'INR' }).format(v) } catch { return `${c || ''} ${v}` } }
const qty = (v) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(v || 0)
async function loadMeta() { try { meta.value = await api.kbMeta(); metaErr.value = '' } catch (e) { metaErr.value = e.message } }
async function loadCatState() {
  try {
    const r = await api.kbCatalogueState()
    cs.value = { erpnext: !!r?.erpnext, groups: r?.groups || [], items_in_groups: r?.items_in_groups ?? null, item_list_link: r?.item_list_link || '/app/item' }
  } catch {
    // Older server without the catalogue state call: fall back to what get_meta tells us.
    cs.value = { erpnext: !!meta.value?.erpnext, groups: meta.value?.item_groups || [], items_in_groups: null, item_list_link: '/app/item' }
  }
}
onMounted(async () => {
  await loadMeta()
  await loadCatState()
  if (cs.value.erpnext && cs.value.groups.length && cs.value.items_in_groups !== 0) search()
})
</script>

<style scoped>
.kb{--kb-top:72px}
.kbhead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;margin-bottom:6px}
.kbform{display:grid;gap:12px;margin-bottom:14px;max-width:900px;scroll-margin-top:80px}
.kbrow{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
.kbgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.kb-tabrow{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap;padding:0 0 10px}
.kbtabs{padding:0}.cnt{margin-left:6px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}
.chip .x{background:none;border:0;padding:0 0 0 4px;min-height:0;font-size:11px;cursor:pointer;color:var(--mut)}
.pick{position:relative;max-width:520px}
.pickres{position:absolute;z-index:5;left:0;right:0;top:100%;background:var(--bg);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px #0002;display:grid;max-height:260px;overflow:auto}
.pickres button{text-align:left;border:0;border-radius:0;background:none;padding:8px 10px;display:flex;flex-direction:column;align-items:flex-start}
.pickres button:hover,.pickres button:focus{background:var(--soft)}
/* F3: the list keeps its own scroll (viewport minus the top bar), filters pinned, detail scrolls on its own beside it */
.kb-split{display:grid;grid-template-columns:minmax(260px,340px) minmax(0,1fr);gap:14px;align-items:start}
.kb-list{display:flex;flex-direction:column;overflow:hidden;position:sticky;top:var(--kb-top);height:calc(100vh - var(--kb-top) - 16px);min-height:360px}
.kb-filter{flex:none;display:flex;gap:6px;padding:10px;border-bottom:1px solid var(--line);flex-wrap:wrap;background:var(--bg)}
.kb-filter input{flex:1;min-width:140px}.kb-filter select{max-width:100%}
.kb-scroll{flex:1;overflow-y:auto;overscroll-behavior:contain}
.kb-det{position:sticky;top:var(--kb-top);max-height:calc(100vh - var(--kb-top) - 16px);overflow-y:auto;overscroll-behavior:contain}
.kb-det:focus{outline:none}
.kb-due{border-radius:99px;font-size:13px}
.kb-due[aria-pressed=true]{background:var(--btn);color:var(--btnink)}
.kb-empty{padding:20px}.kb-empty p{color:var(--mut);margin:6px 0 0}.kb-empty a{color:var(--blue)}
.catrow{display:flex;flex-direction:column;align-items:flex-start;gap:2px;width:100%;text-align:left;border:0;border-bottom:1px solid var(--line);border-radius:0;background:none;padding:10px 12px;min-height:0}
.catrow b{font-weight:500}.catrow:hover{background:var(--soft)}.catrow.cur{background:light-dark(#eef4ff,#14223a)}
.catrow:focus-visible{outline-offset:-2px}
.kbr-top{display:flex;gap:6px;align-items:baseline;flex-wrap:wrap;width:100%}.kbr-top b{overflow-wrap:anywhere}
.kbr-top .chip{font-size:12px;padding:0 7px}
.catrow.off>*{opacity:.6}
.kbd-chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.kb-det h4{font-size:14px;margin:18px 0 6px;display:flex;gap:8px;align-items:center}
.kt{border-collapse:collapse;font-size:13.5px;width:auto}.kt th{text-align:left;font-weight:400;color:var(--mut);padding:4px 16px 4px 0;border:0}.kt td{padding:4px 16px 4px 0;border:0}
.btnlink{font-size:13px;padding:5px 10px;border:1px solid var(--line);border-radius:8px;text-decoration:none;color:inherit}
/* EntryRow: entries linked to a catalogue item, inside the item detail */
.kb-det :deep(.kbentry){display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid var(--line);flex-wrap:wrap}
.kb-det :deep(.kbentry.off){opacity:.6}
:deep(.kbkw){display:flex;gap:4px;flex-wrap:wrap;margin-top:6px}
:deep(.kbmeta){display:grid;gap:2px;text-align:right;min-width:170px}
:deep(.kbbtns){display:flex;gap:6px;flex-wrap:wrap;align-items:flex-start}
:deep(.kbmeta .kbbtns){justify-content:flex-end;margin-top:6px}
:deep(.kbbtns button){min-height:30px;font-size:13px}
:deep(.kbdanger){background:var(--hot);color:#fff}:deep(.kbdanger:hover){background:var(--hot);opacity:.9}
@media(max-width:900px){
  .kb-split{grid-template-columns:1fr}
  .kb-list{position:static;height:auto;max-height:420px}
  .kb-det{position:static;max-height:none;scroll-margin-top:80px}
  :deep(.kbmeta){text-align:left;min-width:0}:deep(.kbmeta .kbbtns){justify-content:flex-start}
}
</style>
