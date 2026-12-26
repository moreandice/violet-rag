<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { CircleCheckFilled, CircleCloseFilled, Loading, UploadFilled } from '@element-plus/icons-vue'
import DocumentTable from '@/components/DocumentTable.vue'
import UploadDropzone from '@/components/UploadDropzone.vue'
import { deleteDocumentApi, listDocumentsApi, uploadDocumentApi } from '@/api/documents'
import type { DocumentItem } from '@/api/types'

interface QueueItem {
  id: string
  file: File
  name: string
  sizeText: string
  status: 'waiting' | 'uploading' | 'success' | 'error'
  message: string
}

const MAX_BYTES = 20 * 1024 * 1024
const router = useRouter()
const queue = ref<QueueItem[]>([])
const documents = ref<DocumentItem[]>([])
const loadingDocs = ref(true)
const processingQueue = ref(false)
const inputKey = ref(0)
let polling: ReturnType<typeof setInterval> | null = null
let seq = 0

const pendingCount = computed(() => queue.value.filter((item) => ['waiting', 'uploading'].includes(item.status)).length)

function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

function addFiles(files: File[]): void {
  const rejected: string[] = []
  for (const file of files) {
    const validName = /\.(pdf|md|markdown|txt)$/i.test(file.name)
    if (!validName) {
      rejected.push(`${file.name}（类型不支持）`)
      continue
    }
    if (file.size === 0) {
      rejected.push(`${file.name}（空文件）`)
      continue
    }
    if (file.size > MAX_BYTES) {
      rejected.push(`${file.name}（超过 20 MB）`)
      continue
    }
    queue.value.push({
      id: `q-${++seq}`,
      file,
      name: file.name,
      sizeText: formatSize(file.size),
      status: 'waiting',
      message: '等待上传',
    })
  }
  if (rejected.length) ElMessage.warning(`已忽略：${rejected.join('、')}`)
  void processQueue()
}

async function processQueue(): Promise<void> {
  if (processingQueue.value) return
  processingQueue.value = true
  try {
    while (true) {
      const next = queue.value.find((item) => item.status === 'waiting')
      if (!next) break
      next.status = 'uploading'
      next.message = '上传中…'
      try {
        const document = await uploadDocumentApi(next.file)
        next.status = 'success'
        next.message = document.status === 'ready' ? '已就绪，可直接问答' : '已上传，后台正在解析'
        ElMessage.success(`「${next.name}」上传成功`)
        await loadDocuments(true)
      } catch (error) {
        next.status = 'error'
        next.message = error instanceof Error ? error.message : '上传失败'
        ElMessage.error(`「${next.name}」${next.message}`)
      }
    }
  } finally {
    processingQueue.value = false
  }
}

