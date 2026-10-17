<template>
  <div>
    <section class="panel">
      <div class="account-head">
        <img :src="session.user?.avatar_url" alt="" />
        <div>
          <label for="username">用户名</label>
          <input id="username" v-model="username" type="text" maxlength="10" />
          <div class="reason">邮箱 {{ session.user?.email }}</div>
          <div class="reason">加入时间 {{ formatTime(session.user?.created_at) }}</div>
          <div class="reason">{{ session.user?.reading_label }}</div>
        </div>
      </div>
      <div class="row">
        <button class="primary" type="button" @click="saveName">保存资料</button>
        <label class="ghost">
          更换头像
          <input class="hidden-file" type="file" accept="image/png,image/jpeg,image/webp" @change="uploadAvatar" />
        </label>
      </div>
      <p class="error">{{ profileError }}</p>
    </section>
    <section class="panel wallet">
      <p class="notice">演示充值，不会产生真实支付</p>
      <div class="balance">书币余额 {{ shownBalance.toLocaleString("zh-CN") }}</div>
      <div class="packages" :class="{ burst: bursting }">
        <button
          v-for="item in packages"
          :key="item.code"
          class="package"
          :class="{ selected: selected === item.code }"
          type="button"
          @click="selected = item.code"
        >
          <strong>{{ item.name }}</strong>
          <div>标价 {{ item.price_label }}</div>
          <div>入账 {{ item.coins }} 书币</div>
          <div>{{ item.bonus_label }}</div>
        </button>
      </div>
      <button class="primary" type="button" :disabled="busy" @click="claim">演示领取</button>
      <p class="error">{{ payError }}</p>
      <div class="list" style="margin-top: 16px">
        <div v-for="row in ledger" :key="row.id" class="ledger-row">
          <span>{{ reasonText(row.reason) }}</span>
          <span>{{ row.delta > 0 ? "+" : "" }}{{ row.delta }}</span>
          <span class="reason">余额 {{ row.balance_after }} · {{ formatTime(row.created_at) }}</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from "vue";
import { api, formatTime, prefersReducedMotion, refreshSession, session } from "../api";

const username = ref(session.user?.username || "");
const packages = ref([]);
const selected = ref("p30");
const ledger = ref([]);
const shownBalance = ref(session.user?.coin_balance || 0);
const profileError = ref("");
const payError = ref("");
const busy = ref(false);
const bursting = ref(false);

function reasonText(reason) {
  return { recharge: "演示领取", unlock: "解锁主题", tip: "打赏" }[reason] || reason;
}

function paintBalance(next) {
  const from = shownBalance.value;
  if (prefersReducedMotion()) {
    shownBalance.value = next;
    return;
  }
  const start = performance.now();
  function frame(now) {
    const ratio = Math.min(1, (now - start) / 600);
    shownBalance.value = Math.round(from + (next - from) * ratio);
    if (ratio < 1) requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
  bursting.value = true;
  window.setTimeout(() => { bursting.value = false; }, 1100);
}

async function loadLedger() {
  const data = await api("/wallet/ledger");
  ledger.value = data.items;
}

async function saveName() {
  profileError.value = "";
  try {
    const user = await api("/me", { method: "PATCH", body: { username: username.value } });
    session.user = user;
    username.value = user.username;
  } catch (err) {
    profileError.value = err.message;
  }
}

async function uploadAvatar(event) {
  profileError.value = "";
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  try {
    const user = await api("/me/avatar", { method: "POST", form });
    session.user = user;
  } catch (err) {
    profileError.value = err.message;
  }
}

async function claim() {
  payError.value = "";
  busy.value = true;
  try {
    const data = await api("/wallet/recharge", { method: "POST", body: { package_code: selected.value } });
    paintBalance(data.coin_balance);
    if (session.user) session.user.coin_balance = data.coin_balance;
    await loadLedger();
  } catch (err) {
    payError.value = err.message;
  } finally {
    busy.value = false;
  }
}

onMounted(async () => {
  await refreshSession();
  username.value = session.user?.username || "";
  shownBalance.value = session.user?.coin_balance || 0;
  const wallet = await api("/wallet");
  shownBalance.value = wallet.coin_balance;
  const pack = await api("/wallet/packages");
  packages.value = pack.items;
  await loadLedger();
});
</script>
