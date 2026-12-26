<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { AgentStep } from '@/api/types'

const props = defineProps<{ steps: AgentStep[]; live?: boolean }>()
const expanded = ref(Boolean(props.live))

watch(
  () => props.steps.length,
  (count) => {
    if (props.live && count > 0) expanded.value = true
  },
)

const formattedSteps = computed(() =>
  props.steps.map((step) => ({
    ...step,
    argsText: JSON.stringify(step.args || {}, null, 0),
  })),
)
</script>

<template>
  <div v-if="steps.length" class="trace-panel">
    <button class="trace-toggle" type="button" @click="expanded = !expanded">
      <span class="trace-dot" :class="{ live }"></span>
      <span>Agent 轨迹 · {{ steps.length }} 步工具调用</span>
      <span class="chevron" :class="{ open: expanded }">⌄</span>
    </button>
    <div v-if="expanded" class="trace-body">
      <div v-for="(step, index) in formattedSteps" :key="`${step.step_no}-${index}`" class="trace-step">
        <div class="step-index">{{ step.step_no }}</div>
        <div class="step-content">
          <div class="step-head">
            <code>{{ step.tool }}</code>
            <span v-if="step.error" class="step-failed">失败</span>
            <span v-else class="step-ok">完成</span>
            <small>{{ step.elapsed_ms }} ms</small>
          </div>
          <div class="step-args">{{ step.argsText }}</div>
          <div v-if="step.error" class="step-error">{{ step.error }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.trace-panel {
  overflow: hidden;
  margin-top: 8px;
  border: 1px solid #e7e0f5;
  border-radius: 12px;
  background: #fbfaff;
}

.trace-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 9px 12px;
  border: 0;
  color: #5c5174;
  background: transparent;
  cursor: pointer;
  font-size: 12px;
  text-align: left;
}

.trace-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #9a8eb3;
}

.trace-dot.live {
  background: var(--violet-600);
  box-shadow: 0 0 0 4px rgba(118, 80, 214, 0.12);
}

.chevron {
  margin-left: auto;
  transition: transform 0.18s ease;
}

.chevron.open {
  transform: rotate(180deg);
}

.trace-body {
  display: grid;
  gap: 10px;
  padding: 4px 12px 12px;
}

.trace-step {
  display: flex;
  gap: 10px;
}

.step-index {
  display: grid;
  flex: 0 0 auto;
  width: 21px;
  height: 21px;
  place-items: center;
  margin-top: 1px;
  border-radius: 50%;
  color: var(--violet-800);
  background: var(--violet-100);
  font-size: 11px;
  font-weight: 700;
}

.step-content {
  min-width: 0;
  flex: 1;
}

.step-head {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
}

.step-head code {
  color: #3d2a69;
  font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
  font-weight: 650;
}

.step-head small {
  margin-left: auto;
  color: #948aa8;
}

.step-ok {
  color: var(--success);
  font-size: 11px;
}

.step-failed,
.step-error {
  color: var(--danger);
  font-size: 11px;
}

.step-args {
  overflow: hidden;
  margin-top: 3px;
  color: #817790;
  font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.step-error {
  margin-top: 4px;
  line-height: 1.5;
}
</style>
