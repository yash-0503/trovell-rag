'use client';

import * as React from 'react';
import { useQuery } from '@tanstack/react-query';
import { TriangleAlertIcon } from 'lucide-react';

import { EmptyState } from '@/components/common/empty-state';
import { ErrorState } from '@/components/common/error-state';
import { CopyButton, MonoId } from '@/components/common/mono-id';
import { PageHeader, PageToolbar } from '@/components/common/page-header';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useUrlState } from '@/hooks/use-url-state';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';
import type { EventRecord } from '@/lib/api/types';
import { RANGES, STAGE_LABELS, STAGE_ORDER } from '@/lib/constants';
import { formatDuration, formatRelative, formatTime } from '@/lib/format';

function ObservabilityPageInner() {
  const { get, setParams } = useUrlState();
  const selectedId = get('event');
  const requestId = get('request');

  const [range, setRange] = React.useState<number>(RANGES[1].value);
  const [stage, setStage] = React.useState('all');
  const [status, setStatus] = React.useState('all');
  const [search, setSearch] = React.useState('');

  const events = useQuery({
    // The window is computed when the query runs, not when the
    // component renders. A `Date.now()` in the *key* would give
    // every render a new key, so the query would never settle — it
    // would refetch forever, and the list would never appear.
    queryKey: queryKeys.events({ range, stage, status, q: search }),
    queryFn: () =>
      api.events({
        limit: 100,
        since: Date.now() / 1000 - range,
        stage: stage === 'all' ? undefined : stage,
        status: status === 'all' ? undefined : status,
      }),
  });

  const detail = useQuery({
    queryKey: queryKeys.event(Number(selectedId) || 0),
    queryFn: () => api.event(Number(selectedId)),
    enabled: Boolean(selectedId),
  });

  const telemetry = events.data?.telemetry;
  const filtered = (events.data?.events ?? []).filter((event) =>
    search
      ? `${event.request_id} ${event.operation ?? ''} ${event.error_message ?? ''}`
          .toLowerCase()
          .includes(search.toLowerCase())
      : true,
  );

  // The panel opens as soon as an event is selected, and shows what
  // it has while it loads. Making the panel wait for the fetch means
  // a slow request looks like a click that did nothing.
  const selected = detail.data?.event ?? null;
  const siblings = detail.data?.request.events ?? [];

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Operations"
        title="Observability"
        description="What the pipeline actually did, stage by stage."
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
        * The telemetry is incomplete. A trace that quietly lost a
        * span reads as a trace that was fast — so the gap is shown
        * rather than hidden.
        */}
      {telemetry?.incomplete ? (
        <Alert variant="warning">
          <TriangleAlertIcon />
          <AlertTitle>This telemetry is incomplete</AlertTitle>
          <AlertDescription>
            {telemetry.dropped_events > 0
              ? `${telemetry.dropped_events} span(s) were dropped`
              : null}
            {telemetry.dropped_events > 0 && telemetry.write_failures > 0 ? ' and ' : null}
            {telemetry.write_failures > 0
              ? `${telemetry.write_failures} write(s) failed`
              : null}
            . Some traces below are missing stages, and the timings may be low.
          </AlertDescription>
        </Alert>
      ) : null}

      <PageToolbar
        filters={
          <>
            <Input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Filter by request id"
              className="h-8 w-56 font-mono text-xs"
              aria-label="Filter events by request id"
            />
            <Select value={stage} onValueChange={setStage}>
              <SelectTrigger className="h-8 w-40" aria-label="Filter by stage">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All stages</SelectItem>
                {Object.entries(STAGE_LABELS).map(([value, label]) => (
                  <SelectItem key={value} value={value}>
                    {label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={status} onValueChange={setStatus}>
              <SelectTrigger className="h-8 w-32" aria-label="Filter by status">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All outcomes</SelectItem>
                <SelectItem value="ok">Succeeded</SelectItem>
                <SelectItem value="error">Failed</SelectItem>
              </SelectContent>
            </Select>
          </>
        }
        count={
          events.data
            ? `${filtered.length} event${filtered.length === 1 ? '' : 's'}`
            : undefined
        }
      />

      {events.isError ? (
        <ErrorState
          title="The events could not load"
          description={(events.error as { detail?: string })?.detail}
          onRetry={() => void events.refetch()}
        />
      ) : null}

      {events.isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 8 }).map((_, index) => (
            <Skeleton key={index} className="h-8 w-full" />
          ))}
        </div>
      ) : filtered.length ? (
        <div className="rounded-md border border-border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Time</TableHead>
                <TableHead>Stage</TableHead>
                <TableHead>Request</TableHead>
                <TableHead>Operation</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Duration</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((event) => (
                <TableRow
                  key={event.event_id}
                  className="cursor-pointer"
                  onClick={() => setParams({ event: String(event.event_id) })}
                >
                  <TableCell
                    className="font-mono text-xs text-muted-foreground"
                    title={formatTime(event.started_at)}
                  >
                    {formatRelative(event.started_at)}
                  </TableCell>
                  <TableCell>
                    <Badge variant={event.status === 'error' ? 'destructive' : 'secondary'}>
                      {STAGE_LABELS[event.stage] ?? event.stage}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <MonoId value={event.request_id} chars={10} />
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {event.operation ?? '—'}
                  </TableCell>
                  <TableCell>
                    <span
                      className={`font-mono text-[11px] uppercase ${
                        event.status === 'error' ? 'text-destructive' : 'text-muted-foreground'
                      }`}
                    >
                      {event.status}
                    </span>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs" data-numeric>
                    {formatDuration(event.duration_ms)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      ) : events.data ? (
        <EmptyState
          title="No events in this window"
          description={
            telemetry?.enabled === false
              ? 'Event recording is switched off on this server (REQUEST_EVENTS_ENABLED=0).'
              : 'Nothing has been recorded in this window.'
          }
        />
      ) : null}

      <Sheet
        open={Boolean(selectedId)}
        onOpenChange={(open) => !open && setParams({ event: null })}
      >
        <SheetContent className="sm:max-w-2xl">
          <SheetHeader>
            <SheetTitle>Request</SheetTitle>
            <SheetDescription>
              <span className="flex flex-wrap items-center gap-2">
                <MonoId value={selected?.request_id ?? requestId} chars={24} />
                {selected?.request_id ? <CopyButton value={selected.request_id} label="request id" /> : null}
              </span>
            </SheetDescription>
          </SheetHeader>

          {detail.isError ? (
            <div className="p-5">
              <ErrorState
                title="That request could not be loaded"
                description={(detail.error as { detail?: string })?.detail}
                onRetry={() => void detail.refetch()}
              />
            </div>
          ) : detail.isLoading || !selected ? (
            <div className="flex flex-col gap-2 p-5">
              <Skeleton className="h-4 w-40" />
              <Skeleton className="h-8 w-full" />
              <Skeleton className="h-8 w-full" />
            </div>
          ) : (
            <Tabs defaultValue="timeline" className="flex flex-1 flex-col">
              <TabsList>
                <TabsTrigger value="timeline">Timeline</TabsTrigger>
                <TabsTrigger value="raw">Raw</TabsTrigger>
              </TabsList>

              <TabsContent value="timeline" className="overflow-y-auto p-5">
                <StageTimeline events={siblings} />

                {selected.error_message ? (
                  <div className="mt-5 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2">
                    <p className="font-mono text-[11px] tracking-label uppercase text-destructive">
                      {selected.error_type ?? 'Error'}
                    </p>
                    <p className="mt-1 text-sm text-destructive/90">{selected.error_message}</p>
                  </div>
                ) : null}

                {selected.attributes ? (
                  <div className="mt-5">
                    <p className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
                      Attributes
                    </p>
                    <pre className="mt-1 overflow-auto rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs">
                      {JSON.stringify(selected.attributes, null, 2)}
                    </pre>
                  </div>
                ) : null}
              </TabsContent>

              <TabsContent value="raw" className="overflow-y-auto p-5">
                <div className="flex items-center justify-between pb-2">
                  <p className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
                    Every event of this request
                  </p>
                  <CopyButton
                    value={JSON.stringify(siblings, null, 2)}
                    label="events"
                  />
                </div>
                <pre className="overflow-auto rounded-md border border-border bg-muted/40 px-3 py-2 font-mono text-xs leading-relaxed">
                  {JSON.stringify(siblings, null, 2)}
                </pre>
              </TabsContent>
            </Tabs>
          )}
        </SheetContent>
      </Sheet>
    </div>
  );
}

export default function ObservabilityPage() {
  return (
    <React.Suspense fallback={<div className="h-64" />}>
      <ObservabilityPageInner />
    </React.Suspense>
  );
}

/**
 * The stage timeline.
 *
 * Small multiples rather than one grouped chart: four bars, each
 * labelled, beat four categories on one axis.
 */
function StageTimeline({ events }: { events: EventRecord[] }) {
  const stages = STAGE_ORDER.filter((stage) =>
    events.some((event) => event.stage === stage),
  );
  const longest = Math.max(
    ...events.map((event) => event.duration_ms ?? 0),
    1,
  );

  if (!stages.length) return null;

  return (
    <div className="flex flex-col gap-2.5">
      {stages.map((stage) => {
        const stageEvents = events.filter((event) => event.stage === stage);
        const total = stageEvents.reduce((sum, event) => sum + (event.duration_ms ?? 0), 0);
        const failed = stageEvents.some((event) => event.status === 'error');
        return (
          <div key={stage} className="flex items-center gap-3">
            <span className="w-28 shrink-0 font-mono text-[11px] uppercase text-muted-foreground">
              {STAGE_LABELS[stage] ?? stage}
            </span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted">
              <div
                className={`h-full ${failed ? 'bg-destructive' : 'bg-primary'}`}
                style={{ width: `${Math.max(2, (total / longest) * 100)}%` }}
              />
            </div>
            <span
              className="w-20 shrink-0 text-right font-mono text-xs"
              data-numeric
            >
              {formatDuration(total)}
            </span>
          </div>
        );
      })}
    </div>
  );
}
