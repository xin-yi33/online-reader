<template>
  <div>
    <Status v-if="loading || loadError" :loading="loading" :error="loadError" @retry="load(page)" />
    <template v-else>
      <p class="error">{{ error }}</p>
      <div v-if="!items.length" class="panel">还没有上传书籍。</div>
      <div v-else class="panel list">
        <div v-for="book in items" :key="book.id" class="list-row">
          <img class="thumb" :src="book.cover_url" alt="" />
          <div>
            <strong>{{ book.title }}</strong>
            <div class="reason">{{ book.author }} · {{ book.visibility === "private" ? "私有" : "公开" }}</div>
          </div>
          <div class="row">
            <router-link class="ghost" :to="`/read/${book.id}`" @click="remember">继续阅读</router-link>
            <button class="ghost" type="button" @click="save(book)">复制到下载</button>
            <button class="ghost" type="button" @click="remove(book)">删除</button>
          </div>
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
import { useRoute } from "vue-router";
import Status from "../components/Status.vue";
import { api, downloadFile } from "../api";

const route = useRoute();
const items = ref([]);
const page = ref(1);
const pageCount = ref(0);
const error = ref("");
const loadError = ref("");
const loading = ref(true);

function remember() {
  sessionStorage.setItem("read-back", route.fullPath);
}

async function load(nextPage = 1) {
  loading.value = true;
  loadError.value = "";
  try {
    const data = await api(`/books/mine?page=${nextPage}`);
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

async function remove(book) {
  if (!window.confirm(`确定删除《${book.title}》？`)) return;
  error.value = "";
  try {
    await api(`/books/${book.id}`, { method: "DELETE" });
    await load(page.value);
  } catch (err) {
    error.value = err.message;
  }
}

onMounted(() => load(1));
</script>
