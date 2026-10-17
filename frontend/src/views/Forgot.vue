<template>
  <div class="auth-page">
    <form v-if="!temporary" class="card" @submit.prevent="submit">
      <h1 class="brand">忘记密码</h1>
      <label for="email">邮箱</label>
      <input id="email" v-model="email" type="text" autocomplete="username" required />
      <label>验证码</label>
      <p class="question">{{ question || "正在出题" }}</p>
      <div class="field">
        <input v-model="answer" type="text" inputmode="numeric" autocomplete="off" aria-label="验证码答案" />
        <button class="ghost" type="button" @click="loadCaptcha">换一题</button>
      </div>
      <p class="error">{{ error }}</p>
      <button class="primary wide" type="submit" :disabled="busy">找回</button>
      <div class="links">
        <router-link to="/login">返回登录</router-link>
      </div>
    </form>
    <div v-else class="modal-mask">
      <div class="card" role="dialog" aria-labelledby="temp-title">
        <h1 id="temp-title" class="brand">已生成临时密码</h1>
        <p>{{ notice }}</p>
        <div class="secret" draggable="false" @copy.prevent @cut.prevent @dragstart.prevent @selectstart.prevent>{{ temporary }}</div>
        <p class="error">{{ copyMessage }}</p>
        <div class="row">
          <button class="primary" type="button" @click="copyPassword">复制密码</button>
          <button class="ghost" type="button" @click="goLogin">返回登录</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { api } from "../api";

const router = useRouter();
const email = ref("");
const answer = ref("");
const question = ref("");
const captchaId = ref("");
const error = ref("");
const busy = ref(false);
const temporary = ref("");
const notice = ref("");
const copyMessage = ref("");

async function loadCaptcha() {
  captchaId.value = "";
  answer.value = "";
  const data = await api("/captcha?purpose=reset");
  captchaId.value = data.captcha_id;
  question.value = data.question;
}

async function submit() {
  error.value = "";
  busy.value = true;
  try {
    const data = await api("/auth/password/reset", {
      method: "POST",
      body: {
        email: email.value,
        captcha_id: captchaId.value,
        captcha_answer: answer.value.trim(),
      },
    });
    temporary.value = data.temporary_password;
    notice.value = data.notice;
  } catch (err) {
    error.value = err.message;
    try { await loadCaptcha(); } catch (loadError) { error.value = loadError.message; }
  } finally {
    busy.value = false;
  }
}

async function copyPassword() {
  try {
    await navigator.clipboard.writeText(temporary.value);
    copyMessage.value = "已复制临时密码";
  } catch {
    copyMessage.value = "复制失败，请检查浏览器剪贴板权限";
  }
}

function goLogin() {
  temporary.value = "";
  router.push("/login");
}

onMounted(async () => {
  try { await loadCaptcha(); } catch (err) { error.value = err.message; }
});
</script>
