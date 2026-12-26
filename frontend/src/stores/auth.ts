import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { loginApi, meApi, registerApi } from '@/api/auth'
import { clearToken, getToken, setToken } from '@/api/token'
import type { User } from '@/api/types'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(getToken())
  const user = ref<User | null>(null)
  const loaded = ref(false)
  const isAuthenticated = computed(() => Boolean(token.value))

  async function login(email: string, password: string): Promise<void> {
    const result = await loginApi(email, password)
    token.value = result.access_token
    user.value = result.user
    loaded.value = true
    setToken(result.access_token)
  }

  async function register(email: string, password: string): Promise<void> {
    const result = await registerApi(email, password)
    token.value = result.access_token
    user.value = result.user
    loaded.value = true
    setToken(result.access_token)
  }

  async function fetchMe(): Promise<User> {
    const me = await meApi()
    user.value = me
    loaded.value = true
    return me
  }

  function logout(): void {
    token.value = ''
    user.value = null
    loaded.value = false
    clearToken()
  }

  return { token, user, loaded, isAuthenticated, login, register, fetchMe, logout }
})
