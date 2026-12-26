import { clearToken, getToken } from './token'

export const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown
  auth?: boolean
}

export function extractErrorDetail(payload: unknown): string {
  if (!payload || typeof payload !== 'object') return ''
  const detail = (payload as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string }
    return first?.msg || ''
  }
  const message = (payload as { message?: unknown }).message
  return typeof message === 'string' ? message : ''
}

function unauthorized(): void {
  clearToken()
  window.dispatchEvent(new Event('violet:unauthorized'))
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, auth = true, headers: inputHeaders, ...rest } = options
  const headers = new Headers(inputHeaders)
  if (auth && getToken()) headers.set('Authorization', `Bearer ${getToken()}`)
  let requestBody: BodyInit | undefined
  if (body instanceof FormData) {
    requestBody = body
  } else if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
    requestBody = JSON.stringify(body)
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers,
    body: requestBody,
  })

  if (response.status === 401 && auth) {
    unauthorized()
  }
  if (!response.ok) {
    let detail = ''
    try {
      detail = extractErrorDetail(await response.json())
    } catch {
      detail = ''
    }
    throw new ApiError(response.status, detail || `请求失败（HTTP ${response.status}）`)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}
