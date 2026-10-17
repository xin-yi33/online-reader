<template>
  <form class="panel fields" @submit.prevent="submit">
    <label for="file">书籍文件</label>
    <input id="file" type="file" accept=".txt,.epub,text/plain,application/epub+zip" required @change="onFile" />
    <label for="title">书名</label>
    <input id="title" v-model="title" type="text" maxlength="80" placeholder="不填则使用文件名" />
    <label for="author">作者</label>
    <input id="author" v-model="author" type="text" maxlength="40" placeholder="不填则记为佚名" />
    <label for="tags">标签</label>
    <textarea id="tags" v-model="tags" rows="3" placeholder="用逗号或换行分开，最多 8 个"></textarea>
    <label for="visibility">可见范围</label>
    <select id="visibility" v-model="visibility">
      <option value="public">公开</option>
      <option value="private">私有</option>
    </select>
    <label for="cover">封面</label>
    <input id="cover" type="file" accept="image/png,image/jpeg,image/webp" @change="onCover" />
    <label class="check">
      <input v-model="rights" type="checkbox" />
      <span>我确认拥有该文件的合法使用权</span>
    </label>
    <p class="error">{{ error }}</p>
    <button class="primary" type="submit" :disabled="busy">上传</button>
  </form>
</template>

<script setup>
import { ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../api";

const router = useRouter();
const file = ref(null);
const cover = ref(null);
const title = ref("");
const author = ref("");
const tags = ref("");
const visibility = ref("public");
const rights = ref(false);
const error = ref("");
const busy = ref(false);

function onFile(event) { file.value = event.target.files[0] || null; }
function onCover(event) { cover.value = event.target.files[0] || null; }

async function submit() {
  error.value = "";
  if (!rights.value) {
    error.value = "请确认拥有该文件的合法使用权";
    return;
  }
  if (!file.value) {
    error.value = "仅支持 txt 和 epub";
    return;
  }
  const form = new FormData();
  form.append("file", file.value);
  form.append("title", title.value);
  form.append("author", author.value);
  form.append("tags", tags.value);
  form.append("visibility", visibility.value);
  form.append("rights_confirmed", "true");
  if (cover.value) form.append("cover", cover.value);
  busy.value = true;
  try {
    const data = await api("/books", { method: "POST", form });
    router.push(`/read/${data.book.id}`);
  } catch (err) {
    error.value = err.message;
  } finally {
    busy.value = false;
  }
}
</script>
