<template>
  <div class="kb">
    <div class="kbhead">
      <div>
        <h2 class="hello" style="margin-top:0">Knowledge</h2>
        <p class="lede">Titan's own reference material for sales and the automation: the product catalogue from ERPNext, FAQs, product notes, documents and policies.{{ meta && !meta.can_edit ? ' Only Sales Managers can add or change entries.' : '' }}</p>
      </div>
      <button v-if="meta?.can_edit && !editing" class="blk" @click="startEdit()">Add entry</button>
    </div>
    <div v-if="metaErr" class="err">{{ metaErr }}</div>

    <form v-if="editing" class="card pad kbform" @submit.prevent="saveEntry" aria-label="Knowledge entry">
      <div class="kbrow">
        <label>Type <select v-model="editing.entry_type"><option v-for="t in meta.entry_types" :key="t">{{ t }}</option></select></label>
        <label style="flex:1;min-width:240px">{{ editing.entry_type === 'FAQ' ? 'Customer question' : 'Title' }} <input v-model="editing.title" required style="width:100%" /></label>
      </div>
      <label>{{ textLabel }} <textarea v-model="editing.content" rows="4" :required="editing.entry_type !== 'Document'" style="width:100%"></textarea></label>
      <div v-if="editing.entry_type === 'Document'" class="kbrow">
        <label>Document (PDF, image, spreadsheet) <input type="file" @change="upload" :disabled="uploading" /></label>
        <span v-if="uploading" class="mut sm">Uploading…</span>
        <a v-else-if="safeUrl(editing.attachment)" :href="editing.attachment" target="_blank" rel="noopener" class="sm">{{ fileName(editing.attachment) }}</a>
      </div>
      <div class="kbrow">
        <label>Product line <select v-model="editing.product_line"><option value="">Any</option><option v-for="p in meta.product_lines" :key="p">{{ p }}</option></select></label>
        <label v-if="meta.erpnext">Item Group <select v-model="editing.item_group"><option value="">None</option><option v-for="g in meta.item_groups" :key="g">{{ g }}</option></select></label>
      </div>
      <div v-if="meta.erpnext">
        <span class="sm">Linked ERPNext items</span>
        <div class="chips">
          <span v-for="(it, i) in editing.items" :key="it.item" class="chip">{{ it.item_name || it.item }} <button type="button" class="x" :aria-label="`Remove ${it.item}`" @click="editing.items.splice(i, 1)">✕</button></span>
        </div>
        <div class="pick">
          <input v-model="pickTxt" placeholder="Search items to link" @input="pickSearch" aria-label="Search items to link" style="width:100%" />
          <div v-if="pickRes.length" class="pickres" role="listbox">
            <button v-for="r in pickRes" :key="r.item_code" type="button" role="option" @click="addItem(r)">{{ r.item_name }} <span class="mut sm">{{ r.item_code }} · {{ r.item_group }}</span></button>
          </div>
        </div>
      </div>
      <div class="kbrow">
        <label><input v-model="editing.active" type="checkbox" :true-value="1" :false-value="0" /> Active</label>
        <label><input v-model="editing.customer_facing" type="checkbox" :true-value="1" :false-value="0" /> May be shared with customers</label>
      </div>
      <div style="display:flex;gap:8px"><button class="blk" :disabled="saving || uploading">Save</button><button type="button" @click="editing = null">Cancel</button></div>
    </form>

    <div class="tabs kbtabs" role="tablist" aria-label="Knowledge sections">
      <button v-for="t in tabs" :key="t.key" role="tab" :aria-selected="tab === t.key" :class="{ on: tab === t.key }" @click="setTab(t.key)">{{ t.label }}<span v-if="t.count != null" class="mut sm cnt">{{ t.count }}</span></button>
    </div>

    <!-- Catalogue -->
    <template v-if="tab === 'catalogue'">
      <div v-if="meta && !meta.erpnext" class="card empty">ERPNext is not installed on this site, so there is no product catalogue. FAQs, notes, documents and policies still work.</div>
      <div v-else-if="meta && !meta.item_groups.length" class="card empty">No Item Groups chosen yet. Pick them in <a href="/app/titan-desk-settings">Titan Desk Settings</a> → Knowledge base.</div>
      <div v-else-if="meta" class="cat">
        <div class="card catlist">
          <div class="catfilter">
            <input v-model="txt" placeholder="Search name, code or description" aria-label="Search items" @input="searchSoon" />
            <select v-model="group" aria-label="Item Group" @change="search"><option value="">All groups</option><option v-for="g in meta.item_groups" :key="g">{{ g }}</option></select>
          </div>
          <div v-if="itemsErr" class="err" style="margin:10px">{{ itemsErr }}</div>
          <div v-else-if="itemsLoading" class="skel" style="margin:10px"></div>
          <div v-else-if="!items.length" class="empty">No items match.</div>
          <button v-for="r in items" :key="r.item_code" class="catrow" :class="{ cur: sel?.item_code === r.item_code }" @click="openItem(r.item_code)">
            <b>{{ r.item_name }}</b><span class="mut sm">{{ r.item_code }} · {{ r.item_group }}{{ r.has_variants ? ' · template' : '' }}</span>
          </button>
        </div>
        <div class="card pad catdet">
          <div v-if="!sel && !selLoading" class="empty">Choose an item to see its specs, prices, stock and notes.</div>
          <div v-else-if="selLoading" class="skel"></div>
          <template v-else>
            <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap">
              <div><h3 style="font-size:18px;margin:0">{{ sel.item_name }}</h3><div class="mut sm">{{ sel.item_code }} · {{ sel.item_group }} · {{ sel.stock_uom }}</div></div>
              <div style="display:flex;gap:6px;align-items:flex-start"><a v-if="meta.can_edit" class="btnlink" :href="`/app/item/${encodeURIComponent(sel.item_code)}`">Open in ERPNext</a><button v-if="meta.can_edit" @click="startEdit(null, sel)">Add note for this item</button></div>
            </div>
            <p v-if="sel.description" style="white-space:pre-wrap">{{ sel.description }}</p>
            <h4>Specifications</h4>
            <table v-if="sel.specs.length" class="kt"><tr v-for="s in sel.specs" :key="s.attribute"><th>{{ s.attribute }}</th><td>{{ s.value }}</td></tr></table>
            <p v-else class="mut sm">No attributes in ERPNext.</p>
            <p v-if="sel.variants.length" class="sm">Variants: {{ sel.variants.map(v => v.item_name).join(', ') }}</p>
            <h4>Prices <span class="tag" style="background:var(--warm)">Internal</span></h4>
            <table v-if="sel.prices.length" class="kt"><tr v-for="p in sel.prices" :key="p.price_list + p.uom"><th>{{ p.price_list }}</th><td>{{ money(p.price_list_rate, p.currency) }} / {{ p.uom || sel.stock_uom }}</td></tr></table>
            <p v-else class="mut sm">No current selling price.</p>
            <p class="mut sm">Prices never go to a customer automatically: a reply with a price waits in Approvals.</p>
            <h4>Stock</h4>
            <table v-if="sel.stock.length" class="kt"><tr><th>Warehouse</th><td><b>Available</b></td><td class="mut">In stock</td><td class="mut">Reserved</td></tr>
              <tr v-for="b in sel.stock" :key="b.warehouse"><th>{{ b.warehouse }}</th><td><b>{{ qty(b.available_qty) }}</b></td><td class="mut">{{ qty(b.actual_qty) }}</td><td class="mut">{{ qty(b.reserved_qty) }}</td></tr></table>
            <p v-else class="mut sm">No stock records.</p>
            <h4>Notes, FAQs and documents</h4>
            <div v-if="!sel.entries.length" class="mut sm">Nothing linked yet.</div>
            <EntryRow v-for="e in sel.entries" :key="e.name" :e="e" :edit="meta.can_edit" @edit="startEdit(e)" @toggle="toggle(e)" @del="del(e)" />
          </template>
        </div>
      </div>
    </template>

    <!-- Entries -->
    <div v-else class="card pad">
      <input v-model="eTxt" :placeholder="`Search ${curTab.key === 'faq' ? 'FAQs' : curTab.label.toLowerCase()}`" :aria-label="`Search ${curTab.label}`" @input="entriesSoon" style="width:100%;max-width:420px" />
      <div v-if="eErr" class="err" style="margin-top:10px">{{ eErr }}</div>
      <div v-else-if="eLoading" class="skel" style="margin-top:10px"></div>
      <div v-else-if="!entries.length" class="empty">No {{ curTab.key === 'faq' ? 'FAQs' : curTab.label.toLowerCase() }} yet.{{ meta?.can_edit ? ' Use Add entry.' : '' }}</div>
      <EntryRow v-for="e in entries" :key="e.name" :e="e" :edit="meta?.can_edit" @edit="startEdit(e)" @toggle="toggle(e)" @del="del(e)" />
    </div>
  </div>
