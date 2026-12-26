<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const mode = ref<'login' | 'register'>('login')
const formRef = ref<FormInstance>()
const loading = ref(false)
const form = reactive({ email: '', password: '', confirm: '' })

const isRegister = computed(() => mode.value === 'register')
const rules = computed<FormRules>(() => ({
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '邮箱格式不正确', trigger: ['blur', 'change'] },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    ...(isRegister.value
      ? [{ min: 8, max: 128, message: '密码至少 8 位', trigger: 'blur' }]
      : []),
  ],
  confirm: isRegister.value
    ? [{ required: true, message: '请再次输入密码', trigger: 'blur' }]
    : [],
}))

function switchMode(next: 'login' | 'register'): void {
  mode.value = next
  form.confirm = ''
  formRef.value?.clearValidate()
}

async function submit(): Promise<void> {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return
  if (isRegister.value && form.password !== form.confirm) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }
  loading.value = true
  try {
    if (isRegister.value) {
      await auth.register(form.email.trim(), form.password)
      ElMessage.success('注册成功，已为你登录')
    } else {
      await auth.login(form.email.trim(), form.password)
      ElMessage.success('登录成功')
    }
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/chat'
    await router.replace(redirect.startsWith('/') ? redirect : '/chat')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '操作失败，请稍后重试')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <section class="login-story">
      <div class="story-brand">
        <span class="story-mark">V</span>
        <span>violet-rag</span>
      </div>
      <div class="story-copy">
        <span class="eyebrow">AGENTIC RAG · DOCUMENT QA</span>
        <h1>让模型自己决定<br />查什么，以及够不够。</h1>
        <p>
          上传企业文档，Agent 根据问题自主调用检索、改写查询、读取原文；
          证据不足时明确拒答，每个结论都能点回原始片段。
        </p>
        <div class="story-points">
          <div><b>01</b><span>LangChain + LangGraph 状态机与工具调用</span></div>
          <div><b>02</b><span>pgvector 语义检索，严格按用户隔离</span></div>
          <div><b>03</b><span>SSE 逐字输出，引用与工具轨迹全程可见</span></div>
        </div>
      </div>
      <div class="story-foot">FastAPI · PostgreSQL / pgvector · Redis · Vue 3</div>
    </section>

    <section class="login-form-wrap">
      <div class="login-card">
        <div class="card-heading">
          <span class="mini-mark">V</span>
          <div>
            <h2>{{ isRegister ? '创建账号' : '欢迎回来' }}</h2>
            <p>{{ isRegister ? '注册后即可上传文档并开始问答' : '登录你的文档问答工作台' }}</p>
          </div>
        </div>

        <div class="mode-tabs" role="tablist">
          <button :class="{ active: !isRegister }" type="button" @click="switchMode('login')">登录</button>
          <button :class="{ active: isRegister }" type="button" @click="switchMode('register')">注册</button>
        </div>

        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="submit">
          <el-form-item label="邮箱" prop="email">
            <el-input v-model="form.email" size="large" placeholder="you@example.com" autocomplete="email" />
          </el-form-item>
          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              size="large"
              type="password"
              show-password
              placeholder="至少 8 位"
              :autocomplete="isRegister ? 'new-password' : 'current-password'"
              @keyup.enter="!isRegister && submit()"
            />
          </el-form-item>
          <el-form-item v-if="isRegister" label="确认密码" prop="confirm">
            <el-input
              v-model="form.confirm"
              size="large"
              type="password"
              show-password
              placeholder="再次输入密码"
              autocomplete="new-password"
              @keyup.enter="submit()"
            />
          </el-form-item>
          <button class="submit-btn" type="submit" :disabled="loading">
            {{ loading ? '请稍候…' : isRegister ? '注册并进入工作台' : '登录' }}
          </button>
        </el-form>

        <p class="login-note">模型与数据库通过仓库根目录 <code>.env</code> 配置，账号仅用于隔离个人文档与会话。</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.login-page {
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(420px, 0.92fr);
  min-height: 100vh;
  background: #f8f6fc;
}

.login-story {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
  padding: 42px clamp(36px, 6vw, 86px);
  color: #fff;
  background:
    radial-gradient(circle at 82% 12%, rgba(255, 255, 255, 0.16), transparent 20rem),
    linear-gradient(150deg, #2b184d 0%, #513095 52%, #7650d6 100%);
}

.login-story::after {
  position: absolute;
  right: -90px;
  bottom: 14%;
  width: 310px;
  height: 310px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 42% 58% 62% 38%;
  content: "";
  transform: rotate(18deg);
}

.story-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 17px;
  font-weight: 750;
  letter-spacing: -0.02em;
}

