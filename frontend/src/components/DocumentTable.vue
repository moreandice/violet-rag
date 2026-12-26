<script setup lang="ts">
import type { DocumentItem } from '@/api/types'

defineProps<{ documents: DocumentItem[]; loading?: boolean }>()
const emit = defineEmits<{
  (event: 'delete', document: DocumentItem): void
  (event: 'chat', document: DocumentItem): void
}>()

const statusLabels: Record<string, { label: string; tone: string }> = {
  pending: { label: '等待处理', tone: 'pending' },
  processing: { label: '解析与向量化中', tone: 'processing' },
  ready: { label: '可检索', tone: 'ready' },
  failed: { label: '处理失败', tone: 'failed' },
}

function statusOf(status: string): { label: string; tone: string } {
  return statusLabels[status] || { label: status, tone: 'pending' }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}
</script>

<template>
  <div class="doc-table" :class="{ loading }">
    <div class="doc-head">
      <span>文档</span>
      <span>大小</span>
      <span>切片</span>
      <span>状态</span>
      <span>上传时间</span>
      <span>操作</span>
    </div>
    <div v-for="doc in documents" :key="doc.id" class="doc-row">
      <div class="doc-name">
        <span class="file-badge">{{ (doc.filename.split('.').pop() || '?').toUpperCase().slice(0, 4) }}</span>
        <div>
          <strong :title="doc.filename">{{ doc.filename }}</strong>
          <small v-if="doc.error" class="doc-error" :title="doc.error">{{ doc.error }}</small>
          <small v-else>{{ doc.content_type || '文档' }}</small>
        </div>
      </div>
      <span class="cell-muted">{{ formatSize(doc.size_bytes) }}</span>
      <span class="cell-muted">{{ doc.chunk_count }} 块</span>
      <span class="status-pill" :class="statusOf(doc.status).tone">
        <i></i>{{ statusOf(doc.status).label }}
      </span>
      <span class="cell-muted">{{ formatDate(doc.created_at) }}</span>
      <div class="doc-actions">
        <button
          class="action-btn"
          type="button"
          :disabled="doc.status !== 'ready'"
          @click="emit('chat', doc)"
        >
          问答
        </button>
        <button class="action-btn danger" type="button" @click="emit('delete', doc)">删除</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.doc-table {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: #fff;
  transition: opacity 0.2s;
}

.doc-table.loading {
  opacity: 0.62;
}

.doc-head,
.doc-row {
  display: grid;
  grid-template-columns: minmax(240px, 2fr) 90px 78px 150px 125px 112px;
  gap: 14px;
  align-items: center;
  padding: 12px 18px;
}

.doc-head {
  color: #8b819e;
  background: #faf9fd;
  font-size: 11px;
  font-weight: 650;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.doc-row {
  border-top: 1px solid #f0ecf7;
  font-size: 13px;
}

.doc-name {
  display: flex;
  align-items: center;
  gap: 11px;
  min-width: 0;
}

.file-badge {
  display: grid;
  flex: 0 0 auto;
  width: 40px;
  height: 40px;
  place-items: center;
  border-radius: 11px;
  color: var(--violet-800);
  background: var(--violet-100);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.03em;
}

.doc-name > div {
  min-width: 0;
}

.doc-name strong {
  display: block;
  overflow: hidden;
  color: #302642;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-name small {
  display: block;
  overflow: hidden;
  max-width: 340px;
  margin-top: 3px;
  color: #9a91ab;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-name small.doc-error {
  color: var(--danger);
}

.cell-muted {
  color: #7f758f;
  font-size: 12px;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: fit-content;
  padding: 4px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.status-pill i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.status-pill.pending {
  color: var(--warning);
  background: #fff7e9;
}

.status-pill.processing {
  color: var(--violet-700);
  background: var(--violet-100);
}

.status-pill.processing i {
  animation: pulse 1.2s infinite;
}

.status-pill.ready {
  color: var(--success);
  background: #ebf8f2;
}

.status-pill.failed {
  color: var(--danger);
  background: #fff1f4;
}

.doc-actions {
  display: flex;
  gap: 5px;
}

.action-btn {
  padding: 5px 8px;
  border: 0;
  border-radius: 7px;
  color: var(--violet-700);
  background: transparent;
  cursor: pointer;
  font-size: 12px;
}

.action-btn:hover:not(:disabled) {
  background: var(--violet-100);
}

.action-btn:disabled {
  cursor: not-allowed;
  opacity: 0.35;
}

.action-btn.danger {
  color: #b54a5d;
}

.action-btn.danger:hover {
  background: #fff0f3;
}

@keyframes pulse {
  50% {
    opacity: 0.3;
  }
}

@media (max-width: 920px) {
  .doc-head {
    display: none;
  }

  .doc-row {
    grid-template-columns: 1fr auto;
    gap: 10px;
    padding: 16px;
  }

  .doc-row > .cell-muted,
  .doc-row > .status-pill {
    grid-column: 1;
  }

  .doc-actions {
    grid-column: 2;
    grid-row: 1;
  }
}
</style>
