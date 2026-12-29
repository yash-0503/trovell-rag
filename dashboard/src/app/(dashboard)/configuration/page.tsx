'use client';

import * as React from 'react';
import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { InfoIcon } from 'lucide-react';

import { ErrorState } from '@/components/common/error-state';
import { PageHeader } from '@/components/common/page-header';
import { SupportBadge } from '@/components/common/support-badge';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { ScrollArea } from '@/components/ui/scroll-area';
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
import type { AppConfig } from '@/lib/api/types';
import { CHUNKING_PRESETS } from '@/lib/constants';

/**
 * The configuration inspector.
 *
 * Almost everything here is read from the environment at startup, so
 * the dashboard cannot change it. That is worth saying out loud on
 * the page: a screen full of greyed-out inputs reads as a broken
 * screen, and a screen that says "these are the server's settings,
 * and they are fixed until it restarts" reads as a truthful one.
 *
 * So: no editable controls at all. What the page has is a read-only
 * view, and a badge on every section saying whether changing it is
 * possible today.
 */

const TABS = [
  { value: 'storage', label: 'Storage' },
  { value: 'embedding', label: 'Embedding' },
  { value: 'chunking', label: 'Chunking' },
  { value: 'retrieval', label: 'Retrieval' },
  { value: 'metadata', label: 'Metadata' },
  { value: 'keys', label: 'API keys' },
] as const;

type TabValue = (typeof TABS)[number]['value'];

function isTab(value: string): value is TabValue {
  return TABS.some((tab) => tab.value === value);
}

interface Knob {
  label: string;
  /** The key in the server's `effective` object. */
  setting: string;
  /** Whether the value is a credential and must not be printed. */
  secret?: boolean;
}

interface Backend {
  /** The key the server uses, in `capabilities.storage` and `vector_db`. */
  key: string;
  label: string;
  description: string;
  knobs: Knob[];
}

const BACKENDS: Backend[] = [
  {
    key: 'sqlite',
    label: 'SQLite',
    description:
      'A local file beside the project. The default — a fresh install works with no database server and no container.',
    knobs: [{ label: 'Database file', setting: 'local_db_path' }],
  },
  {
    key: 'pgvector',
    label: 'PostgreSQL / pgvector',
    description:
      'Postgres with the pgvector extension. The right choice once the corpus outgrows a file on disk.',
    knobs: [{ label: 'Connection string', setting: 'pg_conn', secret: true }],
  },
  {
    key: 'qdrant',
    label: 'Qdrant',
    description:
      'A standalone vector database. Useful when the corpus is large or several services read it at once.',
    knobs: [
      { label: 'Host', setting: 'qdrant_host' },
      { label: 'Port', setting: 'qdrant_port' },
    ],
  },
];

/**
 * The parent numbers the context-rich preset uses.
 *
 * `CHUNKING_PRESETS` in `@/lib/constants` carries the child numbers;
 * the parent/child preset has a second pair on top of them, and the
 * server is the authority for both.
 */
const PARENT_PRESETS: Record<string, { target: number; overlap: number }> = {
  context_rich: { target: 3000, overlap: 300 },
};

const METADATA_FIELDS = [
  {
    name: 'element_type',
    description: 'What the chunk came from — a paragraph, a heading, a table, a code block.',
  },
  {
    name: 'chunking_strategy',
    description: 'The strategy that produced the chunk, so a corpus can be traced back to how it was cut.',
  },
  { name: 'page_number', description: 'The page of the source document the chunk came from, when the format has pages.' },
  { name: 'section_path', description: 'The heading path that leads to the chunk — ["Retention", "Exceptions"].' },
  { name: 'kb_id', description: 'The knowledge base the chunk belongs to, so a search can be scoped to one.' },
];

export default function ConfigurationPage() {
  return (
    <React.Suspense fallback={<ConfigurationSkeleton />}>
      <ConfigurationInner />
    </React.Suspense>
  );
}

function ConfigurationSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-4 w-72" />
      </div>
      <Skeleton className="h-9 w-96" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

