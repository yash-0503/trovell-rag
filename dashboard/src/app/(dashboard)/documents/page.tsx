'use client';

import * as React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  FileTextIcon,
  MoreHorizontalIcon,
  RefreshCwIcon,
  TrashIcon,
  UploadIcon,
} from 'lucide-react';
import { toast } from 'sonner';

import { EmptyState } from '@/components/common/empty-state';
import { ErrorState } from '@/components/common/error-state';
import { CopyButton, MonoId } from '@/components/common/mono-id';
import { PageHeader, PageToolbar } from '@/components/common/page-header';
import {
  CardList,
  CardListItem,
  RecordCard,
  ResponsiveTable,
} from '@/components/common/responsive-table';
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
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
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
import { CHUNKING_MODES, CHUNKING_PRESETS } from '@/lib/constants';
import {
  fileTypeOf,
  formatBytes,
  formatCount,
  formatDuration,
  formatPage,
  formatRelative,
} from '@/lib/format';

const PAGE_SIZE = 25;

function DocumentsPageInner() {
  const { get, setParams } = useUrlState();
  const selectedId = get('doc');
  const tab = get('tab') || 'metadata';
  const query = useQueryClient();
  void query;

  const [search, setSearch] = React.useState('');
  const [status, setStatus] = React.useState('all');
  const [kb, setKb] = React.useState('all');
  const [page, setPage] = React.useState(0);
  // The dialogs are rendered by the page, not by the menu items that
  // open them: a dialog inside the dropdown's tree is unmounted with
  // the dropdown when the menu closes, and it closes itself before it
  // can be seen. See DeleteDocumentDialog.
  const [dialog, setDialog] = React.useState<
    | { kind: 'delete'; docId: string; name: string }
    | { kind: 'reprocess'; docId: string; name: string; sourceAvailable: boolean }
    | { kind: 'retry'; docId: string; name: string }
    | null
  >(null);

  const knowledgeBases = useQuery({
    queryKey: queryKeys.knowledgeBases,
    queryFn: api.knowledgeBases,
  });

  const documents = useQuery({
    queryKey: queryKeys.documents({ page, pageSize: PAGE_SIZE, status, kb, q: search }),
    queryFn: () =>
      api.documents({
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
        status: status === 'all' ? undefined : status,
        kb_id: kb === 'all' ? undefined : kb,
        q: search || undefined,
      }),
  });

  const selected = documents.data?.documents.find((document) => document.doc_id === selectedId);

  const select = (docId: string | null, nextTab?: string) => {
    setParams({ doc: docId, tab: nextTab ?? (docId ? tab : null) });
  };

  const total = documents.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Corpus"
        title="Documents"
        description="Every document in the corpus, with what the parser made of it."
        actions={
          <Button onClick={() => setParams({ upload: '1' })}>
            <UploadIcon />
            Upload documents
          </Button>
        }
      />

      <PageToolbar
        filters={
          <>
            <Input
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(0);
              }}
              placeholder="Search by filename"
              className="h-8 w-52"
              aria-label="Search documents by filename"
            />
            <Select
              value={status}
              onValueChange={(value) => {
                setStatus(value);
                setPage(0);
              }}
            >
              <SelectTrigger className="h-8 w-36" aria-label="Filter by status">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All statuses</SelectItem>
                <SelectItem value="complete">Complete</SelectItem>
                <SelectItem value="running">Running</SelectItem>
                <SelectItem value="pending">Pending</SelectItem>
                <SelectItem value="failed">Failed</SelectItem>
              </SelectContent>
            </Select>
            <Select
              value={kb}
              onValueChange={(value) => {
                setKb(value);
                setPage(0);
              }}
            >
              <SelectTrigger className="h-8 w-44" aria-label="Filter by knowledge base">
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
          </>
        }
        count={
          documents.data
            ? `${formatCount(total)} document${total === 1 ? '' : 's'}`
            : undefined
        }
        actions={
          pageCount > 1 ? (
            <div className="flex items-center gap-1">
              <Button
                variant="outline"
                size="sm"
                disabled={page === 0}
                onClick={() => setPage((value) => Math.max(0, value - 1))}
              >
                Previous
              </Button>
              <span className="font-mono text-[11px] text-muted-foreground">
                {page + 1}/{pageCount}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= pageCount - 1}
                onClick={() => setPage((value) => value + 1)}
              >
                Next
              </Button>
            </div>
          ) : undefined
        }
      />

      {documents.isError ? (
        <ErrorState
          title="The documents could not load"
          description={(documents.error as { detail?: string })?.detail}
          onRetry={() => void documents.refetch()}
        />
      ) : null}

      {documents.isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, index) => (
            <Skeleton key={index} className="h-9 w-full" />
          ))}
        </div>
      ) : documents.data?.documents.length ? (
        <ResponsiveTable
          className="rounded-md border border-border"
          table={
            <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Knowledge base</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Pages</TableHead>
                <TableHead className="text-right">Chunks</TableHead>
                <TableHead className="text-right">Size</TableHead>
                <TableHead>Created</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {documents.data.documents.map((document) => (
                <TableRow key={document.doc_id}>
                  <TableCell>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] uppercase text-muted-foreground">
                        {fileTypeOf(document.filename)}
                      </span>
                      <button
                        type="button"
                        onClick={() => select(document.doc_id)}
                        className="truncate text-left font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        {document.filename ?? document.doc_id}
                      </button>
                    </div>
                  </TableCell>
                  <TableCell className="text-sm text-muted-foreground">
                    {document.kb_name ?? '—'}
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={document.status} />
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs" data-numeric>
                    {document.page_count ?? '—'}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs" data-numeric>
                    {formatCount(document.chunk_count)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs" data-numeric>
                    {formatBytes(document.size_bytes)}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {formatRelative(document.created_at)}
                  </TableCell>
                  <TableCell>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Actions for ${document.filename ?? document.doc_id}`}
                        >
                          <MoreHorizontalIcon />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem onSelect={() => select(document.doc_id)}>
                          Open
                        </DropdownMenuItem>
                        {document.status === 'failed' ? (
                          <RetryItem
                            onRetry={() =>
                              setDialog({
                                kind: 'retry',
                                docId: document.doc_id,
                                name: document.filename ?? '',
                              })
                            }
                          />
                        ) : null}
                        <ReprocessItem
                          sourceAvailable={document.source_available}
                          onReprocess={() =>
                            setDialog({
                              kind: 'reprocess',
                              docId: document.doc_id,
                              name: document.filename ?? '',
                              sourceAvailable: document.source_available,
                            })
                          }
                        />
                        <DeleteItem
                          onDelete={() =>
                            setDialog({
                              kind: 'delete',
                              docId: document.doc_id,
                              name: document.filename ?? '',
                            })
                          }
                        />
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          }
          cards={
            <CardList>
              {documents.data.documents.map((document) => (
                <CardListItem key={document.doc_id}>
                  <div className="flex items-center gap-2 pb-1">
                    <span className="font-mono text-[11px] uppercase text-muted-foreground">
                      {fileTypeOf(document.filename)}
                    </span>
                    <button
                      type="button"
                      onClick={() => select(document.doc_id)}
                      className="min-w-0 flex-1 truncate text-left text-sm font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {document.filename ?? document.doc_id}
                    </button>
                    <StatusBadge status={document.status} />
                  </div>
                  <RecordCard label="Knowledge base">{document.kb_name ?? '—'}</RecordCard>
                  <RecordCard label="Chunks">
                    <span className="font-mono">{formatCount(document.chunk_count)}</span>
                  </RecordCard>
                  <RecordCard label="Size">
                    <span className="font-mono">{formatBytes(document.size_bytes)}</span>
                  </RecordCard>
                </CardListItem>
              ))}
            </CardList>
          }
        />
      ) : documents.data ? (
        <EmptyState
          title={
            search || status !== 'all' || kb !== 'all'
              ? 'No documents match those filters'
              : 'No documents yet'
          }
          description={
            search || status !== 'all' || kb !== 'all'
              ? 'Try widening the filters.'
              : 'Upload a document to build a corpus.'
          }
          action={
            search || status !== 'all' || kb !== 'all' ? undefined : (
              <Button onClick={() => setParams({ upload: '1' })}>
                <UploadIcon />
                Upload a document
              </Button>
            )
          }
        />
      ) : null}

      <UploadSheet open={get('upload') === '1'} onOpenChange={(open) => setParams({ upload: open ? '1' : null })} />

      <DocumentSheet
        document={selected ?? null}
        tab={tab}
        onTabChange={(next) => setParams({ tab: next })}
        onClose={() => setParams({ doc: null, tab: null })}
      />

      {dialog?.kind === 'delete' ? (
        <DeleteDocumentDialog
          docId={dialog.docId}
          name={dialog.name}
          onClose={() => setDialog(null)}
        />
      ) : null}

      {dialog?.kind === 'reprocess' ? (
        <ReprocessDocumentDialog
          docId={dialog.docId}
          name={dialog.name}
          sourceAvailable={dialog.sourceAvailable}
          onClose={() => setDialog(null)}
        />
      ) : null}

      {dialog?.kind === 'retry' ? (
        <RetryDocumentDialog
          docId={dialog.docId}
          name={dialog.name}
          onClose={() => setDialog(null)}
        />
      ) : null}
    </div>
  );
}

export default function DocumentsPage() {
  // `useUrlState` reads the search parameters, and a statically
  // exported route that does that has to be inside a Suspense
  // boundary — otherwise the build refuses to prerender it.
  return (
    <React.Suspense fallback={<DocumentsSkeleton />}>
      <DocumentsPageInner />
    </React.Suspense>
  );
}

function DocumentsSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <Skeleton className="h-6 w-40" />
      <div className="flex flex-col gap-2">
        {Array.from({ length: 6 }).map((_, index) => (
          <Skeleton key={index} className="h-9 w-full" />
        ))}
      </div>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  if (status === 'complete') return <Badge variant="success">Complete</Badge>;
  if (status === 'failed') return <Badge variant="destructive">Failed</Badge>;
  if (status === 'running') return <Badge variant="secondary">Running</Badge>;
  return <Badge variant="outline">Pending</Badge>;
}

/**
 * The menu item that starts a delete.
 *
 * It opens nothing itself: the dialog lives on the page, because a
 * dialog rendered inside the dropdown's tree is unmounted the moment
 * the menu closes — which is the same moment the dialog opens.
 */
function DeleteItem({ onDelete }: { onDelete: () => void }) {
  return (
    <DropdownMenuItem onSelect={onDelete} className="text-destructive">
      <TrashIcon />
      Delete
    </DropdownMenuItem>
  );
}

/**
 * The delete confirmation, rendered by the page.
 */
function DeleteDocumentDialog({
  docId,
  name,
  onClose,
}: {
  docId: string;
  name: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();

  const remove = useMutation({
    mutationFn: () => api.deleteDocument(docId),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      toast.success(`Deleted “${name}”. ${result.chunks_deleted} chunk(s) removed.`);
      onClose();
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not delete it.');
    },
  });

  return (
    <AlertDialog open onOpenChange={(next) => { if (!next) onClose(); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Delete {name}?</AlertDialogTitle>
          <AlertDialogDescription>
            The document and its chunks are removed from the corpus. There is no undo.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => remove.mutate()}
            className="bg-destructive text-destructive-foreground hover:bg-destructive-hover"
          >
            Delete
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * The menu item that starts a re-process.
 *
 * It opens nothing itself — the dialog lives on the page. See
 * DeleteDocumentDialog for why.
 */
function ReprocessItem({
  sourceAvailable,
  onReprocess,
}: {
  sourceAvailable: boolean;
  onReprocess: () => void;
}) {
  return (
    <DropdownMenuItem onSelect={onReprocess}>
      <RefreshCwIcon />
      {sourceAvailable ? 'Reprocess' : 'Re-upload & reprocess'}
    </DropdownMenuItem>
  );
}

/**
 * The re-process confirmation, rendered by the page.
 *
 * Two cases, and they are not the same thing. When the source was
 * retained, the document can be re-processed as it is. When it was
 * not, the file has to be uploaded again — and the UI says so
 * rather than offering a one-click action that cannot work.
 */
function ReprocessDocumentDialog({
  docId,
  name,
  sourceAvailable,
  onClose,
}: {
  docId: string;
  name: string;
  sourceAvailable: boolean;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [file, setFile] = React.useState<File | null>(null);

  const reprocess = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.append('file', file);
      return api.reprocessDocument(docId, form);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      toast.success(`Re-processing “${name}”.`);
      onClose();
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not re-process it.');
    },
  });

  return (
    <AlertDialog open onOpenChange={(next) => { if (!next) onClose(); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            {sourceAvailable ? `Reprocess ${name}?` : `Re-upload and reprocess ${name}?`}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {sourceAvailable ? (
              <>
                The document is parsed and chunked again from its retained source. The
                chunks it currently has are replaced.
              </>
            ) : (
              <>
                The original bytes of this document were not retained, so it cannot be
                re-processed without uploading the file again. Choose the file to
                replace it.
              </>
            )}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {!sourceAvailable ? (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="reprocess-file">The document</Label>
            <input
              id="reprocess-file"
              type="file"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              className="text-sm file:mr-3 file:rounded-sm file:border-0 file:bg-muted file:px-2.5 file:py-1.5 file:text-sm file:font-medium"
            />
          </div>
        ) : null}
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={!sourceAvailable && !file}
            onClick={() => reprocess.mutate()}
          >
            {sourceAvailable ? 'Reprocess' : 'Upload and reprocess'}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/**
 * The menu item that starts a retry.
 *
 * It opens nothing itself — the dialog lives on the page. See
 * DeleteDocumentDialog for why.
 */
function RetryItem({ onRetry }: { onRetry: () => void }) {
  return (
    <DropdownMenuItem onSelect={onRetry}>
      <RefreshCwIcon />
      Retry
    </DropdownMenuItem>
  );
}

/**
 * The retry confirmation, rendered by the page.
 */
function RetryDocumentDialog({
  docId,
  name,
  onClose,
}: {
  docId: string;
  name: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [file, setFile] = React.useState<File | null>(null);

  const retry = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.append('file', file);
      return api.retryDocument(docId, form);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      toast.success(`Retrying “${name}”.`);
      onClose();
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not retry it.');
    },
  });

  return (
    <AlertDialog open onOpenChange={(next) => { if (!next) onClose(); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Retry {name}?</AlertDialogTitle>
          <AlertDialogDescription>
            The ingest runs again. If the original bytes were not retained, upload the
            file again to retry it.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="retry-file">The document (if it was not retained)</Label>
          <input
            id="retry-file"
            type="file"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="text-sm file:mr-3 file:rounded-sm file:border-0 file:bg-muted file:px-2.5 file:py-1.5 file:text-sm file:font-medium"
          />
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={() => retry.mutate()}>Retry</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function UploadSheet({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const queryClient = useQueryClient();
  const [files, setFiles] = React.useState<File[]>([]);
  const [mode, setMode] = React.useState('balanced');
  const [config, setConfig] = React.useState('');
  const [kbId, setKbId] = React.useState('default');
  const [progress, setProgress] = React.useState<number | null>(null);

  const knowledgeBases = useQuery({
    queryKey: queryKeys.knowledgeBases,
    queryFn: api.knowledgeBases,
  });

  const upload = useMutation({
    mutationFn: async () => {
      const form = new FormData();
      for (const file of files) form.append('file', file);
      form.append('kb_id', kbId);
      form.append('chunking_mode', mode);
      if (mode === 'custom' && config.trim()) {
        form.append('chunking_config', config.trim());
      }
      return api.uploadDocument(form);
    },
    onSuccess: (result) => {
      onOpenChange(false);
      setFiles([]);
      setProgress(null);
      void queryClient.invalidateQueries({ queryKey: ['documents'] });
      toast.success(`Uploaded ${files.length} document(s). Job ${result.job_id}.`);
    },
    onError: (error) => {
      setProgress(null);
      toast.error((error as { detail?: string })?.detail ?? 'The upload failed.');
    },
  });

  const preset = CHUNKING_PRESETS[mode];

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle>Upload documents</SheetTitle>
          <SheetDescription>
            Files are parsed, chunked, embedded and stored. Watch them on the Documents
            page.
          </SheetDescription>
        </SheetHeader>
        <form
          className="flex flex-1 flex-col gap-5 p-5"
          onSubmit={(event) => {
            event.preventDefault();
            if (files.length) upload.mutate();
          }}
        >
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="upload-files">Files</Label>
            <input
              id="upload-files"
              type="file"
              multiple
              onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
              className="text-sm file:mr-3 file:rounded-sm file:border-0 file:bg-muted file:px-2.5 file:py-1.5 file:text-sm file:font-medium"
            />
            {files.length ? (
              <ul className="mt-1 flex flex-col gap-1">
                {files.map((file) => (
                  <li
                    key={file.name}
                    className="flex items-center justify-between gap-2 text-xs text-muted-foreground"
                  >
                    <span className="truncate">{file.name}</span>
                    <span className="font-mono">{formatBytes(file.size)}</span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="upload-kb">Knowledge base</Label>
            <Select value={kbId} onValueChange={setKbId}>
              <SelectTrigger id="upload-kb">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {knowledgeBases.data?.knowledge_bases.map((item) => (
                  <SelectItem key={item.kb_id} value={item.kb_id}>
                    {item.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="upload-mode">Chunking mode</Label>
            <Select value={mode} onValueChange={setMode}>
              <SelectTrigger id="upload-mode">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {CHUNKING_MODES.map((item) => (
                  <SelectItem key={item.value} value={item.value}>
                    {item.label} — {item.hint}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {mode !== 'custom' && preset ? (
              <p className="font-mono text-[11px] text-muted-foreground">
                {preset.target} chars, {preset.overlap} overlap
              </p>
            ) : null}
          </div>

          {mode === 'custom' ? (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="upload-config">Chunking configuration (JSON)</Label>
              <textarea
                id="upload-config"
                value={config}
                onChange={(event) => setConfig(event.target.value)}
                rows={4}
                spellCheck={false}
                placeholder='{"target_chars": 900, "overlap_chars": 120}'
                className="rounded-md border border-input bg-background px-3 py-2 font-mono text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              />
              <p className="text-xs text-muted-foreground">
                Unknown keys are rejected by the server. The valid keys are target_chars,
                overlap_chars, min_chunk_chars, strategy, parent_target_chars,
                parent_overlap_chars, sentence_pack and preserve_atomic_units.
              </p>
            </div>
          ) : null}

          {progress !== null ? (
            <div className="flex flex-col gap-1.5">
              <Progress value={progress} />
              <span className="font-mono text-[11px] text-muted-foreground">
                Uploading…
              </span>
            </div>
          ) : null}

          <div className="mt-auto flex flex-row justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!files.length || upload.isPending}>
              {upload.isPending ? 'Uploading…' : 'Upload'}
            </Button>
          </div>
        </form>
      </SheetContent>
    </Sheet>
  );
}

function DocumentSheet({
  document,
  tab,
  onTabChange,
  onClose,
}: {
  document: {
    doc_id: string;
    kb_id: string | null;
    kb_name: string | null;
    filename: string | null;
    mime_type: string | null;
    size_bytes: number | null;
    page_count: number | null;
    status: string;
    chunk_count: number | null;
    chunking_mode: string | null;
    chunking_strategy: string | null;
    error: string | null;
    job_id: string | null;
    ingest_run_id: string | null;
    request_id: string | null;
    duration_ms: number | null;
    source_available: boolean;
    created_at: number;
    updated_at: number;
  } | null;
  tab: string;
  onTabChange: (tab: string) => void;
  onClose: () => void;
}) {
  const detail = useQuery({
    queryKey: queryKeys.document(document?.doc_id ?? ''),
    queryFn: () => api.document(document!.doc_id, { chunk_limit: 50 }),
    enabled: Boolean(document),
  });

  const document_ = detail.data?.document ?? document;
  const chunks = detail.data?.chunks ?? [];

  return (
    <Sheet open={Boolean(document)} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>{document_?.filename ?? 'Document'}</SheetTitle>
          <SheetDescription>
            {document_ ? (
              <span className="flex flex-wrap items-center gap-2">
                <StatusBadge status={document_.status} />
                {document_.kb_name ? <span>{document_.kb_name}</span> : null}
                <MonoId value={document_.doc_id} />
              </span>
            ) : null}
          </SheetDescription>
        </SheetHeader>

        {document_ ? (
          <Tabs value={tab} onValueChange={onTabChange} className="flex flex-1 flex-col">
            <TabsList>
              <TabsTrigger value="metadata">Metadata</TabsTrigger>
              <TabsTrigger value="content">Parsed content</TabsTrigger>
              <TabsTrigger value="chunks">Chunks</TabsTrigger>
            </TabsList>

            <TabsContent value="metadata" className="overflow-y-auto p-5">
              {document_.error ? (
                <div className="mb-4 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2">
                  <p className="font-mono text-[11px] tracking-label uppercase text-destructive">
                    The ingest failed
                  </p>
                  <p className="mt-1 text-sm text-destructive">{document_.error}</p>
                </div>
              ) : null}
              <dl className="grid grid-cols-[9rem_1fr] gap-x-4 gap-y-2 text-sm">
                <Field label="Document id">
                  <MonoId value={document_.doc_id} chars={24} />
                </Field>
                <Field label="Filename">{document_.filename ?? '—'}</Field>
                <Field label="Type">{document_.mime_type ?? '—'}</Field>
                <Field label="Size">{formatBytes(document_.size_bytes)}</Field>
                <Field label="Pages">{document_.page_count ?? '—'}</Field>
                <Field label="Chunks">{formatCount(document_.chunk_count)}</Field>
                <Field label="Chunking">
                  {document_.chunking_mode ?? '—'}
                  {document_.chunking_strategy ? (
                    <span className="ml-1.5 font-mono text-xs text-muted-foreground">
                      ({document_.chunking_strategy})
                    </span>
                  ) : null}
                </Field>
                <Field label="Ingest took">{formatDuration(document_.duration_ms)}</Field>
                <Field label="Job">
                  <MonoId value={document_.job_id} />
                </Field>
                <Field label="Run">
                  <MonoId value={document_.ingest_run_id} />
                </Field>
                <Field label="Request">
                  <MonoId value={document_.request_id} />
                </Field>
                <Field label="Source kept">
                  {document_.source_available ? (
                    <Badge variant="success">Retained</Badge>
                  ) : (
                    <Badge variant="outline">Not retained</Badge>
                  )}
                </Field>
                <Field label="Created">{new Date(document_.created_at * 1000).toLocaleString()}</Field>
              </dl>
            </TabsContent>

            <TabsContent value="content" className="overflow-y-auto p-5">
              {chunks.length ? (
                <div className="flex flex-col gap-4">
                  {chunks.map((chunk, index) => (
                    <article key={chunk.chunk_id ?? index} className="flex flex-col gap-1">
                      {chunk.section_path?.length ? (
                        <p className="font-mono text-[11px] text-muted-foreground">
                          {chunk.section_path.join(' › ')}
                        </p>
                      ) : null}
                      <p className="font-serif text-[15px] leading-relaxed">{chunk.text}</p>
                    </article>
                  ))}
                </div>
              ) : (
                <EmptyState
                  title="No parsed content"
                  description="The chunks have not been loaded yet, or this document has none."
                />
              )}
            </TabsContent>

            <TabsContent value="chunks" className="overflow-y-auto p-5">
              {chunks.length ? (
                <div className="rounded-md border border-border">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Element</TableHead>
                        <TableHead>Page</TableHead>
                        <TableHead>Section</TableHead>
                        <TableHead className="text-right">Chars</TableHead>
                        <TableHead className="w-10" />
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {chunks.map((chunk) => (
                        <TableRow key={chunk.chunk_id}>
                          <TableCell>
                            <Badge variant="secondary">{chunk.element_type}</Badge>
                          </TableCell>
                          <TableCell className="font-mono text-xs">
                            {formatPage(chunk.page_number)}
                          </TableCell>
                          <TableCell className="font-mono text-xs text-muted-foreground">
                            {chunk.section_path?.join(' › ') || '—'}
                          </TableCell>
                          <TableCell className="text-right font-mono text-xs" data-numeric>
                            {chunk.text?.length ?? 0}
                          </TableCell>
                          <TableCell>
                            <CopyButton value={chunk.text ?? ''} label="chunk text" />
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              ) : (
                <EmptyState title="No chunks" description="This document has no chunks." />
              )}
            </TabsContent>
          </Tabs>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        {label}
      </dt>
      <dd className="min-w-0">{children}</dd>
    </>
  );
}
