<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ChatDotRound, Plus, Refresh, UploadFilled } from '@element-plus/icons-vue'
import DocumentTable from '@/components/DocumentTable.vue'
import { deleteDocumentApi, listDocumentsApi } from '@/api/documents'
import type { DocumentItem } from '@/api/types'

const router = useRouter()
const documents = ref<DocumentItem[]>([])
const loading = ref(true)
let polling: ReturnType<typeof setInterval> | null = null

const stats = computed(() => ({
  total: documents.value.length,
  ready: documents.value.filter((item) => item.status === 'ready').length,
  chunks: documents.value.reduce((sum, item) => sum + item.chunk_count, 0),
  processing: documents.value.filter((item) => ['pending', 'processing'].includes(item.status)).length,
}))

async function loadDocuments(silent = false): Promise<void> {
  if (!silent) loading.value = true
  try {
    documents.value = await listDocumentsApi()
  } catch (error) {
    if (!silent) ElMessage.error(error instanceof Error ? error.message : '加载文档失败')
  } finally {
    loading.value = false
    syncPolling()
  }
}

function syncPolling(): void {
  const active = documents.value.some((item) => ['pending', 'processing'].includes(item.status))
  if (active && !polling) {
    polling = setInterval(() => void loadDocuments(true), 2200)
  } else if (!active && polling) {
    clearInterval(polling)
    polling = null
  }
}

async function removeDocument(document: DocumentItem): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `删除「${document.filename}」后，它的 ${document.chunk_count} 个切片与向量也会一并删除。`,
      '删除文档',
      { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteDocumentApi(document.id)
    documents.value = documents.value.filter((item) => item.id !== document.id)
    ElMessage.success('文档已删除')
    syncPolling()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '删除失败')
  }
}

function askDocument(document: DocumentItem): void {
  void router.push({ path: '/chat', query: { doc: String(document.id) } })
}

onMounted(() => void loadDocuments())
onUnmounted(() => {
  if (polling) clearInterval(polling)
})
</script>

<template>
  <div>
    <div class="page-head">
      <div>
        <h1>文档库</h1>
        <p>上传的文档会在这里展示解析进度、切片数量与失败原因；只有状态为「可检索」的文档会进入 Agent 的检索范围。</p>
      </div>
      <div class="head-actions">
        <button class="secondary-btn" type="button" :disabled="loading" @click="loadDocuments()">
          <Refresh /> 刷新
        </button>
        <button class="primary-btn" type="button" @click="router.push('/upload')">
          <Plus /> 上传文档
        </button>
      </div>
    </div>

    <div class="stats-grid">
      <div class="stat-card">
        <span>文档总数</span>
        <strong>{{ stats.total }}</strong>
        <small>当前账号下</small>
      </div>
      <div class="stat-card">
        <span>可检索</span>
        <strong>{{ stats.ready }}</strong>
        <small>已完成 embedding</small>
      </div>
      <div class="stat-card">
        <span>向量切片</span>
        <strong>{{ stats.chunks }}</strong>
        <small>pgvector 中可召回的 chunk</small>
      </div>
      <div class="stat-card accent">
        <span>处理中</span>
        <strong>{{ stats.processing }}</strong>
        <small>页面会自动轮询刷新</small>
      </div>
    </div>

    <div v-if="loading && !documents.length" class="panel empty-state">
      <h3>正在加载文档…</h3>
    </div>
    <div v-else-if="!documents.length" class="panel empty-state">
      <div class="empty-icon"><UploadFilled /></div>
      <h3>还没有文档</h3>
      <p>先上传一份 PDF、Markdown 或 TXT 文件，系统会在后台完成解析、切块与向量化。</p>
      <button class="primary-btn" type="button" @click="router.push('/upload')">
        <UploadFilled /> 去上传第一份文档
      </button>
    </div>
    <DocumentTable
      v-else
      :documents="documents"
      :loading="loading"
      @delete="removeDocument"
      @chat="askDocument"
    />

    <div class="library-note">
      <ChatDotRound />
      <span>想让 Agent 只基于某一份文档回答？在文档行点击「问答」，会自动带上该文档的检索范围。</span>
    </div>
  </div>
</template>

<style scoped>
.head-actions {
  display: flex;
  gap: 10px;
  flex: 0 0 auto;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}

.stat-card {
  display: flex;
  flex-direction: column;
  padding: 18px 20px;
  border: 1px solid var(--line);
  border-radius: 17px;
  background: rgba(255, 255, 255, 0.88);
}

.stat-card.accent {
  border-color: #d9cdf6;
  background: linear-gradient(145deg, #fbf9ff, #f1ebff);
}

.stat-card span {
  color: var(--muted);
  font-size: 12px;
}

.stat-card strong {
  margin: 8px 0 4px;
  color: #2c2042;
  font-size: 28px;
  letter-spacing: -0.04em;
}

.stat-card small {
  color: #9a91ab;
  font-size: 11px;
}

.empty-icon {
  display: grid;
  width: 58px;
  height: 58px;
  place-items: center;
  border-radius: 17px;
  color: var(--violet-700);
  background: var(--violet-100);
  font-size: 26px;
}

.library-note {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  padding: 0 4px;
  color: #8a809d;
  font-size: 12px;
}

@media (max-width: 840px) {
  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .head-actions {
    width: 100%;
  }
}
</style>
