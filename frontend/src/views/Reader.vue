<template>
  <div v-if="missing" class="auth-page"><div class="card"><p>找不到这本书</p><router-link class="ghost" to="/console">回到书架</router-link></div></div>
  <div v-else-if="loadError" class="auth-page">
    <div class="card"><p class="error">{{ loadError }}</p><button class="primary wide" type="button" @click="boot">重试</button></div>
  </div>
  <div v-else-if="loading" class="auth-page"><div class="card"><p>正在打开书籍…</p></div></div>
  <div v-else class="reader" :class="{ 'chapter-mode': settings.page_mode === 'chapter' }" :style="paperStyle">
    <header class="reader-bar">
      <button class="ghost" type="button" @click="back">返回</button>
      <strong>{{ book?.title }}</strong>
      <button class="ghost" type="button" @click="toggle('toc')">目录</button>
      <button class="ghost" type="button" @click="toggleFavorite">{{ book?.favorited ? "已收藏" : "收藏" }}</button>
      <button class="ghost" type="button" @click="addBookmark">书签</button>
      <button class="ghost" type="button" :disabled="!canSpeak" @click="toggle('listen')">听书</button>
      <button class="ghost" type="button" @click="toggle('notes')">笔记</button>
      <button class="ghost" type="button" @click="toggle('settings')">设置</button>
      <span>{{ progressText }}</span>
      <span v-if="fontMissing" class="font-missing">该字体文件未安装</span>
      <span v-if="!canSpeak" class="font-missing">当前浏览器不支持朗读</span>
    </header>
    <div class="reader-stage">
      <div class="veil" :style="{ opacity: veilOpacity }"></div>
      <div ref="scrollEl" class="reader-scroll" @scroll="onScroll" @wheel="onChapterWheel">
        <article class="reader-body" :style="textStyle">
          <h2>{{ chapter?.title }}</h2>
          <div ref="textEl" @mouseup="captureSelection">
            <p v-for="(para, index) in paragraphs" :key="index" class="para">
              <span v-for="(seg, markIndex) in para.segments" :key="markIndex" :data-start="seg.start" :class="{ mark: seg.mark }">{{ seg.text }}</span>
            </p>
          </div>
        </article>
      </div>
      <div v-if="layer" class="layer" @click.stop>
        <div class="row">
          <strong>{{ layerTitle }}</strong>
          <button class="ghost" type="button" @click="closeLayer">关闭</button>
        </div>
        <div v-if="layer === 'toc'" class="list">
          <button v-for="item in chapters" :key="item.id" class="ghost" type="button" @click="openChapter(item.id, 0)">
            {{ item.title }}
          </button>
        </div>
        <div v-else-if="layer === 'listen'">
          <div class="row">
            <button class="ghost" type="button" @click="pauseSpeech">暂停</button>
            <button class="ghost" type="button" @click="resumeSpeech">继续</button>
            <button class="ghost" type="button" @click="stepSentence(-1)">上一句</button>
            <button class="ghost" type="button" @click="stepSentence(1)">下一句</button>
          </div>
          <label>语速
            <select v-model.number="rate" @change="restartSentence">
              <option v-for="item in rates" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
        </div>
        <div v-else-if="layer === 'bookmarks'" class="list">
          <div v-for="item in bookmarks" :key="item.id" class="list-row">
            <button class="ghost" type="button" @click="openChapter(item.chapter_id, item.offset)">
              第 {{ chapterIndex(item.chapter_id) }} 章 · 位置 {{ item.offset }}
            </button>
            <button class="ghost" type="button" @click="removeBookmark(item)">删除</button>
          </div>
        </div>
        <div v-else-if="layer === 'settings'" class="list">
          <label>色调
            <select :value="toneValue" @change="onTone">
              <option value="1">浅色</option>
              <option value="2">深色</option>
              <option value="3">木质黄</option>
              <option v-if="settings.theme_id > 3" :value="String(settings.theme_id)">{{ settings.theme?.name }}</option>
              <option value="more">更多</option>
            </select>
          </label>
          <label>字体
            <select :value="settings.font_family" @change="onFont">
              <option v-for="font in fonts" :key="font.code" :value="font.code">{{ font.name }}</option>
            </select>
          </label>
          <label>字号
            <select :value="settings.font_size_px" @change="onSize">
              <option v-for="size in sizes" :key="size" :value="size">{{ size }}</option>
            </select>
          </label>
          <label>亮度
            <input :value="brightness" type="range" min="20" max="100" @input="onBrightInput" @change="onBrightCommit" />
          </label>
          <label>进度
            <input :value="progressSlider" type="range" min="0" max="1000" @input="onProgressInput" @change="onProgressCommit" />
          </label>
          <span>{{ progressText }}</span>
        </div>
        <div v-else class="list">
          <p v-if="selection">已选中 {{ selection.end - selection.start }} 个字</p>
          <textarea v-model="note" rows="3" maxlength="200" placeholder="笔记，最多 200 字"></textarea>
          <button class="primary" type="button" @click="addHighlight">划线</button>
          <div v-for="item in highlights" :key="item.id" class="list-row">
            <span>{{ snippet(item) }}</span>
            <span>{{ item.note }}</span>
            <button class="ghost" type="button" @click="removeHighlight(item)">删除</button>
          </div>
          <label>打赏书币
            <input v-model.number="tipCoins" type="number" min="10" max="1000" step="10" />
          </label>
          <button class="ghost" type="button" @click="sendTip">打赏</button>
          <p v-if="book">热度 {{ book.heat }}</p>
        </div>
        <p class="error">{{ error }}</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, session } from "../api";

