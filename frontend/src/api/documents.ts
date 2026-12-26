import { apiRequest } from './client'
import type { DocumentItem } from './types'

export function listDocumentsApi(): Promise<DocumentItem[]> {
  return apiRequest<DocumentItem[]>('/api/documents')
}

export function uploadDocumentApi(file: File): Promise<DocumentItem> {
  const form = new FormData()
  form.append('file', file)
  return apiRequest<DocumentItem>('/api/documents', {
    method: 'POST',
    body: form,
  })
}

export function deleteDocumentApi(id: number): Promise<void> {
  return apiRequest<void>(`/api/documents/${id}`, { method: 'DELETE' })
}