</template>

<script setup>
import { computed, defineComponent, h, onMounted, ref } from 'vue'
import { api, uploadFile } from '../api'
import { act } from '../use'

const EntryRow = defineComponent({
  props: { e: Object, edit: Boolean },
  emits: ['edit', 'toggle', 'del'],
  setup(p, { emit }) {
    return () => h('div', { class: ['kbentry', { off: !p.e.active }] }, [
      h('div', { style: 'flex:1;min-width:0' }, [
        h('div', { style: 'display:flex;gap:6px;align-items:center;flex-wrap:wrap' }, [
          h('span', { class: 'chip' }, p.e.entry_type), h('b', { style: 'font-weight:500' }, p.e.title),
          !p.e.customer_facing ? h('span', { class: 'chip' }, 'Internal only') : null,
          !p.e.active ? h('span', { class: 'chip' }, 'Inactive') : null]),
        p.e.content ? h('div', { style: 'white-space:pre-wrap;margin-top:4px' }, p.e.content) : null,
        safeUrl(p.e.attachment) ? h('a', { href: p.e.attachment, target: '_blank', rel: 'noopener', class: 'sm' }, fileName(p.e.attachment)) : null,
        h('div', { class: 'mut sm', style: 'margin-top:4px' }, [p.e.product_line || 'Any product line', p.e.item_group ? ` · ${p.e.item_group}` : '',
          (p.e.items || []).length ? ` · ${p.e.items.map((i) => i.item_name || i.item).join(', ')}` : ''].join('')),
      ]),
      p.edit ? h('div', { style: 'display:flex;gap:6px;flex:none' }, [
        h('button', { onClick: () => emit('toggle') }, p.e.active ? 'Deactivate' : 'Activate'),
        h('button', { onClick: () => emit('edit') }, 'Edit'),
        h('button', { onClick: () => emit('del') }, 'Delete')]) : null,
    ])
  },
})

