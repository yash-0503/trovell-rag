/**
 * The API client.
 *
 * The dashboard is served by the same FastAPI app as the API, so the
 * requests are same-origin and relative: no CORS, no base URL to
 * configure.
 *
 * The API key lives in memory by default. It is read from
 * `sessionStorage` at call time — not at module load — so a key that
 * is entered, changed or cleared takes effect immediately. It is
 * never written to `localStorage`, never put in a URL and never
 * logged.
 */

import type {
  ApiKeyRecord,
  AppConfig,
  ChunkRecord,
  DocumentRecord,
  EventRecord,
  HealthResponse,
  JobRecord,
  KnowledgeBase,
  ListResponse,
  MetadataFilter,
  Overview,
  SearchResponse,
  TelemetryStatus,
} from './types';

const KEY_STORAGE = 'trovell.apiKey';

/**
 * The key, in memory.
 *
 * The default is memory-only: the key is used for this page and
 * forgotten when it closes. A reader who asks for it to be kept gets
 * it in `sessionStorage`, which dies with the tab — not
 * `localStorage`, which would leave it on the machine.
 */
let memoryKey: string | null = null;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly fieldErrors?: Record<string, string[]>;

  constructor(
    status: number,
    code: string,
    detail: string,
    requestId?: string,
    fieldErrors?: Record<string, string[]>,
  ) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.fieldErrors = fieldErrors;
  }

  /** Whether the key is missing or wrong — the app opens the connect
   *  gate when it sees this. */
  get isUnauthorized() {
    return this.status === 401;
  }
}

/** Read the API key.
 *
 *  Read at call time rather than cached at module load, because the
 *  key can change while the app is open. */
export function getApiKey(): string | null {
  if (memoryKey) return memoryKey;
  if (typeof window === 'undefined') return null;
  try {
    return window.sessionStorage.getItem(KEY_STORAGE);
  } catch {
    // A browser with storage disabled is a browser the key cannot be
    // kept in — the connection simply has to be made again.
    return null;
  }
}

/** Set the key.
 *
 *  `remember` decides whether it also goes into `sessionStorage`. */
export function setApiKey(key: string, remember: boolean): void {
  memoryKey = key;
  try {
    if (remember) {
      window.sessionStorage.setItem(KEY_STORAGE, key);
    } else {
      window.sessionStorage.removeItem(KEY_STORAGE);
    }
  } catch {
    // Storage refused it; the key stays in memory for this page.
  }
}

export function forgetApiKey(): void {
  memoryKey = null;
  try {
    window.sessionStorage.removeItem(KEY_STORAGE);
  } catch {
    // Nothing to forget.
  }
}

function errorCode(status: number): string {
  switch (status) {
    case 401:
      return 'unauthorized';
    case 403:
      return 'forbidden';
    case 404:
      return 'not_found';
    case 409:
      return 'conflict';
    case 413:
      return 'payload_too_large';
    case 422:
      return 'validation';
    default:
      return status >= 500 ? 'server_error' : 'error';
  }
}

function fieldErrorsOf(body: unknown): Record<string, string[]> | undefined {
  if (!body || typeof body !== 'object') return undefined;
  const detail = (body as { detail?: unknown }).detail;
  if (!Array.isArray(detail)) return undefined;
  const errors: Record<string, string[]> = {};
  for (const item of detail) {
    if (!item || typeof item !== 'object') continue;
    const record = item as { loc?: unknown[]; msg?: string };
    const location = Array.isArray(record.loc) ? record.loc.join('.') : '';
    if (!record.msg) continue;
    if (location) {
      errors[location] = [...(errors[location] ?? []), record.msg];
    }
  }
  return Object.keys(errors).length ? errors : undefined;
}

type QueryValue = string | number | boolean | undefined | null | string[];

export async function apiFetch<T>(
  path: string,
  init: RequestInit & { query?: Record<string, QueryValue> } = {},
): Promise<T> {
  const { query, ...rest } = init;

  let url = path;
  if (query) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '') continue;
      if (Array.isArray(value)) {
        for (const item of value) params.append(key, item);
      } else {
        params.append(key, String(value));
      }
    }
    const encoded = params.toString();
    if (encoded) url += `?${encoded}`;
  }

  const headers = new Headers(rest.headers);
  const key = getApiKey();
  if (key) headers.set('Authorization', `Bearer ${key}`);
  if (rest.body && !(rest.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }

  let response: Response;
  try {
    response = await fetch(url, { ...rest, headers });
  } catch (cause) {
    throw new ApiError(
      0,
      'network',
      `could not reach the server (${url}). Is it still running?`,
    );
  }

  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    const detail =
      body && typeof body === 'object' && 'detail' in body
        ? String((body as { detail: unknown }).detail)
        : response.statusText || `HTTP ${response.status}`;
    throw new ApiError(
      response.status,
      errorCode(response.status),
      detail,
      response.headers.get('X-Request-ID') ?? undefined,
      fieldErrorsOf(body),
    );
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    return text as unknown as T;
  }
}

/* -- the API -- */