function ConfigurationInner() {
  const { get, setParams } = useUrlState();
  const requested = get('tab');
  const tab: TabValue = isTab(requested) ? requested : 'storage';

  const config = useQuery({
    queryKey: queryKeys.config,
    queryFn: api.config,
  });

  const data = config.data;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Operations"
        title="Configuration"
        description="An inspector for the server's effective settings. They are read from the environment at startup, so they do not change until the server restarts."
      />

      {config.isError ? (
        <ErrorState
          title="The configuration could not load"
          description={(config.error as { detail?: string })?.detail}
          onRetry={() => void config.refetch()}
        />
      ) : null}

      {config.isLoading ? (
        <ConfigurationSkeleton />
      ) : data ? (
        <>
          <Alert>
            <InfoIcon />
            <AlertTitle>This page is read-only</AlertTitle>
            <AlertDescription>
              Every value below comes from the server&apos;s environment and is fixed for
              the life of the process. Nothing here can be edited from the dashboard.
            </AlertDescription>
          </Alert>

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

            <TabsContent value="storage" className="flex flex-col gap-4">
              <StorageTab config={data} />
            </TabsContent>
            <TabsContent value="embedding" className="flex flex-col gap-4">
              <EmbeddingTab config={data} />
            </TabsContent>
            <TabsContent value="chunking" className="flex flex-col gap-4">
              <ChunkingTab config={data} />
            </TabsContent>
            <TabsContent value="retrieval" className="flex flex-col gap-4">
              <RetrievalTab config={data} />
            </TabsContent>
            <TabsContent value="metadata" className="flex flex-col gap-4">
              <MetadataTab config={data} />
            </TabsContent>
            <TabsContent value="keys" className="flex flex-col gap-4">
              <ApiKeysTab config={data} />
            </TabsContent>
          </Tabs>

          <RawConfig effective={data.effective} />
        </>
      ) : null}
    </div>
  );
}

/* -- the tabs -- */

function StorageTab({ config }: { config: AppConfig }) {
  const { effective, capabilities, vector_db } = config;

  return (
    <>
      <SectionHeading
        title="Vector store"
        description="Where the corpus lives. The server reads this once, at startup."
        level={capabilities.runtime_reconfiguration}
      />
      <div className="grid gap-4 lg:grid-cols-3">
        {BACKENDS.map((backend) => {
          const active = vector_db === backend.key;
          return (
            <section
              key={backend.key}
              className="flex flex-col gap-3 rounded-md border border-border px-4 py-4"
              aria-label={backend.label}
            >
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-medium">{backend.label}</h3>
                {active ? <Badge>Active</Badge> : null}
                <SupportBadge level={capabilities.storage[backend.key] ?? 'planned'} />
              </div>
              <p className="text-sm text-muted-foreground">{backend.description}</p>
              <dl className="flex flex-col gap-2">
                {backend.knobs.map((knob) => (
                  <Setting
                    key={knob.setting}
                    label={knob.label}
                    setting={knob.setting}
                    effective={effective}
                    secret={knob.secret}
                  />
                ))}
              </dl>
            </section>
          );
        })}
      </div>
    </>
  );
}

