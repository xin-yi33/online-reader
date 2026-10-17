<template>
  <form class="panel fields" @submit.prevent="save">
    <label for="font">默认字体</label>
    <select id="font" v-model="form.font_family">
      <option v-for="font in fonts" :key="font.code" :value="font.code">{{ font.name }}</option>
    </select>
    <label for="size">字号</label>
    <select id="size" v-model.number="form.font_size_px">
      <option v-for="size in sizes" :key="size" :value="size">{{ size }}</option>
    </select>
    <label for="height">行距</label>
    <select id="height" v-model.number="form.line_height">
      <option v-for="item in heights" :key="item" :value="item">{{ item }}</option>
    </select>
    <label for="bright">亮度 {{ form.brightness }}</label>
    <input id="bright" v-model.number="form.brightness" type="range" min="20" max="100" />
    <label for="width">正文宽度</label>
    <select id="width" v-model.number="form.content_width_px">
      <option :value="640">640</option>
      <option :value="800">800</option>
      <option :value="960">960</option>
    </select>
    <label for="mode">翻页方式</label>
    <select id="mode" v-model="form.page_mode">
      <option value="scroll">滚动</option>
      <option value="chapter">按章</option>
    </select>
    <p class="error">{{ error }}</p>
    <div class="row">
      <button class="primary" type="submit">保存设置</button>
      <router-link class="ghost" to="/settings/themes">主题馆</router-link>
      <button class="ghost" type="button" @click="source">下载源码包</button>
      <button class="ghost" type="button" @click="logout">退出登录</button>
    </div>
  </form>
</template>

<script setup>
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { api, downloadFile, refreshSession } from "../api";

const router = useRouter();
const fonts = ref([]);
const sizes = [14, 16, 18, 20, 22, 24, 28];
const heights = [1.5, 1.8, 2.0, 2.2];
const error = ref("");
const form = reactive({
  font_family: "noto-serif-sc",
  font_size_px: 18,
  line_height: 1.8,
  brightness: 100,
  content_width_px: 800,
  page_mode: "scroll",
  theme_id: 1,
});

async function save() {
  error.value = "";
  try {
    await api("/me/settings", { method: "PUT", body: { ...form } });
  } catch (err) {
    error.value = err.message;
  }
}

async function source() {
  error.value = "";
  try {
    await downloadFile("/system/source", "online-reader-source.zip");
  } catch (err) {
    error.value = err.message;
  }
}

async function logout() {
  await api("/auth/logout", { method: "POST", body: {} });
  await refreshSession().catch(() => {});
  router.push("/login");
}

onMounted(async () => {
  const [settings, fontData] = await Promise.all([api("/me/settings"), api("/meta/fonts")]);
  fonts.value = fontData.items;
  Object.assign(form, {
    font_family: settings.font_family,
    font_size_px: settings.font_size_px,
    line_height: settings.line_height,
    brightness: settings.brightness,
    content_width_px: settings.content_width_px,
    page_mode: settings.page_mode,
    theme_id: settings.theme_id,
  });
});
</script>
