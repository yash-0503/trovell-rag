/**
 * Constants.
 *
 * The chunking presets are mirrored from the server so the upload
 * form can show the real numbers. The server sends them too (in
 * `/api/config`), and where it does, that wins — this file is the
 * fallback for when the server has not been reached yet.
 */

export const CHUNKING_MODES = [
  { value: 'balanced', label: 'Balanced', hint: 'A sliding window. Fastest.' },
  { value: 'precise', label: 'Precise', hint: 'Boundaries land on element edges.' },
  { value: 'context_rich', label: 'Context rich', hint: 'Wide parents, small children.' },
  { value: 'auto', label: 'Auto', hint: 'Resolves to the precise strategy.' },
  { value: 'custom', label: 'Custom', hint: 'Your own target and overlap.' },
] as const;

export const CHUNKING_PRESETS: Record<string, { target: number; overlap: number }> = {
  balanced: { target: 1000, overlap: 150 },
  precise: { target: 1200, overlap: 100 },
  context_rich: { target: 1000, overlap: 150 },
  auto: { target: 1200, overlap: 100 },
};

export const ELEMENT_TYPES = [
  'paragraph',
  'heading',
  'table',
  'code',
  'list',
  'image_caption',
] as const;

export const RANGES = [
  { value: 3600, label: 'Last hour' },
  { value: 86_400, label: 'Last 24 hours' },
  { value: 604_800, label: 'Last 7 days' },
  { value: 2_592_000, label: 'Last 30 days' },
] as const;

/** The stages the Observability view knows how to draw, in the order
 *  they happen.
 *
 *  `http` is first: it is the request as a whole — the span that
 *  wraps the others — so it is the row that says how long the
 *  request took, and it is what the bars are scaled against. Without
 *  it a fast request draws every stage at full width, because a
 *  half-millisecond stage is the longest thing in the trace. */
export const STAGE_ORDER = [
  'http',
  'parse',
  'chunk',
  'embed',
  'store',
  'vector_search',
  'bm25',
  'rerank',
  'parent_resolve',
] as const;

export const STAGE_LABELS: Record<string, string> = {
  http: 'Request',
  parse: 'Parse',
  chunk: 'Chunk',
  embed: 'Embed',
  store: 'Store',
  vector_search: 'Vector search',
  bm25: 'Lexical',
  rerank: 'Rerank',
  parent_resolve: 'Parents',
};
