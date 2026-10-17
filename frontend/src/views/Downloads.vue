<template>
  <div>
    <Status v-if="loading || loadError" :loading="loading" :error="loadError" @retry="load(page)" />
    <template v-else>
      <p class="error">{{ error }}</p>
      <div v-if="!items.length" class="panel">没有可下载的书。</div>
      <div v-else class="panel">
        <div v-for="book in items" :key="book.id" class="download-row">
          <img class="thumb" :src="book.cover_url" alt="" />
          <div>
            <strong>{{ book.title }}</strong>
            <div class="reason">{{ book.author }} · {{ book.format }} · {{ sizeText(book.file_size) }}</div>
          </div>
          <button class="primary" type="button" @click="save(book)">下载</button>
        </div>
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
import Status from "../components/Status.vue";
import { api, downloadFile } from "../api";

const items = ref([]);
const page = ref(1);
const pageCount = ref(0);
const error = ref("");
const loadError = ref("");
const loading = ref(true);

function sizeText(value) {
  const size = Number(value) || 0;
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

async function load(nextPage = 1) {
  loading.value = true;
  loadError.value = "";
  try {
    const data = await api(`/downloads?page=${nextPage}`);
    page.value = nextPage;
    items.value = data.items;
    pageCount.value = data.pagination.page_count;
  } catch (err) {
    loadError.value = err.message;
  } finally {
    loading.value = false;
  }
}

async function save(book) {
  error.value = "";
  try {
    await downloadFile(`/books/${book.id}/download`, `${book.title}.${book.format}`);
  } catch (err) {
    error.value = err.message;
  }
}

onMounted(() => load(1));
</script>
