'use client';

import * as React from 'react';
import { usePathname } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { MenuIcon, XIcon } from 'lucide-react';

import { NavLinks } from '@/components/app-shell/navigation';
import { ConnectGate, Topbar } from '@/components/app-shell/topbar';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { useConnection } from '@/hooks/use-connection';
import { queryKeys } from '@/lib/api/keys';
import { api } from '@/lib/api/client';

/**
 * The app shell.
 *
 * A sidebar, a topbar and the page. The sidebar is the way around
 * and the command palette is the fast way around — a static export
 * has no prefetching, so the palette earns its place.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const [navOpen, setNavOpen] = React.useState(false);
  const pathname = usePathname();

  // The mobile navigation closes on navigation. The effect is the
  // only way to catch a navigation the user did not click — the
  // browser's back button — so it stays, but it does not set state
  // synchronously in the effect body: the state is only reset when
  // the navigation is actually open.
  const navWasOpen = React.useRef(false);
  React.useEffect(() => {
    if (navWasOpen.current) {
      navWasOpen.current = false;
      setNavOpen(false);
    }
  }, [pathname]);

  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:border focus:border-border focus:bg-popover focus:px-3 focus:py-2 focus:text-sm"
      >
        Skip to content
      </a>

      <Topbar
        onOpenNav={() => {
          navWasOpen.current = true;
          setNavOpen(true);
        }}
      />

      <div className="flex flex-1">
        {/* The permanent sidebar. Below `lg` it becomes a sheet. */}
        <aside className="hidden w-60 shrink-0 border-r border-border lg:block">
          <div className="sticky top-14 flex h-[calc(100vh-3.5rem)] flex-col overflow-y-auto px-3">
            <NavLinks />
            <StoreStatus />
          </div>
        </aside>

        {/* The mobile sidebar. */}
        {navOpen ? (
          <div className="fixed inset-0 z-40 lg:hidden">
            <button
              type="button"
              className="absolute inset-0 bg-black/50"
              onClick={() => setNavOpen(false)}
              aria-label="Close navigation"
            />
            <div className="absolute inset-y-0 left-0 w-72 max-w-[85vw] overflow-y-auto border-r border-border bg-background px-3 pt-3">
              <div className="flex items-center justify-between px-3 pb-2">
                <span className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
                  Trovell
                </span>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  onClick={() => setNavOpen(false)}
                  aria-label="Close navigation"
                >
                  <XIcon />
                </Button>
              </div>
              <NavLinks onNavigate={() => setNavOpen(false)} />
            </div>
          </div>
        ) : null}

        <main id="main" className="min-w-0 flex-1 px-4 py-6 md:px-6">
          <div className="mx-auto w-full max-w-[1600px]">{children}</div>
        </main>
      </div>
    </div>
  );
}

/** What the server is and what it is storing.
 *
 *  Two facts that are worth having in view at all times: which
 *  vector store the corpus is in, and whether the server is
 *  protected. */
function StoreStatus() {
  const connection = useConnection();
  const queryClient = useQueryClient();
  const health = useQuery({
    queryKey: queryKeys.health,
    queryFn: api.health,
    staleTime: 60_000,
  });

  if (connection.state === 'probing' || !health.data) {
    return (
      <div className="mt-auto border-t border-border px-3 py-3">
        <Skeleton className="h-3 w-24" />
      </div>
    );
  }

  return (
    <div className="mt-auto border-t border-border px-3 py-3">
      <p className="font-mono text-[10px] tracking-label uppercase text-muted-foreground">
        Vector store
      </p>
      <p className="mt-0.5 font-mono text-xs text-foreground">
        {health.data.vector_db_type}
      </p>
      <p className="mt-2 font-mono text-[10px] tracking-label uppercase text-muted-foreground">
        Auth
      </p>
      <p className="mt-0.5 font-mono text-xs text-foreground">
        {health.data.auth_required ? 'API key required' : 'none — open'}
      </p>
      <button
        type="button"
        onClick={() => {
          void queryClient.invalidateQueries({ queryKey: queryKeys.health });
        }}
        className="mt-2 font-mono text-[10px] tracking-label uppercase text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
      >
        Refresh
      </button>
    </div>
  );
}
