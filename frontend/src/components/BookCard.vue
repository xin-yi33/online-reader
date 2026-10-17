<template>
  <router-link class="book" :to="`/read/${book.id}`" @click="remember">
    <div class="cover">
      <img :src="book.cover_url" alt="" />
      <div v-if="book.has_cover_image" class="shade"></div>
      <div v-else class="cover-text">
        <span class="cover-name">{{ book.title }}</span>
        <span class="cover-author">{{ book.author }}</span>
      </div>
    </div>
    <p class="book-title">{{ book.title }}</p>
    <div class="meta">
      <strong>{{ book.author }}</strong>
      <span v-if="book.last_read_at || book.reason">
        <template v-if="book.last_read_at">{{ formatTime(book.last_read_at) }}</template>
        <template v-if="book.last_read_at && book.reason"> · </template>
        <template v-if="book.reason">{{ book.reason }}</template>
      </span>
    </div>
  </router-link>
</template>

<script setup>
import { useRoute } from "vue-router";
import { formatTime } from "../api";

defineProps({ book: { type: Object, required: true } });
const route = useRoute();

function remember() {
  sessionStorage.setItem("read-back", route.fullPath);
}
</script>