async function loadDocuments(silent = false): Promise<void> {
  if (!silent) loadingDocs.value = true
  try {
    documents.value = await listDocumentsApi()
  } catch (error) {
    if (!silent) ElMessage.error(error instanceof Error ? error.message : '加载文档失败')
  } finally {
    loadingDocs.value = false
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
    await deleteDocumentApi(document.id)
    documents.value = documents.value.filter((item) => item.id !== document.id)
    ElMessage.success('文档已删除')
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
        <h1>上传文档</h1>
        <p>文件按 SHA-256 幂等：同一账号重复上传相同内容不会重复解析。上传完成后，后台任务负责提取文本、切块并写入 pgvector。</p>
      </div>
    </div>

    <div class="upload-grid">
      <div class="panel upload-panel">
        <UploadDropzone :key="inputKey" :disabled="processingQueue" @files="addFiles" />
        <div class="upload-tips">
          <span><b>1</b> 文本提取：PDF 保留页码，TXT / MD 自动识别 UTF-8 与 GB18030</span>
          <span><b>2</b> 中文友好切块：默认 500 字符，重叠 80 字符</span>
          <span><b>3</b> 批量 embedding 后写入用户隔离的向量表</span>
        </div>
      </div>

      <aside class="panel queue-panel">
        <div class="queue-head">
          <div>
            <h2>上传队列</h2>
            <p>{{ queue.length ? `${queue.length} 个文件 · ${pendingCount} 个进行中` : '还没有待处理文件' }}</p>
          </div>
          <button
            v-if="queue.length && !processingQueue"
            class="text-btn"
            type="button"
            @click="queue = []; inputKey++"
          >
            清空
          </button>
        </div>
        <div v-if="!queue.length" class="queue-empty">
          <UploadFilled />
          <p>选择文件后会显示在这里</p>
        </div>
        <div v-else class="queue-list">
          <div v-for="item in queue" :key="item.id" class="queue-item">
            <div class="queue-icon" :class="item.status">
              <Loading v-if="item.status === 'uploading'" />
              <CircleCheckFilled v-else-if="item.status === 'success'" />
              <CircleCloseFilled v-else-if="item.status === 'error'" />
              <UploadFilled v-else />
            </div>
            <div class="queue-info">
              <strong :title="item.name">{{ item.name }}</strong>
              <small>{{ item.sizeText }} · {{ item.message }}</small>
            </div>
          </div>
        </div>
        <div class="queue-foot">上传成功后无需停留：解析完成后文档状态会自动变为「可检索」。</div>
      </aside>
    </div>

    <div class="recent-head">
      <div>
        <h2>最近文档</h2>
        <p>后台解析完成后会自动刷新状态。</p>
      </div>
      <button class="secondary-btn" type="button" @click="router.push('/documents')">进入文档库</button>
    </div>

    <div v-if="!documents.length && !loadingDocs" class="panel empty-state">
      <h3>还没有上传记录</h3>
      <p>从上方选择文档开始，支持 PDF / Markdown / TXT。</p>
    </div>
    <DocumentTable
      v-else
      :documents="documents.slice(0, 8)"
      :loading="loadingDocs"
      @delete="removeDocument"
      @chat="askDocument"
    />
  </div>
</template>

<style scoped>
.upload-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(300px, 0.75fr);
  gap: 18px;
}

.upload-panel {
  padding: 18px;
}

.upload-tips {
  display: grid;
  gap: 9px;
  padding: 18px 6px 2px;
}

.upload-tips span {
  display: flex;
  align-items: center;
  gap: 9px;
  color: #776d89;
  font-size: 12px;
}

.upload-tips b {
  display: grid;
  flex: 0 0 auto;
  width: 19px;
  height: 19px;
  place-items: center;
  border-radius: 50%;
  color: var(--violet-800);
  background: var(--violet-100);
  font-size: 10px;
}

.queue-panel {
  display: flex;
  flex-direction: column;
  min-height: 430px;
  padding: 22px;
}

.queue-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.queue-head h2,
.recent-head h2 {
  margin: 0 0 5px;
  font-size: 17px;
  letter-spacing: -0.02em;
}

.queue-head p,
.recent-head p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.text-btn {
  border: 0;
  color: var(--violet-700);
  background: transparent;
  cursor: pointer;
  font-size: 12px;
}

.queue-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: #a198b2;
}

.queue-empty svg {
  font-size: 30px;
}

.queue-empty p {
  margin: 0;
  font-size: 12px;
}

.queue-list {
  display: grid;
  gap: 8px;
  max-height: 330px;
  margin-top: 16px;
  overflow: auto;
}

.queue-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px;
  border: 1px solid #ede8f6;
  border-radius: 12px;
  background: #fbfaff;
}

.queue-icon {
  display: grid;
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  place-items: center;
  border-radius: 9px;
  color: var(--violet-700);
  background: var(--violet-100);
}

.queue-icon.uploading svg {
  animation: spin 1s linear infinite;
}

.queue-icon.success {
  color: var(--success);
  background: #e9f8f1;
}

.queue-icon.error {
  color: var(--danger);
  background: #fff1f4;
}

.queue-info {
  min-width: 0;
}

.queue-info strong {
  display: block;
  overflow: hidden;
  color: #3b3050;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-info small {
  display: block;
  margin-top: 3px;
  color: #948aa6;
  font-size: 10px;
}

.queue-foot {
  margin-top: auto;
  padding-top: 14px;
  border-top: 1px solid #f0ecf7;
  color: #9b91ad;
  font-size: 11px;
  line-height: 1.6;
}

.recent-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  margin: 28px 2px 14px;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 900px) {
  .upload-grid {
    grid-template-columns: 1fr;
  }

  .queue-panel {
    min-height: 240px;
  }
}
</style>
