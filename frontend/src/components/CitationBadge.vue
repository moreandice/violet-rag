<script setup lang="ts">
import { computed } from 'vue'
import type { Citation } from '@/api/types'

const props = defineProps<{ chunkId: number; citations: Citation[] }>()
const citation = computed(() => props.citations.find((item) => item.chunk_id === props.chunkId))
const location = computed(() => {
  const item = citation.value
  if (!item) return ''
  const page = item.page_no ? `第 ${item.page_no} 页 · ` : ''
  return `${page}片段 #${item.seq} · 相似度 ${Math.max(0, Math.min(1, item.score)).toFixed(2)}`
})
</script>

<template>
  <el-popover trigger="click" placement="top" :width="430" popper-class="citation-popover">
    <template #reference>
      <button class="cite-badge" :class="{ invalid: !citation }" type="button" :title="`查看证据 chunk #${chunkId}`">
        [{{ chunkId }}]
      </button>
    </template>
    <div v-if="citation" class="cite-card">
      <div class="cite-head">
        <strong>{{ citation.filename }}</strong>
        <span>chunk #{{ citation.chunk_id }}</span>
      </div>
      <div class="cite-meta">{{ location }}</div>
      <p class="cite-text">{{ citation.snippet || citation.text }}</p>
      <div class="cite-foot">来源已通过本轮工具证据校验</div>
    </div>
    <div v-else class="cite-card invalid-card">
      <strong>未找到对应证据</strong>
      <p>该引用标记没有出现在本轮 Agent 检索到的 chunk 中，系统不会把它列为可信引用。</p>
    </div>
  </el-popover>
</template>

<style scoped>
.cite-badge {
  display: inline-flex;
  align-items: center;
  margin: 0 2px;
  padding: 1px 6px;
  border: 1px solid #d8c9fa;
  border-radius: 6px;
  color: #5e38ad;
  background: #f3eeff;
  cursor: pointer;
  font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
  font-size: 0.78em;
  line-height: 1.45;
  vertical-align: 1px;
}

.cite-badge:hover {
  border-color: var(--violet-500);
  background: #eae2ff;
}

.cite-badge.invalid {
  border-color: #f0cbd2;
  color: #a44a5a;
  background: #fff3f5;
  text-decoration: line-through;
}

.cite-card {
  padding: 3px 2px;
}

.cite-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.cite-head strong {
  overflow: hidden;
  color: #2c2042;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cite-head span {
  flex: 0 0 auto;
  color: #6d5a9c;
  font-family: "JetBrains Mono", Consolas, monospace;
  font-size: 11px;
}

.cite-meta {
  margin: 5px 0 10px;
  color: #9287a6;
  font-size: 11px;
}

.cite-text {
  max-height: 260px;
  overflow: auto;
  margin: 0;
  padding: 10px 12px;
  border-radius: 9px;
  color: #40364f;
  background: #f7f4fd;
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
}

.cite-foot {
  margin-top: 9px;
  color: #7d6aab;
  font-size: 11px;
}

.invalid-card p {
  margin: 8px 0 0;
  color: #8a6570;
  font-size: 12px;
  line-height: 1.65;
}
</style>