.story-mark,
.mini-mark {
  display: grid;
  place-items: center;
  color: #fff;
  background: rgba(255, 255, 255, 0.16);
  font-weight: 800;
}

.story-mark {
  width: 34px;
  height: 34px;
  border: 1px solid rgba(255, 255, 255, 0.25);
  border-radius: 11px;
}

.story-copy {
  position: relative;
  z-index: 1;
  max-width: 590px;
  margin: 8vh 0;
}

.eyebrow {
  display: inline-block;
  margin-bottom: 20px;
  color: #d8c9ff;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.16em;
}

.story-copy h1 {
  margin: 0;
  font-size: clamp(38px, 5vw, 66px);
  line-height: 1.14;
  letter-spacing: -0.045em;
}

.story-copy > p {
  max-width: 520px;
  margin: 24px 0 36px;
  color: rgba(255, 255, 255, 0.78);
  font-size: 16px;
  line-height: 1.8;
}

.story-points {
  display: grid;
  gap: 12px;
}

.story-points div {
  display: flex;
  align-items: center;
  gap: 13px;
  color: rgba(255, 255, 255, 0.88);
  font-size: 13px;
}

.story-points b {
  color: #cdb9ff;
  font-family: "JetBrains Mono", Consolas, monospace;
  font-size: 11px;
}

.story-foot {
  position: relative;
  z-index: 1;
  color: rgba(255, 255, 255, 0.55);
  font-size: 12px;
  letter-spacing: 0.04em;
}

.login-form-wrap {
  display: grid;
  place-items: center;
  padding: 40px 28px;
}

.login-card {
  width: min(430px, 100%);
  padding: 36px;
  border: 1px solid #ebe5f7;
  border-radius: 26px;
  background: rgba(255, 255, 255, 0.92);
  box-shadow: 0 24px 70px rgba(45, 26, 84, 0.1);
}

.card-heading {
  display: flex;
  align-items: center;
  gap: 13px;
  margin-bottom: 24px;
}

.mini-mark {
  width: 42px;
  height: 42px;
  border-radius: 13px;
  background: linear-gradient(145deg, var(--violet-600), var(--violet-900));
  box-shadow: 0 8px 18px rgba(98, 59, 176, 0.23);
}

.card-heading h2 {
  margin: 0 0 4px;
  font-size: 23px;
  letter-spacing: -0.03em;
}

.card-heading p {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.mode-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  margin-bottom: 24px;
  padding: 4px;
  border-radius: 12px;
  background: #f4f1fa;
}

.mode-tabs button {
  padding: 9px;
  border: 0;
  border-radius: 9px;
  color: var(--muted);
  background: transparent;
  cursor: pointer;
  font-weight: 600;
}

.mode-tabs button.active {
  color: var(--violet-800);
  background: #fff;
  box-shadow: 0 4px 13px rgba(53, 32, 94, 0.08);
}

.submit-btn {
  width: 100%;
  height: 46px;
  margin-top: 6px;
  border: 0;
  border-radius: 12px;
  color: #fff;
  background: linear-gradient(135deg, var(--violet-600), var(--violet-800));
  box-shadow: 0 10px 24px rgba(98, 59, 176, 0.22);
  cursor: pointer;
  font-weight: 700;
}

.submit-btn:disabled {
  cursor: wait;
  opacity: 0.6;
}

.login-note {
  margin: 20px 0 0;
  color: #978da9;
  font-size: 11px;
  line-height: 1.65;
  text-align: center;
}

.login-note code {
  color: #6d559d;
}

:deep(.el-form-item__label) {
  color: #514664;
  font-size: 12px;
  font-weight: 600;
}

@media (max-width: 900px) {
  .login-page {
    grid-template-columns: 1fr;
  }

  .login-story {
    min-height: 310px;
    padding: 28px 24px;
  }

  .story-copy {
    margin: 42px 0 20px;
  }

  .story-copy h1 {
    font-size: 36px;
  }

  .story-copy > p,
  .story-points,
  .story-foot {
    display: none;
  }

  .login-form-wrap {
    padding: 26px 16px 40px;
  }

  .login-card {
    padding: 26px 22px;
  }
}
</style>
