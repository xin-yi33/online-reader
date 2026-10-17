<template>
  <div>
    <p v-if="!canSpeak" class="error">当前浏览器不支持朗读</p>
    <Status v-if="loading || error" :loading="loading" :error="error" @retry="load" />
    <template v-else>
      <div v-if="!items.length" class="panel">收藏和阅读记录里还没有书。</div>
      <div v-else class="panel list">
        <button v-for="book in items" :key="book.id" class="list-row" type="button" :disabled="!canSpeak" @click="open(book)">
          <img class="thumb" :src="book.cover_url" alt="" />
          <div>
            <strong>{{ book.title }}</strong>
            <div class="reason">{{ book.author }}</div>
          </div>
          <span>听这本书</span>
        </button>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import Status from "../components/Status.vue";
import { api } from "../api";

const route = useRoute();
const router = useRouter();
const items = ref([]);
const loading = ref(true);
const error = ref("");
const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

async function loadAll(path) {
  const found = [];
  let page = 1;
  let count = 1;
  while (page <= count) {
    const data = await api(`${path}?page=${page}`);
    found.push(...data.items);
    count = data.pagination.page_count;
    page += 1;
    if (!data.items.length) break;
  }
  return found;
}

function open(book) {
  sessionStorage.setItem("read-back", route.fullPath);
  router.push(`/read/${book.id}?listen=1`);
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [shelf, history] = await Promise.all([loadAll("/shelf"), loadAll("/history")]);
    const map = new Map();
    for (const book of [...shelf, ...history]) map.set(book.id, book);
    items.value = [...map.values()];
  } catch (err) {
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>
