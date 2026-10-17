<template>
  <Status v-if="loading || error" :loading="loading" :error="error" @retry="load(page)" />
  <WindowGrid v-else :items="items" :page="page" :page-count="pageCount" :total="total" @page="load">
    <template #empty>暂时没有可推荐的书。</template>
    <template #default="{ item }">
      <BookCard :book="item" />
    </template>
  </WindowGrid>
</template>

<script setup>
import { onMounted, ref } from "vue";
import BookCard from "../components/BookCard.vue";
import Status from "../components/Status.vue";
import WindowGrid from "../components/WindowGrid.vue";
import { api } from "../api";

const items = ref([]);
const page = ref(1);
const pageCount = ref(0);
const total = ref(0);
const loading = ref(true);
const error = ref("");

async function load(nextPage = 1) {
  loading.value = true;
  error.value = "";
  try {
    const data = await api(`/books/recommend?page=${nextPage}`);
    page.value = nextPage;
    items.value = data.items;
    pageCount.value = data.pagination.page_count;
    total.value = data.pagination.total;
  } catch (err) {
    error.value = err.message;
  } finally {
    loading.value = false;
  }
}

onMounted(() => load(1));
</script>
