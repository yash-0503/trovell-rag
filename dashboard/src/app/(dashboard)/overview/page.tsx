'use client';

import * as React from 'react';
import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { ArrowUpRightIcon, TriangleAlertIcon } from 'lucide-react';

import { EmptyState } from '@/components/common/empty-state';
import { ErrorState } from '@/components/common/error-state';
import { MetricCell, MetricStrip } from '@/components/common/metric-cell';
import { MonoId } from '@/components/common/mono-id';
import { PageHeader, PageToolbar } from '@/components/common/page-header';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useConnection } from '@/hooks/use-connection';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';
import {
  formatCount,
  formatDuration,
  formatPercent,
  formatRelative,
  formatTime,
} from '@/lib/format';
import { RANGES } from '@/lib/constants';

export default function OverviewPage() {
  const [range, setRange] = React.useState<number>(RANGES[1].value);
  const connection = useConnection();

  const overview = useQuery({
    queryKey: queryKeys.overview(range),
    queryFn: () => api.overview(range),
    enabled: connection.state === 'open',
  });

  // The window is computed when the query runs, not when the
  // component renders: a `Date.now()` in the *key* would give every
  // render a new key, so the query would never settle.
  const events = useQuery({
    queryKey: queryKeys.events({ limit: 8, range }),
    queryFn: () => api.events({ limit: 8, since: Date.now() / 1000 - range }),
    enabled: connection.state === 'open',
  });

  const errors = useQuery({
    queryKey: queryKeys.events({ limit: 8, status: 'error', range }),
    queryFn: () =>
      api.events({ limit: 8, status: 'error', since: Date.now() / 1000 - range }),
    enabled: connection.state === 'open',
  });

  const data = overview.data;
  const telemetry = data?.telemetry;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Trovell"
        title="Overview"
        description="What your corpus looks like, and what the pipeline has been doing."
        actions={
          <div className="flex items-center gap-1 rounded-md border border-border p-0.5">
            {RANGES.map((option) => (
              <button
                key={option.value}
                type="button"
                onClick={() => setRange(option.value)}
                aria-pressed={range === option.value}
                className={`rounded-sm px-2.5 py-1 font-mono text-[11px] tracking-label uppercase transition-colors ${
                  range === option.value
                    ? 'bg-accent text-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {option.label.replace('Last ', '')}
              </button>
            ))}
          </div>
        }
      />

      {/*
        * The server has no API key. That is worth saying out loud:
        * every endpoint is open, and a reader looking at a dashboard
        * has no way to tell that from a protected one.
        */}
      {connection.state === 'open' && !connection.authRequired ? (
        <Alert variant="warning">
          <TriangleAlertIcon />
          <AlertTitle>This server has no API key set</AlertTitle>
          <AlertDescription>
            Anyone who can reach it can ingest, search and read the corpus. Set{' '}
            <code className="font-mono">API_KEY</code> and restart to require one.
          </AlertDescription>
        </Alert>
      ) : null}

      {/*
        * The telemetry is incomplete. A trace that quietly lost a span
        * reads as a trace that was fast — so the gap is shown rather
        * than hidden.
        */}
      {telemetry?.incomplete ? (
        <Alert variant="warning">
          <TriangleAlertIcon />
          <AlertTitle>Some telemetry was lost</AlertTitle>
          <AlertDescription>
            {telemetry.dropped_events > 0
              ? `${telemetry.dropped_events} span(s) were dropped`
              : null}
            {telemetry.dropped_events > 0 && telemetry.write_failures > 0 ? ' and ' : null}
            {telemetry.write_failures > 0
              ? `${telemetry.write_failures} write(s) failed`
              : null}
            . The traces below may be missing stages, and the timings may be low.
          </AlertDescription>
        </Alert>
      ) : null}

      {overview.isError ? (
        <ErrorState
          title="The overview could not load"
          description={
            (overview.error as { detail?: string })?.detail ?? 'The request failed.'
          }
          onRetry={() => void overview.refetch()}
        />
      ) : null}

      {overview.isLoading ? (
        <div className="grid grid-cols-2 gap-4 rounded-md border border-border px-4 py-4 sm:grid-cols-3 xl:grid-cols-6">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="flex flex-col gap-2">
              <Skeleton className="h-3 w-16" />
              <Skeleton className="h-7 w-20" />
            </div>
          ))}
        </div>
      ) : data ? (
        <MetricStrip>
          <MetricCell
            label="Documents"
            value={formatCount(data.totals.documents)}
            hint={`${data.ingestion.pending + data.ingestion.running} in flight`}
          />
          <MetricCell
            label="Knowledge bases"
            value={formatCount(data.totals.knowledge_bases)}
          />
          <MetricCell
            label="Chunks"
            value={formatCount(data.totals.chunks)}
            hint={`${formatPercent(data.ingestion.success_rate, 0)} ingested`}
          />
          <MetricCell
            label="Retrievals"
            value={formatCount(data.totals.retrieval_requests)}
            hint="in this window"
          />
          <MetricCell
            label="Avg ingestion"
            value={formatDuration(data.ingestion.avg_duration_ms)}
          />
          <MetricCell
            label="Avg latency"
            value={formatDuration(data.retrieval.avg_latency_ms)}
            hint={`p95 ${formatDuration(data.retrieval.p95_ms)}`}
          />
        </MetricStrip>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-2">
        <section className="flex flex-col gap-3">
          <h2 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            Recent activity
          </h2>
          {events.isError ? (
            /*
             * One failing region never blanks the page. The metrics
             * above still stand; this region says what went wrong.
             */
            <ErrorState
              title="The activity feed could not load"
              description={(events.error as { detail?: string })?.detail}
              onRetry={() => void events.refetch()}
            />
          ) : events.isLoading ? (
            <div className="flex flex-col gap-2">
              {Array.from({ length: 5 }).map((_, index) => (
                <Skeleton key={index} className="h-8 w-full" />
              ))}
            </div>
          ) : events.data?.events.length ? (
            <ul className="flex flex-col divide-y divide-border rounded-md border border-border">
              {events.data.events.map((event) => (
                <li key={event.event_id} className="flex items-center gap-3 px-3 py-2">
                  <Badge variant={event.status === 'error' ? 'destructive' : 'secondary'}>
                    {event.stage}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-sm">
                    {event.operation ?? event.stage}
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {formatDuration(event.duration_ms)}
                  </span>
                  <span
                    className="w-20 shrink-0 text-right font-mono text-[11px] text-muted-foreground"
                    title={formatTime(event.started_at)}
                  >
                    {formatRelative(event.started_at)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              title="No activity in this window"
              description="Nothing has been ingested or searched recently."
            />
          )}
        </section>

        <section className="flex flex-col gap-3">
          <h2 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            Recent errors
          </h2>
          {errors.isError ? (
            <ErrorState
              title="The error feed could not load"
              description={(errors.error as { detail?: string })?.detail}
              onRetry={() => void errors.refetch()}
            />
          ) : errors.data?.events.length ? (
            <ul className="flex flex-col gap-2">
              {errors.data.events.map((event) => (
                <li
                  key={event.event_id}
                  className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2"
                >
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="font-mono text-[11px] tracking-label uppercase text-destructive">
                      {event.stage}
                    </span>
                    <Link
                      href={`/dashboard/observability?request=${event.request_id}`}
                      className="inline-flex items-center gap-1 font-mono text-[11px] text-destructive underline-offset-4 hover:underline"
                    >
                      Inspect
                      <ArrowUpRightIcon className="size-3" />
                    </Link>
                  </div>
                  <p className="mt-1 text-sm text-destructive/90">
                    {event.error_message ?? event.error_type ?? 'Unknown error'}
                  </p>
                  <p className="mt-1">
                    <MonoId value={event.request_id} />
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              title="No errors in this window"
              description="Nothing has failed recently."
            />
          )}
        </section>
      </div>

      {data?.totals.documents === 0 ? (
        <EmptyState
          title="No documents yet"
          description="Upload a document to build a corpus, and the numbers above will fill in."
          action={
            <Button asChild>
              <Link href="/dashboard/documents?upload=1">Upload a document</Link>
            </Button>
          }
        />
      ) : null}
    </div>
  );
}
