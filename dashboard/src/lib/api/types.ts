/**
 * The shape of the backend's JSON.
 *
 * These are hand-written rather than generated. The backend is still
 * moving, a generated client turns every backend tweak into a
 * dashboard rebuild, and it would put a code-generation step in a
 * release pipeline that currently runs ruff, mypy, pytest and a
 * wheel smoke test. A CI job diffs the *route list* against
 * `routes.ts`, which catches the drift that actually costs.
 */

export interface KnowledgeBase {
  kb_id: string;
  name: string;
  description: string | null;
  created_at: number;
  updated_at: number;
  document_count: number;
  chunk_count: number;
  failed_count: number;
  pending_count: number;
}

export interface DocumentRecord {
  doc_id: string;
  kb_id: string | null;
  kb_name: string | null;
  filename: string | null;
  mime_type: string | null;
  size_bytes: number | null;
  page_count: number | null;
  status: 'pending' | 'running' | 'complete' | 'failed';
  chunk_count: number | null;
  chunking_mode: string | null;
  chunking_strategy: string | null;
  error: string | null;
  job_id: string | null;
  ingest_run_id: string | null;
  request_id: string | null;
  duration_ms: number | null;
  /** Whether the original bytes were retained, so it can be re-processed
   *  without being uploaded again. */
  source_available: boolean;
  created_at: number;
  updated_at: number;
}

export interface ChunkRecord {
  chunk_id: string;
  doc_id: string;
  text: string;
  filename: string;
  page_number: number | null;
  section_index: number | null;
  section_path: string[];
  element_type: string;
  is_parent: boolean;
  parent_id: string | null;
  chunking_strategy: string;
  kb_id: string | null;
}

export interface JobRecord {
  job_id: string;
  doc_id: string | null;
  status: 'pending' | 'running' | 'complete' | 'failed';
  chunks_written: number | null;
  error: string | null;
  created_at: number;
  updated_at: number;
  claimed_by: string | null;
  claimed_at: number | null;
  attempts: number;
  ocr_failures: number;
  skipped_elements: number;
  skipped_reasons: string | null;
  next_attempt_at: number | null;
  request_id: string | null;
  filename: string | null;
}

export interface EventRecord {
  event_id: number;
  request_id: string;
  parent_event_id: number | null;
  stage: string;
  operation: string | null;
  status: 'ok' | 'error';
  started_at: number;
  duration_ms: number | null;
  error_type: string | null;
  error_message: string | null;
  attributes: Record<string, unknown> | null;
  process: string | null;
  created_at: number;
}

/** How complete the recorded telemetry is.
 *
 *  `incomplete` is the field that matters: it says the traces may be
 *  missing spans, and the UI shows that rather than presenting a
 *  partial trace as the whole story. */
export interface TelemetryStatus {
  enabled: boolean;
  dropped_events: number;
  write_failures: number;
  recorded_events: number;
  incomplete: boolean;
}

export interface Overview {
  generated_at: number;
  range_seconds: number;
  totals: {
    documents: number;
    knowledge_bases: number;
    chunks: number;
    jobs: number;
    retrieval_requests: number;
  };
  ingestion: {
    total: number;
    complete: number;
    failed: number;
    running: number;
    pending: number;
    success_rate: number;
    avg_duration_ms: number;
  };
  retrieval: {
    requests: number;
    avg_latency_ms: number;
    p50_ms: number;
    p95_ms: number;
    error_rate: number;
  };
  documents_by_kb: Array<{ kb_id: string; name: string; documents: number }>;
  recent: {
    documents: DocumentRecord[];
    events: EventRecord[];
  };
  errors: EventRecord[];
  telemetry: TelemetryStatus;
}

export interface AppConfig {
  effective: Record<string, unknown>;
  capabilities: {
    storage: Record<string, 'supported' | 'read-only' | 'planned'>;
    runtime_reconfiguration: string;
    metadata_editor: string;
    api_key_management: string;
    source_retention: string;
    observability: string;
  };
  vector_db: string;
}

export interface ApiKeyRecord {
  key_id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: number;
  last_used_at: number | null;
  revoked_at: number | null;
  revoked: boolean;
}

export interface SearchResult {
  rank: number;
  score: number;
  score_type: string;
  chunk_id: string;
  doc_id: string;
  text: string;
  page_number: number | null;
  section_index: number | null;
  section_path: string[];
  element_type: string;
  chunking_strategy: string;
  is_parent: boolean;
  parent_id: string | null;
  parent_text: string | null;
  parent_page_number: number | null;
  parent_section_path: string[];
  kb_id: string | null;
}

export interface SearchResponse {
  query: string;
  top_k: number;
  rerank: boolean;
  hybrid: boolean;
  score_type: string;
  rerank_available: boolean;
  count: number;
  corpus_chunks: number | null;
  took_ms: number;
  kb_id: string | null;
  kb_ids: string[] | null;
  doc_ids: string[] | null;
  request_id: string | null;
  results: SearchResult[];
}

export interface HealthResponse {
  status: 'ok' | 'degraded';
  db: boolean;
  embedder: boolean;
  vector_db_type: string;
  auth_required: boolean;
}

export interface MetadataFilter {
  element_type?: string[];
  chunking_strategy?: string[];
  page_number?: number[];
  min_page?: number;
  max_page?: number;
}

export interface ListResponse<T> {
  total: number;
  limit: number;
  offset: number;
}