const meta = ref(null), metaErr = ref('')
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

// catalogue
const txt = ref(''), group = ref(''), items = ref([]), itemsErr = ref(''), itemsLoading = ref(false)
const sel = ref(null), selLoading = ref(false)
let t1
function searchSoon() { clearTimeout(t1); t1 = setTimeout(search, 250) }
async function search() {
  itemsLoading.value = true; itemsErr.value = ''
  try { items.value = await api.kbItems(txt.value || null, group.value || null) } catch (e) { itemsErr.value = e.message } finally { itemsLoading.value = false }
}
async function openItem(code) {
  selLoading.value = true
  try { sel.value = await api.kbItem(code) } catch (e) { itemsErr.value = e.message; sel.value = null } finally { selLoading.value = false }
}

// entries
const entries = ref([]), eErr = ref(''), eLoading = ref(false), eTxt = ref('')
let t2
function entriesSoon() { clearTimeout(t2); t2 = setTimeout(loadEntries, 250) }
async function loadEntries() {
  if (!TYPES[tab.value]) return
  eLoading.value = true; eErr.value = ''
  try { entries.value = await api.kbEntries(TYPES[tab.value], eTxt.value || null) } catch (e) { eErr.value = e.message } finally { eLoading.value = false }
}
function setTab(k) { tab.value = k; eTxt.value = ''; entries.value = []; if (TYPES[k]) loadEntries() }

