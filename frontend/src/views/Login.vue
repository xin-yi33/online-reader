<template>
  <div class="auth-page">
    <form class="card" @submit.prevent="submit">
      <h1 class="brand">在线阅读</h1>
      <label for="email">邮箱</label>
      <input id="email" v-model="email" type="text" autocomplete="username" required />
      <label for="password">密码</label>
      <div class="field">
        <input id="password" v-model="password" :type="shown ? 'text' : 'password'" autocomplete="current-password" required />
        <button class="ghost" type="button" @click="shown = !shown">{{ shown ? "隐藏" : "显示" }}</button>
      </div>
      <label>验证码</label>
      <p class="question">{{ question || "正在出题" }}</p>
      <div class="field">
        <input v-model="answer" type="text" inputmode="numeric" autocomplete="off" aria-label="验证码答案" />
        <button class="ghost" type="button" @click="loadCaptcha">换一题</button>
      </div>
      <p class="error">{{ error }}</p>
      <button class="primary wide" type="submit" :disabled="busy">登录</button>
      <div class="links">
        <router-link to="/register">注册</router-link>
        <router-link to="/forgot-password">忘记密码</router-link>
      </div>
    </form>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api, refreshSession, session } from "../api";

const route = useRoute();
const router = useRouter();
const email = ref("");
const password = ref("");
const answer = ref("");
const question = ref("");
const captchaId = ref("");
const shown = ref(false);
const error = ref("");
const busy = ref(false);

async function loadCaptcha() {
  captchaId.value = "";
  answer.value = "";
  const data = await api("/captcha?purpose=login");
  captchaId.value = data.captcha_id;
  question.value = data.question;
}

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    const data = await api("/auth/login", {
      method: "POST",
      body: {
        email: email.value,
        password: password.value,
        captcha_id: captchaId.value,
        captcha_answer: answer.value.trim(),
      },
    });
    await refreshSession();
    const next = typeof route.query.next === "string" ? route.query.next : "";
    if (session.user?.must_change_password) router.push("/account/password");
    else if (next.startsWith("/") && !next.startsWith("//")) router.push(next);
    else router.push(data.redirect || "/console");
  } catch (err) {
    error.value = err.message;
    try { await loadCaptcha(); } catch (loadError) { error.value = loadError.message; }
  } finally {
    busy.value = false;
  }
}

onMounted(async () => {
  try { await loadCaptcha(); } catch (err) { error.value = err.message; }
});
</script>
