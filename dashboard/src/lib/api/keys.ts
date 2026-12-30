/**
 * The query keys.
 *
 * One module, so no page hand-builds a key string — a hand-built key
 * is a key that is subtly different from the one the cache was
 * written under, and the symptom is a list that never refreshes.
 *
 * Every list key carries its filters; every detail key carries its
 * id. The filters are a frozen object so the key string is stable.
 */

export const queryKeys = {
  health: ['health'] as const,
  overview: (range: number) => ['overview', { range }] as const,
  config: ['config'] as const,
  knowledgeBases: ['knowledge-bases'] as const,
  knowledgeBase: (kbId: string) => ['knowledge-base', kbId] as const,
  documents: (filters: Record<string, unknown>) =>
    ['documents', Object.freeze({ ...filters })] as const,
  document: (docId: string) => ['document', docId] as const,
  documentChunks: (docId: string, filters: Record<string, unknown>) =>
    ['document-chunks', docId, Object.freeze({ ...filters })] as const,
  jobs: (filters: Record<string, unknown>) =>
    ['jobs', Object.freeze({ ...filters })] as const,
  job: (jobId: string) => ['job', jobId] as const,
  events: (filters: Record<string, unknown>) =>
    ['events', Object.freeze({ ...filters })] as const,
  event: (eventId: number) => ['event', eventId] as const,
  keys: ['api-keys'] as const,
};
