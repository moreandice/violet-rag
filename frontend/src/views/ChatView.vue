<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ChatDotRound, Delete, Plus, Promotion, VideoPause } from '@element-plus/icons-vue'
import ChatMessage from '@/components/ChatMessage.vue'
import {
  deleteConversationApi,
  getConversationMessagesApi,
  listConversationsApi,
  streamChat,
} from '@/api/chat'
import { listDocumentsApi } from '@/api/documents'
import type {
  AgentStep,
  Citation,
  Conversation,
  DocumentItem,
  MessageItem,
  UiMessage,
} from '@/api/types'

const route = useRoute()
const router = useRouter()

const conversations = ref<Conversation[]>([])
const documents = ref<DocumentItem[]>([])
const messages = ref<UiMessage[]>([])
const currentConversationId = ref<number | null>(null)
const selectedDocumentIds = ref<number[]>([])
const question = ref('')
const streaming = ref(false)
const loadingMessages = ref(false)
const loadingConversations = ref(true)

const messagesEl = ref<HTMLElement | null>(null)
const inputEl = ref<HTMLTextAreaElement | null>(null)

let abortController: AbortController | null = null
let uiSeq = 0

const readyDocuments = computed(() => documents.value.filter((item) => item.status === 'ready'))
const currentConversation = computed(
  () => conversations.value.find((item) => item.id === currentConversationId.value) ?? null,
)
const canSend = computed(() => question.value.trim().length > 0 && !streaming.value)

function toUiMessage(item: MessageItem): UiMessage {
  return {
    key: `m-${item.id}-${++uiSeq}`,
    id: item.id,
    role: item.role,
    content: item.content,
    citations: item.citations || [],
    steps: item.steps || [],
    created_at: item.created_at,
  }
}

async function loadConversations(): Promise<void> {
  loadingConversations.value = true
  try {
    conversations.value = await listConversationsApi()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '加载会话失败')
  } finally {
    loadingConversations.value = false
  }
}

async function loadDocuments(): Promise<void> {
  try {
    documents.value = await listDocumentsApi()
  } catch {
    documents.value = []
  }
}

async function openConversation(id: number): Promise<void> {
  if (streaming.value) stopStreaming()
  if (currentConversationId.value === id && messages.value.length) return
  currentConversationId.value = id
  loadingMessages.value = true
  try {
    const data = await getConversationMessagesApi(id)
    messages.value = data.messages.map(toUiMessage)
    scrollToBottom(true)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '加载会话失败')
    currentConversationId.value = null
    messages.value = []
  } finally {
    loadingMessages.value = false
  }
}

function startNewConversation(): void {
  if (streaming.value) stopStreaming()
  currentConversationId.value = null
  messages.value = []
  question.value = ''
  nextTick(() => inputEl.value?.focus())
}

