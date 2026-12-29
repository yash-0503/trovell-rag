'use client';

import * as React from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ChevronDownIcon, ChevronUpIcon, SearchIcon, XIcon } from 'lucide-react';

import { EmptyState } from '@/components/common/empty-state';
import { ErrorState } from '@/components/common/error-state';
import { CopyButton, MonoId } from '@/components/common/mono-id';
import { PageHeader } from '@/components/common/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Slider } from '@/components/ui/slider';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { useUrlState } from '@/hooks/use-url-state';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';
import type { SearchResponse, SearchResult } from '@/lib/api/types';
import { ELEMENT_TYPES } from '@/lib/constants';
import { formatCount, formatDuration, formatPage, formatScore } from '@/lib/format';

interface FilterRow {
  field: string;
  op: string;
  value: string;
}

const OPERATORS = ['eq', 'neq', 'gt', 'gte', 'lt', 'lte', 'in', 'contains'];

function PlaygroundPageInner() {
  const { get, setParams } = useUrlState();

  const [query, setQuery] = React.useState(get('q'));
  const [kbId, setKbId] = React.useState(get('kb') || 'all');
  const [topK, setTopK] = React.useState(Number(get('top_k') || 8));
  const [rerank, setRerank] = React.useState(get('rerank') || 'default');
  const [threshold, setThreshold] = React.useState(0);
  const [filters, setFilters] = React.useState<FilterRow[]>([]);
  const [lastResponse, setLastResponse] = React.useState<SearchResponse | null>(null);

  const knowledgeBases = useQuery({
    queryKey: queryKeys.knowledgeBases,
    queryFn: api.knowledgeBases,
  });

  const search = useMutation({
    mutationFn: () =>
      api.search({
        query,
        top_k: topK,
        rerank: rerank === 'default' ? undefined : rerank === 'on',
        kb_id: kbId === 'all' ? undefined : kbId,
        score_threshold: threshold > 0 ? threshold : undefined,
        filters: filters.length ? buildFilters(filters) : undefined,
      }),
    onSuccess: (result) => {
      setLastResponse(result);
      // The query lives in the URL, so a search is shareable.
      setParams({
        q: query,
        kb: kbId === 'all' ? null : kbId,
        top_k: String(topK),
        rerank: rerank === 'default' ? null : rerank,
      });
    },
  });

  const submit = (event?: React.FormEvent) => {
    event?.preventDefault();
    if (!query.trim()) return;
    search.mutate();
  };

  const results = lastResponse?.results ?? [];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Corpus"
        title="Retrieval playground"
        description="Run the same search your own code runs, and look at exactly what came back."
      />

      <div className="grid gap-6 lg:grid-cols-[400px_1fr]">
        <form onSubmit={submit} className="flex flex-col gap-5">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pg-query">Query</Label>
            <Textarea
              id="pg-query"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
                  submit();
                }
              }}
              placeholder="What is the retention policy?"
              rows={3}
              autoFocus
            />
            <p className="font-mono text-[11px] text-muted-foreground">
              ⌘↵ to run
            </p>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pg-kb">Knowledge base</Label>
            <Select value={kbId} onValueChange={setKbId}>
              <SelectTrigger id="pg-kb">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All knowledge bases</SelectItem>
                {knowledgeBases.data?.knowledge_bases.map((item) => (
                  <SelectItem key={item.kb_id} value={item.kb_id}>
                    {item.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pg-topk">Top K</Label>
            <Input
              id="pg-topk"
              type="number"
              min={1}
              max={100}
              value={topK}
              onChange={(event) => {
                const value = Number(event.target.value);
                setTopK(Number.isFinite(value) ? Math.min(100, Math.max(1, value)) : 1);
              }}
              className="font-mono"
            />
            <p className="font-mono text-[11px] text-muted-foreground">
              The server accepts 1 to 100.
            </p>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pg-rerank">Rerank</Label>
            <Select value={rerank} onValueChange={setRerank}>
              <SelectTrigger id="pg-rerank">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="default">Server default</SelectItem>
                <SelectItem value="on">On</SelectItem>
                <SelectItem value="off">Off</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pg-threshold">Score threshold</Label>
            <div className="flex items-center gap-3">
              <Slider
                id="pg-threshold"
                min={-1}
                max={1}
                step={0.05}
                value={[threshold]}
                onValueChange={([value]) => setThreshold(value)}
                className="flex-1"
              />
              <span className="w-14 text-right font-mono text-xs" data-numeric>
                {threshold.toFixed(2)}
              </span>
            </div>
            <p className="font-mono text-[11px] text-muted-foreground">
              {threshold > 0 ? 'Chunks below this are dropped.' : 'No floor.'}
            </p>
          </div>

          <FilterRows
            filters={filters}
            onChange={setFilters}
          />

          <div className="flex flex-row gap-2">
            <Button type="submit" disabled={!query.trim() || search.isPending}>
              <SearchIcon />
              {search.isPending ? 'Searching…' : 'Search'}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setQuery('');
                setFilters([]);
                setThreshold(0);
                setLastResponse(null);
              }}
            >
              Reset
            </Button>
          </div>

          {search.isError ? (
            <ErrorState
              title="The search failed"
              description={(search.error as { detail?: string })?.detail}
              onRetry={() => submit()}
            />
          ) : null}
        </form>

        <section className="flex flex-col gap-3">
          {lastResponse ? (
            <>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-border px-4 py-2.5">
                <span className="font-mono text-sm" data-numeric>
                  {formatCount(lastResponse.count)} result
                  {lastResponse.count === 1 ? '' : 's'}
                </span>
                <span className="font-mono text-xs text-muted-foreground">
                  {formatDuration(lastResponse.took_ms)}
                </span>
                <span className="font-mono text-xs text-muted-foreground">
                  {formatCount(lastResponse.corpus_chunks)} chunks in the corpus
                </span>
                <Badge variant="secondary">{lastResponse.score_type}</Badge>
                {lastResponse.hybrid ? <Badge variant="outline">hybrid</Badge> : null}
                {lastResponse.rerank ? <Badge variant="outline">reranked</Badge> : null}
                {lastResponse.kb_id ? (
                  <Badge variant="outline">scoped to one knowledge base</Badge>
                ) : null}
                {lastResponse.request_id ? (
                  <span className="ml-auto flex items-center gap-1">
                    <MonoId value={lastResponse.request_id} chars={10} />
                  </span>
                ) : null}
              </div>

              {/*
                * The reranker being unavailable is a different fact
                * from it not having run. The results are the vector
                * ranking, and saying so is the difference between
                * "these are the best matches" and "these are the best
                * matches this server could produce".
                */}
              {lastResponse.rerank_available === false && rerank === 'on' ? (
                <p className="text-sm text-muted-foreground">
                  No reranker is available on this server, so these results are the
                  vector ranking.
                </p>
              ) : null}

              {results.length ? (
                <ol className="flex flex-col gap-3">
                  {results.map((result) => (
                    <ResultCard key={result.chunk_id} result={result} />
                  ))}
                </ol>
              ) : (
                <EmptyState
                  title="No results"
                  description={
                    lastResponse.corpus_chunks === 0
                      ? 'The corpus is empty — ingest a document first.'
                      : 'The query matched nothing. Try different terms, or widen the knowledge base.'
                  }
                />
              )}

              <details className="rounded-md border border-border">
                <summary className="cursor-pointer px-4 py-2.5 font-mono text-[11px] tracking-label uppercase text-muted-foreground hover:text-foreground">
                  Raw response
                </summary>
                <div className="border-t border-border">
                  <div className="flex items-center justify-between px-4 py-2">
                    <span className="font-mono text-[11px] text-muted-foreground">
                      The exact body the API returned
                    </span>
                    <CopyButton value={JSON.stringify(lastResponse, null, 2)} label="response" />
                  </div>
                  <pre className="max-h-96 overflow-auto border-t border-border px-4 py-3 font-mono text-xs leading-relaxed">
                    {JSON.stringify(lastResponse, null, 2)}
                  </pre>
                </div>
              </details>
            </>
          ) : (
            <EmptyState
              title="No search yet"
              description="Run a query to see the chunks it returns, their scores and where they came from."
            />
          )}
        </section>
      </div>
    </div>
  );
}

