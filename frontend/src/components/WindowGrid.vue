<template>
  <div>
    <div v-if="!items.length" class="panel empty-state">
      <slot name="empty">这一窗还没有书。</slot>
    </div>
    <div v-else ref="scroller" class="window-scroll" @wheel.prevent="onWheel" @scroll="onScroll">
      <div class="window-spacer" :style="{ height: spacerHeight }">
        <div class="window">
          <slot v-for="item in visible" :key="item.id" :item="item" />
        </div>
      </div>
    </div>
    <div v-if="windowCount > 1" class="pager">
      <button class="ghost" type="button" :disabled="windowIndex <= 1" @click="prev">上一窗</button>
      <span>窗口 {{ windowIndex }}/{{ windowCount }}</span>
      <button class="ghost" type="button" :disabled="windowIndex >= windowCount" @click="next">下一窗</button>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

const props = defineProps({
  items: { type: Array, default: () => [] },
  page: { type: Number, default: 1 },
  pageCount: { type: Number, default: 0 },
  total: { type: Number, default: 0 },
});
const emit = defineEmits(["page"]);
const columns = ref(4);
const slot = ref(0);
const pending = ref("start");
const desiredSlot = ref(0);
const wheel = ref(0);
const scroller = ref(null);
let syncing = false;
let snapTimer = 0;

function measure() {
  const width = window.innerWidth;
  columns.value = width >= 1200 ? 4 : width >= 800 ? 2 : 1;
}

const capacity = computed(() => columns.value * 3);
const visible = computed(() => {
  const start = slot.value * capacity.value;
  return props.items.slice(start, start + capacity.value);
});
const windowCount = computed(() => (props.total > 0 ? Math.ceil(props.total / capacity.value) : 0));
const windowIndex = computed(() => {
  if (!props.total) return 0;
  const start = (props.page - 1) * 20 + slot.value * capacity.value;
  return Math.floor(start / capacity.value) + 1;
});
const spacerHeight = computed(() => (windowCount.value > 1 ? `calc(${windowCount.value} * 100%)` : "100%"));

function placeSlot(mode) {
  const fullChunks = Math.max(1, Math.ceil(20 / capacity.value));
  if (mode === "end") {
    slot.value = fullChunks - 1;
  } else if (mode === "slot") {
    slot.value = Math.min(desiredSlot.value, fullChunks - 1);
  } else {
    slot.value = 0;
  }
}

watch(() => props.page, () => {
  placeSlot(pending.value);
  pending.value = "start";
  syncScroll();
});

watch(() => props.items, () => {
  const chunks = Math.max(1, Math.ceil((props.items.length || 1) / capacity.value));
  if (slot.value > chunks - 1) slot.value = chunks - 1;
  syncScroll();
});

watch(capacity, () => {
  slot.value = 0;
  syncScroll();
});

function syncScroll() {
  nextTick(() => {
    const el = scroller.value;
    if (!el) return;
    syncing = true;
    const frame = el.clientHeight || 1;
    el.scrollTop = Math.max(0, windowIndex.value - 1) * frame;
    requestAnimationFrame(() => {
      syncing = false;
    });
  });
}

function goToIndex(index) {
  const cap = capacity.value;
  const page = Math.floor((index * cap) / 20) + 1;
  const nextSlot = Math.floor(((index * cap) % 20) / cap);
  if (page !== props.page) {
    pending.value = "slot";
    desiredSlot.value = nextSlot;
    emit("page", page);
    return;
  }
  slot.value = nextSlot;
}

function next() {
  const chunks = Math.ceil(props.items.length / capacity.value);
  if (slot.value + 1 < chunks) {
    slot.value += 1;
    syncScroll();
    return;
  }
  if (props.page < props.pageCount) {
    pending.value = "start";
    emit("page", props.page + 1);
  }
}

function prev() {
  if (slot.value > 0) {
    slot.value -= 1;
    syncScroll();
    return;
  }
  if (props.page > 1) {
    pending.value = "end";
    emit("page", props.page - 1);
  }
}

function onWheel(event) {
  wheel.value += event.deltaY;
  if (wheel.value > 90) {
    wheel.value = 0;
    if (windowIndex.value < windowCount.value) next();
  } else if (wheel.value < -90) {
    wheel.value = 0;
    if (windowIndex.value > 1) prev();
  }
}

function onScroll() {
  if (syncing || !scroller.value || windowCount.value <= 1) return;
  const frame = scroller.value.clientHeight || 1;
  const index = Math.min(windowCount.value - 1, Math.max(0, Math.round(scroller.value.scrollTop / frame)));
  const current = Math.max(0, windowIndex.value - 1);
  if (index !== current) goToIndex(index);
  clearTimeout(snapTimer);
  snapTimer = setTimeout(() => {
    if (!syncing) syncScroll();
  }, 80);
}

onMounted(() => {
  measure();
  window.addEventListener("resize", measure);
  nextTick(syncScroll);
});
onBeforeUnmount(() => {
  window.removeEventListener("resize", measure);
  clearTimeout(snapTimer);
});
</script>
