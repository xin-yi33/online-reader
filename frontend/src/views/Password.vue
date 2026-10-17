<template>
  <div class="auth-page">
    <form class="card" @submit.prevent="submit">
      <h1 class="brand">修改密码</h1>
      <p v-if="session.user?.must_change_password">请先修改临时密码</p>
      <label for="current">当前密码</label>
      <input id="current" v-model="current" type="password" autocomplete="current-password" required />
      <label for="password">新密码</label>
      <input id="password" v-model="password" type="password" autocomplete="new-password" required />
      <label for="confirm">确认新密码</label>
      <input id="confirm" v-model="confirm" type="password" autocomplete="new-password" required />
      <p class="error">{{ error }}</p>
      <button class="primary wide" type="submit" :disabled="busy">保存新密码</button>
    </form>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { useRouter } from "vue-router";
import { api, refreshSession, session } from "../api";

const router = useRouter();
const current = ref("");
const password = ref("");
const confirm = ref("");
const error = ref("");
const busy = ref(false);

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    await api("/auth/password/change", {
      method: "POST",
      body: {
        current_password: current.value,
        password: password.value,
        confirm_password: confirm.value,
      },
    });
    await refreshSession();
    router.push("/console");
  } catch (err) {
    error.value = err.message;
  } finally {
    busy.value = false;
  }
}
</script>
