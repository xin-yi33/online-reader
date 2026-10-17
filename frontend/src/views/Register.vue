<template>
  <div class="auth-page">
    <form class="card" @submit.prevent="submit">
      <h1 class="brand">注册</h1>
      <label for="username">用户名</label>
      <input id="username" v-model="username" type="text" maxlength="10" required />
      <label for="email">邮箱</label>
      <input id="email" v-model="email" type="text" autocomplete="username" required />
      <label for="password">密码</label>
      <div class="field">
        <input id="password" v-model="password" :type="shown ? 'text' : 'password'" autocomplete="new-password" required />
        <button class="ghost" type="button" @click="shown = !shown">{{ shown ? "隐藏" : "显示" }}</button>
      </div>
      <label for="confirm">确认密码</label>
      <div class="field">
        <input id="confirm" v-model="confirm" :type="confirmShown ? 'text' : 'password'" autocomplete="new-password" required />
        <button class="ghost" type="button" @click="confirmShown = !confirmShown">{{ confirmShown ? "隐藏" : "显示" }}</button>
      </div>
      <p class="error">{{ error }}</p>
      <button class="primary wide" type="submit" :disabled="busy">注册</button>
      <div class="links">
        <router-link to="/login">返回登录</router-link>
      </div>
    </form>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../api";

const router = useRouter();
const username = ref("");
const email = ref("");
const password = ref("");
const confirm = ref("");
const shown = ref(false);
const confirmShown = ref(false);
const error = ref("");
const busy = ref(false);

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    await api("/auth/register", {
      method: "POST",
      body: {
        username: username.value,
        email: email.value,
        password: password.value,
        confirm_password: confirm.value,
      },
    });
    router.push("/login");
  } catch (err) {
    error.value = err.message;
  } finally {
    busy.value = false;
  }
}
</script>
