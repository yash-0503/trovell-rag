/**
 * The mocked API.
 *
 * The tests fulfil the API at the network boundary, so they do not
 * need the Python server at all. The fixtures are static JSON with
 * fixed ids and fixed timestamps — a test that depends on when it
 * ran is a test that fails sometimes.
 */

import type { Page, Route } from '@playwright/test';

export const KB_HANDBOOK = 'kb-handbook';
export const KB_POLICIES = 'kb-policies';
export const DOC_POLICY = 'doc-policy';
export const DOC_RETENTION = 'doc-retention';

const FIXED_TIME = 1_767_000_000;

export const knowledgeBases = [
  {
    kb_id: KB_HANDBOOK,
    name: 'Handbook',
    description: 'How we work',
    created_at: FIXED_TIME,
    updated_at: FIXED_TIME,
    document_count: 2,
    chunk_count: 412,
    failed_count: 0,
    pending_count: 0,
  },
  {
    kb_id: KB_POLICIES,
    name: 'Policies',
    description: 'The rules',
    created_at: FIXED_TIME,
    updated_at: FIXED_TIME,
    document_count: 1,
    chunk_count: 96,
    failed_count: 1,
    pending_count: 0,
  },
];

export const documents = [
  {
    doc_id: DOC_POLICY,
    kb_id: KB_HANDBOOK,
    kb_name: 'Handbook',
    filename: 'policy.pdf',
    mime_type: 'application/pdf',
    size_bytes: 182_344,
    page_count: 24,
    status: 'complete',
    chunk_count: 96,
    chunking_mode: 'balanced',
    chunking_strategy: 'baseline',
    error: null,
    job_id: 'job-policy',
    ingest_run_id: 'run-policy',
    request_id: 'req-policy',
    duration_ms: 8421.7,
    source_available: true,
    created_at: FIXED_TIME,
    updated_at: FIXED_TIME,
  },
  {
    doc_id: DOC_RETENTION,
    kb_id: KB_POLICIES,
    kb_name: 'Policies',
    filename: 'retention.docx',
    mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    size_bytes: 42_100,
    page_count: 6,
    status: 'failed',
    chunk_count: 0,
    chunking_mode: 'precise',
    chunking_strategy: 'structure_aware',
    error: 'No readable content: 6 page(s) unreadable (no_vision_or_ocr_adapter=6).',
    job_id: 'job-retention',
    ingest_run_id: null,
    request_id: 'req-retention',
    duration_ms: 1204.2,
    source_available: false,
    created_at: FIXED_TIME,
    updated_at: FIXED_TIME,
  },
];

export const chunks = [
  {
    chunk_id: 'chunk-1',
    doc_id: DOC_POLICY,
    text: 'The retention policy is ninety days. Documents are deleted after that.',
    filename: 'policy.pdf',
    page_number: 3,
    section_index: 2,
    section_path: ['Policy', 'Retention'],
    element_type: 'paragraph',
    is_parent: false,
    parent_id: null,
    chunking_strategy: 'baseline',
    kb_id: KB_HANDBOOK,
  },
  {
    chunk_id: 'chunk-2',
    doc_id: DOC_POLICY,
    text: 'A table of retention periods by record type.',
    filename: 'policy.pdf',
    page_number: 4,
    section_index: 2,
    section_path: ['Policy', 'Retention'],
    element_type: 'table',
    is_parent: false,
    parent_id: null,
    chunking_strategy: 'baseline',
    kb_id: KB_HANDBOOK,
  },
];

export const searchResults = {
  query: 'retention policy',
  top_k: 8,
  rerank: false,
  hybrid: true,
  score_type: 'rrf',
  rerank_available: false,
  count: 2,
  corpus_chunks: 508,
  took_ms: 41,
  kb_id: KB_HANDBOOK,
  kb_ids: null,
  doc_ids: null,
  request_id: 'req-search',
  results: [
    {
      rank: 1,
      score: 0.0324,
      score_type: 'rrf',
      chunk_id: 'chunk-1',
      doc_id: DOC_POLICY,
      text: 'The retention policy is ninety days. Documents are deleted after that.',
      page_number: 3,
      section_index: 2,
      section_path: ['Policy', 'Retention'],
      element_type: 'paragraph',
      chunking_strategy: 'baseline',
      is_parent: false,
      parent_id: null,
      parent_text: null,
      parent_page_number: null,
      parent_section_path: [],
      kb_id: KB_HANDBOOK,
    },
    {
      rank: 2,
      score: 0.0311,
      score_type: 'rrf',
      chunk_id: 'chunk-2',
      doc_id: DOC_POLICY,
      text: 'A table of retention periods by record type.',
      page_number: 4,
      section_index: 2,
      section_path: ['Policy', 'Retention'],
      element_type: 'table',
      chunking_strategy: 'baseline',
      is_parent: false,
      parent_id: null,
      parent_text: null,
      parent_page_number: null,
      parent_section_path: [],
      kb_id: KB_HANDBOOK,
    },
  ],
};

