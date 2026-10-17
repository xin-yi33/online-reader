<template>
  <div>
    <Status v-if="loading || error" :loading="loading" :error="error" @retry="load(page)" />
    <template v-else>
      <div v-if="!items.length" class="panel">还没有阅读记录。</div>
      <div v-else class="panel list">
        <router-link v-for="book in items" :key="book.id" class="list-row" :to="`/read/${book.id}`" @click="remember">
          <img class="thumb" :src="book.cover_url" alt="" />
          <div>
            <strong>{{ book.title }}</strong>
            <div class="reason">{{ book.author }} · {{ formatTime(book.last_read_at) }}</div>
          </div>
          <span>{{ Math.round((book.progress_ratio || 0) * 100) }}%</span>
        </router-link>
      </div>
      <div v-if="pageCount > 1" class="pager">
        <button class="ghost" type="button" :disabled="page <= 1" @click="load(page - 1)">上一页</button>
        <span>{{ page }}/{{ pageCount }}</span>
        <button class="ghost" type="button" :disabled="page >= pageCount" @click="load(page + 1)">下一页</button>
      </div>
    </template>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import Status from "../components/Status.vue";
import { api, formatTime } from "../api";

const route = useRoute();
const items = ref([]);
const page = ref(1);
const pageCount = ref(0);
const loading = ref(true);
const error = ref("");

function remember() {
  sessionStorage.setItem("read-back", route.fullPath);
}

async function load(nextPage = 1) {
  loading.value = true;
  error.value = "";
  try {
    const data = await api(`/history?page=${nextPage}`);
    page.value = nextPage;
    items.value = data.items;
    pageCount.value = data.pagination.page_count;
  } catch (err) {
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}

onMounted(() => load(1));
</script>