const route = useRoute();
const router = useRouter();
const bookId = computed(() => route.params.bookId);
const book = ref(null);
const chapters = ref([]);
const chapter = ref(null);
const highlights = ref([]);
const bookmarks = ref([]);
const fonts = ref([]);
const settings = ref({
  font_family: "noto-serif-sc",
  font_size_px: 18,
  line_height: 1.8,
  brightness: 100,
  content_width_px: 800,
  page_mode: "scroll",
  theme_id: 1,
  theme: { background: "#F7F3E8", text_color: "#2B2B2B", name: "浅色" },
});
const brightness = ref(100);
const progressSlider = ref(0);
const layer = ref("");
const error = ref("");
const missing = ref(false);
const loading = ref(true);
const loadError = ref("");
const note = ref("");
const tipCoins = ref(10);
const selection = ref(null);
const scrollEl = ref(null);
const textEl = ref(null);
const rate = ref(1);
const rates = [0.75, 1, 1.25, 1.5, 2];
const sizes = [14, 16, 18, 20, 22, 24, 28];
const sentenceIndex = ref(0);
const listening = ref(false);
const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
let voice = null;
let lastActivity = Date.now();
let scrollTimer = 0;
let heartTimer = 0;
let progressPreview = null;
const chapterWheel = ref(0);

const fallback = '"LXGW WenKai","Microsoft YaHei","PingFang SC","SimSun",serif';
const fontStacks = {
  "noto-serif-sc": `"Noto Serif SC","Source Han Serif SC",${fallback}`,
  "noto-sans-sc": `"Noto Sans SC","Source Han Sans SC",${fallback}`,
  "lxgw-wenkai": `"LXGW WenKai","Noto Serif SC",${fallback}`,
  "lxgw-wenkai-screen": `"LXGW WenKai Screen","Noto Serif SC",${fallback}`,
  "zhuque-fangsong": `"Zhuque Fangsong","Noto Serif SC",${fallback}`,
  "lxgw-neo-zhisong": `"LXGW Neo ZhiSong","Noto Serif SC",${fallback}`,
};