export const api = {
  health: () => apiFetch<HealthResponse>('/health'),

  knowledgeBases: () =>
    apiFetch<{ knowledge_bases: KnowledgeBase[]; count: number }>('/api/knowledge-bases'),

  createKnowledgeBase: (name: string, description?: string) =>
    apiFetch<{ knowledge_base: KnowledgeBase }>('/api/knowledge-bases', {
      method: 'POST',
      body: JSON.stringify({ name, description }),
    }),

  knowledgeBase: (kbId: string) =>
    apiFetch<{ knowledge_base: KnowledgeBase }>(`/api/knowledge-bases/${kbId}`),

  updateKnowledgeBase: (kbId: string, fields: { name?: string; description?: string }) =>
    apiFetch<{ knowledge_base: KnowledgeBase }>(`/api/knowledge-bases/${kbId}`, {
      method: 'PATCH',
      body: JSON.stringify(fields),
    }),

  deleteKnowledgeBase: (kbId: string, cascade = false) =>
    apiFetch<{ deleted: boolean; kb_id: string; documents_deleted: number }>(
      `/api/knowledge-bases/${kbId}`,
      { method: 'DELETE', query: cascade ? { cascade: 'true' } : undefined },
    ),

  reindexKnowledgeBase: (kbId: string) =>
    apiFetch<{ kb_id: string; queued: number; documents: string[]; skipped: unknown[] }>(
      `/api/knowledge-bases/${kbId}/reindex`,
      { method: 'POST' },
    ),

  documents: (params: Record<string, QueryValue>) =>
    apiFetch<ListResponse<DocumentRecord> & { documents: DocumentRecord[] }>('/api/documents', {
      query: params,
    }),

  document: (docId: string, params: Record<string, QueryValue> = {}) =>
    apiFetch<{
      document: DocumentRecord;
      chunks: ChunkRecord[];
      chunk_total: number;
    }>(`/api/documents/${docId}`, { query: params }),

  documentChunks: (docId: string, params: Record<string, QueryValue>) =>
    apiFetch<{ chunks: ChunkRecord[] }>(`/api/documents/${docId}/chunks`, { query: params }),

  uploadDocument: (form: FormData) =>
    apiFetch<{ job_id: string; doc_id: string; document: DocumentRecord }>('/api/documents', {
      method: 'POST',
      body: form,
    }),

  reprocessDocument: (docId: string, form: FormData) =>
    apiFetch<{ job_id: string; doc_id: string }>(`/api/documents/${docId}/reprocess`, {
      method: 'POST',
      body: form,
    }),

  retryDocument: (docId: string, form: FormData) =>
    apiFetch<{ job_id: string; doc_id: string }>(`/api/documents/${docId}/retry`, {
      method: 'POST',
      body: form,
    }),

  deleteDocument: (docId: string) =>
    apiFetch<{ deleted: boolean; doc_id: string; chunks_deleted: number }>(
      `/api/documents/${docId}`,
      { method: 'DELETE' },
    ),

  moveDocument: (docId: string, kbId: string) =>
    apiFetch<{ document: DocumentRecord }>(`/api/documents/${docId}`, {
      method: 'PATCH',
      body: JSON.stringify({ kb_id: kbId }),
    }),

  jobs: (params: Record<string, QueryValue>) =>
    apiFetch<ListResponse<JobRecord> & { jobs: JobRecord[] }>('/api/jobs', { query: params }),

  job: (jobId: string) => apiFetch<{ job: JobRecord }>(`/api/jobs/${jobId}`),

  events: (params: Record<string, QueryValue>) =>
    apiFetch<ListResponse<EventRecord> & { events: EventRecord[]; telemetry: TelemetryStatus }>(
      '/api/events',
      { query: params },
    ),

  event: (eventId: number) =>
    apiFetch<{
      event: EventRecord;
      request: { events: EventRecord[] };
      telemetry: TelemetryStatus;
    }>(`/api/events/${eventId}`),

  overview: (rangeSeconds = 86400) =>
    apiFetch<Overview>('/api/stats/overview', { query: { range_seconds: rangeSeconds } }),

  config: () => apiFetch<AppConfig>('/api/config'),

  keys: () =>
    apiFetch<{
      keys: ApiKeyRecord[];
      env_key_configured: boolean;
      management_enabled: boolean;
    }>('/api/keys'),

  createKey: (name: string, scopes?: string[]) =>
    apiFetch<{ key: ApiKeyRecord; api_key: string }>('/api/keys', {
      method: 'POST',
      body: JSON.stringify({ name, scopes }),
    }),

  revokeKey: (keyId: string) =>
    apiFetch<{ revoked: boolean; key: ApiKeyRecord }>(`/api/keys/${keyId}`, {
      method: 'DELETE',
    }),

  /**
   * The product's own search endpoint.
   *
   * Not a dashboard-specific one: the playground should exercise the
   * same search a user's own code does, or it would be testing
   * something else.
   */
  search: (body: {
    query: string;
    top_k?: number;
    rerank?: boolean;
    candidate_k?: number;
    score_threshold?: number;
    kb_id?: string;
    kb_ids?: string[];
    doc_ids?: string[];
    filters?: MetadataFilter;
  }) =>
    apiFetch<SearchResponse>('/search', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
};
