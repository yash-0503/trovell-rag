'use client';

import * as React from 'react';
import { useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ActivityIcon,
  FileTextIcon,
  FlaskConicalIcon,
  LayoutDashboardIcon,
  LibraryIcon,
  RefreshCwIcon,
  UploadIcon,
} from 'lucide-react';

import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from '@/components/ui/command';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';

const PAGE_COMMANDS = [
  { label: 'Overview', href: '/overview', icon: LayoutDashboardIcon },
  { label: 'Knowledge bases', href: '/knowledge-bases', icon: LibraryIcon },
  { label: 'Documents', href: '/documents', icon: FileTextIcon },
  { label: 'Playground', href: '/playground', icon: FlaskConicalIcon },
  { label: 'Observability', href: '/observability', icon: ActivityIcon },
];

/**
 * The command palette.
 *
 * A static export has no prefetching, so the palette is how a reader
 * gets around fast. It searches the pages, the actions, and the
 * corpus — the knowledge bases and documents already in the query
 * cache, so it can find something by name without a round trip.
 */
export function CommandPalette() {
  const [open, setOpen] = React.useState(false);
  const router = useRouter();
  const queryClient = useQueryClient();

  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'k' && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setOpen((value) => !value);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, []);

  const knowledgeBases = useQuery({
    queryKey: queryKeys.knowledgeBases,
    queryFn: api.knowledgeBases,
    staleTime: 30_000,
  });
  const documents = useQuery({
    queryKey: queryKeys.documents({ limit: 50 }),
    queryFn: () => api.documents({ limit: 50 }),
    staleTime: 30_000,
  });

  const go = React.useCallback(
    (href: string) => {
      setOpen(false);
      // The path is the app's own — Next prepends the basePath.
      router.push(href);
    },
    [router],
  );

  const refresh = React.useCallback(() => {
    void queryClient.invalidateQueries();
  }, [queryClient]);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex h-8 items-center gap-2 rounded-md border border-border px-2.5 text-sm text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        // The accessible name has to contain the visible text, or a
        // screen reader user hears a name that is not on the screen.
        // "Search ⌘K" is both.
        aria-label="Search ⌘K"
      >
        <span className="hidden sm:inline">Search</span>
        {/*
         * The badge uses the *foreground* colour, not the muted one:
         * muted text on the muted ground is 4.16:1, which fails AA at
         * this size.
         */}
        <kbd className="hidden rounded-sm border border-border bg-muted px-1 font-mono text-[10px] text-foreground sm:inline">
          ⌘K
        </kbd>
      </button>

      <CommandDialog open={open} onOpenChange={setOpen}>
        <CommandInput placeholder="Search pages, knowledge bases and documents…" />
        <CommandList>
          <CommandEmpty>No matches.</CommandEmpty>

          <CommandGroup heading="Navigate">
            {PAGE_COMMANDS.map((page) => {
              const Icon = page.icon;
              return (
                <CommandItem
                  key={page.href}
                  value={page.label}
                  onSelect={() => go(page.href)}
                >
                  <Icon />
                  {page.label}
                </CommandItem>
              );
            })}
          </CommandGroup>

          <CommandSeparator />

          <CommandGroup heading="Actions">
            <CommandItem
              value="Refresh all data"
              onSelect={() => {
                refresh();
                setOpen(false);
              }}
            >
              <RefreshCwIcon />
              Refresh all data
            </CommandItem>
            <CommandItem value="Upload a document" onSelect={() => go('/documents?upload=1')}>
              <UploadIcon />
              Upload a document
            </CommandItem>
            <CommandItem value="Run a playground query" onSelect={() => go('/playground')}>
              <FlaskConicalIcon />
              Run a playground query
            </CommandItem>
          </CommandGroup>

          {knowledgeBases.data?.knowledge_bases.length ? (
            <>
              <CommandSeparator />
              <CommandGroup heading="Knowledge bases">
                {knowledgeBases.data.knowledge_bases.map((kb) => (
                  <CommandItem
                    key={kb.kb_id}
                    value={`${kb.name} ${kb.kb_id}`}
                    onSelect={() => go(`/knowledge-bases?kb=${kb.kb_id}`)}
                  >
                    <LibraryIcon />
                    <span className="truncate">{kb.name}</span>
                    <span className="ml-auto font-mono text-[11px] text-muted-foreground">
                      {kb.document_count}
                    </span>
                  </CommandItem>
                ))}
              </CommandGroup>
            </>
          ) : null}

          {documents.data?.documents.length ? (
            <>
              <CommandSeparator />
              <CommandGroup heading="Documents">
                {documents.data.documents.slice(0, 20).map((document) => (
                  <CommandItem
                    key={document.doc_id}
                    value={`${document.filename ?? ''} ${document.doc_id}`}
                    onSelect={() => go(`/documents?doc=${document.doc_id}`)}
                  >
                    <FileTextIcon />
                    <span className="truncate">{document.filename ?? document.doc_id}</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            </>
          ) : null}
        </CommandList>
      </CommandDialog>
    </>
  );
}
