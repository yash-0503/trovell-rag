'use client';

import * as React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRoundIcon, PlusIcon, TriangleAlertIcon } from 'lucide-react';
import { toast } from 'sonner';

import { EmptyState } from '@/components/common/empty-state';
import { ErrorState } from '@/components/common/error-state';
import { MetricCell, MetricStrip } from '@/components/common/metric-cell';
import { CopyButton } from '@/components/common/mono-id';
import { PageHeader } from '@/components/common/page-header';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useUrlState } from '@/hooks/use-url-state';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';
import type { ApiKeyRecord } from '@/lib/api/types';
import { RANGES } from '@/lib/constants';
import { formatCount, formatDuration, formatPercent, formatRelative } from '@/lib/format';

/**
 * The developer page.
 *
 * Four things a developer needs: the keys that call this server, what
 * the server has been doing for them, how to make the first call, and
 * what the endpoints are.
 *
 * A key's plaintext is shown exactly once — when it is minted. The
 * server hashes it and keeps only the hash, so there is no second
 * chance to read it, and the page says so rather than pretending the
 * reader can come back for it later.
 */

const TABS = [
  { value: 'keys', label: 'Keys' },
  { value: 'usage', label: 'Usage' },
  { value: 'quickstart', label: 'Quickstart' },
  { value: 'reference', label: 'Reference' },
] as const;

type TabValue = (typeof TABS)[number]['value'];

function isTab(value: string): value is TabValue {
  return TABS.some((tab) => tab.value === value);
}

const SCOPES = ['read', 'write', 'admin'] as const;

/** Where a freshly installed server listens. */
const BASE_URL = 'http://localhost:8000';

export default function DevelopersPage() {
  return (
    <React.Suspense fallback={<DevelopersSkeleton />}>
      <DevelopersInner />
    </React.Suspense>
  );
}

function DevelopersSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-4 w-72" />
      </div>
      <Skeleton className="h-9 w-80" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

function DevelopersInner() {
  const { get, setParams } = useUrlState();
  const requested = get('tab');
  const tab: TabValue = isTab(requested) ? requested : 'keys';

  const rangeParam = Number(get('range'));
  const range = RANGES.some((option) => option.value === rangeParam)
    ? rangeParam
    : RANGES[1].value;

  const setRange = (value: number) => setParams({ range: String(value) });

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Resources"
        title="Developers"
        description="The keys, the usage and the calls that reach this server."
      />

      <Tabs
        value={tab}
        onValueChange={(value) => setParams({ tab: value })}
        className="flex flex-col gap-6"
      >
        <TabsList>
          {TABS.map((item) => (
            <TabsTrigger key={item.value} value={item.value}>
              {item.label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="keys" className="flex flex-col gap-4">
          <KeysTab />
        </TabsContent>
        <TabsContent value="usage" className="flex flex-col gap-4">
          <UsageTab range={range} onRangeChange={setRange} />
        </TabsContent>
        <TabsContent value="quickstart" className="flex flex-col gap-4">
          <QuickstartTab />
        </TabsContent>
        <TabsContent value="reference" className="flex flex-col gap-4">
          <ReferenceTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

/* -- keys -- */

function KeysTab() {
  const queryClient = useQueryClient();
  const [creating, setCreating] = React.useState(false);
  const [plaintext, setPlaintext] = React.useState<string | null>(null);

  const keys = useQuery({
    queryKey: queryKeys.keys,
    queryFn: api.keys,
  });

  const create = useMutation({
    mutationFn: (input: { name: string; scopes: string[] }) =>
      api.createKey(input.name, input.scopes),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.keys });
      setCreating(false);
      setPlaintext(result.api_key);
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not create the key.');
    },
  });

  const data = keys.data;
  const managementEnabled = data?.management_enabled ?? false;

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-sm font-medium">API keys</h2>
          <p className="text-sm text-muted-foreground">
            A key is a bearer token. It is shown once, at creation, and never again.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button onClick={() => setCreating(true)} disabled={!managementEnabled}>
            <PlusIcon />
            Create key
          </Button>
        </div>
      </div>

      {!managementEnabled && data ? (
        <Alert variant="warning">
          <TriangleAlertIcon />
          <AlertTitle>Key management is off</AlertTitle>
          <AlertDescription>
            <code className="font-mono">API_KEY_MANAGEMENT_ENABLED</code> is not set, so
            the server refuses to mint or revoke keys. Set it to <code className="font-mono">1</code>{' '}
            and restart to enable this. The keys below are still listed.
          </AlertDescription>
        </Alert>
      ) : null}

      {data?.env_key_configured ? (
        <Alert>
          <KeyRoundIcon />
          <AlertTitle>The environment key is also valid</AlertTitle>
          <AlertDescription>
            This server was started with <code className="font-mono">API_KEY</code>. That
            key still works, it is the master key, and it carries every scope — including{' '}
            <code className="font-mono">admin</code>. The keys below are additional.
          </AlertDescription>
        </Alert>
      ) : null}

      {keys.isError ? (
        <ErrorState
          title="The keys could not load"
          description={(keys.error as { detail?: string })?.detail}
          onRetry={() => void keys.refetch()}
        />
      ) : null}

      {keys.isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-10 w-full" />
          ))}
        </div>
      ) : data && data.keys.length ? (
        <div className="rounded-md border border-border">
          <Table>
            <TableCaption className="sr-only">
              The API keys this server knows about. A secret is never shown here.
            </TableCaption>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Prefix</TableHead>
                <TableHead>Scopes</TableHead>
                <TableHead>Created</TableHead>
                <TableHead>Last used</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.keys.map((key) => (
                <KeyRow key={key.key_id} record={key} />
              ))}
            </TableBody>
          </Table>
        </div>
      ) : data ? (
        <EmptyState
          title="No keys yet"
          description="Create one to call the API, or use the environment key the server was started with."
        />
      ) : null}

      <CreateKeyDialog
        open={creating}
        onOpenChange={setCreating}
        pending={create.isPending}
        onCreate={(name, scopes) => create.mutate({ name, scopes })}
      />

      <PlaintextDialog plaintext={plaintext} onClose={() => setPlaintext(null)} />
    </>
  );
}

