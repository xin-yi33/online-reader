<template>
  <div class="shell">
    <nav class="side">
      <div class="brand-block">
        <span class="seal">阅</span>
        <div>
          <strong>在线阅读</strong>
          <em>公版书库</em>
        </div>
      </div>
      <router-link to="/console">我的书籍</router-link>
      <router-link to="/console/recommend">推荐书籍</router-link>
      <router-link to="/console/uploads">我上传的</router-link>
      <router-link to="/console/history">阅读记录</router-link>
      <router-link to="/console/upload">上传书籍</router-link>
      <router-link to="/console/downloads">下载书籍</router-link>
      <router-link to="/listen">听书</router-link>
    </nav>
    <section class="workspace">
      <header class="topbar">
        <form class="search" @submit.prevent="runSearch(1)">
          <input v-model="query" type="text" placeholder="查找书籍" aria-label="查找书籍" maxlength="50" />
          <button class="primary" type="submit">查找</button>
        </form>
        <button class="account-button" type="button" @click="menuOpen = !menuOpen">
          <img :src="session.user?.avatar_url" alt="" />
          <span>{{ session.user?.username }}</span>
        </button>
        <div v-if="menuOpen" class="menu">
          <button type="button" @click="go('/account')">账户</button>
          <div class="rank">{{ session.user?.reading_label }}</div>
          <button type="button" @click="go('/settings')">设置</button>
        </div>
      </header>
      <main class="main">
        <div v-if="pageTitle" class="mast">
          <h1>{{ pageTitle }}</h1>
        </div>
        <WindowGrid v-if="searching" :items="results" :page="page" :page-count="pageCount" :total="total" @page="runSearch">
          <template #empty>{{ message }}</template>
          <template #default="{ item }">
            <BookCard :book="item" />
          </template>
        </WindowGrid>
        <router-view v-else />
      </main>
    </section>
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import BookCard from "../components/BookCard.vue";
import WindowGrid from "../components/WindowGrid.vue";
import { api, session } from "../api";

const route = useRoute();
const router = useRouter();
const menuOpen = ref(false);
const titles = {
  "/console": "我的书籍",
  "/console/recommend": "推荐书籍",
  "/console/uploads": "我上传的",
  "/console/history": "阅读记录",
  "/console/upload": "上传书籍",
  "/console/downloads": "下载书籍",
  "/listen": "听书",
  "/account": "账户",
  "/settings": "设置",
  "/settings/themes": "主题",
};
const pageTitle = computed(() => (searching.value ? "查找" : titles[route.path] || ""));
const query = ref("");
const searching = ref(false);
const results = ref([]);
const message = ref("");
const page = ref(1);
const pageCount = ref(0);
const total = ref(0);

watch(() => route.fullPath, () => {
  searching.value = false;
  menuOpen.value = false;
});

function go(path) {
  menuOpen.value = false;
  router.push(path);
}

async function runSearch(nextPage) {
  const text = query.value.trim();
  if (!text) {
    searching.value = false;
    message.value = "";
    results.value = [];
    total.value = 0;
    return;
  }
  searching.value = true;
  page.value = nextPage || 1;
  try {
    const data = await api(`/books/search?q=${encodeURIComponent(text)}&page=${page.value}`);
    results.value = data.items;
    message.value = data.message || "";
    pageCount.value = data.pagination.page_count;
    total.value = data.pagination.total;
  } catch (err) {
    results.value = [];
    message.value = err.message;
    pageCount.value = 0;
    total.value = 0;
  }
}
</script>