const fontMissing = computed(() => {
  const row = fonts.value.find((item) => item.code === settings.value.font_family);
  return row ? !row.installed : false;
});
const toneValue = computed(() => String(settings.value.theme_id || 1));
const veilOpacity = computed(() => ((100 - brightness.value) / 100) * 0.65);
const paperStyle = computed(() => ({
  "--paper": settings.value.theme?.background || "#F7F3E8",
  "--ink": settings.value.theme?.text_color || "#2B2B2B",
  "--accent": settings.value.theme?.text_color || "#2B2B2B",
}));
const textStyle = computed(() => ({
  maxWidth: `${settings.value.content_width_px}px`,
  fontSize: `${settings.value.font_size_px}px`,
  lineHeight: String(settings.value.line_height),
  fontFamily: fontMissing.value ? fontStacks["noto-serif-sc"] : (fontStacks[settings.value.font_family] || fontStacks["noto-serif-sc"]),
}));
function cutChapter(content, start, end, marks) {
  const points = [start, end];
  for (const mark of marks) {
    const left = Math.max(start, mark.start_offset);
    const right = Math.min(end, mark.end_offset);
    if (left < right) points.push(left, right);
  }
  const sorted = [...new Set(points)].sort((a, b) => a - b);
  const rows = [];
  for (let index = 0; index < sorted.length - 1; index += 1) {
    const from = sorted[index];
    const to = sorted[index + 1];
    rows.push({
      start: from,
      text: content.slice(from, to),
      mark: marks.some((item) => item.start_offset <= from && item.end_offset >= to),
    });
  }
  return rows;
}
const paragraphs = computed(() => {
  const content = chapter.value?.content || "";
  const marks = highlights.value.filter((item) => item.chapter_id === chapter.value?.id);
  const rows = [];
  let index = 0;
  while (index <= content.length) {
    const next = content.indexOf("\n", index);
    const end = next === -1 ? content.length : next;
    if (content.slice(index, end).trim()) {
      rows.push({ segments: cutChapter(content, index, end, marks) });
    }
    if (next === -1) break;
    index = next + 1;
  }
  return rows.length ? rows : [{ segments: [{ start: 0, text: content, mark: false }] }];
});
const sentences = computed(() => {
  const text = chapter.value?.content || "";
  const rows = [];
  let buffer = "";
  for (const char of text) {
    buffer += char;
    if ("。？！\n".includes(char)) {
      if (buffer.trim()) rows.push(buffer);
      buffer = "";
    }
  }
  if (buffer.trim()) rows.push(buffer);
  return rows.length ? rows : (text ? [text] : []);
});
const progressText = computed(() => `${(progressSlider.value / 10).toFixed(1)}%`);
const layerTitle = computed(() => ({ toc: "目录", listen: "听书", bookmarks: "书签", notes: "笔记", settings: "设置" }[layer.value] || ""));