function EmbeddingTab({ config }: { config: AppConfig }) {
  const { effective, capabilities } = config;

  const provider = readString(effective, 'embed_provider');
  const model = readString(effective, 'embed_model');
  const dimension = readString(effective, 'embed_dim');
  const baseUrl = readString(effective, 'embed_base_url');
  const apiKey = readString(effective, 'embed_api_key');

  return (
    <>
      <SectionHeading
        title="Embedding provider"
        description="The model that turns text into vectors. The corpus is bound to it."
        level={capabilities.runtime_reconfiguration}
      />

      <section className="flex flex-col gap-4 rounded-md border border-border px-4 py-4">
        <dl className="grid gap-4 sm:grid-cols-2">
          <Setting label="Provider" setting="embed_provider" effective={effective} />
          <Setting label="Model" setting="embed_model" effective={effective} />
          <Setting label="Base URL" setting="embed_base_url" effective={effective} />
          <Setting label="Dimension" setting="embed_dim" effective={effective} />
        </dl>

        <div className="flex flex-col gap-1.5">
          <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            API key
          </span>
          <div className="flex items-center gap-2">
            <Badge variant={apiKey ? 'success' : 'outline'}>
              {apiKey ? 'set' : 'not set'}
            </Badge>
            <span className="text-sm text-muted-foreground">
              {apiKey
                ? 'The provider credential is present. It is never shown here.'
                : 'No credential. A local provider (Ollama, fastembed) does not need one.'}
            </span>
          </div>
        </div>
      </section>

      <section className="flex flex-col gap-3 rounded-md border border-border px-4 py-4">
        <h3 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
          The chain
        </h3>
        <ol className="flex flex-wrap items-center gap-2 text-sm">
          <ChainStep label="Provider" value={provider ?? '—'} />
          <Arrow />
          <ChainStep label="Model" value={model ?? '—'} />
          <Arrow />
          <ChainStep label="Dimension" value={dimension ?? '—'} />
        </ol>
        <p className="text-sm text-muted-foreground">
          The provider fixes the model, and the model fixes the dimension. Changing the
          model changes the dimension, and a corpus whose vectors have the wrong
          dimension cannot be searched — it has to be re-ingested from scratch.
        </p>
        {baseUrl ? (
          <p className="text-sm text-muted-foreground">
            The provider is reached at <code className="font-mono">{baseUrl}</code>. Any
            OpenAI-compatible server works — Ollama, vLLM, LM Studio, Together.
          </p>
        ) : null}
      </section>
    </>
  );
}

