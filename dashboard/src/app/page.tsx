'use client';

import * as React from 'react';
import { useRouter } from 'next/navigation';

/**
 * The dashboard's root.
 *
 * A redirect rather than a page: `/dashboard` is where a reader lands
 * and the Overview is where they meant to be.
 */
export default function DashboardRoot() {
  const router = useRouter();

  React.useEffect(() => {
    // The app's own path, without the basePath: the router prepends
    // `/dashboard` itself, and a path that already carries it lands
    // on `/dashboard/dashboard/overview` — the 404 page.
    router.replace('/overview');
  }, [router]);

  return (
    <main className="flex min-h-screen items-center justify-center">
      <p className="font-mono text-[11px] tracking-label uppercase text-muted-foreground">
        Opening the dashboard…
      </p>
    </main>
  );
}