function bump() { lastActivity = Date.now(); }
function chapterIndex(id) {
  return chapters.value.find((item) => item.id === id)?.index || "";
}
function snippet(item) {
  if (!chapter.value || item.chapter_id !== chapter.value.id) return "其他章节";
  return chapter.value.content.slice(item.start_offset, item.end_offset).slice(0, 24);
}
function ratioFrom(chapterId, offset) {
  let prior = 0;
  for (const item of chapters.value) {
    if (item.id === chapterId) break;
    prior += item.word_count;
  }
  const total = book.value?.word_count || 1;
  return (prior + offset) / total;
}
function placeScroll(offset) {
  const el = scrollEl.value;
  const length = chapter.value?.content?.length || 0;
  if (!el || !length) return;
  const max = el.scrollHeight - el.clientHeight;
  el.scrollTop = max > 0 ? (offset / length) * max : 0;
}
function currentOffset() {
  const el = scrollEl.value;
  const length = chapter.value?.content?.length || 0;
  if (!el || !length) return 0;
  const max = el.scrollHeight - el.clientHeight;
  if (max <= 0) return 0;
  return Math.max(0, Math.min(length, Math.round((el.scrollTop / max) * length)));
}
async function saveProgress(offset = currentOffset()) {
  if (!chapter.value) return;
  const data = await api(`/progress/${bookId.value}`, {
    method: "PUT",
    body: { chapter_id: chapter.value.id, offset },
  });
  progressSlider.value = Math.round(data.progress_ratio * 1000);
}
function onChapterWheel(event) {
  if (settings.value.page_mode !== "chapter" || !chapter.value) return;
  const el = scrollEl.value;
  if (!el) return;
  const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 4;
  const atTop = el.scrollTop <= 4;
  if (event.deltaY > 0 && atBottom && chapter.value.next_chapter_id) {
    chapterWheel.value += event.deltaY;
    if (chapterWheel.value > 90) {
      chapterWheel.value = 0;
      event.preventDefault();
      openChapter(chapter.value.next_chapter_id, 0, listening.value);
    }
  } else if (event.deltaY < 0 && atTop && chapter.value.prev_chapter_id) {
    chapterWheel.value += event.deltaY;
    if (chapterWheel.value < -90) {
      chapterWheel.value = 0;
      event.preventDefault();
      openChapter(chapter.value.prev_chapter_id, 0, listening.value);
    }
  } else {
    chapterWheel.value = 0;
  }
}
function onScroll() {
  bump();
  progressSlider.value = Math.round(ratioFrom(chapter.value?.id, currentOffset()) * 1000);
  window.clearTimeout(scrollTimer);
  scrollTimer = window.setTimeout(() => { saveProgress().catch(() => {}); }, 800);
}
async function openChapter(id, offset = 0, speak = listening.value) {
  error.value = "";
  const data = await api(`/books/${bookId.value}/chapters/${id}`);
  chapter.value = data;
  selection.value = null;
  layer.value = layer.value === "toc" ? "" : layer.value;
  progressSlider.value = Math.round(ratioFrom(id, offset) * 1000);
  await loadMarks();
  await nextTick();
  placeScroll(offset);
  await saveProgress(offset);
  if (speak && canSpeak) startSpeech(0);
}
async function loadMarks() {
  const [markData, bookmarkData] = await Promise.all([
    api(`/books/${bookId.value}/highlights`),
    api(`/books/${bookId.value}/bookmarks`),
  ]);
  highlights.value = markData.items;
  bookmarks.value = bookmarkData.items;
}
async function writeSettings(patch) {
  const body = {
    font_family: settings.value.font_family,
    font_size_px: settings.value.font_size_px,
    line_height: settings.value.line_height,
    brightness: brightness.value,
    content_width_px: settings.value.content_width_px,
    page_mode: settings.value.page_mode,
    theme_id: settings.value.theme_id,
    ...patch,
  };
  settings.value = await api("/me/settings", { method: "PUT", body });
  brightness.value = settings.value.brightness;
}
function back() {
  const stored = sessionStorage.getItem("read-back");
  router.push(stored && stored.startsWith("/") ? stored : "/console");
}
function toggle(name) {
  error.value = "";
  if (name === "listen" && !canSpeak) return;
  layer.value = layer.value === name ? "" : name;
  if (name === "listen" && layer.value === "listen") startSpeech(sentenceIndex.value);
  if (name === "listen" && layer.value !== "listen") stopSpeech();
}
function closeLayer() {
  if (layer.value === "listen") stopSpeech();
  layer.value = "";
}
async function onTone(event) {
  const value = event.target.value;
  if (value === "more") {
    router.push("/settings/themes");
    return;
  }
  await api(`/themes/${value}/apply`, { method: "POST", body: {} });
  settings.value = await api("/me/settings");
}
async function onFont(event) {
  await writeSettings({ font_family: event.target.value });
}
async function onSize(event) {
  await writeSettings({ font_size_px: Number(event.target.value) });
}
function onBrightInput(event) { brightness.value = Number(event.target.value); }
async function onBrightCommit() { await writeSettings({ brightness: brightness.value }); }
function onProgressInput(event) {
  progressPreview = Number(event.target.value);
  progressSlider.value = progressPreview;
}
async function onProgressCommit() {
  const ratio = (progressPreview ?? progressSlider.value) / 1000;
  const target = Math.round(ratio * (book.value?.word_count || 0));
  let prior = 0;
  for (const item of chapters.value) {
    if (prior + item.word_count >= target || item === chapters.value[chapters.value.length - 1]) {
      await openChapter(item.id, Math.max(0, Math.min(item.word_count, target - prior)), false);
      break;
    }
    prior += item.word_count;
  }
  progressPreview = null;
}
async function toggleFavorite() {
  if (!book.value) return;
  if (book.value.favorited) await api(`/shelf/${book.value.id}`, { method: "DELETE" });
  else await api(`/shelf/${book.value.id}`, { method: "POST", body: {} });
  book.value.favorited = !book.value.favorited;
}
async function addBookmark() {
  error.value = "";
  try {
    await api(`/books/${bookId.value}/bookmarks`, {
      method: "POST",
      body: { chapter_id: chapter.value.id, offset: currentOffset() },
    });
    await loadMarks();
    layer.value = "bookmarks";
  } catch (err) {
    error.value = err.message;
  }
}
async function removeBookmark(item) {
  await api(`/bookmarks/${item.id}`, { method: "DELETE" });
  await loadMarks();
}
function captureSelection() {
  const root = textEl.value;
  const selected = window.getSelection();
  if (!root || !selected || !selected.rangeCount || selected.isCollapsed) return;
  const range = selected.getRangeAt(0);
  if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return;
  function offsetAt(node, nodeOffset) {
    const host = node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
    const span = host?.closest?.("[data-start]");
    if (!span) return 0;
    const base = Number(span.dataset.start) || 0;
    let extra = 0;
    const walker = document.createTreeWalker(span, NodeFilter.SHOW_TEXT);
    let current = walker.nextNode();
    while (current && current !== node) {
      extra += current.textContent.length;
      current = walker.nextNode();
    }
    return base + extra + nodeOffset;
  }
  const start = offsetAt(range.startContainer, range.startOffset);
  const end = offsetAt(range.endContainer, range.endOffset);
  if (start < end) selection.value = { start, end };
}
async function addHighlight() {
  error.value = "";
  if (!selection.value) {
    error.value = "划线位置不正确";
    return;
  }
  try {
    await api(`/books/${bookId.value}/highlights`, {
      method: "POST",
      body: {
        chapter_id: chapter.value.id,
        start_offset: selection.value.start,
        end_offset: selection.value.end,
        note: note.value,
      },
    });
    note.value = "";
    selection.value = null;
    await loadMarks();
  } catch (err) {
    error.value = err.message;
  }
}
async function removeHighlight(item) {
  await api(`/highlights/${item.id}`, { method: "DELETE" });
  await loadMarks();
}
async function sendTip() {
  error.value = "";
  try {
    const data = await api(`/books/${bookId.value}/tip`, { method: "POST", body: { coins: tipCoins.value } });
    if (book.value) book.value.heat = data.heat;
    if (session.user) session.user.coin_balance = data.coin_balance;
  } catch (err) {
    error.value = err.message;
  }
}
function pickVoice() {
  const list = window.speechSynthesis.getVoices();
  voice = list.find((item) => (item.lang || "").toLowerCase().startsWith("zh")) || null;
}
function startSpeech(index) {
  if (!canSpeak || !sentences.value.length) return;
  listening.value = true;
  sentenceIndex.value = Math.max(0, Math.min(index, sentences.value.length - 1));
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(sentences.value[sentenceIndex.value]);
  utter.rate = rate.value;
  utter.lang = "zh-CN";
  if (voice) utter.voice = voice;
  utter.onend = () => {
    if (!listening.value) return;
    if (sentenceIndex.value + 1 < sentences.value.length) startSpeech(sentenceIndex.value + 1);
  };
  window.speechSynthesis.speak(utter);
}
function pauseSpeech() { if (canSpeak) window.speechSynthesis.pause(); }
function resumeSpeech() { if (canSpeak) window.speechSynthesis.resume(); }
function stepSentence(delta) { startSpeech(sentenceIndex.value + delta); }
function restartSentence() { if (listening.value) startSpeech(sentenceIndex.value); }
function stopSpeech() {
  listening.value = false;
  if (canSpeak) window.speechSynthesis.cancel();
}
function typing(event) {
  const tag = event.target?.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || event.target?.isContentEditable;
}
function onKey(event) {
  bump();
  if (typing(event)) return;
  if (event.key === "Escape") closeLayer();
  if (event.altKey && event.key === "ArrowLeft") {
    event.preventDefault();
    const prev = chapter.value?.prev_chapter_id;
    if (prev) openChapter(prev, 0, false);
  }
  if (event.altKey && event.key === "ArrowRight") {
    event.preventDefault();
    const next = chapter.value?.next_chapter_id;
    if (next) openChapter(next, 0, false);
  }
  if (event.ctrlKey && event.key.toLowerCase() === "d") {
    event.preventDefault();
    toggleFavorite();
  }
  if (event.ctrlKey && event.key.toLowerCase() === "b") {
    event.preventDefault();
    addBookmark();
  }
}
async function boot() {
  loading.value = true;
  loadError.value = "";
  missing.value = false;
  try {
    const [detail, chapterData, settingData, fontData, progress] = await Promise.all([
      api(`/books/${bookId.value}`),
      api(`/books/${bookId.value}/chapters`),
      api("/me/settings"),
      api("/meta/fonts"),
      api(`/progress/${bookId.value}`),
    ]);
    book.value = detail;
    chapters.value = chapterData.items;
    settings.value = settingData;
    brightness.value = settingData.brightness;
    fonts.value = fontData.items;
    const start = progress.chapter_id || chapters.value[0]?.id;
    if (start) await openChapter(start, progress.offset || 0, route.query.listen === "1");
    if (route.query.listen === "1") layer.value = canSpeak ? "listen" : "";
  } catch (err) {
    if (err.code === "BOOK_NOT_FOUND" || err.code === "NOT_FOUND") missing.value = true;
    else loadError.value = err.message;
  } finally {
    loading.value = false;
  }
}