export default function PlaygroundPage() {
  return (
    <React.Suspense fallback={<div className="h-64" />}>
      <PlaygroundPageInner />
    </React.Suspense>
  );
}

function buildFilters(rows: FilterRow[]) {
  const filters: Record<string, Record<string, unknown>> = {};
  for (const row of rows) {
    if (!row.field.trim()) continue;
    const value = row.value;
    if (row.op === 'in') {
      filters[row.field] = { in: value.split(',').map((item) => item.trim()) };
    } else if (row.op === 'contains') {
      filters[row.field] = { contains: value };
    } else {
      filters[row.field] = { [row.op]: value };
    }
  }
  return filters;
}

function FilterRows({
  filters,
  onChange,
}: {
  filters: FilterRow[];
  onChange: (rows: FilterRow[]) => void;
}) {
  const [expanded, setExpanded] = React.useState(false);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <Label>Metadata filters</Label>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => setExpanded((value) => !value)}
          aria-expanded={expanded}
        >
          {expanded ? <ChevronUpIcon /> : <ChevronDownIcon />}
          {expanded ? 'Hide' : 'Add filters'}
        </Button>
      </div>

      {expanded ? (
        <>
          {filters.map((row, index) => (
            <div key={index} className="flex items-end gap-1.5">
              <Input
                value={row.field}
                onChange={(event) => {
                  const next = [...filters];
                  next[index] = { ...row, field: event.target.value };
                  onChange(next);
                }}
                placeholder="element_type"
                className="h-8 flex-1 font-mono text-xs"
                aria-label={`Filter field ${index + 1}`}
              />
              <Select
                value={row.op}
                onValueChange={(value) => {
                  const next = [...filters];
                  next[index] = { ...row, op: value };
                  onChange(next);
                }}
              >
                <SelectTrigger className="h-8 w-24" aria-label={`Filter operator ${index + 1}`}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {OPERATORS.map((op) => (
                    <SelectItem key={op} value={op}>
                      {op}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input
                value={row.value}
                onChange={(event) => {
                  const next = [...filters];
                  next[index] = { ...row, value: event.target.value };
                  onChange(next);
                }}
                placeholder="paragraph"
                className="h-8 flex-1 font-mono text-xs"
                aria-label={`Filter value ${index + 1}`}
              />
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={() => onChange(filters.filter((_, i) => i !== index))}
                aria-label={`Remove filter ${index + 1}`}
              >
                <XIcon />
              </Button>
            </div>
          ))}
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => onChange([...filters, { field: '', op: 'eq', value: '' }])}
            >
              Add a filter
            </Button>
            <span className="font-mono text-[11px] text-muted-foreground">
              {ELEMENT_TYPES.slice(0, 3).join(', ')}…
            </span>
          </div>
        </>
      ) : null}
    </div>
  );
}

