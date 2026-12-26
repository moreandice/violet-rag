import { apiRequest } from './client'
import type { AuthResponse, User } from './types'

export function loginApi(email: string, password: string): Promise<AuthResponse> {
  return apiRequest<AuthResponse>('/api/auth/login', {
    method: 'POST',
    body: { email, password },
    auth: false,
  })
}

export function registerApi(email: string, password: string): Promise<AuthResponse> {
  return apiRequest<AuthResponse>('/api/auth/register', {
    method: 'POST',
    body: { email, password },
    auth: false,
  })
}

export function meApi(): Promise<User> {
  return apiRequest<User>('/api/auth/me')
}