async function removeConversation(item: Conversation): Promise<void> {
  try {
    await ElMessageBox.confirm(`删除会话「${item.title || '未命名'}」？历史消息与引用记录会一并删除。`, '删除会话', {
      confirmButtonText: '删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await deleteConversationApi(item.id)
    conversations.value = conversations.value.filter((row) => row.id !== item.id)
    if (currentConversationId.value === item.id) startNewConversation()
    ElMessage.success('会话已删除')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '删除失败')
  }
}

function scrollToBottom(force = false): void {
  void nextTick(() => {
    const el = messagesEl.value
    if (!el) return
    if (force) {
      el.scrollTop = el.scrollHeight
      return
    }
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 220
    if (nearBottom) el.scrollTop = el.scrollHeight
  })
}

function stopStreaming(): void {
  abortController?.abort()
}

async function sendMessage(): Promise<void> {
  const text = question.value.trim()
  if (!text || streaming.value) return

  const userMessage: UiMessage = {
    key: `u-${++uiSeq}`,
    id: `u-${uiSeq}`,
    role: 'user',
    content: text,
    citations: [],
    steps: [],
    created_at: new Date().toISOString(),
  }
  const assistantMessage: UiMessage = {
    key: `a-${++uiSeq}`,
    id: `a-${uiSeq}`,
    role: 'assistant',
    content: '',
    citations: [],
    steps: [],
    streaming: true,
    created_at: new Date().toISOString(),
  }
  messages.value.push(userMessage, assistantMessage)
  const userTarget = messages.value[messages.value.length - 2]
  const assistant = messages.value[messages.value.length - 1]
  question.value = ''
  streaming.value = true
  scrollToBottom(true)

  let target = assistant
  let failed = false
  const controller = new AbortController()
  abortController = controller

  const onToken = (chunk: string): void => {
    target.content += chunk
    scrollToBottom()
  }
  const onTrace = (trace: AgentStep): void => {
    target.steps = [...target.steps, trace]
  }
  const onCitations = (citations: Citation[]): void => {
    target.citations = citations
  }

  try {
    await streamChat(
      {
        question: text,
        conversation_id: currentConversationId.value,
        document_ids: selectedDocumentIds.value.length ? [...selectedDocumentIds.value] : null,
      },
      {
        onMeta: (meta) => {
          if (currentConversationId.value === null) {
            currentConversationId.value = meta.conversation_id
          }
          userTarget.id = meta.user_message_id
        },
        onToken,
        onTrace,
        onCitations,
        onDone: (done) => {
          target.content = done.answer || target.content
          target.id = done.message_id
          if (!target.content) target.content = '（模型返回了空回答）'
          target.streaming = false
          currentConversationId.value = done.conversation_id
        },
        onError: (error) => {
          failed = true
          target.error = error.message || '未知错误'
          target.streaming = false
        },
      },
      controller.signal,
    )
  } catch (error) {
    if ((error as Error)?.name === 'AbortError') {
      if (!target.content) target.content = '（已停止生成）'
    } else {
      failed = true
      target.error = error instanceof Error ? error.message : '请求失败'
    }
  } finally {
    target.streaming = false
    streaming.value = false
    abortController = null
    if (!target.content && !target.error) target.content = '（没有返回内容）'
    scrollToBottom()
    void loadConversations()
    if (!failed) void router.replace({ path: '/chat' })
  }
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
  event.preventDefault()
  if (canSend.value) void sendMessage()
}

function useExample(text: string): void {
  question.value = text
  nextTick(() => inputEl.value?.focus())
}

watch(
  () => route.query.doc,
  (value) => {
    const raw = Array.isArray(value) ? value[0] : value
    const id = raw ? Number(raw) : NaN
    if (Number.isFinite(id) && id > 0) {
      selectedDocumentIds.value = [id]
    }
  },
  { immediate: true },
)

watch(
  () => route.query.conversation,
  (value) => {
    const raw = Array.isArray(value) ? value[0] : value
    const id = raw ? Number(raw) : NaN
    if (Number.isFinite(id) && id > 0) void openConversation(id)
  },
  { immediate: true },
)

onMounted(() => {
  void loadConversations()
  void loadDocuments()
  nextTick(() => inputEl.value?.focus())
})

onUnmounted(() => {
  abortController?.abort()
})

const examples = [
  '差旅报销的审批流程是什么？',
  '年假可以跨年使用吗？',
  '密码最少需要多少位？',
]

function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}
</script>