function ChunkingTab({ config }: { config: AppConfig }) {
  const { effective, capabilities } = config;
  // The server reports its chunking mode when it exposes one. The
  // built-in default is `balanced`, and the presets below are the
  // server's own numbers either way.
  const reportedMode = readString(effective, 'chunking_mode');
  const mode = reportedMode ?? 'balanced';

  const presets = Object.entries(CHUNKING_PRESETS);

  return (
    <>
      <SectionHeading
        title="Chunking"
        description="How a document is cut into the pieces that are embedded and searched."
        level={capabilities.runtime_reconfiguration}
      />

      <section className="flex flex-col gap-4 rounded-md border border-border px-4 py-4">
        <div className="flex flex-col gap-1.5">
          <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            Default mode
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <code className="font-mono text-sm">{mode}</code>
            {reportedMode ? (
              <span className="text-sm text-muted-foreground">
                — the mode a request gets when it does not ask for another.
              </span>
            ) : (
              <span className="text-sm text-muted-foreground">
                — the built-in default. The server reads{' '}
                <code className="font-mono">CHUNKING_MODE</code> at startup and does not
                report the result here.
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col gap-2">
          <h3 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
            The presets
          </h3>
          <div className="rounded-md border border-border">
            <Table>
              <TableCaption className="px-3 py-2 text-left text-xs text-muted-foreground">
                The chunk sizes the server ships with. A request can override them with
                <code className="font-mono"> chunking_mode</code>.
              </TableCaption>
              <TableHeader>
                <TableRow>
                  <TableHead>Preset</TableHead>
                  <TableHead className="text-right">Target</TableHead>
                  <TableHead className="text-right">Overlap</TableHead>
                  <TableHead className="text-right">Parent target</TableHead>
                  <TableHead className="text-right">Parent overlap</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {presets.map(([name, preset]) => {
                  const parent = PARENT_PRESETS[name];
                  const active = name === mode;
                  return (
                    <TableRow key={name}>
                      <TableCell>
                        <code className="font-mono text-xs">{name}</code>
                        {active ? (
                          <Badge className="ml-2" variant="secondary">
                            default
                          </Badge>
                        ) : null}
                        {name === 'auto' ? (
                          <span className="ml-2 text-xs text-muted-foreground">
                            an alias for precise
                          </span>
                        ) : null}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs" data-numeric>
                        {preset.target}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs" data-numeric>
                        {preset.overlap}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs" data-numeric>
                        {parent ? parent.target : '—'}
                      </TableCell>
                      <TableCell className="text-right font-mono text-xs" data-numeric>
                        {parent ? parent.overlap : '—'}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
          <p className="text-sm text-muted-foreground">
            Sizes are characters, not tokens. The context-rich preset also cuts a wide
            parent around each child, so a search can return more of the surrounding
            passage than the child alone holds.
          </p>
        </div>
      </section>
    </>
  );
}

function RetrievalTab({ config }: { config: AppConfig }) {
  const { effective, capabilities } = config;

  const rerankEnabled = readBoolean(effective, 'rerank_enabled');
  const hybrid = readBoolean(effective, 'hybrid_enabled');

  return (
    <>
      <SectionHeading
        title="Retrieval"
        description="How a query is turned into results, and what the server does before it answers."
        level={capabilities.runtime_reconfiguration}
      />

      <section className="flex flex-col gap-4 rounded-md border border-border px-4 py-4">
        <dl className="grid gap-4 sm:grid-cols-2">
          <Setting label="Default top-k" setting="default_top_k" effective={effective} />
          <Setting label="Dense minimum score" setting="dense_min_score" effective={effective} />
          <Setting label="Dense confident gap" setting="dense_confident_gap" effective={effective} />
          <Setting label="Rerank" setting="rerank_enabled" effective={effective} />
          <Setting label="Rerank provider" setting="rerank_provider" effective={effective} />
          <Setting label="Rerank model" setting="rerank_model" effective={effective} />
        </dl>
      </section>

      <section className="flex flex-col gap-3 rounded-md border border-border px-4 py-4">
        <h3 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
          How it reads
        </h3>
        <dl className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <dt className="text-sm font-medium">Dense retrieval</dt>
            <dd className="text-sm text-muted-foreground">
              The vector store is searched first. A result below the dense minimum score
              is treated as uncertain, and a top-two gap under the confident gap means
              the store is not sure either.
            </dd>
          </div>
          <div className="flex flex-col gap-1">
            <dt className="text-sm font-medium">Hybrid (BM25)</dt>
            <dd className="text-sm text-muted-foreground">
              {hybrid === null ? (
                <>
                  Not a server-wide setting. The lexical half is opt-in per request, and
                  the answer reports whether it contributed.
                </>
              ) : hybrid ? (
                'Enabled. Sparse and dense rankings are fused with RRF.'
              ) : (
                'Disabled. Retrieval is dense-only unless a request opts in.'
              )}
            </dd>
          </div>
          <div className="flex flex-col gap-1">
            <dt className="text-sm font-medium">Rerank</dt>
            <dd className="text-sm text-muted-foreground">
              {rerankEnabled === null ? (
                'The server does not report a rerank setting.'
              ) : rerankEnabled ? (
                <>
                  On by default. A cross-encoder re-scores the candidates — better on most
                  corpora, worse on some.
                </>
              ) : (
                <>
                  Off by default. A request can still ask for it with{' '}
                  <code className="font-mono">rerank: true</code>.
                </>
              )}
            </dd>
          </div>
        </dl>
      </section>
    </>
  );
}

function MetadataTab({ config }: { config: AppConfig }) {
  const { capabilities } = config;

  return (
    <>
      <SectionHeading
        title="Metadata"
        description="What is recorded about every chunk when it is written."
        level={capabilities.metadata_editor}
      />

      <section className="flex flex-col gap-4 rounded-md border border-border px-4 py-4">
        <p className="text-sm text-muted-foreground">
          Every chunk carries these fields. They are written during ingestion and read
          back by the filters, so a search can be narrowed by page, by section or by
          knowledge base without reading the text.
        </p>
        <div className="rounded-md border border-border">
          <Table>
            <TableCaption className="px-3 py-2 text-left text-xs text-muted-foreground">
              The metadata stored per chunk.
            </TableCaption>
            <TableHeader>
              <TableRow>
                <TableHead>Field</TableHead>
                <TableHead>What it holds</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {METADATA_FIELDS.map((field) => (
                <TableRow key={field.name}>
                  <TableCell className="align-top">
                    <code className="font-mono text-xs">{field.name}</code>
                  </TableCell>
                  <TableCell className="align-top text-muted-foreground">
                    {field.description}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </section>

      <Alert variant="warning">
        <InfoIcon />
        <AlertTitle>Editing metadata is planned, not shipped</AlertTitle>
        <AlertDescription>
          There is no endpoint that edits a chunk&apos;s metadata, so the dashboard
          offers no editor for it. The values above are what the server wrote.
        </AlertDescription>
      </Alert>
    </>
  );
}

function ApiKeysTab({ config }: { config: AppConfig }) {
  const { capabilities } = config;
  const management = capabilities.api_key_management;

  return (
    <>
      <SectionHeading
        title="API keys"
        description="Who may call this server, and how the keys are managed."
        level={management}
      />

      <section className="flex flex-col gap-3 rounded-md border border-border px-4 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <SupportBadge level={management} />
          <span className="text-sm text-muted-foreground">
            {management === 'supported'
              ? 'Key management is enabled. Keys can be created and revoked from the dashboard.'
              : management === 'read-only'
                ? 'Key management is disabled. The dashboard can list the keys but not mint or revoke them.'
                : 'Key management is not available.'}
          </span>
        </div>
        <p className="text-sm text-muted-foreground">
          When management is off, the server refuses the create and revoke endpoints
          outright. It is the server that decides, not the dashboard — the dashboard
          only mirrors the answer.
        </p>
        <p className="text-sm text-muted-foreground">
          Keys themselves are managed on the{' '}
          <Link
            href="/developers"
            className="font-medium underline underline-offset-4 hover:text-foreground"
          >
            Developers page
          </Link>
          .
        </p>
      </section>
    </>
  );
}

/* -- pieces -- */

function SectionHeading({
  title,
  description,
  level,
}: {
  title: string;
  description: string;
  level: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="min-w-0">
        <h2 className="text-sm font-medium">{title}</h2>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <SupportBadge level={level} />
    </div>
  );
}

function Setting({
  label,
  setting,
  effective,
  secret,
}: {
  label: string;
  setting: string;
  effective: Record<string, unknown>;
  secret?: boolean;
}) {
  const raw = effective[setting];
  const value = raw === null || raw === undefined ? null : formatValue(raw);

  return (
    <div className="flex flex-col gap-0.5">
      <dt className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        {label}
      </dt>
      <dd className="font-mono text-sm break-words">{secret ? maskSecret(value) : (value ?? '—')}</dd>
    </div>
  );
}

function ChainStep({ label, value }: { label: string; value: string }) {
  return (
    <li className="flex items-center gap-2 rounded-md border border-border px-3 py-1.5">
      <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        {label}
      </span>
      <code className="font-mono text-sm">{value}</code>
    </li>
  );
}

function Arrow() {
  return (
    <li aria-hidden className="text-muted-foreground">
      →
    </li>
  );
}

function RawConfig({ effective }: { effective: Record<string, unknown> }) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
          Raw effective configuration
        </h2>
        <p className="text-sm text-muted-foreground">
          Everything the server resolved, exactly as it resolved it. Credentials are
          already masked by the server.
        </p>
      </div>
      <ScrollArea className="max-h-96 rounded-md border border-border">
        <pre className="px-4 py-3 font-mono text-xs leading-relaxed">
          {JSON.stringify(effective, null, 2)}
        </pre>
      </ScrollArea>
    </section>
  );
}

/* -- reading the server's dict -- */

/** A value as the page shows it. A boolean reads as on/off rather
 *  than as Python's True/False. */
function formatValue(value: unknown): string {
  if (typeof value === 'boolean') return value ? 'on' : 'off';
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  return JSON.stringify(value);
}

function readString(effective: Record<string, unknown>, key: string): string | null {
  const value = effective[key];
  if (value === null || value === undefined) return null;
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return JSON.stringify(value);
}

function readBoolean(effective: Record<string, unknown>, key: string): boolean | null {
  const value = effective[key];
  if (typeof value === 'boolean') return value;
  if (typeof value === 'string') {
    if (value === '1' || value.toLowerCase() === 'true') return true;
    if (value === '0' || value.toLowerCase() === 'false') return false;
  }
  return null;
}

/** A credential is never printed. The server masks the ones it knows
 *  about; this covers the rest. */
function maskSecret(value: string | null): string {
  if (!value) return 'not set';
  return '***set***';
}
