<template>
  <div class="panel empty-state status">
    <p v-if="loading">正在加载…</p>
    <template v-else-if="error">
      <p>{{ error }}</p>
      <button class="ghost" type="button" @click="$emit('retry')">重试</button>
    </template>
    <slot v-else />
  </div>
</template>

<script setup>
defineProps({
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
defineEmits(["retry"]);
</script>