export const events = [
  {
    event_id: 1,
    request_id: 'req-policy',
    parent_event_id: null,
    stage: 'http',
    operation: 'POST /api/documents',
    status: 'ok',
    started_at: FIXED_TIME,
    duration_ms: 1204.5,
    error_type: null,
    error_message: null,
    attributes: { method: 'POST', status_code: 202 },
    process: 'api',
    created_at: FIXED_TIME,
  },
  {
    event_id: 2,
    request_id: 'req-policy',
    parent_event_id: null,
    stage: 'parse',
    operation: null,
    status: 'ok',
    started_at: FIXED_TIME + 0.1,
    duration_ms: 812.3,
    error_type: null,
    error_message: null,
    attributes: { elements: 24 },
    process: 'api',
    created_at: FIXED_TIME + 0.1,
  },
  {
    event_id: 3,
    request_id: 'req-search',
    parent_event_id: null,
    stage: 'vector_search',
    operation: null,
    status: 'ok',
    started_at: FIXED_TIME + 1,
    duration_ms: 18.4,
    error_type: null,
    error_message: null,
    attributes: { top_k: 8, candidates: 30 },
    process: 'api',
    created_at: FIXED_TIME + 1,
  },
];

const telemetry = {
  enabled: true,
  dropped_events: 0,
  write_failures: 0,
  recorded_events: events.length,
  incomplete: false,
};

/**
 * Fulfil the API at the network boundary.
 *
 * `authRequired` decides whether `/health` says the server wants a
 * key, which is what the connect gate keys off.
 */
export async function mockApi(page: Page, options: { authRequired?: boolean } = {}) {
  const authRequired = options.authRequired ?? false;

  await page.route('**/health', async (route: Route) => {
    await route.fulfill({
      json: {
        status: 'ok',
        db: true,
        embedder: true,
        vector_db_type: 'sqlite',
        auth_required: authRequired,
      },
    });
  });

  await page.route('**/api/knowledge-bases', async (route: Route) => {
    if (route.request().method() === 'POST') {
      await route.fulfill({
        json: { knowledge_base: { ...knowledgeBases[0], name: 'New' } },
        status: 201,
      });
      return;
    }
    await route.fulfill({ json: { knowledge_bases: knowledgeBases, count: knowledgeBases.length } });
  });

  await page.route(`**/api/knowledge-bases/${KB_HANDBOOK}`, async (route: Route) => {
    if (route.request().method() === 'DELETE') {
      await route.fulfill({
        json: { deleted: true, kb_id: KB_HANDBOOK, documents_deleted: 0 },
      });
      return;
    }
    await route.fulfill({ json: { knowledge_base: knowledgeBases[0] } });
  });

  await page.route('**/api/documents**', async (route: Route) => {
    const url = new URL(route.request().url());
    if (route.request().method() === 'POST') {
      await route.fulfill({
        json: { job_id: 'job-new', doc_id: 'doc-new', document: documents[0] },
        status: 202,
      });
      return;
    }
    await route.fulfill({
      json: { documents, total: documents.length, limit: 25, offset: 0 },
    });
  });

  await page.route(`**/api/documents/${DOC_POLICY}**`, async (route: Route) => {
    if (route.request().method() === 'DELETE') {
      await route.fulfill({
        json: { deleted: true, doc_id: DOC_POLICY, chunks_deleted: 96 },
      });
      return;
    }
    await route.fulfill({
      json: { document: documents[0], chunks, chunk_total: chunks.length },
    });
  });

  // One handler for both the list and the detail: a glob for the
  // list would also match `/api/events/3`, and the detail would
  // then be answered with the list's shape.
  await page.route('**/api/events**', async (route: Route) => {
    const url = new URL(route.request().url());
    const detail = url.pathname.match(/\/api\/events\/(\d+)$/);
    if (detail) {
      const event = events.find((item) => item.event_id === Number(detail[1]));
      await route.fulfill({
        json: {
          event,
          request: {
            events: events.filter((item) => item.request_id === event?.request_id),
          },
          telemetry,
        },
      });
      return;
    }
    await route.fulfill({
      json: { events, total: events.length, limit: 100, offset: 0, telemetry },
    });
  });

  await page.route('**/api/stats/overview**', async (route: Route) => {
    await route.fulfill({
      json: {
        generated_at: FIXED_TIME,
        range_seconds: 86_400,
        totals: {
          documents: 2,
          knowledge_bases: 2,
          chunks: 508,
          jobs: 2,
          retrieval_requests: 128,
        },
        ingestion: {
          total: 2,
          complete: 1,
          failed: 1,
          running: 0,
          pending: 0,
          success_rate: 0.5,
          avg_duration_ms: 4812.9,
        },
        retrieval: {
          requests: 128,
          avg_latency_ms: 63.2,
          p50_ms: 58,
          p95_ms: 141,
          error_rate: 0.008,
        },
        documents_by_kb: [],
        recent: { documents, events },
        errors: [],
        telemetry,
      },
    });
  });

  await page.route('**/api/config', async (route: Route) => {
    await route.fulfill({
      json: {
        effective: { vector_db: 'sqlite', embed_model: 'bge-large', embed_dim: 1024 },
        capabilities: {
          storage: {
            sqlite: 'supported',
            pgvector: 'supported',
            qdrant: 'supported',
          },
          runtime_reconfiguration: 'planned',
          metadata_editor: 'planned',
          api_key_management: 'read-only',
          source_retention: 'supported',
          observability: 'supported',
        },
        vector_db: 'sqlite',
      },
    });
  });

  await page.route('**/api/keys', async (route: Route) => {
    await route.fulfill({
      json: { keys: [], env_key_configured: true, management_enabled: false },
    });
  });

  await page.route('**/search', async (route: Route) => {
    await route.fulfill({ json: searchResults });
  });
}
