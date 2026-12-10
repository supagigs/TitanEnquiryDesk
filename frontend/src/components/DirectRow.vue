<template>
  <!-- 1.1.2 (Direct chats): an Inbox list row for a WhatsApp number with no lead (All tab only) -->
  <div class="wl" :class="{ sel }" tabindex="0" role="button" :aria-current="sel ? 'true' : null" @click="emit('open')" @keydown.enter.prevent="emit('open')" @keydown.space.prevent="emit('open')">
    <span class="wav dav" aria-hidden="true">{{ d.profile_name ? initials(d.profile_name) : '#' }}</span>
    <div class="wb"><div class="wr1"><span class="wn">{{ d.profile_name || d.number }} <span class="chip dir">Direct</span><span v-if="d.is_test" class="chip itst">Test</span></span><span class="wt g">{{ ago(d.last?.creation) }}</span></div>
      <div class="wr2"><span class="wm">{{ d.last?.message }}</span><span class="wu">{{ d.count }}</span></div></div>
  </div>
</template>

<script setup>
import { ago, initials } from '../api'
defineProps({ d: { type: Object, required: true }, sel: { type: Boolean, default: false } })
const emit = defineEmits(['open'])
</script>