function KeyRow({ record }: { record: ApiKeyRecord }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = React.useState(false);

  const revoke = useMutation({
    mutationFn: () => api.revokeKey(record.key_id),
    onSuccess: () => {
      setOpen(false);
      void queryClient.invalidateQueries({ queryKey: queryKeys.keys });
      toast.success(`Revoked “${record.name}”.`);
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not revoke the key.');
    },
  });

  return (
    <TableRow className={record.revoked ? 'opacity-60' : undefined}>
      <TableCell>
        <span
          className={
            record.revoked ? 'font-medium line-through text-muted-foreground' : 'font-medium'
          }
        >
          {record.name}
        </span>
      </TableCell>
      <TableCell>
        <code className="font-mono text-xs">{record.prefix}…</code>
      </TableCell>
      <TableCell>
        <div className="flex flex-wrap gap-1">
          {record.scopes.length ? (
            record.scopes.map((scope) => (
              <Badge key={scope} variant="secondary">
                {scope}
              </Badge>
            ))
          ) : (
            <span className="text-xs text-muted-foreground">—</span>
          )}
        </div>
      </TableCell>
      <TableCell className="font-mono text-xs text-muted-foreground">
        {formatRelative(record.created_at)}
      </TableCell>
      <TableCell className="font-mono text-xs text-muted-foreground">
        {record.last_used_at ? formatRelative(record.last_used_at) : 'never'}
      </TableCell>
      <TableCell>
        {record.revoked ? (
          <Badge variant="destructive">Revoked</Badge>
        ) : (
          <Badge variant="success">Active</Badge>
        )}
      </TableCell>
      <TableCell>
        {record.revoked ? null : (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setOpen(true)}
            aria-label={`Revoke ${record.name}`}
          >
            Revoke
          </Button>
        )}
      </TableCell>

      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Revoke {record.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              Requests made with this key will start failing. The key is not deleted — it
              stays in the list, marked revoked, so that who revoked it and when still
              has an answer.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => revoke.mutate()}
              className="bg-destructive text-destructive-foreground hover:bg-destructive-hover"
            >
              Revoke
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </TableRow>
  );
}

