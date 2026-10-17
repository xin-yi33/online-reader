<template>
  <div>
    <WindowGrid :items="items" :page="page" :page-count="pageCount" :total="total" @page="load">
      <template #empty>还没有主题。</template>
      <template #default="{ item }">
        <button class="theme-card" type="button" :style="{ background: item.background, color: item.text_color }" @click="useTheme(item)">
          <div class="theme-sheet">
            <strong>{{ item.name }}</strong>
            <div class="sample">{{ item.preview_text }}</div>
          </div>
          <small v-if="item.applied">正在使用</small>
          <small v-else-if="item.unlocked">点击使用</small>
          <small v-else>{{ item.price_coins }} 书币</small>
          <span v-if="item.kind === 'custom'" class="ghost" @click.stop="remove(item)">删除</span>
        </button>
      </template>
    </WindowGrid>
    <form class="panel fields" style="margin-top: 16px" @submit.prevent="create">
      <h2>自定义主题</h2>
      <label for="name">名称</label>
      <input id="name" v-model="name" type="text" maxlength="10" />
      <label for="background">背景色</label>
      <input id="background" v-model="background" type="color" />
      <label for="ink">字色</label>
      <input id="ink" v-model="textColor" type="color" />
      <label for="font">字体</label>
      <select id="font" v-model="font">
        <option v-for="item in fonts" :key="item.code" :value="item.code">{{ item.name }}</option>
      </select>
      <p class="error">{{ error }}</p>
      <button class="primary" type="submit">保存自定义主题</button>
    </form>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import WindowGrid from "../components/WindowGrid.vue";
import { api, session } from "../api";

const items = ref([]);
const page = ref(1);
const pageCount = ref(0);
const total = ref(0);
const fonts = ref([]);
const name = ref("");
const background = ref("#f7f3e8");
const textColor = ref("#2b2b2b");
const font = ref("noto-serif-sc");
const error = ref("");

async function load(nextPage = 1) {
  page.value = nextPage;
  const data = await api(`/themes?page=${page.value}`);
  items.value = data.items;
  pageCount.value = data.pagination.page_count;
  total.value = data.pagination.total;
}

async function useTheme(item) {
  error.value = "";
  try {
    if (item.unlocked) await api(`/themes/${item.id}/apply`, { method: "POST", body: {} });
    else {
      const data = await api(`/themes/${item.id}/unlock`, { method: "POST", body: {} });
      if (session.user) session.user.coin_balance = data.coin_balance;
    }
    await load(page.value);
  } catch (err) {
    error.value = err.message;
  }
}

async function remove(item) {
  error.value = "";
  try {
    await api(`/themes/${item.id}`, { method: "DELETE" });
    await load(page.value);
  } catch (err) {
    error.value = err.message;
  }
}

async function create() {
  error.value = "";
  try {
    await api("/themes", {
      method: "POST",
      body: {
        name: name.value,
        background: background.value,
        text_color: textColor.value,
        font_family: font.value,
      },
    });
    name.value = "";
    await load(page.value);
  } catch (err) {
    error.value = err.message;
  }
}

onMounted(async () => {
  const fontData = await api("/meta/fonts");
  fonts.value = fontData.items;
  await load(1);
});
</script>
