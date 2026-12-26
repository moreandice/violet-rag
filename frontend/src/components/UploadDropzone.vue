<script setup lang="ts">
import { ref } from 'vue'
import { UploadFilled } from '@element-plus/icons-vue'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{ (event: 'files', files: File[]): void }>()

const inputRef = ref<HTMLInputElement | null>(null)
const dragging = ref(false)

function openPicker(): void {
  if (!props.disabled) inputRef.value?.click()
}

function emitFiles(files: FileList | File[] | null): void {
  if (!files) return
  const list = Array.from(files)
  if (list.length) emit('files', list)
}

function onInputChange(event: Event): void {
  const input = event.target as HTMLInputElement
  emitFiles(input.files)
  input.value = ''
}

function onDrop(event: DragEvent): void {
  dragging.value = false
  if (props.disabled) return
  emitFiles(event.dataTransfer?.files || null)
}
</script>

<template>
  <div
    class="dropzone"
    :class="{ dragging, disabled }"
    role="button"
    tabindex="0"
    @click="openPicker"
    @keydown.enter.prevent="openPicker"
    @keydown.space.prevent="openPicker"
    @dragenter.prevent="dragging = true"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
  >
    <input
      ref="inputRef"
      class="hidden-input"
      type="file"
      multiple
      accept=".pdf,.md,.markdown,.txt"
      @change="onInputChange"
    />
    <div class="drop-icon"><UploadFilled /></div>
    <h3>把文档拖到这里，或点击选择文件</h3>
    <p>支持 PDF / Markdown / TXT，单个文件不超过 20 MB；后台自动解析、切块与向量化。</p>
    <span class="drop-cta">选择文件</span>
  </div>
</template>

<style scoped>
.dropzone {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 310px;
  padding: 38px 28px;
  border: 1.5px dashed #cfc2ee;
  border-radius: 22px;
  outline: none;
  background:
    radial-gradient(circle at 50% 0%, rgba(145, 114, 235, 0.12), transparent 55%),
    #fcfbff;
  cursor: pointer;
  transition: 0.2s ease;
}

.dropzone:hover,
.dropzone:focus-visible,
.dropzone.dragging {
  border-color: var(--violet-600);
  background: var(--violet-50);
  box-shadow: 0 0 0 4px rgba(118, 80, 214, 0.08);
}

.dropzone.disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.hidden-input {
  display: none;
}

.drop-icon {
  display: grid;
  width: 58px;
  height: 58px;
  place-items: center;
  border-radius: 18px;
  color: var(--violet-700);
  background: #fff;
  box-shadow: 0 10px 30px rgba(70, 43, 128, 0.12);
  font-size: 27px;
}

.dropzone h3 {
  margin: 20px 0 8px;
  font-size: 19px;
  letter-spacing: -0.02em;
}

.dropzone p {
  max-width: 520px;
  margin: 0;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.7;
  text-align: center;
}

.drop-cta {
  margin-top: 20px;
  padding: 9px 20px;
  border-radius: 11px;
  color: #fff;
  background: var(--violet-700);
  font-size: 14px;
  font-weight: 650;
}
</style>
