<script setup lang="ts">
import { computed } from 'vue'
import AgentTracePanel from '@/components/AgentTracePanel.vue'
import CitationBadge from '@/components/CitationBadge.vue'
import type { UiMessage } from '@/api/types'

type Segment =
  | { kind: 'text'; text: string }
  | { kind: 'citation'; chunkId: number }

const props = defineProps<{ message: UiMessage }>()

const segments = computed<Segment[]>(() => {
  const result: Segment[] = []
  const regex = /\[chunk:(\d+)\]/g
  const content = props.message.content || ''
  let lastIndex = 0
  for (const match of content.matchAll(regex)) {
    const index = match.index ?? 0
    if (index > lastIndex) result.push({ kind: 'text', text: content.slice(lastIndex, index) })
    result.push({ kind: 'citation', chunkId: Number(match[1]) })
    lastIndex = index + match[0].length
  }
  if (lastIndex < content.length) result.push({ kind: 'text', text: content.slice(lastIndex) })
  return result
})
</script>

<template>
  <div class="message-row" :class="message.role">
    <div class="avatar" aria-hidden="true">{{ message.role === 'user' ? '我' : 'V' }}</div>
    <div class="message-column">
      <div class="message-card">
        <div v-if="message.role === 'assistant' && message.streaming && !message.content" class="thinking">
          <span></span><span></span><span></span>
          <small>Agent 正在判断是否需要检索…</small>
        </div>
        <div class="message-text">
          <template v-for="(segment, index) in segments" :key="index">
            <CitationBadge
              v-if="segment.kind === 'citation'"
              :chunk-id="segment.chunkId"
              :citations="message.citations"
            />
            <span v-else>{{ segment.text }}</span>
          </template>
          <span v-if="message.streaming && message.content" class="stream-cursor"></span>
        </div>
      </div>

      <div v-if="message.error" class="message-error">
        <strong>回答失败</strong>
        <span>{{ message.error }}</span>
      </div>

      <AgentTracePanel
        v-if="message.role === 'assistant' && message.steps.length"
        :steps="message.steps"
        :live="message.streaming"
      />

      <div
        v-if="message.role === 'assistant' && message.citations.length"
        class="evidence-strip"
      >
        <span class="evidence-label">已校验 {{ message.citations.length }} 个证据</span>
        <span
          v-for="citation in message.citations"
          :key="citation.chunk_id"
          class="evidence-file"
          :title="citation.filename"
        >
          {{ citation.filename }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.message-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.message-row.user {
  flex-direction: row-reverse;
}

.avatar {
  display: grid;
  flex: 0 0 auto;
  width: 32px;
  height: 32px;
  place-items: center;
  margin-top: 2px;
  border-radius: 10px;
  color: #fff;
  background: linear-gradient(145deg, var(--violet-600), var(--violet-900));
  font-size: 12px;
  font-weight: 750;
  box-shadow: 0 6px 14px rgba(76, 44, 134, 0.18);
}

.message-row.user .avatar {
  color: var(--violet-800);
  background: var(--violet-100);
  box-shadow: none;
}

.message-column {
  display: flex;
  flex-direction: column;
  min-width: 0;
  max-width: min(760px, calc(100% - 44px));
}

.message-row.user .message-column {
  align-items: flex-end;
}

.message-card {
  padding: 12px 15px;
  border: 1px solid #ebe5f6;
  border-radius: 4px 16px 16px 16px;
  background: #fff;
  box-shadow: 0 5px 18px rgba(53, 32, 94, 0.045);
}

.message-row.user .message-card {
  border-color: transparent;
  border-radius: 16px 4px 16px 16px;
  color: #fff;
  background: linear-gradient(135deg, #6d48c9, #543096);
  box-shadow: 0 8px 20px rgba(84, 48, 150, 0.18);
}

.message-text {
  color: inherit;
  font-size: 14px;
  line-height: 1.78;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.thinking {
  display: flex;
  align-items: center;
  gap: 4px;
  color: var(--muted);
}

.thinking span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--violet-500);
  animation: pulse 1.1s infinite ease-in-out;
}

.thinking span:nth-child(2) {
  animation-delay: 0.14s;
}

.thinking span:nth-child(3) {
  animation-delay: 0.28s;
}

.thinking small {
  margin-left: 6px;
  font-size: 12px;
}

.stream-cursor {
  display: inline-block;
  width: 2px;
  height: 1.05em;
  margin-left: 3px;
  vertical-align: -2px;
  background: var(--violet-600);
  animation: blink 0.9s steps(2) infinite;
}

.message-error {
  display: flex;
  gap: 8px;
  margin-top: 8px;
  padding: 9px 12px;
  border: 1px solid #f2d4da;
  border-radius: 10px;
  color: #9b3e50;
  background: #fff5f7;
  font-size: 12px;
  line-height: 1.55;
}

.evidence-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}

.evidence-label {
  color: #887d9c;
  font-size: 11px;
}

.evidence-file {
  overflow: hidden;
  max-width: 190px;
  padding: 2px 8px;
  border: 1px solid #e1d7f6;
  border-radius: 999px;
  color: #6e589d;
  background: #f8f5ff;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@keyframes pulse {
  0%,
  80%,
  100% {
    opacity: 0.35;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-2px);
  }
}

@keyframes blink {
  50% {
    opacity: 0;
  }
}
</style>
