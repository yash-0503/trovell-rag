/**
 * Formatting.
 *
 * The numbers in this dashboard are read by people comparing them to
 * each other, so they are formatted for comparison: consistent
 * precision, consistent units, and no rounding that changes what the
 * number means.
 */

/** A duration in milliseconds, in the largest unit that reads well. */
export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return '—';
  if (ms < 1) return '<1 ms';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 2 : 1)} s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes}m ${seconds}s`;
}

/** A byte count. */
export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return '—';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

/** A count, with thousands separators. */
export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return '—';
  return value.toLocaleString();
}

/** A ratio, as a percentage. */
export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

/** A score. Four decimals, because a cosine similarity past the
 *  second decimal is not a difference anybody can see. */
export function formatScore(score: number | null | undefined): string {
  if (score === null || score === undefined || Number.isNaN(score)) return '—';
  return score.toFixed(4);
}

/** An absolute time. */
export function formatTime(epochSeconds: number | null | undefined): string {
  if (epochSeconds === null || epochSeconds === undefined) return '—';
  return new Date(epochSeconds * 1000).toLocaleString();
}

/** A relative time, for a column where the exact moment is secondary. */
export function formatRelative(epochSeconds: number | null | undefined): string {
  if (epochSeconds === null || epochSeconds === undefined) return '—';
  const seconds = Date.now() / 1000 - epochSeconds;
  if (seconds < 0) return 'just now';
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86_400) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds < 604_800) return `${Math.floor(seconds / 86_400)}d ago`;
  return formatTime(epochSeconds);
}

/** A page number, for a document's filename. */
export function formatPage(page: number | null | undefined): string {
  if (page === null || page === undefined) return '—';
  return `p. ${page}`;
}

/** The file type of a document, from its name. */
export function fileTypeOf(filename: string | null | undefined): string {
  if (!filename) return '—';
  const extension = filename.includes('.') ? filename.split('.').pop() : null;
  return extension ? extension.toUpperCase() : '—';
}