<template>
  <div class="chat-page">
    <aside class="panel conv-panel">
      <div class="conv-head">
        <div>
          <h2>会话</h2>
          <p>{{ conversations.length }} 个历史会话</p>
        </div>
        <button class="new-chat-btn" type="button" @click="startNewConversation">
          <Plus /> 新对话
        </button>
      </div>

      <div v-if="loadingConversations && !conversations.length" class="conv-empty">加载中…</div>
      <div v-else-if="!conversations.length" class="conv-empty">
        <ChatDotRound />
        <span>还没有历史会话</span>
        <small>在右侧提出第一个问题</small>
      </div>
      <div v-else class="conv-list">
        <div
          v-for="item in conversations"
          :key="item.id"
          class="conv-item"
          :class="{ active: item.id === currentConversationId }"
          role="button"
          tabindex="0"
          @click="openConversation(item.id)"
          @keydown.enter="openConversation(item.id)"
        >
          <ChatDotRound class="conv-icon" />
          <div class="conv-info">
            <strong :title="item.title">{{ item.title || '未命名会话' }}</strong>
            <small>{{ formatTime(item.updated_at) }}</small>
          </div>
          <button
            class="conv-delete"
            type="button"
            title="删除会话"
            aria-label="删除会话"
            @click.stop="removeConversation(item)"
          >
            <Delete />
          </button>
        </div>
      </div>
    </aside>

    <section class="panel chat-panel">
      <header class="chat-head">
        <div class="chat-title">
          <h2>{{ currentConversation?.title || '新对话' }}</h2>
          <p>Agent 自主判断是否检索；[chunk] 引用可点击核对原文，检索过程可展开查看。</p>
        </div>
        <el-select
          v-model="selectedDocumentIds"
          class="doc-filter"
          multiple
          collapse-tags
          collapse-tags-tooltip
          :max-collapse-tags="2"
          clearable
          filterable
          placeholder="全部可用文档"
        >
          <el-option
            v-for="doc in readyDocuments"
            :key="doc.id"
            :label="doc.filename"
            :value="doc.id"
          />
        </el-select>
      </header>

      <div ref="messagesEl" class="messages">
        <div v-if="loadingMessages" class="chat-loading">正在加载历史消息…</div>
        <div v-else-if="!messages.length" class="chat-empty">
          <div class="chat-empty-mark">V</div>
          <h3>向你的文档提问</h3>
          <p v-if="!readyDocuments.length">
            知识库还没有可用文档。先去
            <router-link to="/upload">上传文档</router-link>
            ，解析完成后再回来提问。
          </p>
          <p v-else>
            已准备 {{ readyDocuments.length }} 份文档。Agent 会先判断是否需要检索，再基于证据回答并标注引用。
          </p>
          <div class="example-list">
            <button
              v-for="example in examples"
              :key="example"
              type="button"
              class="example-chip"
              @click="useExample(example)"
            >
              {{ example }}
            </button>
          </div>
        </div>
        <ChatMessage v-for="message in messages" :key="message.key" :message="message" />
      </div>

      <footer class="composer">
        <div class="composer-box">
          <textarea
            ref="inputEl"
            v-model="question"
            class="composer-input"
            rows="2"
            placeholder="输入问题，Enter 发送，Shift + Enter 换行"
            :disabled="streaming"
            @keydown="handleKeydown"
          ></textarea>
          <button
            v-if="streaming"
            class="send-btn stop"
            type="button"
            title="停止生成"
            @click="stopStreaming"
          >
            <VideoPause /> 停止
          </button>
          <button
            v-else
            class="send-btn"
            type="button"
            :disabled="!canSend"
            title="发送"
            @click="sendMessage"
          >
            <Promotion /> 发送
          </button>
        </div>
        <div class="composer-hint">
          <span>检索范围：{{ selectedDocumentIds.length ? `已选 ${selectedDocumentIds.length} 份文档` : '全部可用文档' }}</span>
          <span>不编造：证据不足时 Agent 应明确拒答</span>
        </div>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.chat-page {
  display: grid;
  grid-template-columns: 264px minmax(0, 1fr);
  gap: 18px;
  height: calc(100vh - 142px);
  min-height: 560px;
}

.conv-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 16px 12px 12px;
}

.conv-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  padding: 2px 6px 12px;
}

.conv-head h2 {
  margin: 0 0 3px;
  font-size: 16px;
}

.conv-head p {
  margin: 0;
  color: var(--muted);
  font-size: 11px;
}

.new-chat-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 10px;
  border: 0;
  border-radius: 10px;
  color: #fff;
  background: linear-gradient(135deg, var(--violet-600), var(--violet-800));
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.new-chat-btn svg {
  width: 13px;
  height: 13px;
}

.conv-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: #9c92af;
  font-size: 12px;
}

.conv-empty svg {
  font-size: 26px;
}

.conv-empty small {
  font-size: 11px;
}

.conv-list {
  display: grid;
  align-content: start;
  gap: 4px;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding-right: 2px;
}

.conv-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 8px;
  border-radius: 11px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.conv-item:hover {
  background: #f6f3fd;
}

.conv-item.active {
  background: var(--violet-100);
}

.conv-icon {
  flex: 0 0 auto;
  width: 15px;
  height: 15px;
  color: #8a7bab;
}

.conv-item.active .conv-icon {
  color: var(--violet-700);
}

.conv-info {
  min-width: 0;
  flex: 1;
}

