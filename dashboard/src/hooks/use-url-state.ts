'use client';

import * as React from 'react';
import { usePathname, useSearchParams } from 'next/navigation';

/**
 * The URL is the state.
 *
 * A static export cannot prerender a route for an id it does not
 * know yet, so a knowledge base, a document and an event are not
 * routes — they are query parameters. `/dashboard/documents?doc=doc-42`
 * is a real, shareable link that opens the same panel.
 *
 * This hook is the only place that reads or writes them, so every
 * page agrees on how the URL changes.
 *
 * **A caller must be inside a `<Suspense>` boundary.** Reading search
 * parameters in a statically exported route opts out of prerendering,
 * and Next refuses the build without the boundary — the error is
 * `missing-suspense-with-csr-bailout`.
 */
export function useUrlState() {
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const setParams = React.useCallback(
    (updates: Record<string, string | null | undefined>, options?: { replace?: boolean }) => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(updates)) {
        if (value === null || value === undefined || value === '') {
          next.delete(key);
        } else {
          next.set(key, value);
        }
      }
      const query = next.toString();

      /*
       * The native History API, not `router.replace`.
       *
       * `router.replace` takes an app path and prepends the
       * basePath to it — and `usePathname()` hands back a pathname
       * that already carries it, so passing one to the router would
       * double it. The native API takes the URL literally, which is
       * exactly what a query-string update wants: the path does not
       * change, only the parameters.
       *
       * Next's router listens for these, so `useSearchParams` still
       * updates and the components that read it re-render.
       */
      const url = query ? `${window.location.pathname}?${query}` : window.location.pathname;
      if (options?.replace === false) {
        window.history.pushState(null, '', url);
      } else {
        window.history.replaceState(null, '', url);
      }
    },
    [searchParams],
  );

  const get = React.useCallback(
    (key: string) => searchParams.get(key) ?? '',
    [searchParams],
  );

  return { get, setParams, searchParams, pathname };
}
