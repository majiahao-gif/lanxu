import client from './client'
import type { SearchHit } from './documents'
import type { MemoryHit } from './memories'

interface Wrapped<T> {
  code: number
  message: string
  data: T
}

export interface GlobalSearchResult {
  verified_field?: { text: string; answered: boolean; cited: string[]; reason: string }
  evidence_id?: string
  trace?: { stop: string; missing: string[]; rounds: { hop: number; added: string[] }[] }
  mode?: string
  cache?: string
  rank_profile?: { device: string; batch?: number; queue_ms?: number; gpu_batch_ms?: number }
  failed?: string[]
  timing_ms?: { prepare: number; retrieval: number; queue?: number }
  documents: SearchHit[]
  images: SearchHit[]
  memories: MemoryHit[]
}

export const searchApi = {
  feedback(kind: string, ref?: string) {
    return client.post('/evidence/feedback?kind=' + kind + (ref ? '&ref=' + ref : ''))
  },
  global(q: string, topK = 8, mode = 'auto', signal?: AbortSignal) {
    const params = new URLSearchParams({ q, mode, top_k: String(topK) })
    return client.get<unknown, Wrapped<GlobalSearchResult>>(`/search?${params.toString()}`, { signal })
  },
}
