<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

function handleUnauthorized(): void {
  auth.logout()
  if (route.path !== '/login') {
    void router.replace({ path: '/login', query: { redirect: route.fullPath } })
  }
}

function logout(): void {
  auth.logout()
  void router.replace('/login')
}

onMounted(() => window.addEventListener('violet:unauthorized', handleUnauthorized))
onUnmounted(() => window.removeEventListener('violet:unauthorized', handleUnauthorized))
</script>

<template>
  <router-view v-if="route.meta.public" />
  <div v-else class="app-shell">
    <header class="topbar">
      <div class="topbar-inner">
        <router-link to="/chat" class="brand" aria-label="violet-rag 首页">
          <span class="brand-mark">V</span>
          <span class="brand-text">
            <strong>violet-rag</strong>
            <small>Agentic RAG</small>
          </span>
        </router-link>

        <nav class="main-nav" aria-label="主导航">
          <router-link to="/chat">问答</router-link>
          <router-link to="/documents">文档库</router-link>
          <router-link to="/upload">上传</router-link>
        </nav>

        <div class="account">
          <span class="account-email" :title="auth.user?.email">{{ auth.user?.email }}</span>
          <button class="ghost-link" type="button" @click="logout">退出</button>
        </div>
      </div>
    </header>
    <main class="page-wrap">
      <router-view />
    </main>
  </div>
</template>