.conv-info strong {
  display: block;
  overflow: hidden;
  color: #3a3050;
  font-size: 12.5px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conv-info small {
  display: block;
  margin-top: 2px;
  color: #9a90ad;
  font-size: 10.5px;
}

.conv-delete {
  display: grid;
  flex: 0 0 auto;
  width: 24px;
  height: 24px;
  place-items: center;
  border: 0;
  border-radius: 7px;
  color: #a69cb8;
  background: transparent;
  cursor: pointer;
  opacity: 0;
  transition: 0.15s ease;
}

.conv-item:hover .conv-delete,
.conv-delete:focus-visible {
  opacity: 1;
}

.conv-delete:hover {
  color: var(--danger);
  background: #fff1f4;
}

.conv-delete svg {
  width: 13px;
  height: 13px;
}

.chat-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.chat-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 16px 20px;
  border-bottom: 1px solid #efeaf7;
}

.chat-title {
  min-width: 0;
}

.chat-title h2 {
  overflow: hidden;
  margin: 0 0 3px;
  font-size: 17px;
  letter-spacing: -0.02em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chat-title p {
  margin: 0;
  color: var(--muted);
  font-size: 11.5px;
}

.doc-filter {
  flex: 0 0 auto;
  width: 230px;
}

.messages {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 22px;
  min-height: 0;
  padding: 22px 22px 14px;
  overflow-y: auto;
}

.chat-loading {
  padding: 30px;
  color: var(--muted);
  text-align: center;
  font-size: 13px;
}

.chat-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px;
  text-align: center;
}

.chat-empty-mark {
  display: grid;
  width: 54px;
  height: 54px;
  place-items: center;
  border-radius: 18px;
  color: #fff;
  background: linear-gradient(145deg, var(--violet-500), var(--violet-900));
  box-shadow: 0 14px 30px rgba(76, 44, 134, 0.24);
  font-size: 22px;
  font-weight: 800;
}

.chat-empty h3 {
  margin: 16px 0 8px;
  font-size: 20px;
  letter-spacing: -0.02em;
}

.chat-empty p {
  max-width: 480px;
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.75;
}

.chat-empty a {
  color: var(--violet-700);
  font-weight: 600;
  text-decoration: underline;
}

.example-list {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 18px;
}

.example-chip {
  padding: 8px 14px;
  border: 1px solid #e4dcf6;
  border-radius: 999px;
  color: #57497a;
  background: #fbf9ff;
  cursor: pointer;
  font-size: 12.5px;
  transition: 0.15s ease;
}

.example-chip:hover {
  border-color: var(--violet-500);
  color: var(--violet-800);
  background: var(--violet-100);
}

.composer {
  padding: 12px 20px 14px;
  border-top: 1px solid #efeaf7;
  background: #fdfcff;
}

.composer-box {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  padding: 8px 8px 8px 14px;
  border: 1px solid #e2daf3;
  border-radius: 16px;
  background: #fff;
  box-shadow: 0 8px 22px rgba(53, 32, 94, 0.05);
}

.composer-box:focus-within {
  border-color: var(--violet-500);
  box-shadow: 0 0 0 3px rgba(118, 80, 214, 0.12);
}

.composer-input {
  flex: 1;
  min-height: 46px;
  max-height: 150px;
  padding: 8px 0;
  border: 0;
  outline: 0;
  color: var(--ink);
  background: transparent;
  font-size: 14px;
  line-height: 1.6;
  resize: none;
}

.composer-input::placeholder {
  color: #a79dbb;
}

.send-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-radius: 12px;
  color: #fff;
  background: linear-gradient(135deg, var(--violet-600), var(--violet-800));
  box-shadow: 0 8px 18px rgba(98, 59, 176, 0.2);
  cursor: pointer;
  font-size: 13px;
  font-weight: 650;
  white-space: nowrap;
}

.send-btn svg {
  width: 14px;
  height: 14px;
}

.send-btn:disabled {
  cursor: not-allowed;
  opacity: 0.45;
  box-shadow: none;
}

.send-btn.stop {
  background: #fff;
  border: 1px solid #f0c8d0;
  color: var(--danger);
  box-shadow: none;
}

.composer-hint {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
  padding: 0 4px;
  color: #9c92af;
  font-size: 11px;
}

@media (max-width: 980px) {
  .chat-page {
    grid-template-columns: 1fr;
    height: auto;
  }

  .conv-panel {
    max-height: 220px;
  }

  .chat-panel {
    height: 70vh;
  }
}
</style>
