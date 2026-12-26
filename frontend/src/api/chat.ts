import { API_BASE, ApiError, extractErrorDetail } from './client'
import { clearToken, getToken } from './token'
import type {
  AgentStep,
  ChatDone,
  ChatError,
  ChatMeta,
  ChatRequest,
  Citation,
  Conversation,
  ConversationMessages,
} from './types'

export interface ChatHandlers {
  onMeta?: (meta: ChatMeta) => void
  onToken?: (text: string) => void
  onTrace?: (trace: AgentStep) => void
  onCitations?: (citations: Citation[]) => void
  onDone?: (done: ChatDone) => void
  onError?: (error: ChatError) => void
}

export function listConversationsApi(): Promise<Conversation[]> {
  return fetchJson<Conversation[]>('/api/conversations')
}

export function getConversationMessagesApi(id: number): Promise<ConversationMessages> {
  return fetchJson<ConversationMessages>(`/api/conversations/${id}/messages`)
}

export function deleteConversationApi(id: number): Promise<void> {
  return fetchVoid(`/api/conversations/${id}`, { method: 'DELETE' })
}

async function fetchJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { headers: authHeaders() })
  if (response.status === 401) {
    clearToken()
    window.dispatchEvent(new Event('violet:unauthorized'))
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
  return (await response.json()) as T
}

async function fetchVoid(path: string, init: RequestInit): Promise<void> {
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers: authHeaders() })
  if (!response.ok) {
    throw new ApiError(response.status, `请求失败（HTTP ${response.status}）`)
  }
}

function authHeaders(): HeadersInit {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function streamChat(
  payload: ChatRequest,
  handlers: ChatHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${API_BASE}/api/chat/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
      ...authHeaders(),
    },
    body: JSON.stringify(payload),
    signal,
  })

  if (response.status === 401) {
    clearToken()
    window.dispatchEvent(new Event('violet:unauthorized'))
  }
  if (!response.ok) {
    let detail = ''
    try {
      detail = extractErrorDetail(await response.json())
    } catch {
      detail = ''
    }
    throw new ApiError(response.status, detail || `聊天请求失败（HTTP ${response.status}）`)
  }
  if (!response.body) throw new Error('当前浏览器不支持流式响应')

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let serverError: ChatError | null = null

  const dispatchBlock = (block: string): void => {
    if (!block.trim()) return
    let event = 'message'
    const dataLines: string[] = []
    for (const rawLine of block.split('\n')) {
      const line = rawLine.replace(/\r$/, '')
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
    }
    if (!dataLines.length) return
    let data: unknown
    try {
      data = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }
    if (event === 'meta') handlers.onMeta?.(data as ChatMeta)
    else if (event === 'token') handlers.onToken?.((data as { text: string }).text || '')
    else if (event === 'trace') handlers.onTrace?.((data as { trace: AgentStep }).trace)
    else if (event === 'citations') handlers.onCitations?.((data as { citations: Citation[] }).citations || [])
    else if (event === 'done') handlers.onDone?.(data as ChatDone)
    else if (event === 'error') {
      serverError = data as ChatError
      handlers.onError?.(serverError)
    }
  }

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      dispatchBlock(buffer.slice(0, boundary))
      buffer = buffer.slice(boundary + 2)
      boundary = buffer.indexOf('\n\n')
    }
  }
  buffer += decoder.decode()
  if (buffer.trim()) dispatchBlock(buffer)
  if (serverError) return
}