function ResultCard({ result }: { result: SearchResult }) {
  const [open, setOpen] = React.useState(false);
  return (
    <li className="rounded-md border border-border">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 pt-3">
        <span className="font-mono text-xs text-muted-foreground">#{result.rank}</span>
        <span className="font-mono text-sm font-medium" data-numeric>
          {formatScore(result.score)}
        </span>
        <span className="font-mono text-[11px] text-muted-foreground">
          {result.score_type}
        </span>
        <Badge variant="secondary">{result.element_type}</Badge>
        <span className="font-mono text-[11px] text-muted-foreground">
          {result.doc_id} · {formatPage(result.page_number)}
          {result.section_path?.length ? ` · ${result.section_path.join(' › ')}` : ''}
        </span>
      </div>
      <div className="px-4 py-3">
        <p className="font-serif text-[15px] leading-relaxed">{result.text}</p>
      </div>
      <div className="border-t border-border px-4 py-2">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          className="font-mono text-[11px] tracking-label uppercase text-muted-foreground hover:text-foreground"
          aria-expanded={open}
        >
          {open ? 'Hide parent context' : 'Show parent context'}
        </button>
        {open ? (
          <div className="mt-2 flex flex-col gap-1">
            {result.parent_text ? (
              <>
                <p className="font-mono text-[11px] text-muted-foreground">
                  Parent · {formatPage(result.parent_page_number)}
                  {result.parent_section_path?.length
                    ? ` · ${result.parent_section_path.join(' › ')}`
                    : ''}
                </p>
                <p className="font-serif text-sm leading-relaxed text-muted-foreground">
                  {result.parent_text}
                </p>
              </>
            ) : (
              <p className="font-mono text-[11px] text-muted-foreground">
                This chunk has no parent — the corpus was chunked flat.
              </p>
            )}
          </div>
        ) : null}
      </div>
    </li>
  );
}
