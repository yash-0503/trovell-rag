'use client';

import * as React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  LibraryIcon,
  MoreHorizontalIcon,
  PlusIcon,
  RefreshCwIcon,
  TrashIcon,
} from 'lucide-react';
import { toast } from 'sonner';

import { EmptyState } from '@/components/common/empty-state';
import { ErrorState } from '@/components/common/error-state';
import { MonoId } from '@/components/common/mono-id';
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
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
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
import { Textarea } from '@/components/ui/textarea';
import { useUrlState } from '@/hooks/use-url-state';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';
import { formatCount, formatRelative } from '@/lib/format';

export default function KnowledgeBasesPage() {
  const { get, setParams } = useUrlState();
  const selectedId = get('kb');
  const [query, setQuery] = React.useState('');
  const [creating, setCreating] = React.useState(false);
  // The dialogs are rendered by the page, not by the menu items that
  // open them: a dialog inside the dropdown's tree is unmounted with
  // the dropdown when the menu closes, and it closes itself before it
  // can be seen. See DeleteKnowledgeBaseDialog.
  const [dialog, setDialog] = React.useState<
    { kind: 'delete' | 'reindex'; kbId: string; kbName: string } | null
  >(null);

  const queryClient = useQueryClient();

  const knowledgeBases = useQuery({
    queryKey: queryKeys.knowledgeBases,
    queryFn: api.knowledgeBases,
  });

  const selected = knowledgeBases.data?.knowledge_bases.find((kb) => kb.kb_id === selectedId);

  const create = useMutation({
    mutationFn: (input: { name: string; description?: string }) =>
      api.createKnowledgeBase(input.name, input.description),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.knowledgeBases });
      setCreating(false);
      toast.success(`Created “${result.knowledge_base.name}”`);
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not create it.');
    },
  });

  const select = (kbId: string | null) => {
    setParams({ kb: kbId });
  };

  const filtered = (knowledgeBases.data?.knowledge_bases ?? []).filter((kb) =>
    kb.name.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow="Corpus"
        title="Knowledge bases"
        description="A named group of documents. A search scoped to one returns only that group’s chunks."
        actions={
          <Button onClick={() => setCreating(true)}>
            <PlusIcon />
            New knowledge base
          </Button>
        }
      />

      <PageToolbar
        filters={
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search by name"
            className="h-8 w-56"
            aria-label="Search knowledge bases by name"
          />
        }
        count={
          knowledgeBases.data
            ? `${formatCount(filtered.length)} of ${formatCount(knowledgeBases.data.count)}`
            : undefined
        }
      />

      {knowledgeBases.isError ? (
        <ErrorState
          title="The knowledge bases could not load"
          description={(knowledgeBases.error as { detail?: string })?.detail}
          onRetry={() => void knowledgeBases.refetch()}
        />
      ) : null}

      {knowledgeBases.isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 4 }).map((_, index) => (
            <Skeleton key={index} className="h-10 w-full" />
          ))}
        </div>
      ) : filtered.length ? (
        <ResponsiveTable
          className="rounded-md border border-border"
          table={
            <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead className="text-right">Documents</TableHead>
                <TableHead className="text-right">Chunks</TableHead>
                <TableHead>Index status</TableHead>
                <TableHead>Created</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((kb) => (
                <TableRow key={kb.kb_id}>
                  <TableCell>
                    <button
                      type="button"
                      onClick={() => select(kb.kb_id)}
                      className="text-left font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {kb.name}
                    </button>
                    {kb.description ? (
                      <p className="mt-0.5 max-w-md truncate text-xs text-muted-foreground">
                        {kb.description}
                      </p>
                    ) : null}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs" data-numeric>
                    {formatCount(kb.document_count)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs" data-numeric>
                    {formatCount(kb.chunk_count)}
                  </TableCell>
                  <TableCell>
                    {kb.failed_count > 0 ? (
                      <Badge variant="destructive">{kb.failed_count} failed</Badge>
                    ) : kb.pending_count > 0 ? (
                      <Badge variant="secondary">{kb.pending_count} indexing</Badge>
                    ) : (
                      <Badge variant="success">Indexed</Badge>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {formatRelative(kb.created_at)}
                  </TableCell>
                  <TableCell>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Actions for ${kb.name}`}
                        >
                          <MoreHorizontalIcon />
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuItem onSelect={() => select(kb.kb_id)}>
                          Open
                        </DropdownMenuItem>
                        <ReindexItem
                          onReindex={() =>
                            setDialog({ kind: 'reindex', kbId: kb.kb_id, kbName: kb.name })
                          }
                        />
                        <DeleteItem
                          onDelete={() =>
                            setDialog({ kind: 'delete', kbId: kb.kb_id, kbName: kb.name })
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
              {filtered.map((kb) => (
                <CardListItem key={kb.kb_id}>
                  <div className="flex items-center gap-2 pb-1">
                    <button
                      type="button"
                      onClick={() => select(kb.kb_id)}
                      className="min-w-0 flex-1 truncate text-left text-sm font-medium underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {kb.name}
                    </button>
                    {kb.failed_count > 0 ? (
                      <Badge variant="destructive">{kb.failed_count} failed</Badge>
                    ) : kb.pending_count > 0 ? (
                      <Badge variant="secondary">{kb.pending_count} indexing</Badge>
                    ) : (
                      <Badge variant="success">Indexed</Badge>
                    )}
                  </div>
                  <RecordCard label="Documents">
                    <span className="font-mono">{formatCount(kb.document_count)}</span>
                  </RecordCard>
                  <RecordCard label="Chunks">
                    <span className="font-mono">{formatCount(kb.chunk_count)}</span>
                  </RecordCard>
                </CardListItem>
              ))}
            </CardList>
          }
        />
      ) : knowledgeBases.data ? (
        <EmptyState
          title={query ? 'No knowledge base matches that name' : 'No knowledge bases yet'}
          description={
            query
              ? 'Try a different name.'
              : 'Create one to group the documents you want to search together.'
          }
          action={
            !query ? (
              <Button onClick={() => setCreating(true)}>
                <PlusIcon />
                Create one
              </Button>
            ) : undefined
          }
        />
      ) : null}

      <CreateSheet
        open={creating}
        onOpenChange={setCreating}
        onCreate={(name, description) => create.mutate({ name, description })}
        pending={create.isPending}
      />

      <KnowledgeBaseSheet
        kb={selected ?? null}
        onClose={() => select(null)}
        onChanged={() =>
          queryClient.invalidateQueries({ queryKey: queryKeys.knowledgeBases })
        }
      />

      {dialog?.kind === 'delete' ? (
        <DeleteKnowledgeBaseDialog
          kbId={dialog.kbId}
          kbName={dialog.kbName}
          onClose={() => setDialog(null)}
        />
      ) : null}

      {dialog?.kind === 'reindex' ? (
        <ReindexKnowledgeBaseDialog
          kbId={dialog.kbId}
          kbName={dialog.kbName}
          onClose={() => setDialog(null)}
        />
      ) : null}
    </div>
  );
}

/**
 * The menu item that starts a reindex.
 *
 * It opens nothing itself — the dialog lives on the page. See
 * DeleteKnowledgeBaseDialog for why.
 */
function ReindexItem({ onReindex }: { onReindex: () => void }) {
  return (
    <DropdownMenuItem onSelect={onReindex}>
      <RefreshCwIcon />
      Reindex
    </DropdownMenuItem>
  );
}

/**
 * The reindex confirmation, rendered by the page.
 */
function ReindexKnowledgeBaseDialog({
  kbId,
  kbName,
  onClose,
}: {
  kbId: string;
  kbName: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();

  const reindex = useMutation({
    mutationFn: () => api.reindexKnowledgeBase(kbId),
    onSuccess: (result) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.knowledgeBases });
      if (result.skipped.length) {
        toast.warning(
          `Re-queued ${result.queued} document(s). ${result.skipped.length} could not be re-processed — their source was not retained.`,
        );
      } else {
        toast.success(`Re-queued ${result.queued} document(s).`);
      }
      onClose();
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not reindex it.');
    },
  });

  return (
    <AlertDialog open onOpenChange={(next) => { if (!next) onClose(); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Reindex {kbName}?</AlertDialogTitle>
          <AlertDialogDescription>
            Every document in this knowledge base will be parsed and chunked again. A
            document whose source was not retained cannot be re-processed without
            being uploaded again, and will be reported as skipped.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={() => reindex.mutate()}>
            Reindex
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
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
function DeleteKnowledgeBaseDialog({
  kbId,
  kbName,
  onClose,
}: {
  kbId: string;
  kbName: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const [typed, setTyped] = React.useState('');

  const remove = useMutation({
    mutationFn: () => api.deleteKnowledgeBase(kbId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.knowledgeBases });
      toast.success(`Deleted “${kbName}”.`);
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
          <AlertDialogTitle>Delete {kbName}?</AlertDialogTitle>
          <AlertDialogDescription>
            A knowledge base that still holds documents is not deleted. Move or delete
            its documents first.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <div className="flex flex-col gap-2">
          <Label htmlFor="confirm-kb">Type the name to confirm</Label>
          <Input
            id="confirm-kb"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder={kbName}
          />
        </div>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={typed !== kbName}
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

function CreateSheet({
  open,
  onOpenChange,
  onCreate,
  pending,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCreate: (name: string, description?: string) => void;
  pending: boolean;
}) {
  const [name, setName] = React.useState('');
  const [description, setDescription] = React.useState('');

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle>New knowledge base</SheetTitle>
          <SheetDescription>
            A named group of documents. Documents you upload without choosing one go
            into the default knowledge base.
          </SheetDescription>
        </SheetHeader>
        <form
          // The key remounts the form whenever the sheet opens, so
          // it always starts empty. Resetting it in an effect
          // instead would be a state update in the effect body,
          // which causes a cascading render for no benefit.
          key={String(open)}
          className="flex flex-1 flex-col gap-4 p-5"
          onSubmit={(event) => {
            event.preventDefault();
            if (name.trim()) onCreate(name.trim(), description.trim() || undefined);
          }}
        >
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="kb-name">Name</Label>
            <Input
              id="kb-name"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Handbook"
              autoFocus
              required
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="kb-description">Description</Label>
            <Textarea
              id="kb-description"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What belongs in here?"
              rows={3}
            />
          </div>
          <SheetFooter className="mt-auto flex-row justify-end border-t-0 p-0">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={!name.trim() || pending}>
              {pending ? 'Creating…' : 'Create'}
            </Button>
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  );
}

function KnowledgeBaseSheet({
  kb,
  onClose,
  onChanged,
}: {
  kb: { kb_id: string; name: string; description: string | null; document_count: number; chunk_count: number; created_at: number } | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  /*
   * The form's values start as the knowledge base's, and are keyed on
   * its id so that opening a different one remounts the form with
   * that one's values. Setting them in an effect instead would be a
   * state update in the effect body.
   */
  const [name, setName] = React.useState(kb?.name ?? '');
  const [description, setDescription] = React.useState(kb?.description ?? '');

  const update = useMutation({
    mutationFn: () => api.updateKnowledgeBase(kb!.kb_id, { name, description }),
    onSuccess: () => {
      toast.success('Saved.');
      onChanged();
    },
    onError: (error) => {
      toast.error((error as { detail?: string })?.detail ?? 'Could not save it.');
    },
  });

  return (
    <Sheet open={Boolean(kb)} onOpenChange={(open) => !open && onClose()}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle>Knowledge base</SheetTitle>
          <SheetDescription>
            {kb ? <MonoId value={kb.kb_id} /> : null}
          </SheetDescription>
        </SheetHeader>
        {kb ? (
          <form
            key={kb.kb_id}
            className="flex flex-1 flex-col gap-4 p-5"
            onSubmit={(event) => {
              event.preventDefault();
              update.mutate();
            }}
          >
            <div className="grid grid-cols-2 gap-4 rounded-md border border-border px-4 py-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
                  Documents
                </span>
                <span className="font-mono text-lg" data-numeric>
                  {formatCount(kb.document_count)}
                </span>
              </div>
              <div className="flex flex-col gap-0.5">
                <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
                  Chunks
                </span>
                <span className="font-mono text-lg" data-numeric>
                  {formatCount(kb.chunk_count)}
                </span>
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="edit-kb-name">Name</Label>
              <Input
                id="edit-kb-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="edit-kb-description">Description</Label>
              <Textarea
                id="edit-kb-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                rows={3}
              />
            </div>

            <SheetFooter className="mt-auto flex-row justify-end border-t-0 p-0">
              <Button type="submit" disabled={update.isPending}>
                {update.isPending ? 'Saving…' : 'Save'}
              </Button>
            </SheetFooter>
          </form>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
