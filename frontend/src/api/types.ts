export interface User {
  id: number
  email: string
  created_at: string
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: User
}

export interface DocumentItem {
  id: number
  filename: string
  content_type: string
  size_bytes: number
  status: 'pending' | 'processing' | 'ready' | 'failed' | string
  error: string | null
  chunk_count: number
  created_at: string
  updated_at: string
}

export interface Citation {
  chunk_id: number
  document_id: number
  filename: string
  page_no: number | null
  seq: number
  score: number
  snippet: string
  text: string
}

export interface AgentStep {
  id?: number
  step_no: number
  tool: string
  args: Record<string, unknown>
  result_digest?: string
  elapsed_ms: number
  error: string | null
}

export interface MessageItem {
  id: number
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  steps: AgentStep[]
  created_at: string
}

export interface Conversation {
  id: number
  title: string
  created_at: string
  updated_at: string
}

export interface ConversationMessages {
  conversation: Conversation
  messages: MessageItem[]
}

export interface ChatRequest {
  question: string
  conversation_id?: number | null
  document_ids?: number[] | null
}

export interface ChatMeta {
  conversation_id: number
  user_message_id: number
  model: string
}

export interface ChatDone {
  conversation_id: number
  message_id: number
  steps: number
  trace_count: number
  citation_count: number
  first_token_ms: number | null
  elapsed_ms: number
  answer: string
}

export interface ChatError {
  code: string
  message: string
  request_id?: string
}
export interface UiMessage {
  key: string
  id: number | string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  steps: AgentStep[]
  streaming?: boolean
  error?: string
  created_at?: string
}