// editor
const editing = ref(null), saving = ref(false), uploading = ref(false)
const pickTxt = ref(''), pickRes = ref([])
const textLabel = computed(() => ({ FAQ: 'Approved answer', 'Product note': 'Note', Document: 'What this document is (optional)', Policy: 'Policy text' })[editing.value?.entry_type])
function startEdit(e, item) {
  const type = TYPES[tab.value] || (item ? 'Product note' : 'FAQ')
  editing.value = e
    ? { ...e, product_line: e.product_line || '', item_group: e.item_group || '', items: [...(e.items || [])] }
    : { name: null, entry_type: type, title: '', content: '', attachment: '', product_line: '', item_group: '', items: item ? [{ item: item.item_code, item_name: item.item_name }] : [], active: 1, customer_facing: 1 }
  pickTxt.value = ''; pickRes.value = []
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
let t3
function pickSearch() {
  clearTimeout(t3)
  t3 = setTimeout(async () => { pickRes.value = pickTxt.value ? (await api.kbItems(pickTxt.value, null).catch(() => [])).slice(0, 8) : [] }, 250)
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
    active: e.active, customer_facing: e.customer_facing, ...extra }
}
async function refresh() {
  await loadMeta()
  if (TYPES[tab.value]) loadEntries()
  if (sel.value) openItem(sel.value.item_code)
}
async function saveEntry() {
  saving.value = true
  try { await act(api.kbSave(payload(editing.value)), 'Saved'); editing.value = null; refresh() } catch {} finally { saving.value = false }
}
async function toggle(e) { try { await act(api.kbSave(payload(e, { active: e.active ? 0 : 1 })), e.active ? 'Deactivated' : 'Activated'); refresh() } catch {} }
async function del(e) { if (!window.confirm(`Delete "${e.title}"?`)) return; try { await act(api.kbDelete(e.name), 'Deleted'); refresh() } catch {} }

const money = (v, c) => { try { return new Intl.NumberFormat('en-IN', { style: 'currency', currency: c || 'INR' }).format(v) } catch { return `${c || ''} ${v}` } }
const qty = (v) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(v || 0)
async function loadMeta() { try { meta.value = await api.kbMeta() } catch (e) { metaErr.value = e.message } }
onMounted(async () => { await loadMeta(); if (meta.value?.erpnext && meta.value.item_groups.length) search() })
</script>

<style scoped>
.kbhead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
.kbform{display:grid;gap:12px;margin-bottom:14px;max-width:860px}
.kbrow{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
.kbtabs{padding:0 0 10px}.cnt{margin-left:6px}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}
.chip .x{background:none;border:0;padding:0 0 0 4px;min-height:0;font-size:11px;cursor:pointer;color:var(--mut)}
.pick{position:relative;max-width:520px}
.pickres{position:absolute;z-index:5;left:0;right:0;top:100%;background:var(--bg);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px #0002;display:grid;max-height:260px;overflow:auto}
.pickres button{text-align:left;border:0;border-radius:0;background:none;padding:8px 10px;display:flex;flex-direction:column;align-items:flex-start}
.pickres button:hover,.pickres button:focus{background:var(--soft)}
.cat{display:grid;grid-template-columns:minmax(260px,340px) minmax(0,1fr);gap:14px;align-items:start}
.catlist{overflow:hidden}
.catfilter{display:flex;gap:6px;padding:10px;border-bottom:1px solid var(--line);flex-wrap:wrap}.catfilter input{flex:1;min-width:140px}
.catrow{display:flex;flex-direction:column;align-items:flex-start;gap:2px;width:100%;text-align:left;border:0;border-bottom:1px solid var(--line);border-radius:0;background:none;padding:10px 12px}
.catrow b{font-weight:500}.catrow:hover{background:var(--soft)}.catrow.cur{background:light-dark(#eef4ff,#14223a)}
.catdet h4{font-size:14px;margin:18px 0 6px;display:flex;gap:8px;align-items:center}
.kt{border-collapse:collapse;font-size:13.5px}.kt th{text-align:left;font-weight:400;color:var(--mut);padding:4px 16px 4px 0}.kt td{padding:4px 16px 4px 0}
.btnlink{font-size:13px;padding:5px 10px;border:1px solid var(--line);border-radius:8px;text-decoration:none;color:inherit}
.kbentry{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid var(--line);flex-wrap:wrap}
.kbentry:first-of-type{margin-top:10px}.kbentry.off{opacity:.6}
@media(max-width:900px){.cat{grid-template-columns:1fr}}
</style>