async function beat() {
  const active = Date.now() - lastActivity < 60000;
  const visible = document.visibilityState === "visible";
  const focused = document.hasFocus();
  if (!visible || !focused || !active) return;
  await saveProgress();
  const data = await api("/reading/heartbeat", {
    method: "POST",
    body: {
      book_id: Number(bookId.value),
      client_delta_seconds: 30,
      visible: true,
      focused: true,
      active_within_60s: true,
    },
  });
  if (session.user) {
    session.user.reading_seconds = data.reading_seconds;
    session.user.reading_label = data.reading_label;
    session.user.rank = data.rank;
  }
}

onMounted(async () => {
  window.addEventListener("keydown", onKey);
  window.addEventListener("pointerdown", bump);
  window.addEventListener("wheel", bump);
  if (canSpeak) {
    pickVoice();
    window.speechSynthesis.addEventListener("voiceschanged", pickVoice);
  }
  await boot();
  heartTimer = window.setInterval(() => { beat().catch(() => {}); }, 30000);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKey);
  window.removeEventListener("pointerdown", bump);
  window.removeEventListener("wheel", bump);
  window.clearTimeout(scrollTimer);
  window.clearInterval(heartTimer);
  stopSpeech();
  if (canSpeak) window.speechSynthesis.removeEventListener("voiceschanged", pickVoice);
});
</script>