function CreateKeyDialog({
  open,
  onOpenChange,
  pending,
  onCreate,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pending: boolean;
  onCreate: (name: string, scopes: string[]) => void;
}) {
  const [name, setName] = React.useState('');
  const [scope, setScope] = React.useState<string>('read');



  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Create a key</DialogTitle>
          <DialogDescription>
            The key is returned once. It is hashed before it is stored, so it cannot be
            shown again.
          </DialogDescription>
        </DialogHeader>
        <form
          // The key remounts the form whenever the dialog opens, so
          // it always starts empty.
          key={String(open)}
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (name.trim()) onCreate(name.trim(), [scope]);
          }}
        >
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="key-name">Name</Label>
            <Input
              id="key-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Reporting service"
              autoFocus
              required
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="key-scope">Scope</Label>
            <Select value={scope} onValueChange={setScope}>
              <SelectTrigger id="key-scope">
                <SelectValue placeholder="read" />
              </SelectTrigger>
              <SelectContent>
                {SCOPES.map((item) => (
                  <SelectItem key={item} value={item}>
                    {item}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">
              <code className="font-mono">read</code> searches, <code className="font-mono">write</code>{' '}
              ingests, <code className="font-mono">admin</code> manages keys.
            </p>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!name.trim() || pending}>
              {pending ? 'Creating…' : 'Create key'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function PlaintextDialog({
  plaintext,
  onClose,
}: {
  plaintext: string | null;
  onClose: () => void;
}) {
  return (
    <Dialog open={plaintext !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Your new key</DialogTitle>
          <DialogDescription>
            Copy it now. This will not be shown again.
          </DialogDescription>
        </DialogHeader>
        <div className="flex items-center gap-2 rounded-md border border-border bg-muted/50 px-3 py-2">
          <code className="min-w-0 flex-1 break-all font-mono text-xs">{plaintext}</code>
          <CopyButton value={plaintext ?? ''} label="the new key" />
        </div>
        <DialogFooter>
          <Button onClick={onClose}>Done</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* -- usage -- */

function UsageTab({
  range,
  onRangeChange,
}: {
  range: number;
  onRangeChange: (value: number) => void;
}) {
  const overview = useQuery({
    queryKey: queryKeys.overview(range),
    queryFn: () => api.overview(range),
  });

  // The per-day breakdown is not in the overview: it is counted here
  // from the event log, so it is only as complete as the log is.
  //
  // The window is computed when the query runs, not when the
  // component renders: a `Date.now()` in the *key* would change on
  // every render and the query would refetch itself for ever, and
  // computing it during render is an impure call.
  const events = useQuery({
    queryKey: queryKeys.events({ limit: 500, range }),
    queryFn: () => api.events({ limit: 500, since: Date.now() / 1000 - range }),
  });

  const data = overview.data;
  const retrieval = data?.retrieval;
  const days = React.useMemo(() => dailyRequests(events.data?.events ?? []), [events.data]);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-sm font-medium">Usage</h2>
          <p className="text-sm text-muted-foreground">
            What the server has been asked for in this window.
          </p>
        </div>
        <div className="flex items-center gap-1 rounded-md border border-border p-0.5">
          {RANGES.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => onRangeChange(option.value)}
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
      </div>

      {overview.isError ? (
        <ErrorState
          title="The usage could not load"
          description={(overview.error as { detail?: string })?.detail}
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
      ) : retrieval ? (
        <MetricStrip>
          <MetricCell
            label="Requests"
            value={formatCount(data?.totals.retrieval_requests ?? retrieval.requests)}
            hint="retrievals"
          />
          <MetricCell label="Avg latency" value={formatDuration(retrieval.avg_latency_ms)} />
          <MetricCell label="p50" value={formatDuration(retrieval.p50_ms)} />
          <MetricCell label="p95" value={formatDuration(retrieval.p95_ms)} />
          <MetricCell label="Error rate" value={formatPercent(retrieval.error_rate)} />
          <MetricCell
            label="Chunks"
            value={formatCount(data?.totals.chunks)}
            hint="in the corpus"
          />
        </MetricStrip>
      ) : null}

      <section className="flex flex-col gap-3">
        <h3 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
          Requests by day
        </h3>
        {events.isError ? (
          <ErrorState
            title="The daily breakdown could not load"
            description={(events.error as { detail?: string })?.detail}
            onRetry={() => void events.refetch()}
          />
        ) : events.isLoading ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 4 }).map((_, index) => (
              <Skeleton key={index} className="h-6 w-full" />
            ))}
          </div>
        ) : days.length ? (
          <>
            <DailyBars days={days} />
            {events.data && events.data.total > events.data.events.length ? (
              <p className="text-xs text-muted-foreground">
                Counted from the last {formatCount(events.data.events.length)} recorded
                events. The log holds {formatCount(events.data.total)} in this window, so
                the earliest requests in it are not in these bars.
              </p>
            ) : null}
          </>
        ) : (
          <EmptyState
            title="No requests in this window"
            description="Nothing has been searched recently."
          />
        )}
      </section>
    </>
  );
}

interface DailyCount {
  day: string;
  count: number;
}

/** Count the retrieval events by the day they happened.
 *
 *  The event log is the only place a per-day count exists. It is
 *  capped, so the number is what the log holds — not necessarily
 *  every request that was made. */
function dailyRequests(
  events: { started_at: number; operation: string | null }[],
): DailyCount[] {
  const counts = new Map<string, number>();
  for (const event of events) {
    if (event.operation !== 'POST /search') continue;
    const day = new Date(event.started_at * 1000).toISOString().slice(0, 10);
    counts.set(day, (counts.get(day) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([day, count]) => ({ day, count }))
    .sort((a, b) => (a.day < b.day ? -1 : 1));
}

function DailyBars({ days }: { days: DailyCount[] }) {
  const max = days.reduce((peak, day) => Math.max(peak, day.count), 0);

  return (
    <ul className="flex flex-col gap-1.5">
      {days.map((day) => (
        <li key={day.day} className="flex items-center gap-3">
          <span className="w-24 shrink-0 font-mono text-[11px] text-muted-foreground">
            {day.day}
          </span>
          <span className="h-2 flex-1 overflow-hidden rounded-sm bg-muted">
            <span
              className="block h-full rounded-sm bg-primary"
              style={{ width: `${max ? Math.max(2, (day.count / max) * 100) : 0}%` }}
            />
          </span>
          <span className="w-12 shrink-0 text-right font-mono text-xs" data-numeric>
            {formatCount(day.count)}
          </span>
        </li>
      ))}
    </ul>
  );
}

/* -- quickstart -- */

const QUICKSTART_STEPS = [
  {
    title: 'Install it',
    body: 'The package pulls in the server, the pipeline and the SDK.',
    code: 'pip install trovell-rag',
  },
  {
    title: 'Set the machine up',
    body: 'It detects what is installed, asks which vector store and embedding provider you want, shows you the configuration before it is written, and then checks it with a real embedding call.',
    code: 'trovell init',
  },
  {
    title: 'Serve it',
    body: 'The server binds to 127.0.0.1 by default and reads .env from the working directory.',
    code: 'trovell serve',
  },
  {
    title: 'Search it',
    body: 'Ingest a document, then ask a question. The response says whether the sparse ranking contributed, and what the scores mean.',
    code: `curl -X POST ${BASE_URL}/ingest \\\n  -H "Authorization: Bearer $TROVELL_API_KEY" \\\n  -F "files=@./report.pdf"

curl -X POST ${BASE_URL}/search \\
  -H "Authorization: Bearer $TROVELL_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"query": "What is the retention policy?", "top_k": 8}'`,
  },
];

function QuickstartTab() {
  return (
    <>
      <div className="flex flex-col gap-1">
        <h2 className="text-sm font-medium">Quickstart</h2>
        <p className="text-sm text-muted-foreground">
          Four commands from nothing to a search result.
        </p>
      </div>

      <ol className="flex flex-col gap-4">
        {QUICKSTART_STEPS.map((step, index) => (
          <li
            key={step.title}
            className="flex flex-col gap-2 rounded-md border border-border px-4 py-4"
          >
            <div className="flex items-center gap-2">
              <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
                Step {index + 1}
              </span>
              <h3 className="text-sm font-medium">{step.title}</h3>
            </div>
            <p className="text-sm text-muted-foreground">{step.body}</p>
            <CodeBlock code={step.code} label={`step ${index + 1}`} />
          </li>
        ))}
      </ol>

      <section className="flex flex-col gap-2 rounded-md border border-border px-4 py-4">
        <h3 className="text-sm font-medium">The Python SDK</h3>
        <p className="text-sm text-muted-foreground">
          The same API, as a client. It raises on an HTTP error rather than returning
          one, so a failure is an exception and not a status code.
        </p>
        <CodeBlock
          label="the Python example"
          code={`from trovell import Client

client = Client(base_url="${BASE_URL}", api_key="tvk_...")

hits = client.search("retention policy", top_k=8)
for hit in hits["results"]:
    print(hit["score"], hit["chunk_id"], hit["text"][:80])`}
        />
      </section>
    </>
  );
}

/* -- reference -- */

interface RouteDoc {
  method: 'GET' | 'POST';
  path: string;
  description: string;
  /** A JSON body, for the routes that take one. */
  json?: Record<string, unknown>;
  /** A multipart field, for the routes that take a file. */
  file?: { field: string; value: string };
}

/**
 * The endpoints.
 *
 * One list, and the curl examples are generated from it — a curl
 * example written by hand next to a table is a curl example that
 * stops matching the row above it.
 */
const ROUTES: RouteDoc[] = [
  {
    method: 'GET',
    path: '/health',
    description: "The server's liveness, and whether it needs a key.",
  },
  {
    method: 'POST',
    path: '/search',
    description: 'Search the corpus. The only required field is the query.',
    json: { query: 'What is the retention policy?', top_k: 8 },
  },
  {
    method: 'POST',
    path: '/ingest',
    description: 'Ingest one or more files, inline, and return one record per file.',
    file: { field: 'files', value: '@./report.pdf' },
  },
  {
    method: 'POST',
    path: '/jobs',
    description: 'Queue a file for the worker. Returns a job id immediately.',
    file: { field: 'file', value: '@./big-report.pdf' },
  },
  {
    method: 'GET',
    path: '/jobs/{job_id}',
    description: 'The status of a queued job.',
  },
  {
    method: 'POST',
    path: '/preview',
    description: 'Parse and chunk a file without embedding or storing it.',
    file: { field: 'file', value: '@./report.pdf' },
  },
];

/** The curl for a route. Generated, never hand-written. */
function curlFor(route: RouteDoc): string {
  const lines = [
    `curl -X ${route.method} ${BASE_URL}${route.path}`,
    `  -H "Authorization: Bearer $TROVELL_API_KEY"`,
  ];
  if (route.json) {
    lines.push('  -H "Content-Type: application/json"');
    lines.push(`  -d '${JSON.stringify(route.json)}'`);
  }
  if (route.file) {
    lines.push(`  -F "${route.file.field}=${route.file.value}"`);
  }
  return lines.join(' \\\n');
}

function ReferenceTab() {
  return (
    <>
      <div className="flex flex-col gap-1">
        <h2 className="text-sm font-medium">Endpoints</h2>
        <p className="text-sm text-muted-foreground">
          The API this server serves. Every request carries the key as a bearer token.
        </p>
      </div>

      <div className="rounded-md border border-border">
        <Table>
          <TableCaption className="sr-only">
            The HTTP endpoints of the Trovell API, with what each one does.
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead>Method</TableHead>
              <TableHead>Path</TableHead>
              <TableHead>What it does</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {ROUTES.map((route) => (
              <TableRow key={`${route.method} ${route.path}`}>
                <TableCell>
                  <Badge variant="secondary">{route.method}</Badge>
                </TableCell>
                <TableCell>
                  <code className="font-mono text-xs">{route.path}</code>
                </TableCell>
                <TableCell className="text-muted-foreground">{route.description}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <section className="flex flex-col gap-3">
        <h3 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
          With curl
        </h3>
        <p className="text-sm text-muted-foreground">
          Set the key in the environment first:{' '}
          <code className="font-mono">export TROVELL_API_KEY=tvk_…</code>
        </p>
        {ROUTES.map((route) => (
          <div key={`curl-${route.method} ${route.path}`} className="flex flex-col gap-1.5">
            <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
              {route.method} {route.path}
            </span>
            <CodeBlock code={curlFor(route)} label={`${route.method} ${route.path}`} />
          </div>
        ))}
      </section>
    </>
  );
}

/* -- pieces -- */

function CodeBlock({ code, label }: { code: string; label: string }) {
  return (
    <div className="group relative rounded-md border border-border bg-muted/50">
      <pre className="overflow-x-auto px-3 py-2.5 pr-16 font-mono text-xs leading-relaxed">
        <code>{code}</code>
      </pre>
      <span className="absolute right-2 top-2">
        <CopyButton value={code} label={label} />
      </span>
    </div>
  );
}
